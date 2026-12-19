"""Paired release gates. Instrumented WASM timings are diagnostic only."""
from math import ceil, isfinite
from statistics import median

from perf_stages import stage_report
from perf_validation import BROWSER_TIMINGS, SCENES, validate, validate_browser


def quantiles(values):
    if not values or not all(isfinite(v) and v >= 0 for v in values):
        raise ValueError("Empty, negative or non-finite timings")
    return median(values), sorted(values)[ceil(.95 * len(values)) - 1]


def _timing_failure(pairs, *, ratio, floor):
    """CT-104: test magnitude on medians and consistency on paired direction."""
    a, b = zip(*pairs)
    left, right = quantiles(a)[0], quantiles(b)[0]

    slower = sum(y > x for x, y in pairs)
    required = ceil(.75 * len(pairs))
    if right > left * ratio and right - left > floor and slower >= required:
        return (f"gate medians {left:.6f} → {right:.6f} ms, slower {slower}/{len(pairs)} pairs "
                f"(limits >{ratio - 1:.0%} and >{floor:.2f} ms and >={required}/{len(pairs)})")
    return None


def regression(pairs, *, ratio, floor):
    return _timing_failure(pairs, ratio=ratio, floor=floor) is not None


# Trial values use the 60 Hz frame interval from spec/benchmark-plan.yaml.
FRAME_MS = 16.7


def _scene_pairs(blocks, scene):
    samples = [[row for row in block["rows"] if row["scene"] == scene] for block in blocks]
    # Adjacent AB, BA, BA, AB. Normalize each pair to (base, current).
    return [(samples[i], samples[j]) for i, j in ((0, 1), (3, 2), (5, 4), (6, 7))]


def _warm_samples(pairs, metric):
    # Skip the first open and the first cycle with screenshot collection.
    return [([metric(r) for r in a[1:]], [metric(r) for r in b[1:]]) for a, b in pairs]


def browser_phases(blocks):
    """Partition validated samples for diagnostics only. Restart at each browser launch."""
    for scene in SCENES:
        pairs = _scene_pairs(blocks, scene)
        if scene == "first":
            spans = (("cold", 0, 1), ("reopen", 1, None))
        else:
            spans = (("cycle 1", 0, 1), ("cycle 2", 1, 2),
                     ("cycle 3", 2, 3), ("cycles 4+", 3, None))
        for phase, start, end in spans:
            base, current = ([r for rows in arm for r in rows[start:end]]
                             for arm in zip(*pairs))
            yield scene, phase, base, current


def _phase_report(blocks):
    lines = ["", "### Chromium · startup and later cycles (diagnostic only)", "",
             "Median / p95 ms from request to DOM update and to the second animation callback. "
             "Each group has at most 16 samples per build, so nearest-rank p95 is the maximum. "
             "Cycle 1 includes screenshot collection after each timed scene. "
             "The release gates still use cycles 2 onward and the original open samples.", "",
             "| Scene | Phase | n per build | Base DOM | Current DOM | Base 2 rAF | Current 2 rAF |",
             "|---|---|---:|---:|---:|---:|---:|"]
    for scene, phase, base, current in browser_phases(blocks):
        cells = []
        for key in ("dom", "frame"):
            for rows in (base, current):
                mid, tail = quantiles([r[key] for r in rows])
                cells.append(f"{mid:.3f} / {tail:.3f}")
        lines.append(f"| {scene} | {phase} | {len(base)} | " + " | ".join(cells) + " |")
    return lines


def _medians(samples):
    return [(median(a), median(b)) for a, b in samples]


def browser_pairs(blocks, scene):
    """Matched DOM block medians for the release gate and its controls."""
    validate_browser(blocks)
    return _medians(_warm_samples(_scene_pairs(blocks, scene), lambda r: r["dom"]))


def dom_failure(pairs):
    failure = _timing_failure(pairs, ratio=1.35, floor=4.)
    if failure:
        return failure
    # Slow scenes can lose half a frame without crossing the percentage gate.
    # Require the existing 4 ms floor in every pair for this second test.
    deltas = [b - a for a, b in pairs]
    gap = median(deltas)
    over = sum(delta > FRAME_MS / 2 for delta in deltas)
    if min(deltas) > 4. and over >= 3:
        a, b = map(median, zip(*pairs))
        return (f"gate medians {a:.6f} → {b:.6f} ms, median paired delay {gap:.6f} ms "
                f"({over}/{len(pairs)} pairs >{FRAME_MS / 2:.2f} ms, >=3 required), all pairs >4.00 ms "
                "(all required)")
    return None


def _repeated_failure(pairs, *, floor, ratio=1., pooled=None):
    # Single cold observations and block maxima are noisy. Require the
    # full magnitude in at least three distinct pairs, not just direction.
    def exceeds(a, b):
        return b > a * ratio and b - a > floor

    count = sum(exceeds(a, b) for a, b in pairs)
    if count < 3 or (pooled is not None and not exceeds(*pooled)):
        return None
    a, b = pooled if pooled is not None else map(median, zip(*pairs))
    label = "pooled p95" if pooled is not None else "gate medians"
    relative = f">{ratio - 1:.0%} and " if ratio > 1. else ""
    scope = "pooled and " if pooled is not None else ""
    return (f"{label} {a:.6f} → {b:.6f} ms, {count}/{len(pairs)} pairs over limits "
            f"({relative}>{floor:.2f} ms, {scope}>=3/{len(pairs)} pairs)")


def summarize(wasm, blocks, *, require_browser=False):
    validate(wasm, blocks, require_browser=require_browser)
    report, failures = _report(wasm, blocks)
    return report, list(failures)


def write_report(out, wasm, blocks, *, require_browser=False):
    validate(wasm, blocks, require_browser=require_browser)
    report, failures = _report(wasm, blocks)
    (out/"summary.md").write_text(report, encoding="utf-8")
    if failures:
        (out/"failures.txt").write_text("\n".join(failures.values()) + "\n", encoding="utf-8")
    return list(failures)


def _viewport_summary(rows):
    if rows[0]["viewportMode"] == "legacy":
        return "N/A | N/A"
    count = sum(row["viewportCalls"] for row in rows)
    mid, tail = quantiles([row["viewportMs"] for row in rows])
    return f"{count}/{len(rows)} | {mid:.3f} / {tail:.3f}"


def _report(wasm, blocks):
    failures = {}
    lines = ["## Miruplex performance", "", "Release timings in ms · median / p95", "",
             "| Case | Base | Current | Median change | Gate |",
             "|---|---:|---:|---:|---|"]

    def timing(name, observations, failed):
        (a, ap), (b, bp) = map(quantiles, zip(*observations))
        if failed:
            failures[name] = f"{name} {failed}"
        delta = f"{(b / a - 1):+.1%}" if a else "–"
        lines.append(f"| {name} | {a:.3f} / {ap:.3f} | {b:.3f} / {bp:.3f} | {delta} | "
                     f"{'FAIL' if failed else 'pass'} |")

    resources = []
    stages = []
    for name, case in wasm["cases"].items():
        rows = case["rows"]
        for key in rows[0][0]["ms"]:
            pairs = [(a["ms"][key], b["ms"][key]) for a, b in rows]
            if key == "media" and name == "charts":
                continue
            timing(f"{name}/{key}", pairs, _timing_failure(pairs, ratio=1.20, floor=.30))
        a, b = [max(item["capacity"] for item in group) for group in zip(*rows)]
        ratio, floor = 1.20, 256 * 1024
        if b > a * ratio and b - a > floor:
            key = name + "/capacity"
            failures[key] = f"{key} {a} → {b} bytes (limits >{ratio - 1:.0%} and >{floor} bytes)"
        resources.append(f"- {name} WASM capacity {a:,} → {b:,} bytes")
        for stage, count in case["stages"][0]["calls"].items():
            if count:
                mid, tail = quantiles([s["ms"][stage] for s in case["stages"]])
                stages.append(f"| {name}/{stage} | {count} | {mid:.3f} | {tail:.3f} |")
    a, b = [build["size"] for build in wasm["builds"][:2]]
    ratio = 1.10
    if b > a * ratio:
        failures["wasm/size"] = f"wasm/size {a} → {b} bytes (limit >{ratio - 1:.0%})"
    resources.append(f"- WASM file {a:,} → {b:,} bytes")

    if blocks:
        for scene in SCENES:
            paired = _scene_pairs(blocks, scene)
            if scene == "first":
                # First file selection in a fresh page, after worker startup.
                cold = [(a[0]["dom"], b[0]["dom"]) for a, b in paired]
                timing("DOM/cold", cold, _repeated_failure(cold, ratio=1.35, floor=2 * FRAME_MS))

            dom = _warm_samples(paired, lambda r: r["dom"])
            observations = [pair for a, b in dom for pair in zip(a, b)]
            timing("DOM/" + scene, observations, dom_failure(_medians(dom)))

            # With just 4 or 6 values per block the nearest-rank p95 is
            # the maximum. A pooled p95 spike alone cannot fail the gate.
            tails = [(max(a), max(b)) for a, b in dom]
            pooled = tuple(quantiles(v)[1] for v in zip(*observations))
            timing("Tail/" + scene, tails,
                   _repeated_failure(tails, ratio=1.5, floor=50., pooled=pooled))

            # Two animation callbacks indicate a paint opportunity, not
            # confirmed presentation. Remove DOM work on the same clock.
            waits = _warm_samples(paired, lambda r: r["frame"] - r["dom"])
            paint = _medians(waits)
            timing("Paint/" + scene, paint, _repeated_failure(paint, floor=FRAME_MS))

        lines += ["", "DOM/cold measures the first file selection after startup. "
                  "Other DOM rows pool warm samples. Tail rows summarize block maxima "
                  "and also require pooled DOM p95 growth. Paint rows summarize block "
                  "medians of the wait from DOM to the second animation callback."]

    lines += ["", *resources, "", "### Instrumented WASM · exclusive ms per deck", "",
              "| Stage | Calls | Median | p95 |", "|---|---:|---:|---:|", *stages]
    if blocks:
        lines += ["", "### Chromium · current median ms (overlapping intervals)", "",
                  "| Scene | Worker round trip | JSON | SVG + layout | Images | DOM | 2 rAF |",
                  "|---|---:|---:|---:|---:|---:|---:|"]
        for scene in SCENES:
            rows = [row for block in blocks if block["tag"] == "b"
                    for row in [r for r in block["rows"] if r["scene"] == scene][1:]]
            cells = [f"{quantiles([r[key] for r in rows])[0]:.2f}" for key in BROWSER_TIMINGS]
            lines.append(f"| {scene} | " + " | ".join(cells) + " |")
        lines += _phase_report(blocks)
        lines += stage_report(browser_phases(blocks), quantiles)
        lines += ["", "### Chromium · synchronous viewport reads (diagnostic only)", "",
                  "Calls per samples and median / p95 ms per publication, including skipped reads. "
                  "N/A indicates a build with inline sizing. Resize callbacks are excluded.", "",
                  "| Scene | Base calls | Base ms | Current calls | Current ms |",
                  "|---|---:|---:|---:|---:|"]
        for scene in ("cold", *SCENES):
            cold = scene == "cold"
            pairs = _scene_pairs(blocks, "first" if cold else scene)
            cells = [_viewport_summary([r for rows in arm for r in (rows[:1] if cold else rows[1:])])
                     for arm in zip(*pairs)]
            lines.append(f"| {scene} | " + " | ".join(cells) + " |")
    if failures:
        lines += ["", "### Failed gates", "", *("- " + detail for detail in failures.values())]
    lines += ["", "**FAIL** " + ", ".join(failures) if failures else "**PASS**", ""]
    return "\n".join(lines), failures
