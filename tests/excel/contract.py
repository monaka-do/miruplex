"""X01/X02 synthetic fixture oracle only. Excel product reader/rendering is NOT implemented."""
import datetime as dt
import io
import posixpath
import re
import subprocess
import sys
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

BASE = "http://schemas.openxmlformats.org/"
S = BASE + "spreadsheetml/2006/main"
R = BASE + "officeDocument/2006/relationships"
PKG = BASE + "package/2006/"
OPC_TEST = "opc::tests::workbook_relationship_ids_are_local_and_external_targets_are_discarded"


def rels(entries):
    body = "".join(f'<Relationship Id="{rid}" Type="{R}/{kind}" Target="{target}"/>'
                   for rid, kind, target in entries)
    return f'<Relationships xmlns="{PKG}relationships">{body}</Relationships>'


def fixture(far=1048576, epoch=0, mutation=None):
    types = {"xl/workbook.xml": "sheet.main", "xl/worksheets/sheet2.xml": "worksheet",
             "xl/strings.xml": "sharedStrings", "xl/styles.xml": "styles"}
    overrides = "".join(f'<Override PartName="/{p}" ContentType="application/vnd.openxmlformats-'
                        f'officedocument.spreadsheetml.{kind}+xml"/>' for p, kind in types.items())
    parts = {
        "[Content_Types].xml": f'<Types xmlns="{PKG}content-types"><Default Extension="rels" '
                               f'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>{overrides}</Types>',
        "_rels/.rels": rels([("r7", "officeDocument", "xl/workbook.xml")]),
        "xl/_rels/workbook.xml.rels": rels([("r7", "worksheet", "worksheets/sheet2.xml"),
                                            ("r3", "sharedStrings", "strings.xml"), ("r1", "styles", "styles.xml")]),
        "xl/workbook.xml": f'<workbook xmlns="{S}" xmlns:r="{R}"><workbookPr date1904="{epoch}"/>'
                           '<sheets><sheet name="Grid" sheetId="9" r:id="r7"/></sheets></workbook>',
        "xl/strings.xml": f'<sst xmlns="{S}"><si><t>結合</t></si><si><t>売上</t></si></sst>',
        "xl/styles.xml": f'''<styleSheet xmlns="{S}">
          <numFmts count="3"><numFmt numFmtId="164" formatCode="0.0%"/>
          <numFmt numFmtId="165" formatCode="yyyy-mm-dd"/><numFmt numFmtId="166" formatCode="hh:mm"/></numFmts>
          <cellXfs count="4"><xf numFmtId="0"/><xf applyNumberFormat="1" numFmtId="164"/>
          <xf applyNumberFormat="1" numFmtId="166"/><xf applyNumberFormat="1" numFmtId="165"/></cellXfs></styleSheet>''',
        "xl/worksheets/sheet2.xml": f'''<worksheet xmlns="{S}"><dimension ref="A2:XFD{far}"/><sheetData>
          <row r="2"><c r="A2" t="s"><v>1</v></c><c r="D2"><v>0</v></c></row>
          <row r="3"><c r="A3" t="s"><v>0</v></c><c r="D3"><v>7</v></c></row>
          <row r="5"><c r="A5"/><c r="B5" t="inlineStr"><is><t/></is></c>
          <c r="C5"><f>D2+1</f><v>1</v></c><c r="D5"><f>D2+2</f></c><c r="E5" t="e"><v>#N/A</v></c></row>
          <row r="6"><c r="A6" s="1"><v>0.125</v></c><c r="B6" s="2"><v>0.125</v></c>
          <c r="C6" s="3"><v>1462</v></c></row><row r="{far}"><c r="XFD{far}"><v>9</v></c></row>
          </sheetData><mergeCells count="1"><mergeCell ref="A3:C4"/></mergeCells></worksheet>''',
    }
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as z:
        for name, xml in parts.items():
            z.writestr(name, xml.replace(*mutation) if mutation else xml)
    return data


def point(address):
    col, row = re.fullmatch(r"([A-Z]+)([1-9][0-9]*)", address).groups()
    x = 0
    for ch in col:
        x = 26 * x + ord(ch) - 64
    return x - 1, int(row) - 1


def oracle(data):
    """Read only the synthetic vocabulary above, never user-supplied archives."""
    with zipfile.ZipFile(data) as z:
        def xml(name):
            return ET.fromstring(z.read(name))

        main = xml("_rels/.rels").find(f"{{{PKG}relationships}}Relationship[@Type='{R}/officeDocument']").get("Target")
        book = xml(main)
        folder, filename = posixpath.split(main)
        refs = xml(f"{folder}/_rels/{filename}.rels")

        def part(kind, rid=None):
            matches = [r for r in refs if r.get("Type") == R + "/" + kind and
                       (rid is None or r.get("Id") == rid) and r.get("TargetMode", "Internal") == "Internal"]
            if len(matches) != 1:
                raise ValueError(kind)
            return xml(posixpath.join(folder, matches[0].get("Target")))

        ns = {"": S}
        sheet = part("worksheet", book.find("sheets/sheet", ns).get(f"{{{R}}}id"))
        strings = [s.findtext("t", namespaces=ns) for s in part("sharedStrings").findall("si", ns)]
        styles = part("styles")
        codes = {f.get("numFmtId"): f.get("formatCode") for f in styles.findall("numFmts/numFmt", ns)}
        codes["0"] = "General"
        formats = [codes[f.get("numFmtId")] for f in styles.findall("cellXfs/xf", ns)]
        epoch = dt.date(1904, 1, 1) if book.find("workbookPr", ns).get("date1904") == "1" else dt.date(1899, 12, 30)
        cells = {}
        for c in sheet.findall("sheetData/row/c", ns):
            pos = point(c.get("r"))
            if pos in cells:
                raise ValueError("duplicate")
            kind, value = c.get("t", "n"), c.findtext("v", namespaces=ns)
            formula = c.findtext("f", namespaces=ns)
            if kind == "s":
                if not 0 <= int(value) < len(strings):
                    raise ValueError("shared index")
                display = strings[int(value)]
            elif kind == "inlineStr":
                value = display = c.findtext("is/t", namespaces=ns)
            elif value is None:
                display = "未計算" if formula else ""
            elif kind == "e":
                display = value
            else:
                fmt = formats[int(c.get("s", "0"))]
                value = float(value)
                if fmt == "0.0%":
                    display = f"{value:.1%}"
                elif fmt == "hh:mm":
                    display = f"{int(value * 24):02}:{int(value * 1440) % 60:02}"
                elif fmt == "yyyy-mm-dd":
                    display = (epoch + dt.timedelta(days=value)).isoformat()
                elif fmt == "General":
                    display = f"{value:g}"
                else:
                    raise ValueError(fmt)
            cells[pos] = kind, value, formula, display
        merges = [tuple(map(point, m.get("ref").split(":"))) for m in sheet.findall("mergeCells/mergeCell", ns)]
        return cells, merges


def viewport(cells, merges, left, top, right, bottom):
    visible = {p: v for p, v in cells.items() if left <= p[0] < right and top <= p[1] < bottom}
    clipped = []
    for origin, (x, y) in merges:
        a, b = max(left, origin[0]), max(top, origin[1])
        c, d = min(right, x + 1), min(bottom, y + 1)
        if a < c and b < d:
            visible.pop(origin, None)
            clipped.append((origin, (a, b, c, d), cells[origin][-1]))
    return visible, clipped


class Contract(unittest.TestCase):
    def test_x01(self):
        sizes = []
        for row in (10, 1048576):
            cells, merges = oracle(fixture(row))
            self.assertEqual(len(cells), 13)
            sizes.append(sys.getsizeof(cells))
            self.assertEqual(cells[16383, row - 1][-1], "9")
            self.assertEqual(viewport(cells, merges, 0, 1, 4, 2),
                             ({(0, 1): ("s", "1", None, "売上"), (3, 1): ("n", 0, None, "0")}, []))
            self.assertEqual(viewport(cells, merges, 1, 3, 4, 4), ({}, [((0, 2), (1, 3, 3, 4), "結合")]))
        self.assertEqual(*sizes)  # Shallow fixture dictionary only, not product peak memory.

    def test_x02(self):
        for epoch, date in [(0, "1904-01-01"), (1, "1908-01-02")]:
            cells, _ = oracle(fixture(epoch=epoch))
            self.assertEqual([cells[x, 4] for x in range(5)], [
                ("n", None, None, ""), ("inlineStr", "", None, ""), ("n", 1, "D2+1", "1"),
                ("n", None, "D2+2", "未計算"), ("e", "#N/A", None, "#N/A")])
            self.assertEqual([cells[x, 5] for x in range(3)], [
                ("n", 0.125, None, "12.5%"), ("n", 0.125, None, "03:00"), ("n", 1462, None, date)])

    def test_reject(self):
        for old, new, reason in [('r:id="r7"', 'r:id="r1"', "worksheet"), ('r="D2"', 'r="A2"', "duplicate"),
                                 ('t="s"><v>1', 't="s"><v>2', "shared index"),
                                 ('t="s"><v>0', 't="s"><v>-1', "shared index")]:
            with self.subTest(new=new), self.assertRaisesRegex(ValueError, reason):
                oracle(fixture(mutation=(old, new)))

    def test_rust_opc(self):
        result = subprocess.run(["cargo", "test", "--locked", "--lib", OPC_TEST, "--", "--exact"],
                                cwd=Path(__file__).resolve().parents[2], stdout=subprocess.PIPE, text=True)
        print(result.stdout)
        self.assertEqual(result.returncode, 0)
        self.assertIn(f"test {OPC_TEST} ... ok", result.stdout)
        self.assertIn("test result: ok. 1 passed;", result.stdout)


if __name__ == "__main__":
    print(__doc__, flush=True)
    unittest.main(verbosity=2)
