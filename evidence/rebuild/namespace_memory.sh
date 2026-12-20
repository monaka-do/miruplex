#!/bin/sh
set -eu
here=$(dirname "$0")
target=target/rebuild-measure
cargo build --offline --locked --release --manifest-path src/rebuild/Cargo.toml --target-dir "$target"
rustc --edition 2021 -O "$here/namespace_memory.rs" -o "$target/memory" \
    --extern rebuild_xml="$target/release/librebuild_xml.rlib" -L "dependency=$target/release/deps"
echo 'uri_bytes,children,before_kib,after_kib,delta_kib'
for size in 4096 8192; do
    for count in 2048 4096; do
        for run in 1 2 3 4 5; do
            "$target/memory" "$size" "$count"
        done
    done
done
