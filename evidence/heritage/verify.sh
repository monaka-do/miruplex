#!/bin/sh
# From repository root. Compiler caches and required local schemas are external.
set -eu
unset PYTHONOPTIMIZE
proof=evidence/heritage
prior=evidence/rebuild-next
out=target/rebuild-vertical
manifest=src/rebuild/Cargo.toml
mkdir -p "$out" target/heritage
python3 -B "$proof/gates.py"
cargo fmt --manifest-path "$manifest" --check
cargo test --manifest-path "$manifest" --target-dir "$out" --locked --offline --all-targets
cargo clippy --manifest-path "$manifest" --target-dir "$out" --locked --offline --all-targets -- -D warnings
cargo build --manifest-path "$manifest" --target-dir "$out" --locked --offline --lib --example inspect --example probe
python3 -B tools/rebuild/verify.py
python3 -B "$prior/package_checks.py"
for probe in structure_types mce-check; do
  rustc --edition=2021 -L dependency="$out/debug/deps" --extern rebuild_xml="$out/debug/librebuild_xml.rlib" \
    "$prior/$probe.rs" -o "$out/$probe"
  "$out/$probe"
done
if [ "$#" -gt 0 ]; then
  python3 -B tools/rebuild/schema.py "$1" > "$out/schema.rs"
  cmp src/rebuild/src/schema.rs "$out/schema.rs"
  python3 -B "$prior/structure_checks.py" "$out/debug/examples/inspect" "$1"
  python3 -B "$proof/foundation.py" "$1"
else
  echo "XSD originals omitted. Skipping schema reproduction and independent XSD comparisons."
fi
python3 -B "$proof/previous.py"
python3 -B "$proof/semantics.py"
python3 -B "$proof/outputs.py" "$@"
python3 -B "$prior/layout_checks.py"
sh tools/rebuild/build.sh
python3 -B "$prior/wasm_review.py"
node "$prior/viewer_review.mjs"
python3 -B "$prior/browser.py"
python3 -B "$prior/compare.py"
python3 -B "$proof/display.py"
