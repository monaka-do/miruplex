"""Replay the release gates on A/A samples and independent synthetic delays.

Run both browser arms from the same dist directory. browser.json records
the Chromium version but cannot identify the loaded JS build.
"""
import argparse
from copy import deepcopy
import json
from pathlib import Path

from perf_metrics import quantiles, summarize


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


def controls(wasm, blocks):
    validate(wasm, blocks)
    _, baseline = summarize(wasm, blocks)
    probes = {}

    def check(name, sample, browser, gates):
        _, failures = summarize(sample, browser)
        new = sorted(set(failures) - set(baseline))
        status = "detected" if new else "missed"
        if not new and gates.intersection(baseline):
            status = "inconclusive"
        probes[name] = {"status": status, "new_failures": new}

    sample = deepcopy(wasm)
    for _, candidate in sample["cases"]["mixed"]["rows"]:
        candidate["ms"]["copy"] += 5
        candidate["ms"]["total"] += 5
    check("copy+5ms", sample, blocks, {"mixed/copy", "mixed/total"})

    for name, scene, delay, count, frame_only in (
        ("dense+10ms", "dense", 10, 6, False),
        ("first+1500ms@1/4", "first", 1500, 1, False),
        ("dense-frame+100ms", "dense", 100, 6, True),
    ):
        browser = deepcopy(blocks)
        for block in browser:
            if block["tag"] == "b":
                rows = [r for r in block["rows"] if r["scene"] == scene]
                for row in rows[1:1 + count]:  # Exclude warm-up as in summarize.
                    if not frame_only:
                        row["dom"] += delay
                    row["frame"] += delay
        check(name, wasm, browser, {"DOM/" + scene})
    return {"aa_failures": baseline, "probes": probes}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("perf", type=Path)
    folder = parser.parse_args().perf
    result = controls(json.loads((folder / "wasm.json").read_text()),
                      json.loads((folder / "browser.json").read_text()))
    (folder / "controls.json").write_text(json.dumps(result, indent=2) + "\n")
    print("A/A=" + (",".join(result["aa_failures"]) or "pass"),
          *(f"{name}={probe['status']}" for name, probe in result["probes"].items()))


if __name__ == "__main__":
    main()
