"""Offline, isolated test builds. Never patch the source checkout."""
import os
from pathlib import Path
import shutil
import subprocess
import sys

root = Path(__file__).resolve().parents[2]
out = root/'target/slide-iso'
repo = out/'copy'
target = out/'build'


def edit(file, old, new):
    text = file.read_text()
    if text.count(old) != 1:
        raise ValueError((file, old))
    file.write_text(text.replace(old, new))


def host(name):
    subprocess.run(['cargo','build','--offline','--locked','--target-dir',target,
                    '--example','office'], cwd=repo, check=True)
    shutil.copy(target/'debug/examples/office',out/name)


def baseline():
    out.mkdir()
    shutil.copytree(root/'src/rebuild', repo)
    marker = '    let mode = std::env::args().nth(1);'
    edit(repo/'examples/office.rs', marker, marker+'''
    if mode.as_deref() == Some("--display") {
        let output = match office::read_display(&raw) {
            Ok(book) => serde_json::json!({"pages":(1..=6).map(|i| book.section(i)).collect::<Vec<_>>()}),
            Err(e) => serde_json::json!({"stage":format!("{:?}",e.stage),"status":e.error.kind.code(),"part":e.error.part_id}),
        };
        return println!("{output}");
    }''')
    host('normal')


os.environ.update(CARGO_PROFILE_DEV_DEBUG='0', CARGO_INCREMENTAL='0')
if sys.argv[1:] == ['baseline']:
    baseline()


def trial():
    # Restore the baseline library from the unchanged checkout on rebuild.
    shutil.copytree(root/'src/rebuild/src', repo/'src', dirs_exist_ok=True)
    office = repo/'src/package/office.rs'
    support = office.parent/'office/media/support.rs'
    field = '    pub(in crate::package::office) display: bool,'
    edit(support,field,field+'''
    pub(in crate::package::office) isolate: bool,
    pub(in crate::package::office) missing: Option<(usize, &'static str)>,''')
    edit(office,'            trace.display = false;', '''            trace.isolate = trace.display;
            trace.display = false;''')
    edit(office,'fn prepare_pictures(',Path(__file__).with_name('pptx_slide_gate.rs').read_text()+'\nfn prepare_pictures(')
    edit(office,'    let mut unavailable = None;', '    let mut gap_count = 0;\n    let mut unavailable = None;')
    edit(office,'        return Err(err);\n    }\n    Ok(pictures)', '''        if gap_count != 1 || trace.missing.is_none() {
            return Err(err);
        }
    }
    Ok(pictures)''')
    marker = '                    if trace.display\n'
    edit(office, marker, '''                    gap_count += 1;
                    if trace.isolate && gap_count == 1 {
                        if let Some(index) = isolated_owner(doc, pages, path, id) {
                            let reason = match kind {
                                Fault::UnsupportedCmykJpeg => "cmyk",
                                Fault::UnsupportedPng16 => "png16",
                                _ => return Err(INVALID),
                            };
                            trace.missing = Some((index, reason));
                        }
                    }
'''+marker)
    edit(office,'pub struct Book {',"""pub struct Book {
    missing: Option<(usize, &'static str)>,""")
    edit(office,'        gaps: std::mem::take', '''        missing: trace.missing,
        gaps: std::mem::take''')
    edit(office,'            Some(p) => {\n                let items: Vec<_>', '''            Some(p) => {
                if let Some((page, reason)) = self.missing {
                    if page == position as usize {
                        return json!({"kind":self.kind,"position":position,"size":p.size,"items":[],
                            "isolation":{"page":page,"total":pages.len(),"reason":reason}});
                    }
                }
                let items: Vec<_>''')
    edit(office,'                // The document-level notice', '''                if let Some((page, reason)) = self.missing {
                    v["isolation"] = json!({"page":page,"total":pages.len(),"reason":reason});
                }
                // The document-level notice''')
    host('trial')
    subprocess.run(['cargo','build','--locked','--offline','--target-dir',target,'--example','wasm',
                    '--release','--target','wasm32-unknown-unknown'], cwd=repo,check=True,
                   env=dict(os.environ,RUSTFLAGS='-C link-arg=--max-memory=67108864'))
    site = out/'site'
    site.mkdir(exist_ok=True)
    shutil.copy(target/'wasm32-unknown-unknown/release/examples/wasm.wasm',site)


if sys.argv[1:] == ['trial']:
    trial()


def web():
    from candidate_browser import vertical
    src = out/'web'
    site = out/'site'
    shutil.copytree(root/'web/rebuild',src,dirs_exist_ok=True)
    view = src/'view.ts'
    edit(view,'interface Section {','''interface Isolation { page:number; total:number; reason:"png16"|"cmyk" }
interface Section {
    isolation?: Isolation;''')
    edit(view,'    exactFields(section, keys);','''    if (Object.hasOwn(section, "isolation")) {
        const info = section.isolation;
        requireValid(slide && allowFrames && !trial && !compatible && !!info);
        exactFields(info, ["page","total","reason"]);
        requireValid(Number.isSafeInteger(info.page) && Number.isSafeInteger(info.total) &&
            info.page >= 1 && info.page <= info.total && position <= info.total && info.total <= 0xffffffff &&
            (info.reason === "png16" || info.reason === "cmyk"));
        if (info.page === position) requireValid(Array.isArray(section.items) && section.items.length === 0 &&
            !section.background && !section.chevronLabels);
        keys.push("isolation");
    }
    exactFields(section, keys);''')
    edit(view,'let expected = keys.length + (adjusted', 'let expected = keys.length + (section.isolation ? 3 : 0) + (adjusted')
    edit(view,'interface DisplayResult {','interface DisplayResult {\n    isolation?: Isolation;')
    edit(view,'function drawSection({ kind, items,','function drawSection({ isolation, position, kind, items,')
    marker = '    const outcome: DisplayResult = {status:"complete", displayedImages:0, faithfulImages:null, frames:[]};'
    edit(view,marker,marker+'''
    if (isolation) {
        outcome.status = "partial";
        outcome.isolation = isolation;
        if (position === isolation.page) svg.style.display = "none";
    }''')
    edit(view,'            notice.textContent = "部分表示 ・', '''            const info = t.outcome.isolation;
            notice.textContent = info ?
                "部分表示 ・ " + info.page + "/" + info.total + " 枚目は未対応画像（" +
                (info.reason === "png16" ? "16bit PNG" : "CMYK JPEG") + "）のため表示できません。" :
                "部分表示 ・''')
    edit(view,'                requireValid(notice.getBoundingClientRect().bottom <= t.svg.getBoundingClientRect().top);',
         '''                if (t.outcome?.isolation?.page === t.position) {
                    requireValid(!t.svg.hasChildNodes() && getComputedStyle(t.svg).display === "none");
                } else requireValid(notice.getBoundingClientRect().bottom <= t.svg.getBoundingClientRect().top);''')
    subprocess.run(['node_modules/.bin/tsc','--target','es2022','--module','es2022','--strict',
                    '--lib','es2022,dom','--outDir',site,src/'view.ts',src/'worker.ts'],check=True)
    shutil.copy(vertical.SITE/'index.html',site)


if sys.argv[1:] == ['web']:
    web()
