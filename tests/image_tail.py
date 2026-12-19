"""T15 4K の遅い要求を phase51.py の JSON から調べる。性能判定には使わない。"""
import argparse
import json
import math
from pathlib import Path
from statistics import mean, median

from phase51 import STAGES, validate


def samples(blocks):
    groups = {}
    reference = {}
    if not blocks:
        raise ValueError("No blocks")
    for block, b in enumerate(blocks, 1):
        tag, rows = b["tag"], b["rows"]
        cold = sum(r["scene"] == "first" for r in rows)
        cycles = sum(r["scene"] == "uhd" for r in rows)
        if not cold or not cycles or tag not in ("a", "b"):
            raise ValueError("Missing T15 samples or unknown arm")
        validate(rows, cold, cycles)
        identity = (b["version"], b["dist"], b["hashes"], cold, cycles)
        if reference.setdefault(tag, identity) != identity:
            raise ValueError("Inconsistent blocks within one arm")
        for cycle, row in enumerate((r for r in rows if r["scene"] == "uhd"), 1):
            for key in ("dom", "svg"):
                v = row[key]
                if type(v) not in (float, int) or not math.isfinite(v) or v < 0:
                    raise ValueError(f"Invalid {key}")
            # Window clock only. Worker timings and transit are not subtracted.
            other = row["dom"] - row["svg"] - row["decode"]
            if other < -0.0002:
                raise ValueError("SVG and image intervals exceed DOM")
            groups.setdefault(tag, []).append(dict(
                row, block=block, cycle=cycle, outside=other,
                imageOther=row["decode"] - sum(row[k] for k in STAGES)))
    return groups


def report(tag, rows):
    times = sorted(r["dom"] for r in rows)
    threshold = times[math.ceil(.95 * len(times)) - 1]
    tail = [r for r in rows if r["dom"] >= threshold]
    baseline = [r for r in rows if r["dom"] < threshold]
    print(f"\n{tag}　{len(rows)}件　DOM中央値 {median(times):.2f} ms　p95 {threshold:.2f} ms")
    print(f"p95未満 {len(baseline)}件　p95以上 {len(tail)}件（同値を含む）")
    print("上位群のブロック/周回", " ".join(f"{r['block']}/{r['cycle']}" for r in tail))
    if not baseline:
        print("比較対象なし")
        return
    print("工程別平均 (ms)      p95未満    p95以上      差")
    for key in ("svg", *STAGES, "imageOther", "outside", "dom"):
        low, high = (mean(r[key] for r in part) for part in (baseline, tail))
        print(f"{key:16} {low:10.2f} {high:10.2f} {high-low:+9.2f}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    args = parser.parse_args()
    try:
        groups = samples(json.loads(args.input.read_text())["blocks"])
    except (KeyError, ValueError, TypeError, OSError, OverflowError) as error:
        parser.error(str(error))
    for tag, rows in groups.items():
        report(tag, rows)
    print("\nbitmap はデコードと縮小、svgDecode はバッチ待機。imageOther は画像区間の残り、"
          "outside は Worker 往復を含む SVG・画像区間外。")
    print("全周回を使用。DOM で選んだ少数標本の平均差で、因果や版間の有意差は示さない。")


if __name__ == "__main__":
    main()
