"""Replay the release gates on A/A samples and independent synthetic delays.

Run both browser arms from the same dist directory. browser.json records
the Chromium version but cannot identify the loaded JS build.
"""
import argparse
from copy import deepcopy
import json
from pathlib import Path
from statistics import median

from perf_metrics import FRAME_MS, browser_pairs, quantiles, regression, summarize


def validate(wasm, blocks):
    a, b = wasm["builds"][:2]
    if not a["hash"] or a["hash"] != b["hash"] or a["size"] != b["size"]:
        raise ValueError("Expected identical release WASM builds")
    scenes = ["gallery", "dense", "uhd", "text"]
    for name, slides in (("mixed", scenes), ("charts", ["line32", "columns3d"])):
        required = {"copy", "open", "json_decode", "media", "total", *slides}
        for pair in wasm["cases"][name]["rows"]:
            for item in pair:
                if not required <= item["ms"].keys():
                    raise ValueError("Incomplete WASM timings")
    if len(blocks) != 8 or len({block["version"] for block in blocks}) != 1:
        raise ValueError("Expected eight blocks from one Chromium version")
    for block in blocks:
        if [r["scene"] for r in block["rows"]] != ["first"] * 5 + scenes * 7:
            raise ValueError("Incomplete Chromium sequence")
        for key in ("dom", "frame", "roundtrip", "json", "svg", "decode"):
            quantiles([r[key] for r in block["rows"]])


def legacy_dense(pairs):
    return regression(pairs, ratio=1.35, floor=4.)


def controls(wasm, blocks):
    validate(wasm, blocks)
    _, baseline = summarize(wasm, blocks)
    probes = {}

    def check(name, sample, browser, gates):
        _, failures = summarize(sample, browser)
        new = sorted(gates.intersection(failures).difference(baseline))
        status = "detected" if new else "missed"
        if not new and gates.intersection(baseline):
            status = "inconclusive"
        probes[name] = {"status": status, "new_failures": new}

    sample = deepcopy(wasm)
    for _, candidate in sample["cases"]["mixed"]["rows"]:
        candidate["ms"]["copy"] += 5
        candidate["ms"]["total"] += 5
    check("copy+5ms", sample, blocks, {"mixed/copy", "mixed/total"})

    for name, gate, scene, delay, start, stop, frame_only in (
        ("dense+10ms", "DOM/dense", "dense", 10, 1, 7, False),
        ("first+1500ms@1/4", "Tail/first", "first", 1500, 1, 2, False),
        ("dense-frame+100ms", "Paint/dense", "dense", 100, 1, 7, True),
        ("cold+200ms", "DOM/cold", "first", 200, 0, 1, False),
    ):
        browser = deepcopy(blocks)
        for block in browser:
            if block["tag"] == "b":
                rows = [r for r in block["rows"] if r["scene"] == scene]
                for row in rows[start:stop]:
                    if not frame_only:
                        row["dom"] += delay
                    row["frame"] += delay
        check(name, wasm, browser, {gate})
        if gate == "DOM/dense":
            pairs = browser_pairs(browser, scene)
            left, right = zip(*pairs)
            legacy = "detected" if legacy_dense(pairs) else "missed"
            if legacy_dense(browser_pairs(blocks, scene)):
                legacy = "inconclusive"
            deltas = [y - x for x, y in pairs]
            probes[name].update(base_ms=median(left), injected_ms=median(right),
                                over_half=sum(d > FRAME_MS / 2 for d in deltas), min_delta_ms=min(deltas), median_delta_ms=median(deltas),
                                slower=sum(d > 0 for d in deltas), pairs=len(pairs),
                                legacy=legacy)
    return {"aa_failures": baseline, "probes": probes}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("perf", type=Path)
    folder = parser.parse_args().perf
    result = controls(json.loads((folder / "wasm.json").read_text()),
                      json.loads((folder / "browser.json").read_text()))
    (folder / "controls.json").write_text(json.dumps(result, indent=2) + "\n")
    fields = ["A/A=" + (",".join(result["aa_failures"]) or "pass")]
    for name, probe in result["probes"].items():
        detected = ",".join(probe["new_failures"])
        fields.append(f"{name}={probe['status']}" + (f"({detected})" if detected else ""))
    dense = result["probes"]["dense+10ms"]
    print(*fields, f"denseMs={dense['base_ms']:.3f}->{dense['injected_ms']:.3f}",
          f"deltaMs(min,median)={dense['min_delta_ms']:.3f},{dense['median_delta_ms']:.3f}",
          f"overHalf={dense['over_half']}/4", f"slower={dense['slower']}/{dense['pairs']}", f"legacyDense={dense['legacy']}")


if __name__ == "__main__":
    main()
