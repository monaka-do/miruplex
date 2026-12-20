"""Pair the recorded browser requests and measure the additional XSD paths in their inputs."""
import csv
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import sys

D = Path(__file__).resolve().parent
ROOT = D.parents[1]
spec = importlib.util.spec_from_file_location("paths", ROOT / "tools/ooxml/coverage.py")
paths = importlib.util.module_from_spec(spec)
spec.loader.exec_module(paths)
from refresh import CASES, stable

CHANGES = {
 "W03": ("break off", "word.rs, word/stories.rs", "表外本文の直接指定。最大128区画。先頭・節頭では重複しない"),
 "W04": ("align start end both", "word/paint.rs", "横書きで直接指定した揃え。左右の旧語彙はTransitionalのみ"),
 "W05": ("gap reverse all", "word/paint.rs", "前後0〜1440 twip。隣接余白は大きい方を使うCSS近似"),
 "W06": ("line all", "word/paint.rs", "自動倍率240〜720。絶対値と最小値の指定は対象外"),
 "W07": ("indent all", "word/paint.rs", "0〜1440 twip。手動改行後には字下げを繰り返さない"),
 "X09": ("boolean", "values.rs, values/paint.rs", "0/1の通常値と式の保存値。数値ゼロとは区別。再計算なし"),
 "X26": ("italic plain", "values/paint.rs", "適用フラグ、親書式、解除に対応。斜体の字形は端末依存"),
 "X30": ("wrap plain manual-on manual-off", "values/paint.rs", "手動改行と空白を保持。折り返しなしの長文はセル単位で横スクロール"),
 "P15": ("break multi", "scene.rs", "空の改行要素。連続改行、段落との併用を含む。最大256行"),
 "P18": ("small large overflow multi", "scene.rs, scene/paint.rs", "単色矩形の全ランで同一、整数の百分の一pt。超過時は本文表示"),
 "P21": ("zero default multi wide thin", "scene.rs, scene/paint.rs", "非負整数EMU。指定なしと91440の一致、幅超過・残り1EMUで本文表示"),
}


def load(p):
    return json.loads((D / p).read_text())


def main():
    before, after = [load(s + "/result.json") for s in ("red", "green")]
    assert after["assets"] == {n: h for n, h in load("manifest.json").items() if n != "preview.zip"}
    def index(stage):
        return {(w, v["strict"], v["ext"], v["case"]): v for w, seq in stage["runs"].items() for v in seq}
    old, new = map(index, (before, after))
    assert len(old) == 120 and len(new) == 124 and old.keys() < new.keys()
    assert all(key[3] == "thin" for key in new.keys() - old.keys())
    assert all(v["input"] == new[key]["input"] for key, v in old.items())
    for key, value in new.items():
        assert (value["result"] is None) == (key[3] in ("invalid", "unsafe"))
    print("fixed", len(old), "initial successes", sum(v["result"] is not None for v in old.values()),
          "final successes", sum(new[k]["result"] is not None for k in old), "extra", len(new)-len(old))
    with (D / "changes.tsv").open("w", newline="") as stream:
        writer = csv.writer(stream, delimiter="\t")
        writer.writerow(["id","test","source","scope"])
        for feature, (checks, source, scope) in CHANGES.items():
            ext = dict(W="docx", X="xlsx", P="pptx")[feature[0]]
            for name in checks.split():
                assert all(new[w, strict, ext, name]["result"] is not None
                           for w in ("390", "1100") for strict in (True, False))
            writer.writerow([feature, checks, source, scope])
    result = {}
    with (D / "additional-paths.tsv").open("w", newline="") as stream:
        writer = csv.writer(stream, delimiter="\t")
        writer.writerow(["edition","module","kind","path"])
        for ed, config in load("structure.json").items():
            strict = ed == "Strict"
            universe, labels, hashes = paths.extract(Path(sys.argv[1]) / ("OfficeOpenXML-XMLSchema-" + ed))
            assert hashes == config["files"]
            with (D / "paths.tsv").open() as baseline:
                previous = {(r["kind"], *r["path"].split("/")) for r in csv.DictReader(baseline,delimiter="\t")
                            if r["edition"] == ed and r["in_input"] == "1"}
            inputs = []
            for ext, build, keys in CASES:
                for key in keys.split() + (["thin"] if ext == "pptx" else []):
                    blob = stable(build(strict, key))
                    assert sha256(blob).hexdigest() == new["390", strict, ext, key]["input"]
                    inputs.append(blob)
            extra = (paths.observe(inputs, labels) & universe) - previous
            result[ed] = {m:{k:list(v) for k,v in counts.items()} for m,counts in config["counts"].items()}
            for path in sorted(extra):
                m = path[1].split(":")[0]
                result[ed][m][path[0]][0] += 1
                writer.writerow([ed, m, path[0], "/".join(path[1:])])
            print(ed, "additional", len(extra), "total", len(previous | extra), "/", len(universe))
    (D / "expanded.json").write_text(json.dumps(result,indent=2) + "\n")


if __name__ == "__main__":
    main()
