from work import inputs, ROOT
from pathlib import Path
import subprocess,sys,os,json,hashlib
def cmd(*args):
 return subprocess.check_output(args,text=True,stderr=subprocess.DEVNULL).strip()
def sha(data):return hashlib.sha256(data).hexdigest()
def snapshot():
 return dict(manifest=inputs(ROOT),versions=[cmd('rustc','-Vv'),cmd('cargo','-V'),cmd('node','-v'),cmd(os.environ['CHROME_BIN'],'--version'),sys.version],fonts=sha(cmd("fc-list").encode()),packages=sha(cmd(sys.executable,"-m","pip","freeze").encode()),node=sha(cmd("npm","ls","--all","--json").encode()),locale=cmd("locale"),document=sha(Path('docs/agent-workflow.md').read_bytes()))
if __name__=='__main__':
 target=Path('target/quality')/(sys.argv[1]+'.json')
 target.write_text(json.dumps(snapshot(),indent=2)+'\n')
