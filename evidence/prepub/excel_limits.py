"""Supplementary direct WASM boundary checks. Run from the project root."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile
from xlsxwriter.utility import xl_col_to_name

sys.path.insert(0, str(Path("tests/ooxml").resolve()))
from prepub import merged, patch, read, SITE

OUT = Path(__file__).resolve().parent
ROW = '<row r="1"><c r="A1"><v>72523</v></c></row>'
MERGE = '<mergeCells><mergeCell ref="A1:C2"/></mergeCells>'


def inputs(strict):
    base = patch(merged(strict, "plain"), MERGE, "")
    far = patch(base, ROW, ROW + '<row r="1048576"><c r="XFD1048576"><v>72523</v></c></row>')
    yield "far", far, "XFD1048576", True, [16383,1048575,16384,1048576]
    for size in (511, 512, 513):
        cells = ''.join(f'<mergeCell ref="A{i}:B{i}"/>' for i in range(1, size+1))
        yield f"merges-{size}", patch(merged(strict, "plain"), MERGE, f"<mergeCells>{cells}</mergeCells>"), "B1", size<=512, [1,0,2,1]
    cols = [xl_col_to_name(i) for i in range(64)]
    for size in (65535, 65536, 65537):
        rows = [ROW]
        for start in range(1, size, 64):
            row = 2 + start//64
            cells = ''.join(f'<c r="{c}{row}"/>' for c in cols[:size-start])
            rows.append(f'<row r="{row}">{cells}</row>')
        yield f"cells-{size}", patch(base, ROW, ''.join(rows)), "A1", size<=65536, [0,0,1,1]
    # Pad XML with a legal comment. Keep package compression ratio modest.
    with ZipFile(BytesIO(base)) as z:
        length = len(z.read("xl/s.xml"))
    padding = ''.join(sha256(str(n).encode()).hexdigest() for n in range(131072))
    for size in (8388607,8388608,8388609):
        data = patch(base, "</worksheet>", "<!--"+padding[:size-length-7]+"--></worksheet>")
        with ZipFile(BytesIO(data)) as z:
            assert z.getinfo("xl/s.xml").file_size == size
        yield f"bytes-{size}", data, "A1", size<=8388608, [0,0,1,1]


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("assertions required")
    engine = sha256((SITE/"engine.wasm").read_bytes()).hexdigest()
    assert engine == json.loads((OUT/"manifest.json").read_text())["engine.wasm"]
    runs = []
    for strict in (False,True):
        for key,blob,area,allowed,rect in inputs(strict):
            r, = read(False, [(166,blob,area)])
            runs.append(dict(strict=strict, key=key, area=area, result=r))
            if allowed:
                assert r["kind"]==2 and r["bounds"]==rect and r["cells"]==[dict(text="72523",rect=rect)], (key,r.get("error"))
            else:
                assert r=={"error":"limit"}, (key,r.get("error"))
    (OUT/"excel_limits.json").write_text(json.dumps(dict(engine=engine,runs=runs),indent=2)+"\n")
    print("PASS Excel WASM boundaries",len(runs))
