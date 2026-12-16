#!/usr/bin/env bash
set -euo pipefail
# Run from repo root after npm run build. Do not ship this synthetic-only codec.
src=target/turbo/source
build=target/turbo/cmake
# The distro Emscripten CheckTypeSize module can emit an empty SIZE_T
# on cross builds. Verify the actual target ABI before seeding its cache.
cat >target/turbo/abi.c <<'C'
#include <stddef.h>
_Static_assert(sizeof(size_t)==4 && sizeof(unsigned long)==4, "expected wasm32");
int main(void) {return 0;}
C
emcc -std=c11 -fsyntax-only target/turbo/abi.c
emcmake cmake -S "$src" -B "$build" -G 'Unix Makefiles' \
  -DHAVE_SIZE_T:BOOL=TRUE -DSIZE_T:STRING=4 -DHAVE_UNSIGNED_LONG:BOOL=TRUE -DUNSIGNED_LONG:STRING=4 \
  -DCMAKE_BUILD_TYPE=Release -DENABLE_SHARED=OFF -DENABLE_STATIC=ON \
  -DWITH_SIMD=OFF -DWITH_TURBOJPEG=OFF -DWITH_JAVA=OFF
grep -Eq '^#define +SIZEOF_SIZE_T +4([[:space:]]|$)' "$build/jconfigint.h"
cmake --build "$build" --target jpeg-static -j2
# Older distro packages call this setting TOTAL_STACK.
stack=STACK_SIZE
if ! emcc -sSTACK_SIZE=262144 target/turbo/abi.c -o "$build/test.js" 2>/dev/null; then
  stack=TOTAL_STACK
fi
emcc "-s$stack=262144" -O3 -I"$build" -I"$src" experiments/turbo/decoder.c "$build/libjpeg.a" \
  --no-entry -sMODULARIZE=1 -sEXPORT_ES6=1 -sENVIRONMENT=web -sDYNAMIC_EXECUTION=0 \
  -sINITIAL_MEMORY=8388608 -sALLOW_MEMORY_GROWTH=0 -sABORTING_MALLOC=0 \
  -sEXPORTED_FUNCTIONS='["_mp_decode","_malloc","_free"]' -o target/turbo/codec.mjs
