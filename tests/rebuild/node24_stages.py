"""D0-D6, synthetic only. One supervised attempt per stage, stop on first gap."""
import hashlib
import os
from pathlib import Path
import resource as r
import signal
import errno
import select
import sys
import tempfile
import time

import common_image as ci

NODE = Path('/opt/codex/runtimes/codex-primary-runtime/dependencies/node/bin/node')
DIGEST = 'acbe4b8d9153b841ed0697cbfc4f93e767386620edb745ab9358306c0a6f31aa'
OK = 'require("node:fs").writeSync(1,"D_OK\\n")'
LOAD = 'const {Worker}=require("node:worker_threads");'
WORK = 'const {parentPort}=require("node:worker_threads");'
API = 'const api=typeof WebAssembly==="object";'
MODULE = 'const m=new WebAssembly.Module(Uint8Array.of(0,97,115,109,1,0,0,0));'


def source(stage):
    if stage < 3:
        return (LOAD if stage == 2 else '') + OK
    body = WORK + (API if stage >= 4 else 'const api=true;')
    if stage >= 5:
        body += 'if(api){' + MODULE + ('new WebAssembly.Instance(m);' if stage == 6 else '') + '}'
    body += 'parentPort.postMessage(Number(api));'
    return (LOAD + 'const w=new Worker(' + repr(body) + ',{eval:true});'
            'let reply;w.on("message",x=>{reply=reply===undefined?x:-1});'
            'w.once("exit",e=>{if(e===0&&reply===1){' + OK + '}else if(e===0&&reply===0){require("node:fs").writeSync(1,"D_NO_API\\n");process.exitCode=2}else{process.exitCode=1}});')


# Negative stage numbers are synthetic supervisor controls. Ordered, one shot.
NORMAL, SYNC, PRE, POST, CANCEL, PARENT, LOSS, DEADLINE, BELOW, AT, OVER = range(-11, 0)
SMALL, LARGE = 256 * ci.M, 512 * ci.M
require = ci.require
libc = ci.c.CDLL(None)
clock = time.monotonic
KILL = signal.SIGKILL
STOP = (signal.SIGHUP, signal.SIGINT, signal.SIGTERM)


def send(fd, data):
    require(os.write(fd, data) == len(data))


def child(stage, owner, start, ready, log, folder, end):
    # Arm before the first wait; if the monitor already died, never proceed.
    require(libc.prctl(1, KILL, 0, 0, 0) == 0 and os.getppid() == owner)
    if os.read(start, 1) != b'G':
        os._exit(122)
    os.setsid()
    os.chdir(folder)
    os.dup2(log, 1)
    os.dup2(log, 2)
    os.dup2(os.open(os.devnull, os.O_RDONLY), 0)
    for sig in STOP:
        signal.signal(sig, signal.SIG_DFL)
    for fd in os.listdir('/proc/self/fd'):
        if int(fd) > 2 and int(fd) != ready:
            try:
                os.close(int(fd))
            except OSError as ex:
                require(ex.errno == errno.EBADF)
    ci.restrict()
    ci.limit(r.RLIMIT_AS, LARGE)
    limits = [r.getrlimit(key) for key in (r.RLIMIT_AS, r.RLIMIT_CPU, r.RLIMIT_FSIZE, r.RLIMIT_CORE)]
    require(limits == [(v,v) for v in (LARGE,10,4096,0)])
    require(os.getppid() == owner and clock() < end)
    send(ready, b'R')
    os.close(ready)
    if stage in (POST, CANCEL, PARENT, LOSS, DEADLINE):
        time.sleep(30)
        os._exit(126)
    if stage == OVER:
        send(1, b'x'*4096)
        try:
            os.write(2, b'x')
        except OSError as ex:
            require(ex.errno == errno.EFBIG)
            os._exit(0)
        os._exit(126)
    if stage < 0:
        send(1, b'x'*{BELOW:4095, AT:4096}.get(stage, 1))
        os._exit(0)
    if stage == 0:
        send(1, b' '.join(str(s).encode() for s,h in limits))
        os._exit(0)
    os.execve(NODE, [*ci.NODE, '-e', source(stage)],
              {'PATH': str(NODE.parent), 'MALLOC_ARENA_MAX': '1'})


def kill(pid, group=False):
    try:
        (os.killpg if group else os.kill)(pid, KILL)
    except ProcessLookupError:
        pass


def reap(pid):
    got, status = os.waitpid(pid, os.WNOHANG)
    return os.waitstatus_to_exitcode(status) if got else None


def cleanup(pid):
    # Still our unreaped child. Never signal this ID after waitpid succeeds.
    stop = clock()+2
    if os.getpgid(pid) == pid:
        kill(pid, True)
    else:
        kill(pid)
    while clock() < stop:
        code = reap(pid)
        if code is not None:
            return code
        time.sleep(.005)
    raise RuntimeError


class Injected(Exception):
    pass


def monitor(stage, parent, log, folder, report, end, death):
    start, go = os.pipe()
    ready, ack = os.pipe()
    owner = os.getpid()
    pid = None
    code = None
    cause = 0
    try:
        pid = os.fork()
        if not pid:
            try:
                os.close(go)
                os.close(ready)
                child(stage, owner, start, ack, log, folder, end)
            finally:
                os._exit(125)
        ci.limit(r.RLIMIT_AS, SMALL)
        require(r.getrlimit(r.RLIMIT_AS) == (SMALL,SMALL))
        send(report, b'M')
        os.close(start)
        os.close(ack)
        if stage == PRE:
            raise Injected
        require(not ci.cancelled and os.getppid() == parent and clock() < end)
        send(go, b'X' if stage == SYNC else b'G')
        os.close(go)
        confirmed = False
        while True:
            if ci.cancelled:
                cause = 3
                break
            if os.getppid() != parent:
                cause = 4
                break
            if clock() >= end:
                cause = 5
                break
            if not confirmed and stage != SYNC:
                if not select.select([ready], [], [], .005)[0]:
                    continue
                require(os.read(ready,1) == b'R')
                confirmed = True
                send(report, b'R')
                if stage == POST:
                    raise Injected
                if stage == CANCEL:
                    os.kill(owner, signal.SIGTERM)
                    continue
                if stage == PARENT:
                    send(death, b'X')
                if stage == LOSS:
                    os.kill(owner, KILL)
            code = reap(pid)
            if code is not None:
                break
            time.sleep(.005)
    except Injected:
        cause = 2
    finally:
        if pid and code is None:
            code = cleanup(pid)
    send(report, f'{cause:01d}{code:+04d}'.encode())


def branch(stage, parent, log, folder, report, end):
    # Only the parent-loss control introduces a disposable parent.
    if stage == PARENT:
        wake, death = os.pipe()
        parent = os.getpid()
        if os.fork():
            os.close(death)
            require(os.read(wake, 1) == b'X')
            os._exit(123)
        os.close(wake)
    else:
        death = None
    monitor(stage, parent, log, folder, report, end, death)
    os._exit(0)


def supervise(stage, log, folder, outer):
    end = clock()+15
    parent = os.getpid()
    rd, wr = os.pipe()
    statuses = {}
    pid = None
    try:
        pid = os.fork()
        if not pid:
            try:
                os.close(rd)
                branch(stage, parent, log, folder, wr, end)
            finally:
                os._exit(124)
        os.close(wr)
        while True:
            require(not ci.cancelled and os.getppid() == outer and clock() < end+2)
            try:
                got, status = os.waitpid(-1, os.WNOHANG)
            except ChildProcessError:
                break
            if got:
                statuses[got] = os.waitstatus_to_exitcode(status)
            else:
                time.sleep(.005)
        # All descendants (including any orphans) have been reaped.
        primary = statuses[pid]
        if stage == LOSS:
            require(primary == -KILL and sorted(statuses.values()) == [-KILL,-KILL])
        elif stage == PARENT:
            require(primary == 123 and sorted(statuses.values()) == [0,123])
        else:
            require(primary == 0 and len(statuses) == 1)
        return os.read(rd, 32)
    finally:
        os.close(rd)
        if pid:
            if pid not in statuses:
                kill(pid)
            until = clock()+2
            while clock() < until:
                try:
                    if not os.waitpid(-1, os.WNOHANG)[0]:
                        time.sleep(.005)
                except ChildProcessError:
                    break
            else:
                raise RuntimeError


def attempt(stage, outer):
    before = set(os.listdir('/proc/self/fd'))
    with tempfile.TemporaryDirectory(dir='target') as folder, os.fdopen(os.memfd_create('diag'), 'w+b') as log:
        report = supervise(stage, log.fileno(), folder, outer)
        log.seek(0)
        data = log.read(4096)
        require(os.fstat(log.fileno()).st_size == len(data))
    require(not os.path.exists(folder) and before == set(os.listdir('/proc/self/fd')))
    require(not ci.cancelled and os.getppid() == outer)
    if stage < 0:
        expected = {PRE:b'M2-009', POST:b'MR2-009', CANCEL:b'MR3-009', PARENT:b'MR4-009',
                    LOSS:b'MR', DEADLINE:b'MR5-009', SYNC:b'M0+122'}
        require(report == expected.get(stage,b'MR0+000'))
        size = {NORMAL:1, BELOW:4095, AT:4096, OVER:4096}.get(stage,0)
        require(data == b'x'*size)
        require((len(data) >= 4096) == (stage in (AT,OVER)))
        return 0, 0, data
    require(len(report) == 7 and report.startswith(b'MR0'))
    code = int(report[3:])
    if stage == 0:
        require(code == 0 and data == b'536870912 10 4096 0')
        return 0, code, data
    if len(data) >= 4096:
        return 1, code, data
    lines = data.splitlines()
    if stage == 4 and code == 2 and lines.count(b'D_NO_API') == 1 and b'D_OK' not in lines:
        return 2, code, data
    return int(code != 0 or lines.count(b'D_OK') != 1 or b'D_NO_API' in lines), code, data


def main():
    require(len(sys.argv) == 1)
    outer = os.getppid()
    for sig in STOP:
        signal.signal(sig, ci.cancel)
    ci.limit(r.RLIMIT_CORE, 0)
    soft, hard = r.getrlimit(r.RLIMIT_AS)
    require(hard == r.RLIM_INFINITY or hard >= LARGE)
    require(soft == r.RLIM_INFINITY or soft >= SMALL)
    r.setrlimit(r.RLIMIT_AS, (SMALL,LARGE))
    require(r.getrlimit(r.RLIMIT_AS) == (SMALL,LARGE))
    if libc.prctl(36, 1, 0, 0, 0) != 0:  # PR_SET_CHILD_SUBREAPER
        send(1, b'-12 3\n')
        return 3
    with NODE.open('rb') as f:
        require(hashlib.file_digest(f,'sha256').hexdigest() == DIGEST)
    markers = [b'out of memory', b'failed to reserve', b'virtual memory',
               b'code range', b'pthread_create', b'operation not permitted',
               b'check failed', b'failed to allocate', b'wasm', b'fatal error']
    for stage in range(NORMAL,7):
        require(not ci.cancelled and os.getppid() == outer)
        send(1, f'{stage:+03d} '.encode())
        result, code, data = attempt(stage, outer)
        mask = sum(1<<i for i,key in enumerate(markers) if key in data.lower())
        send(1,f'{result} {code:+04d} {len(data):04d} {mask:04d} {hashlib.sha256(data).hexdigest()}\n'.encode())
        if result:
            return result
    return 0


if __name__ == '__main__':
    try:
        result = main()
    except BaseException:
        try:
            send(1, b'3\n')
        finally:
            os._exit(3)
    os._exit(result)
