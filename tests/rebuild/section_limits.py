"""Synthetic OPC files at the section input limit. No fixture leaves the browser."""
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[2]
MIB = 1 << 20
LIMIT = 16 * MIB
CASES = [
    ('P1/Strict/base', 'pptx', 'HEAD2SUB2'),
    ('X1/Strict/sparse', 'xlsx', '09'),
    ('D1/Transitional/field', 'docx', '前保存後'),
]


def pack(parts, method=0):
    data = BytesIO()
    with ZipFile(data, 'w', compression=method) as z:
        for path, content in parts.items():
            z.writestr(ZipInfo(path), content, compress_type=method)
    return data.getvalue()


def boundary(source, size):
    # Use ordinary stored ZIP entries and JPEG COM segments. Both directory
    # records, the CRC and the encoded image remain valid at each exact length.
    with ZipFile(BytesIO(source)) as z:
        parts = {k:z.read(k) for k in z.namelist()}
    name = 'docProps/thumbnail.jpeg'
    with ZipFile(ROOT/'tests/fixtures/wordflow/report/Miruplex-Wordflow.docx') as z:
        image = z.read(name)
    assert name not in parts and image.startswith(b'\xff\xd8')
    parts['[Content_Types].xml'] = parts['[Content_Types].xml'].replace(
        b'</Types>', b'<Default Extension="jpeg" ContentType="image/jpeg"/></Types>')
    parts['_rels/.rels'] = parts['_rels/.rels'].replace(
        b'</Relationships>', b'<Relationship Id="thumb" Type="http://schemas.openxmlformats.org/'
        b'package/2006/relationships/metadata/thumbnail" Target="docProps/thumbnail.jpeg"/></Relationships>')
    parts[name] = image
    remain = size - len(pack(parts))
    comments = bytearray()
    while remain:
        n = min(65536, remain if remain <= 65536 else remain - 4)
        assert n >= 4
        comments.extend(b'\xff\xfe' + (n-2).to_bytes(2,'big') + b' '*(n-4))
        remain -= n
    parts[name] = image[:2] + comments + image[2:]
    data = pack(parts)
    assert len(data) == size
    return data


def xml_case(source, size):
    with ZipFile(BytesIO(source)) as z:
        parts = {k:z.read(k) for k in z.namelist()}
    key = 'word/document.xml'
    parts[key] += b' '*(size - len(parts[key]))
    return pack(parts, ZIP_DEFLATED)


def exercise(page, inputs, check, capture):
    with TemporaryDirectory() as folder:
        def select(ext, data):
            path = Path(folder)/('limit.'+ext)
            path.write_bytes(data)
            page.locator('#file').set_input_files(str(path))
        for case, ext, text in CASES:
            select(ext, boundary(inputs[case], LIMIT+1))
            check('', result='error')
            assert '16 MiB' in page.inner_text('#empty')
            select(ext, boundary(inputs[case], LIMIT))
            check(text)
        capture('limit')
        source = inputs['D1/Transitional/field']
        select('docx', boundary(source, LIMIT-1))
        check('前保存後')
        select('docx', xml_case(source, 2*MIB+1))
        check('', result='error')
        assert '展開後' in page.inner_text('#empty')
        select('docx', xml_case(source, 2*MIB))
        check('前保存後')
        print('Section input boundaries OK (3 formats, XML limit, recovery)',flush=True)


def native():
    """Run after building the office witness with the rebuild test suite."""
    import json
    import subprocess
    from formats import BIN, trials
    result = []
    def probe(key, data, expected):
        answer = json.loads(subprocess.run([BIN], input=data, capture_output=True, check=True).stdout)
        outcome = answer.get('load') or (answer['stage']+'/'+answer['status'])
        assert outcome == expected, (key, outcome, expected)
        result.append(dict(key=key, size=len(data), outcome=outcome))

    samples = {k:d for k,d,*_ in trials()}
    for case, ext, _ in CASES:
        for delta in [-1, 0, 1]:
            probe(ext+str(delta), boundary(samples[case], LIMIT+delta),
                  'Zip/limit' if delta>0 else 'strict')
    for delta in [-1, 0, 1]:
        probe('xml'+str(delta), xml_case(samples['D1/Transitional/field'], 2*MIB+delta),
              'Zip/limit' if delta>0 else 'strict')
        # Within the ZIP budget these proceed to OPC and fail on the absent manifest.
        parts = {f'p{i}.xml':b' '*(2*MIB) for i in range(11)}
        parts['a.xml'] = b' '*(2*MIB-1)
        parts['b.xml'] = b' '*(1+delta)
        probe('total'+str(delta), pack(parts, ZIP_DEFLATED),
              'Zip/limit' if delta>0 else 'Opc/invalid')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    native()
