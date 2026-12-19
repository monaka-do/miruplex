"""W3: independently measure actual ZIP, XML, text and table cutoffs."""
from io import BytesIO
from zipfile import ZipFile, ZIP_STORED

from boundaries import read
from check import docx


def sized_zip(size):
    def padded(n):
        stream = BytesIO(docx("<w:p/>"))
        with ZipFile(stream, "a") as package:
            package.writestr("padding.bin", bytes(n), compress_type=ZIP_STORED)
        return stream.getvalue()
    result = padded(size - len(padded(0)))
    assert len(result) == size
    return result


def sized_xml(size):
    with ZipFile(BytesIO(docx("<w:p/>"))) as package:
        overhead = package.getinfo("word/document.xml").file_size
    return docx("<w:p/>" + " " * (size - overhead))


def check():
    # The byte accepted at the input cutoff is tested separately from the
    # Worker rejection of an oversized file (check.py).
    assert len(read(sized_zip(8 << 20))["blocks"]) == 1
    for make, limit in [
        (sized_xml, 4 << 20),
        (lambda n: docx("<w:p><w:r><w:t>" + "a"*n + "</w:t></w:r></w:p>"), 1 << 20),
        (lambda n: docx("<w:p/>"*n), 10_000),
        (lambda n: docx("<w:tbl>" + "<w:tr><w:tc><w:p/></w:tc></w:tr>"*n + "</w:tbl>"), 256),
        (lambda n: docx("<w:tbl><w:tr>" + "<w:tc><w:p/></w:tc>"*n + "</w:tr></w:tbl>"), 64),
    ]:
        assert read(make(limit))["blocks"], limit
        assert read(make(limit + 1)) == {"error": "LimitExceeded"}, limit
    print("PASS Word input / XML / extracted text / nodes / rows / columns")


if __name__ == "__main__":
    check()
