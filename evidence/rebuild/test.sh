#!/bin/sh
# From repository root, with Rust 1.85.1, wasm32-unknown-unknown and cached xmlparser 0.13.6.
set -eu
here=$(dirname "$0")
out=target/rebuild-verification
export CARGO_TARGET_DIR="$PWD/$out"
manifest=src/rebuild/Cargo.toml
cargo fmt --manifest-path "$manifest" --check
cargo test --offline --locked --manifest-path "$manifest" --all-targets
cargo clippy --offline --locked --manifest-path "$manifest" --all-targets -- -D warnings
cargo build --offline --locked --manifest-path "$manifest" --target wasm32-unknown-unknown --lib --release
cargo build --offline --locked --manifest-path "$manifest" --example probe
python3 -B "$here/verify_xml.py" "$out/debug/examples/probe" >"$out/results.json"
python3 -B - "$out/results.json" <<'PY'
import json, sys
r = json.load(open(sys.argv[1]))
print({k: r[k] for k in ('groups','parts','supplemental','failures')})
PY
