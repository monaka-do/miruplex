#!/bin/sh
# Run at project root, with the pinned Rust and cached Cargo dependencies.
set -eu
unset PYTHONOPTIMIZE
ev=evidence/rebuild-next
out=target/rebuild-vertical
manifest=src/rebuild/Cargo.toml
mkdir -p "$out"
cargo fmt --manifest-path "$manifest" --check
cargo test --manifest-path "$manifest" --target-dir "$out" --locked --offline --all-targets
cargo clippy --manifest-path "$manifest" --target-dir "$out" --locked --offline --all-targets -- -D warnings
cargo build --manifest-path "$manifest" --target-dir "$out" --locked --offline
python3 -B tools/rebuild/verify.py
python3 -B "$ev/package_checks.py"
for probe in structure_types mce-check; do
  rustc --edition=2021 -L dependency="$out/debug/deps" --extern rebuild_xml="$out/debug/librebuild_xml.rlib" \
    "$ev/$probe.rs" -o "$out/$probe"
  "$out/$probe"
done
python3 -B "$ev/meaning_checks.py"
if [ "$#" -gt 0 ]; then
  python3 -B tools/rebuild/schema.py "$1" > "$out/schema.rs"
  cmp src/rebuild/src/schema.rs "$out/schema.rs"
  python3 -B "$ev/structure_checks.py" "$out/debug/examples/inspect" "$1"
fi
python3 -B "$ev/layout_checks.py"
sh tools/rebuild/build.sh
python3 -B "$ev/wasm_review.py"
node "$ev/viewer_review.mjs"
python3 -B "$ev/check-gates.py"
python3 -B "$ev/browser.py"
python3 -B "$ev/compare.py"
