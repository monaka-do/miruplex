"""Compare a fresh run of Miruplex screenshots with reviewed PNGs."""
import argparse
from html import escape
import json
from pathlib import Path
import re
import shutil

from PIL import Image, ImageChops, ImageDraw, ImageOps

BASELINE = Path(__file__).resolve().parents[1] / "visual/baseline"


def pixels(before, after, output):
    # PIL's default RGBA bounding box can miss RGB changes with equal alpha.
    channels = ImageChops.difference(before, after).split()
    delta = channels[0]
    for channel in channels[1:]:
        delta = ImageChops.lighter(delta, channel)
    box = delta.getbbox()
    if box is None:
        return {"status": "pass"}
    count = delta.width * delta.height - delta.histogram()[0]
    mask = delta.point(lambda d: 255 if d else 0)
    diff = ImageOps.grayscale(after).convert("RGB")
    diff = Image.blend(diff, Image.new("RGB", after.size, "white"), 0.55)
    diff.paste("#e00049", mask=mask)
    x, y, right, bottom = box
    ImageDraw.Draw(diff).rectangle((x-3, y-3, right+2, bottom+2), outline="#7b37c7", width=2)
    diff.save(output)
    return {"status": "changed", "pixels": count, "bbox": list(box)}


def compare(baseline, current, output):
    if not baseline.is_dir() or not current.is_dir():
        raise ValueError("Missing baseline or screenshot directory")
    names = sorted({p.name for folder in (baseline, current) for p in folder.glob("*.png")})
    if not names:
        raise ValueError("No screenshots to compare")
    # Never reuse reports from earlier runs or modify the reference images.
    output.mkdir(parents=True, exist_ok=False)
    results = {}
    for name in names:
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*\.png", name):
            raise ValueError("Unexpected screenshot name")
        old, new = baseline/name, current/name
        if not old.is_file():
            result = {"status": "unreviewed"}
        elif not new.is_file():
            result = {"status": "missing"}
        else:
            try:
                with Image.open(old) as a, Image.open(new) as b:
                    if a.size != b.size:
                        result = {"status": "resized", "before": a.size, "after": b.size}
                    else:
                        result = pixels(a.convert("RGBA"), b.convert("RGBA"), output/("diff-"+name))
            except (OSError, Image.DecompressionBombError) as error:
                result = {"status": "unreadable", "reason": str(error)}
        results[name] = result
        if result["status"] != "pass":
            for label, source in (("expected", old), ("actual", new)):
                if source.is_file():
                    shutil.copyfile(source, output/(label+"-"+name))
    return results


def report(results, output):
    failures = {k: v for k, v in results.items() if v["status"] != "pass"}
    summary = f'Visual regression: {len(results)-len(failures)}/{len(results)} passed'
    html = ['<meta charset="utf-8"><title>Miruplex | Visual regression</title>',
            '<style>body{font:16px sans-serif;margin:3%;color:#18374a}section{display:flex;gap:1%}'
            'figure{width:32%;margin:0}img{width:100%;background:#eee}h2{margin-top:2em}</style>',
            f'<h1>{summary}</h1><p>赤は変化した画素、紫枠は変化の範囲。画像をクリックすると原寸で開きます。</p>']
    print(summary)
    for name, details in failures.items():
        reason = details["status"]
        if reason == "changed":
            reason += f' ({details["pixels"]} px, bbox {details["bbox"]})'
        elif reason == "resized":
            reason += f' {details["before"]} → {details["after"]}'
        print(f"- {name}: {reason}")
        html.append(f"<h2>{escape(name)} · {escape(reason)}</h2><section>")
        for prefix, label in (("expected", "基準"), ("actual", "今回"), ("diff", "差分")):
            file = prefix+"-"+name
            if (output/file).is_file():
                html.append(f'<figure><figcaption>{label}</figcaption><a href="{file}">'
                            f'<img src="{file}" alt="{label}"></a></figure>')
        html.append("</section>")
    (output/"index.html").write_text("\n".join(html), encoding="utf-8")
    (output/"results.json").write_text(json.dumps(results, indent=2)+"\n", encoding="utf-8")
    return int(bool(failures))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("screenshots", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    raise SystemExit(report(compare(BASELINE, args.screenshots, args.output), args.output))
