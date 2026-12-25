"""Linux address-space headroom probe. No input files, codecs or product calls."""
import json
import mmap
import os
from pathlib import Path
import resource
import subprocess
import sys
from time import perf_counter_ns, process_time_ns

from a30 import MIB, Budget, Image


def vm():
    return int(Path('/proc/self/statm').read_text().split()[0])*os.sysconf('SC_PAGE_SIZE')


def probe(headroom, count, prior):
    # 1,048,576 display pixels split over one or four placements.
    side = 1024 if count == 1 else 512
    # Retained screen consumes part of the new request's available headroom.
    page = mmap.PAGESIZE
    trial = Budget(4*MIB,(headroom-4*prior)*MIB)
    for _ in range(count):
        if not trial.reserve(Image(1,side,side),'rgba'):
            break
    start = vm()
    cap = start + headroom*MIB
    hard = resource.getrlimit(resource.RLIMIT_AS)[1]
    if hard != resource.RLIM_INFINITY and cap > hard:
        raise RuntimeError('lower inherited cap')
    resource.setrlimit(resource.RLIMIT_AS,(cap,hard))
    # Deliberately attempt the *same* bounded allocation even if the model
    # predicts rejection. Only this disposable process performs this probe.
    buffers = []
    before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    cpu,wall = process_time_ns(),perf_counter_ns()
    ok = False
    try:
        def allocate(size):
            buf = mmap.mmap(-1,size,flags=mmap.MAP_PRIVATE|mmap.MAP_ANONYMOUS)
            buffers.append(buf)
            for i in range(0,size,page):
                buf[i] = 1
        if prior:
            allocate(4*MIB)
        for _ in range(count):
            for _ in range(3):
                allocate(side*side*4)
            buffers.pop().close()
        ok = True
    except OSError as err:
        if err.errno != 12:
            raise
    finally:
        for buf in buffers:
            buf.close()
    after = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    if ok == trial.closed or any(not b.closed for b in buffers):
        raise RuntimeError('reservation disagreement or retained mapping')
    print(json.dumps([ok,after-before,process_time_ns()-cpu,perf_counter_ns()-wall]))


def run():
    rows = []
    for prior in (0,1):
        for n in (1,4):
            peak = 8 + 4//n + 4*prior
            for room in sorted({8,peak-1,peak,peak+1,16,32}):
                runs = [json.loads(subprocess.check_output(
                    [sys.executable,'-B',__file__,str(room),str(n),str(prior)]))
                    for _ in range(3)]
                if any(r[0] != (room >= peak) for r in runs):
                    raise RuntimeError('unexpected allocation boundary')
                rows.append(dict(previous=bool(prior),placements=n,MiB=room,peak=peak,
                                 accepted=runs[0][0],samples=runs))
    print(json.dumps(rows,indent=2))


if __name__ == '__main__':
    if len(sys.argv) == 1:
        run()
    else:
        args = tuple(map(int,sys.argv[1:]))
        if len(args)!=3 or not 8 <= args[0] <= 32 or args[1] not in (1,4) or args[2] not in (0,1):
            raise ValueError('invalid probe')
        probe(*args)
