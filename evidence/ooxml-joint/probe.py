"""One-off isolated fault reproduction. No checkout changes or ignored test failures."""
from pathlib import Path
import shutil, subprocess, tempfile, runpy, re, json, os
cases=[
 ('word','visibility.append(&mut text, value)?','text.push_str(value)','jointword_reject_visible_bytes_over_story_limit'),
 ('excel','area.intersect(view).filter(|_| area.0 == origin)','area.intersect(view)','jointexcel_ok_clipped_values'),
 ('scene','v.is_element() && (selected.is_empty() || selected.contains(&v.range().start))','v.is_element()','jointslides_ok_ignore_unselected_frame_only')]
cases.insert(1, ('visibility','if hidden || self.fields.contains(&true) {','if self.fields.contains(&true) {','jointword_ok_visible_controls_and_merged_cells'))
rows=[]
with tempfile.TemporaryDirectory() as tmp:
 dst=Path(tmp)
 for f in ('Cargo.toml','Cargo.lock','build.rs','rust-toolchain.toml'):
  shutil.copy(f,dst/f)
 shutil.copytree('src',dst/'src')
 for m,old,new,target in [('baseline','','','')]+cases:
  if target:
   p=dst/'src/ooxml'/f'{m}.rs'
   text=p.read_text()
   assert text.count(old)==1
   p.write_text(text.replace(old,new))
  result=subprocess.run(['cargo','test','--offline','--locked','--lib','--features','ooxml-prototype','joint','--','--color','never','--format','pretty'],cwd=tmp,stderr=subprocess.STDOUT,stdout=subprocess.PIPE,text=True,env=dict(os.environ,CARGO_TARGET_DIR=str(dst/'target')))
  tests=re.findall(r'^test (ooxml::\S+) \.\.\. (\w+)$',result.stdout,re.M)
  failed=[s for s,r in tests if r=='FAILED']
  assert len(tests)==8 and len(set(s for s,r in tests))==8 and set(r for s,r in tests)<={'ok','FAILED'},result.stdout[-400:]
  if target:
   assert result.returncode!=0 and any(s.endswith('::'+target) for s in failed),result.stdout[-400:]
   p.write_text(text)
  else: assert not failed and not result.returncode
  rows.append(dict(module=m,change=[old,new],expected=target,ran=len(tests),failed=failed,exit=result.returncode))
  print(m,len(tests),failed,flush=True)
Path('evidence/ooxml-joint/faults.json').write_text(json.dumps(rows,indent=2)+'\n')
