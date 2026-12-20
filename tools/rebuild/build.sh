#!/bin/sh
# Isolated synthetic test page. Do not copy to a production static root.
set -eu
out=target/rebuild-vertical
site=target/rebuild-next/site
mkdir -p "$site"
RUSTFLAGS="-C link-arg=--max-memory=67108864" cargo build --offline --locked \
  --manifest-path src/rebuild/Cargo.toml --target-dir "$out" \
  --target wasm32-unknown-unknown --release --example wasm
cp "$out/wasm32-unknown-unknown/release/examples/wasm.wasm" "$site/"
${TSC:-node_modules/.bin/tsc} --target es2022 --module es2022 --strict --lib es2022,dom \
  --outDir "$site" web/rebuild/view.ts web/rebuild/worker.ts
cat > "$site/index.html" <<'HTML'
<!doctype html>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<link rel="icon" href="data:,">
<title>Miruplex · synthetic test</title>
<style>body {margin:0;background:white} #page {width:960px;height:720px}</style>
<div id="page"></div>
<script type="module">
import {Viewer,parseSvg,Reader} from './view.js';
const host=document.querySelector('#page');
if (location.hash==='#reader') window.reader=new Reader(host);
else window.viewer=new Viewer(host);
window.parseSvg=parseSvg;
</script>
HTML
