"""Alternate two dist directories on port 4173, launching fresh Chromium each run."""
from functools import partial
from http.server import ThreadingHTTPServer
import os
from pathlib import Path
import statistics
import subprocess
import sys
from threading import Thread
from verify import Quiet, ROOT

old,new=map(Path,sys.argv[1:])
deltas={"A":[],"B":[]}
hashes=set()
for tag in "ABBAAB":
    directory=old if tag=="A" else new
    if not (directory/"index.html").is_file():
        raise SystemExit("dist missing")
    handler=partial(Quiet,directory=str(directory))
    with ThreadingHTTPServer(("127.0.0.1",4173),handler) as server:
        thread=Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            out=subprocess.check_output([sys.executable,ROOT/"tests/resources_browser.py"],
                                        env=dict(os.environ,MP_RSS_ONLY="1"),text=True)
        finally:
            server.shutdown()
            thread.join()
    fixture,result=out.strip().splitlines()
    hashes.add(fixture)
    base,peak=map(int,result.split("baseline/peak/end ")[1].split()[:2])
    print(tag,result,flush=True)
    deltas[tag].append(peak-base)
if len(hashes)!=1:
    raise SystemExit("Fixture mismatch")
print(hashes.pop())
for tag,values in deltas.items():
    print(tag,"median RSS growth MiB",round(statistics.median(values)/2**20,2))
