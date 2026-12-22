"""A12. Observe two sets of seven narrow Word behaviors in a temporary copy of the A10 crate."""
from pathlib import Path
import json
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/rebuild"))
import word_rules as a10

# v20260818. These are Office expectations, not snapshots of Miruplex.
OFFICE = {
    "indent": ("2.1.44", "a 先頭行240 twipsに対しfirstLineCharsを100→0と適用し文字単位の指定を取り消す", "16px"),
    "table": ("2.1.166", "b 幅指定1500でnilとautoの両方が受理され表の矩形が一致する", "equal"),
    "edges": ("2.1.169", "a 隣接セルの単線4と点線12の競合で重み1の点線が負ける", "single-4"),
    "height": ("2.1.180", "d 固定高900 twipsに下余白60 twipsを加算する（96 dpi）", "64px"),
    "cell": ("2.1.144", "d themeFillなしでcolor=autoよりfillの明示色を使う", "AABBCC"),
    "paragraphs": ("2.1.168", "3 1行のセル数63は受理、64は不正と判定する", "63-ok/64-Invalid"),
    "merge": ("2.1.130", "a gridSpanが0のセルを1列と解釈する", "span-1"),
}


# Part 1: one observable per A10 rule, restricted to A10's declared scope.
ISO = {
    'indent': ('17.3.1.12', '右300を継承しhanging 420をfirstLine 120より優先（px）', '20/-28'),
    'table': ('17.4.63', '固定グリッドと優先幅が一致した1500 twipsの表幅', '100px'),
    'edges': ('17.4.66', '間隔ゼロでセル点線4が表の単線に優先（点線は負値）', '-4'),
    'height': ('17.4.80', '固定行高900 twipsの高さ（96 dpi）', '60px'),
    'cell': ('17.4.32', 'colorとfillを同色にし空セルにも網掛けを適用', 'AABBCC'),
    'paragraphs': ('17.4.65', '同じ書式の2段落を順に保持し段落境界を表現', '"X\\nY"'),
    'merge': ('17.4.84', '同じ列のrestartとcontinueで1セル2行', '1/2'),
}


def measure(crate=None, both_orders=False):
    """Run the production functions with A10's inputs and independent Office checks."""
    crate = crate or ROOT / "src/rebuild"
    book = a10.load()
    names = a10.contract(book)
    if {r["id"] for r in book["rules"]} != set(OFFICE):
        raise ValueError("A10 and Office rule identities differ")
    for rule in book["rules"]:
        a10.function((crate / "src/package/office/story" / rule["file"]).read_text(encoding="utf-8"), rule["fn"])
        if OFFICE[rule["id"]][0] not in {book["sources"][s]["office"] for s in rule["sources"]}:
            raise ValueError("A10 and Office references differ")
    target = ROOT / "target/a12-probes"
    target.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target) as path:
        root = Path(path)
        for name in ("Cargo.toml", "Cargo.lock"):
            shutil.copyfile(crate / name, root / name)
        shutil.copytree(crate / "src", root / "src")
        # The manifest declares an example target even for --lib.
        (root / "examples").mkdir()
        shutil.copyfile(crate / "examples/wasm.rs", root / "examples/wasm.rs")
        story = root / "src/package/office/story"
        for name, test in (("indent", "tests.rs"), ("table", "table/tests.rs")):
            with (story / test).open("ab") as output:
                output.write(b"\n" + (ROOT / f"tests/office_probes/{name}.rs").read_bytes())
        built = subprocess.run(["cargo", "test", "--locked", "--offline", "--lib",
                                "--manifest-path", str(root / "Cargo.toml"), "--target-dir", str(target),
                                "--no-run", "--message-format=json"], cwd=ROOT, check=True, text=True,
                               stdout=subprocess.PIPE)
        binary, = (event["executable"] for event in map(json.loads, built.stdout.splitlines())
                   if event.get("executable") and event["target"]["name"] == "rebuild_xml")
        tests = [*names, *["package::office::story::" + ("" if k == "indent" else "table::")
                           + f"tests::a12_{axis}_" + k for k in OFFICE for axis in ("iso", "office")]]
        normal = observe(binary, tests)
        if both_orders:
            return normal, observe(binary, tests[::-1])
        return normal


def observe(binary, tests):
    # One process per case so libtest cannot reorder filters by name.
    rows = []
    for name in tests:
        result = subprocess.run([binary, "--exact", name, "--format", "pretty", "--show-output"],
                                cwd=ROOT, check=True, text=True, capture_output=True)
        lines = result.stdout.splitlines()
        if '::a12_' in name:
            axis, rule = name.split('::a12_')[1].split('_')
            prefix = ('OI' if axis == 'office' else 'ISO') + ' ' + rule + ' '
            if sum(line.startswith(prefix) for line in lines) != 1:
                raise ValueError("Missing live observation: " + name)
        rows.extend(lines)
    a10.outcomes(tests, rows)
    actual = {"iso": {}, "office": {}}
    for row in rows:
        if row.startswith(("OI ", "ISO ")):
            label, key, value = row.split(" ", 2)
            group = actual["iso" if label == "ISO" else "office"]
            if key not in OFFICE or key in group or not value:
                raise ValueError("Unexpected or duplicate observation")
            group[key] = value
    if any(set(group) != set(OFFICE) for group in actual.values()):
        raise ValueError("Missing observations")
    return actual


if __name__ == "__main__":
    print(json.dumps(measure(), sort_keys=True))
