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
                                 (r"[CWXPH][0-9]+", CASES, 2)]:
        table = rows(text, pattern)
        if table.keys() != keys or any(len(c) != width for c in table.values()):
            raise ValueError(f"check IDs or columns: {keys ^ table.keys()}")
    for link in re.findall(r"\]\(([^)]+)\)", text):
        path = (DOCUMENT.parent / link).resolve()
        if not path.is_relative_to(ROOT) or not path.is_file():
            raise ValueError(f"missing or external design reference: {link}")


if __name__ == "__main__":
    check(DOCUMENT.read_text())
    print("Design structure OK. Product behavior not assessed.")
