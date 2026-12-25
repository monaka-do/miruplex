"""Offline, pinned PNG trial. No product paths or document input."""
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import zlib

import a28_raster_probe as host
from a28_raster_probe import check


def fixed():
    raw, = [v for h, v in host.pinned(host.inputs()).items() if h.startswith('8042790f')]
    index, size, pin = host.PINS['8042790f']
    with ZipFile(BytesIO(raw)) as z:
        host.placements(z, True)
        a, b = z.infolist()[index-1:index+1]
        check(a.file_size == b.file_size == size)
        data = z.read(a)
        check(data == z.read(b))
    host.admit(data, True, pin)
    return data


def compile_probe(folder):
    deps = Path(os.environ.get('A2822_TARGET', host.TARGET)).resolve()/'debug/deps'
    binary = Path(folder)/'trial'
    cmd = ['rustc', '--edition=2021', Path(__file__).with_suffix('.rs'),
           '-L', f'dependency={deps}', '-O', '-o', binary]
    for name, version in [('flate2', '1.1.11'), ('crc32fast', '1.5.6')]:
        lib = next(p for p in sorted(deps.glob(f'lib{name}-*.rlib'))
                   if f'/{name}-{version}/src/' in (deps/(p.stem[3:]+'.d')).read_text())
        cmd.extend(['--extern', f'{name}={lib}'])
    subprocess.run(cmd, check=True)
    return binary


def run(binary, data, mode='fixed', error=None):
    p = subprocess.run(['prlimit', '--as=67108864', '--cpu=10', '--core=0', '--', binary, mode],
                       input=data, capture_output=True, timeout=15)
    if error:
        check(p.returncode == 3 and not p.stdout and p.stderr.strip() == error.encode())
    else:
        check(p.returncode == 0 and len(p.stdout) == 960*540*4)
        return p.stdout


def checked(binary, data):
    rgba = run(binary, data)
    # Independent png crate reference from a2823.fixtures (background).
    check(sha256(rgba).hexdigest() == '88f7971361f87f66a720b303d9a04d723f6d76f36a097fc9d22e1f9caad053aa')
    return rgba


def decode_fixed():
    """Raw background before occlusion, for private processing only."""
    with TemporaryDirectory() as folder:
        return checked(compile_probe(folder), fixed())


def synthetic(width=0, last=0, extra=b''):
    compressor = zlib.compressobj()
    row = bytes([255])*(width*3) + bytes((1920-width)*3)
    stream = bytearray()
    for i in range(1080):
        stream.extend(compressor.compress(bytes([last if i == 1079 else 0])+row))
    return bytes(stream) + compressor.compress(extra) + compressor.flush()


def envelope(data, stream):
    def u32(n):
        return n.to_bytes(4, 'big')
    def chunk(b):
        return u32(len(b))+b'IDAT'+b+u32(zlib.crc32(b'IDAT'+b))
    half = len(stream)//2
    return data[:33]+chunk(stream[:half])+chunk(stream[half:])+data[-12:]


def main():
    data = fixed()
    with TemporaryDirectory() as folder:
        binary = compile_probe(folder)
        output = checked(binary, data)
        print('RGBA', sha256(output).hexdigest())
        for mode in ['scan', 'inflate', 'source', 'screen', 'cancel', 'reserve']:
            run(binary, data, mode, mode)
        run(binary, data, 'unknown', 'mode')
        run(binary, data[:-1], error='chunk')
        run(binary, data+b'!', error='scan')
        run(binary, data[:-1]+bytes([data[-1]^1]), error='crc')
        run(binary, data[:100]+bytes([data[100]^1])+data[101:], error='crc')
        stream = synthetic()
        run(binary, envelope(data, stream)+b'!', error='chunk')
        for bad, reason in [(synthetic(last=5), 'filter'), (synthetic(extra=b'x'), 'end'),
                            (stream[:-1], 'end'), (stream+b'x', 'end'),
                            (stream[:-1]+bytes([stream[-1]^1]), 'zlib')]:
            run(binary, envelope(data, bad), error=reason)
        for width in (2, 3):
            a = envelope(data, stream)
            b = envelope(data, synthetic(width))
            # A screen-only mask ignores a half-covered source footprint.
            left = width//2*4
            base, changed = run(binary, a), run(binary, b)
            diff = sum(base[i:i+4] != changed[i:i+4] for i in range(0, len(base), 4)
                       if i % (960*4) >= left)
            check(diff == (0 if width == 2 else 540))
            if width == 2:
                masked = run(binary, a, 'aligned')
                check(masked == run(binary, b, 'aligned'))
                check(all(masked[i:i+4] == bytes(4) for i in range(0, len(masked), 960*4)))
            else:
                for case in (a, b):
                    run(binary, case, 'partial', 'mask')
        print('拒否17件、境界差0/540、整列マスク差0、部分被覆拒否2件')


if __name__ == '__main__':
    main()
