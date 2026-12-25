"""Local TLC only. Check the A31 pool plus the diagnostic cache extension."""
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import check_tla as tlc

jar=Path(os.environ.get('A31_TLC',tlc.JAR)).resolve()
if tlc.hashlib.sha256(jar.read_bytes()).hexdigest()!=tlc.SHA:
    raise ValueError('unverified TLC')
tlc.JAR=jar
tlc.OUT.mkdir(parents=True,exist_ok=True)
tlc.check('ImagePool')
with TemporaryDirectory() as tmp:
    # check_tla stages a single module. Include the imported module alongside.
    for name in ['ImagePool.tla','BackgroundCache.tla','BackgroundCache.cfg']:
        shutil.copy(tlc.MODEL/name,tmp)
    cfg=Path(tmp)/'BackgroundCache.cfg'
    for negative in [False,True]:
        if negative:
            cfg.write_text(cfg.read_text().replace('StaleCommit = FALSE','StaleCommit = TRUE'))
        run=tlc.subprocess.run(['java','-XX:+UseParallelGC','-Xmx256m','-cp',jar,
            'tlc2.TLC','-workers','1','BackgroundCache'],cwd=tmp,timeout=60,
            stdout=tlc.subprocess.PIPE,stderr=tlc.subprocess.STDOUT,text=True)
        log=run.stdout
        (tlc.OUT/('CacheStale.log' if negative else 'Cache.log')).write_text(log)
        expected='Invariant Current is violated.' if negative else 'Model checking completed. No error'
        if run.returncode!=(12 if negative else 0) or expected not in log:
            raise RuntimeError(log[-900:])
        print(expected,next(line for line in log.splitlines() if 'distinct states found' in line))
