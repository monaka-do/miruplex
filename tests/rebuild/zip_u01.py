"""U01: synthetic outer ZIP representation controls. No private document inputs."""
import hashlib
import io
import json
import os
from pathlib import Path
import runpy
import shutil
import struct
import subprocess
import sys
import tempfile
from zipfile import ZipFile
import zlib

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "target/zip-u01"
BIN = None
FIX = runpy.run_path(str(ROOT / "tests/fixtures/rc0/truth.py"))


def parts(blob):
    with ZipFile(io.BytesIO(blob)) as z:
        return [(i.filename, z.read(i)) for i in z.infolist()]


def hint(size=512, initial=512):
    return struct.pack("<4H", 0xA220, 4 + size, 0xA028, initial) + bytes(size)


def archive(entries, flags=0, extra=b"", method=8):
    """Write local-only extra bytes without zipfile silently resetting the flags."""
    local, central = bytearray(), bytearray()
    for name, raw in entries:
        name = name.encode("ascii")
        data = zlib.compress(raw, wbits=-15) if method == 8 else raw
        meta = struct.pack("<5H3IH", 20, flags, method, 0, 33, zlib.crc32(raw),
                           len(data), len(raw), len(name))
        central.extend(b"PK\x01\x02" + struct.pack("<H", 20) + meta +
                       struct.pack("<4HII", 0, 0, 0, 0, 0, len(local)) + name)
        local.extend(b"PK\x03\x04" + meta + struct.pack("<H", len(extra)) + name + extra + data)
    n = len(entries)
    return bytes(local + central + struct.pack("<4s4HIIH", b"PK\x05\x06", 0, 0, n, n,
                                              len(central), len(local), 0))


def verify_raw(blob, entries, flags, extra, method):
    assert parts(blob) == entries
    with ZipFile(io.BytesIO(blob)) as z:
        for i in z.infolist():
            assert (i.flag_bits, i.extra, i.compress_type) == (flags, b"", method)
            p = i.header_offset
            assert struct.unpack_from("<HH", blob, p + 6) == (flags, method)
            length, size = struct.unpack_from("<HH", blob, p + 26)
            start = p + 30 + length
            assert size == len(extra) and blob[start:start + size] == extra


def read(blob, *args, exe="office"):
    return json.loads(subprocess.check_output([BIN / exe, *args], input=blob, timeout=30))


def rejected(report, status, stage="Zip"):
    assert report == dict(status=status, stage=stage, part=0, byte=0), report.keys()


def check_reference(key, base, entries, expected):
    # Independent RC0 XML inventory, including relationships and ordered text.
    truth = FIX["record"](key, base)
    ids = {name: i for i, (name, _) in enumerate(entries, 1)}
    links = sorted([ids.get(owner, 0), rid, link["type"], ids[link["target"]]]
                   for owner, values in truth["graph"]["relationships"].items()
                   for rid, link in values.items())
    assert expected["model"]["main"] == ids[truth["graph"]["main"]]
    assert sorted(expected["model"]["links"]) == links
    assert [item["text"] for page in expected["pages"] for item in page["items"]] == [
        item.get("text", "") for item in truth["visible"].values()
    ]


def matrix(trial, reference):
    for name in ("plan.docx", "tracker.xlsx", "meeting.pptx"):
        key = "examples/" + name
        base = FIX["inputs"][key]
        assert hashlib.sha256(base).hexdigest() == FIX["pins"][key]
        entries = parts(base)
        if not trial:
            reference[key] = read(base)
        expected = reference[key]
        check_reference(key, base, entries, expected)
        assert expected["retained"] and expected["model"]["links"] and expected["pages"]
        passed = refused = 0
        for method in (0, 8):
            for utf in (0, 0x800):
                for option in ((0,) if method == 0 else (0, 2, 4, 6)):
                    for extra in (b"", hint(), hint(256, 512)):
                        flags = utf | option
                        blob = archive(entries, flags, extra, method)
                        verify_raw(blob, entries, flags, extra, method)
                        for args in ((), ("--compatible",)):
                            result = read(blob, *args)
                            if trial or not (option or extra):
                                assert result == expected, (name, method, flags, len(extra))
                                passed += 1
                            else:
                                rejected(result, "unsupported" if option else "invalid")
                                refused += 1
        print(name, "accepted", passed, "ZIP-rejected", refused, flush=True)


def run(trial, reference):
    global BIN
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=OUT) as tmp:
        target = Path(tmp) / "build"
        BIN = target / "debug/examples"
        src = ROOT / "src/rebuild"
        if trial:
            src = shutil.copytree(src, Path(tmp) / "copy", ignore=shutil.ignore_patterns("target"))
            package = src / "src/package.rs"
            switch = "const U01_OUTER_TRIAL: bool = false;"
            code = package.read_text()
            assert code.count(switch) == 1
            package.write_text(code.replace(switch, switch.replace("false", "true")))
        options = ["--manifest-path", str(src / "Cargo.toml"), "--target-dir",
                   str(target), "--locked", "--offline"]
        env = dict(os.environ, CARGO_PROFILE_DEV_DEBUG="0", CARGO_PROFILE_TEST_DEBUG="0",
                   CARGO_INCREMENTAL="0")
        subprocess.run(["cargo", "build", *options, "--example", "office", "--example", "inspect",
                        "--example", "load"], check=True, env=env)
        for name in ("office", "load", "inspect"):
            print("trial" if trial else "normal", name, hashlib.sha256((BIN / name).read_bytes()).hexdigest())
        matrix(trial, reference)
        if trial:
            negative()
            isolated()
            boundaries()
            subprocess.run(["cargo", "test", *options, "--lib", "a28_sibling_budgets_do_not_reset"],
                           check=True, env=env)


def change(blob, pos, octets):
    return blob[:pos] + octets + blob[pos + len(octets):]


def negative():
    entries = parts(FIX["inputs"]["examples/meeting.pptx"])
    extra = hint(1)
    cases = [
        (archive(entries, flags=6, method=0), "unsupported"),
        (archive(entries, method=9), "unsupported"),
        (archive(entries, flags=1), "unsupported"),
        (archive(entries, flags=8), "unsupported"),
        (archive(entries, flags=0x100), "unsupported"),
    ]
    for wrong in [extra[:7], extra[:8], extra + b"\0", extra + extra,
                  change(extra, 0, b"XY"), change(extra, 2, b"\x03\0"),
                  change(extra, 2, b"\xff\xff"), change(extra, 4, b"AB"),
                  change(extra, 8, b"Z")]:
        cases.append((archive(entries, 6, wrong), "invalid"))
    blob = archive(entries, 6, extra)
    central = struct.unpack_from("<I", blob, len(blob) - 6)[0]
    second = central + 46 + len(entries[0][0])
    for pos in [6, central + 8, 8, 14, 18, 22, 26, 28, 30, second + 42]:
        cases.append((change(blob, pos, bytes([blob[pos] ^ 2])), "invalid"))
    cases.append((change(blob, central + 30, b"\x08\0"), "unsupported"))
    cases.append((change(blob, 28, b"\xff\xff"), "invalid"))
    # Consistent headers, wrong CRC, shortened/extended streams, false expanded length.
    for off, delta in [(14, 1), (18, -1), (18, 1), (22, -1), (22, 1)]:
        value = struct.unpack_from("<I", blob, off)[0]
        packed = struct.pack("<I", value + delta)
        cases.append((change(change(blob, off, packed), central + off + 2, packed), "invalid"))
    for n, (bad, status) in enumerate(cases):
        result = read(bad)
        try:
            rejected(result, status)
        except AssertionError:
            raise AssertionError((n, status, result.get("status")))
    print("ZIP negative", len(cases))


def isolated():
    from a2826 import control
    entries = parts(FIX["inputs"]["examples/tracker.xlsx"])
    book = control()
    key, = [k for k in book if k.endswith(".xlsx")]
    # Omit optional folder markers, which require Stored + DOS attributes.
    inner = [(n, b) for n, b in parts(book[key]) if not n.endswith("/")]
    def nested(flags, extra):
        book[key] = archive(inner, flags, extra)
        verify_raw(book[key], inner, flags, extra, 8)
        return read(archive(book.items(), 6, hint()))
    assert nested(0, b"")["pages"]
    for flags, extra in [(6, b""), (0, hint()), (6, hint())]:
        data = archive(entries, flags, extra)
        key_status = "unsupported" if flags else "invalid"
        assert read(data, "package", exe="inspect")["package"] == key_status
        rejected(read(data, exe="load"), key_status, "ZIP")
        result = nested(flags, extra)
        assert not result.get("pages") and "model" not in result
        assert (result["stage"], result["status"]) == ("Structure", key_status)
        print("embedded", flags, len(extra), result["stage"], result["status"])


def boundaries():
    # Deliberately incomplete OPC, so reaching Opc is the success criterion.
    mib = 1 << 20
    def check(blob, limit):
        result = read(blob)
        if limit:
            rejected(result, "limit")
        else:
            assert result["stage"] == "Opc", result.keys()

    def bulk(count, width, total):
        q, r = divmod(total, count)
        return archive([(f"{i}.xml".rjust(width, "z"), b" " * (q + int(i < r)))
                        for i in range(count)], 6, hint(0, 65535))

    exact = 25 * mib - 400 * (2048 + 192 * 8)
    overhead = len(archive([("part.bin", b"")], 0, hint(), 0))
    for delta in (0, 1):
        check(archive([("part.bin", bytes(16 * mib - overhead + delta))], 0, hint(), 0), delta)
        check(bulk(512 + delta, 12, 1024), delta)
        check(bulk(1, 192 + delta, 128), delta)
        check(bulk(1, 12, 2 * mib + delta), delta)
        check(bulk(24, 12, 24 * mib + delta), delta)
        check(bulk(400, 192, exact + delta), delta)
    print("ZIP budget 6 boundary pairs")


if __name__ == "__main__":
    if not __debug__:
        sys.exit("Assertions required")
    baseline = {}
    run(False, baseline)
    run(True, baseline)
