"""Check proposal structure only. This does not run an OOXML parser."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
DOCUMENT = ROOT / "docs/OOXML-ENGINE-DESIGN.md"
CASES = set("C01 C02 C03 C04 W01 W02 X01 X02 P01 P02 H01".split())


def rows(text, prefix):
    found = {}
    for line in text.splitlines():
        if not line.startswith("|"):
            continue
        key, *cells = [c.strip() for c in line.strip("|").split("|")]
        if re.fullmatch(prefix, key):
            if key in found or not all(cells):
                raise ValueError(f"duplicate or incomplete row {key}")
            found[key] = cells
    return found


def check(text):
    for pattern, keys, width in [(r"G[0-9]+", {"G1", "G2", "G3"}, 3),
                                 (r"[CWXPH][0-9]+", CASES, 4)]:
        table = rows(text, pattern)
        if table.keys() != keys or any(len(c) != width for c in table.values()):
            raise ValueError(f"check IDs or columns: {keys ^ table.keys()}")
    cases = rows(text, r"[CWXPH][0-9]+")
    for key, cells in cases.items():
        expected = {"H": "試作前", "C": "共通部評価"}.get(key[0], "形式別評価")
        if cells[-1] != expected:
            raise ValueError(f"incorrect milestone for {key}")
    rules = rows(text, r"[WXP]-[A-Z]+")
    if not {"W-SDT", "X-VALUE", "P-CHART"} <= rules.keys():
        raise ValueError("missing rule")
    for key, cells in rules.items():
        refs = cells[-1].split("、")
        if len(cells) != 3 or any(r not in cases or r[0] != key[0] for r in refs):
            raise ValueError(f"invalid test references for {key}")
    for link in re.findall(r"\]\(([^)]+)\)", text):
        path = (DOCUMENT.parent / link).resolve()
        if not path.is_relative_to(ROOT) or not path.is_file():
            raise ValueError(f"missing or external design reference: {link}")


if __name__ == "__main__":
    check(DOCUMENT.read_text())
    print("Design structure OK. Product behavior not assessed.")
