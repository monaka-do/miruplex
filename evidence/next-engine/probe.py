"""Instrument the package parser on an isolated source copy. No release hooks."""
import json, os, re, shutil, subprocess, tempfile
from pathlib import Path
dst=Path('evidence/next-engine')
with tempfile.TemporaryDirectory() as temp:
    base=Path(temp)
    for f in ['Cargo.toml','Cargo.lock','build.rs','rust-toolchain.toml']:
        shutil.copy(f,base/f)
    shutil.copytree('src',base/'src')
    def switch(file,old,new):
        p=base/'src'/file
        s=p.read_text()
        assert s.count(old)==1
        p.write_text(s.replace(old,new))
    switch('ooxml/mce.rs','''        #[cfg(test)]
        if doc.root_element().tag_name().name() == "sld" {
            SLIDE_PARSES.with(|n| n.set(n.get() + 1));
        }
''','')
    switch('ooxml/mce.rs','pub(super) static SLIDE_PARSES','pub(crate) static SLIDE_PARSES')
    switch('ooxml/mod.rs','mod mce;', 'pub(crate) mod mce;')
    switch('package.rs','    Document::parse_with_options(', '    let doc = Document::parse_with_options(')
    switch('package.rs','''    .map_err(|_| BROKEN)
}

#[cfg(test)]''','''    .map_err(|_| BROKEN)?;
    if doc.root_element().tag_name().name()=="sld" {
        crate::ooxml::mce::SLIDE_PARSES.with(|n| n.set(n.get()+1));
    }
    Ok(doc)
}

#[cfg(test)]''')
    def check():
        p=subprocess.run(['cargo','test','--offline','--locked','--lib','--features','ooxml-prototype',
            'nextpptx_mce_parse_count_and_events','--','--nocapture'],cwd=temp,text=True,
            env=dict(os.environ,CARGO_TARGET_DIR=str(base/'target')),stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
        return p.returncode,p.stdout
    code,log=check()
    lines=[s for s in log.splitlines() if 'slide parses=' in s]
    assert code==0 and len(lines)==8 and all('slide parses=2->1' in s for s in lines),log[-600:]
    switch('ooxml/scene.rs','        let slide = sd.root();','        let _extra = parse(&sx)?;\n        let slide = sd.root();')
    code,log=check()
    assert code!=0 and 'left: 2' in log and 'right: 1' in log and '1 failed' in log,log[-600:]
    (dst/'parse-count.json').write_text(json.dumps(dict(hook='package::parse',comparisons=lines,
        injected='parse(&sx)?',observed=2,expected=1,mutation_detected=True),indent=2)+'\n')
    print('PASS',len(lines),'cases and duplicate rejection')
