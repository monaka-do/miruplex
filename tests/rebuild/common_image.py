"""Linux synthetic-only v0.2 trial. Run from repo root. No document input."""
import ctypes as c
import errno
import json
import os
from pathlib import Path
import resource
import signal
import subprocess as sp
import sys
import tempfile
import time

M = 1 << 20
ROOT = Path.cwd()
TOOLS = ROOT / 'tools/rebuild'
NODE = ['node', '--jitless', '--max-old-space-size=64']
PROBE = """
const {Worker} = require("node:worker_threads");
const w = new Worker(`
    const {parentPort} = require("node:worker_threads");
    const api = typeof WebAssembly === "object";
    if (api) new WebAssembly.Instance(new WebAssembly.Module(
        Uint8Array.of(0,97,115,109,1,0,0,0)));
    parentPort.postMessage(Number(api));
`, {eval:true});
w.once("message", x => process.stdout.write(JSON.stringify({worker:1, wasm:x})));
"""


def require(ok):
    if not ok:
        raise RuntimeError("trial contract")


def limit(key, n):
    old = resource.getrlimit(key)[1]
    cap = n if old == resource.RLIM_INFINITY else min(n, old)
    resource.setrlimit(key, (cap, cap))


class Comparison(c.Structure):
    _fields_ = [('arg', c.c_uint), ('op', c.c_uint),
                ('mask', c.c_uint64), ('value', c.c_uint64)]


def restrict():
    # Single-threaded supervisor forks once per trial. No subprocesses in
    # workers. glibc may fall back from clone3 to clone(CLONE_THREAD).
    limit(resource.RLIMIT_CPU, 10)
    limit(resource.RLIMIT_FSIZE, 4096)
    limit(resource.RLIMIT_CORE, 0)
    require(c.CDLL(None).prctl(38, 1, 0, 0, 0) == 0)  # no_new_privs
    lib = c.CDLL('libseccomp.so.2')
    lib.seccomp_init.restype = c.c_void_p
    ctx = c.c_void_p(lib.seccomp_init(0x7fff0000))
    require(ctx.value)

    def deny(name, error=errno.EPERM, cmp=None):
        nr = lib.seccomp_syscall_resolve_name(name.encode())
        require(nr >= 0)
        require(lib.seccomp_rule_add_array(ctx, 0x50000 | error, nr,
                int(cmp is not None), c.byref(cmp) if cmp is not None else None) == 0)

    for name in ('socket', 'connect', 'sendto', 'sendmsg', 'sendmmsg',
                 'fork', 'vfork', 'setsid', 'setpgid', 'unshare', 'setns',
                 'io_uring_setup'):
        deny(name)
    deny('clone3', errno.ENOSYS)
    deny('clone', cmp=Comparison(0, 7, 0x10000, 0))  # MASKED_EQ
    require(lib.seccomp_load(ctx) == 0)


def trial(cmd, cwd, parent):
    node = cmd[0] == 'node'

    def setup():
        restrict()
        limit(resource.RLIMIT_AS, (512 if node else 64) * M)

    with os.fdopen(os.memfd_create("codes"), "w+b") as out:
        deadline = time.monotonic() + 15
        proc = sp.Popen(cmd, start_new_session=True, preexec_fn=setup, cwd=cwd,
                        env={'PATH': os.environ['PATH'], 'MALLOC_ARENA_MAX': '1'},
                        stdin=sp.DEVNULL, stdout=out, stderr=sp.DEVNULL)
        try:
            while proc.poll() is None:
                require(not cancelled and os.getppid() == parent and time.monotonic() < deadline)
                time.sleep(.01)
        finally:
            if proc.returncode is None:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait(timeout=2)
            try:
                os.killpg(proc.pid, 0)
            except ProcessLookupError:
                pass
            else:
                raise RuntimeError("unrecovered group")
        require(not cancelled and os.getppid() == parent and time.monotonic() < deadline)
        if proc.returncode:
            return {'exit': proc.returncode}
        out.seek(0)
        data = out.read(4097)
        require(0 < len(data) <= 4096)
        return json.loads(data)


cancelled = False


def cancel(*_):
    global cancelled
    cancelled = True


def status(kind, result):
    """0 verified for this command, 1 failure, 2 missing prerequisite."""
    if type(result) is not dict or 'exit' in result or 'failure' in result:
        return 1
    if kind in ('probe', 'transfer') and result == {'worker': 1, 'wasm': 0}:
        return 2
    if kind == 'probe':
        return 0 if result == {'worker': 1, 'wasm': 1} else 1
    if kind == 'budget':
        if (result.get('cases'), result.get('rejects'), result.get('recoveries'),
                result.get('live')) == (44, 21, 21, 0):
            return 0
    if kind == 'jpeg':
        # Passing local controls cannot establish the required XMP/ICC claims.
        if (result.get('normal'), result.get('reject'), result.get('recovered'),
                result.get('held'), result.get('xmp_run'), result.get('icc_run')) == (
                7, list(range(1, 8)), 7, 0, 0, 0):
            return 2
    if kind == 'transfer':
        if result.get('received') == 13 and len(result.get('rows', [])) == 18:
            return 0
    return 1


def supervise(kind, parent):
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, cancel)
    limit(resource.RLIMIT_CORE, 0)
    with tempfile.TemporaryDirectory(dir=ROOT/'target', prefix='common-image-') as folder:
        tmp = Path(folder)
        cmd = prepare(kind, tmp)
        limit(resource.RLIMIT_AS, 256*M)
        require(not cancelled and os.getppid() == parent)
        result = trial(cmd, tmp, parent)
        if kind == 'transfer' and result == {'worker': 1, 'wasm': 1}:
            result = trial([*NODE, TOOLS/'common_image_transfer.mjs', tmp/'pixels.wasm'], tmp, parent)
    require(not cancelled and os.getppid() == parent)
    print(json.dumps(result, separators=(',', ':')))
    raise SystemExit(status(kind, result))


def prepare(kind, tmp):
    if kind == 'probe':
        return [*NODE, '-e', PROBE]
    require(kind in ('budget', 'jpeg', 'transfer'))
    name = 'pixels' if kind == 'transfer' else kind
    exe = tmp / ('pixels.wasm' if kind == 'transfer' else kind)
    cmd = ['rustc', '--edition=2021', '-C', 'overflow-checks=yes',
           TOOLS / f'common_image_{name}.rs', '-o', exe]
    if kind == 'jpeg':
        # Existing pinned package only. No product build or new dependencies.
        sp.run(['cargo', 'build', '--manifest-path', 'src/rebuild/Cargo.toml',
                '--locked', '--offline', '-p', 'jpeg-decoder', '--target-dir', tmp],
               check=True, timeout=180)
        deps = tmp/'debug/deps'
        lib, = deps.glob('libjpeg_decoder-*.rlib')
        feature, = (tmp/'debug/.fingerprint').glob('jpeg-decoder-*/lib-jpeg_decoder.json')
        require(json.loads(json.loads(feature.read_bytes())['features']) == ['platform_independent'])
        cmd.extend(['-L', f'dependency={deps}', '--extern', f'jpeg_decoder={lib}'])
    if kind == 'transfer':
        cmd.extend(['--crate-type=cdylib', '--target=wasm32-unknown-unknown',
                    '-C', 'opt-level=s', '-C', 'panic=abort',
                    '-C', 'link-arg=--max-memory=67108864', '-C', 'strip=symbols'])
    sp.run(cmd, env=dict(os.environ, TMPDIR=str(tmp)), check=True, timeout=60)
    return [*NODE, '-e', PROBE] if kind == 'transfer' else [exe]


if __name__ == '__main__':
    if len(sys.argv) == 4 and sys.argv[1] == '--monitor':
        supervise(sys.argv[2], int(sys.argv[3]))
    else:
        require(len(sys.argv) == 2)
        monitor = sp.Popen([sys.executable, '-B', __file__, '--monitor',
                            sys.argv[1], str(os.getpid())], start_new_session=True)
        try:
            sys.exit(monitor.wait())
        except KeyboardInterrupt:
            monitor.terminate()
            monitor.wait()
            raise
