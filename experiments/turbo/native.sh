#!/usr/bin/env bash
# Linux with libjpeg-turbo-dev and Node headers, after compiling Miruplex.
set -euo pipefail
mkdir -p target/turbo
gcc -O3 -Wall -Wextra -Werror -shared -fPIC -I"${NODE_INCLUDE:-/usr/include/node}" \
  experiments/turbo/{node,decoder}.c -l:libjpeg.so.62 -o target/turbo/decoder.node
python - <<'PY'
from PIL import Image
image=Image.new("RGB",(640,360),(127,127,127))
for name in ("solid","progressive"):
    image.save(f"target/turbo/{name}.jpg",progressive=name=="progressive")
PY
node --test experiments/turbo/check.mjs
