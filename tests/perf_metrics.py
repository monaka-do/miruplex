"""Paired release gates. Instrumented timings and p95 are diagnostic only."""
from math import ceil, isfinite
from statistics import median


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


def summarize(wasm, blocks):
    report, failures = _report(wasm, blocks)
    return report, list(failures)


def write_report(out, wasm, blocks):
    report, failures = _report(wasm, blocks)
    (out/"summary.md").write_text(report, encoding="utf-8")
    if failures:
        (out/"failures.txt").write_text("\n".join(failures.values()) + "\n", encoding="utf-8")
    return list(failures)


def _report(wasm, blocks):
    failures = {}
    lines = ["## Miruplex performance", "", "Release timings in ms · median / p95", "",
             "| Case | Base | Current | Median change | Gate |",
             "|---|---:|---:|---:|---|"]

    def timing(name, pairs, ratio, floor, samples=None):
        (a, ap), (b, bp) = map(quantiles, zip(*(samples or pairs)))
        failed = _timing_failure(pairs, ratio=ratio, floor=floor)
        if failed:
            failures[name] = f"{name} {failed}"
        delta = f"{(b / a - 1):+.1%}" if a else "–"
        lines.append(f"| {name} | {a:.3f} / {ap:.3f} | {b:.3f} / {bp:.3f} | {delta} | "
                     f"{'FAIL' if failed else 'pass'} |")

    resources = []
    stages = []
    for name, case in wasm["cases"].items():
        rows = case["rows"]
        if len(rows) != 32 or len(case["stages"]) != 16:
            raise ValueError("Incomplete WASM benchmark")
        for key in rows[0][0]["ms"]:
            pairs = [(a["ms"][key], b["ms"][key]) for a, b in rows]
            if key == "media" and name == "charts":
                continue
            timing(f"{name}/{key}", pairs, 1.20, .30)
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
        if "".join(block["tag"] for block in blocks) != "abbabaab":
            raise ValueError("Incomplete browser benchmark")
        # Adjacent A/B blocks form pairs, with alternating order. Skip the
        # first open and first cycle (includes setup and screenshot collection).
        for scene in ("first", "text", "gallery", "dense", "uhd"):
            samples = [[r["dom"] for r in block["rows"] if r["scene"] == scene][1:]
                       for block in blocks]
            if any(len(s) != (4 if scene == "first" else 6) for s in samples):
                raise ValueError("Incomplete Chromium scene")
            pairs = []
            observations = []
            for i in range(0, len(blocks), 2):
                left, right = samples[i:i+2]
                if blocks[i]["tag"] == "b":
                    left, right = right, left
                pairs.append((median(left), median(right)))
                observations.extend(zip(left, right))
            timing("DOM/" + scene, pairs, 1.35, 4., observations)

    lines += ["", *resources, "", "### Instrumented WASM · exclusive ms per deck", "",
              "| Stage | Calls | Median | p95 |", "|---|---:|---:|---:|", *stages]
    if blocks:
        lines += ["", "### Chromium · current median ms (overlapping intervals)", "",
                  "| Scene | Worker round trip | JSON | SVG + layout | Images | DOM | 2 rAF |",
                  "|---|---:|---:|---:|---:|---:|---:|"]
        for scene in ("first", "text", "gallery", "dense", "uhd"):
            rows = [row for block in blocks if block["tag"] == "b"
                    for row in [r for r in block["rows"] if r["scene"] == scene][1:]]
            metrics = ["roundtrip", "json", "svg", "decode", "dom", "frame"]
            cells = [f"{quantiles([r[key] for r in rows])[0]:.2f}" for key in metrics]
            lines.append(f"| {scene} | " + " | ".join(cells) + " |")
    if failures:
        lines += ["", "### Failed gates", "", *("- " + detail for detail in failures.values())]
    lines += ["", "**FAIL** " + ", ".join(failures) if failures else "**PASS**", ""]
    return "\n".join(lines), failures
