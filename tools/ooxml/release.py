"""Build the internal preview only. Nothing here publishes or modifies dist/."""
import argparse
from base64 import b64encode
import hashlib
import sys
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "target/ooxml-release"
SITE = OUT / "site"
TARGET = "wasm32-unknown-unknown"
ASSETS = ("index.html", "view.css", "app.js", "worker.js")
CSP = ("default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self'; "
       "style-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
HEADERS = f"""/*
  Content-Security-Policy: {CSP}
  Cache-Control: no-store
  X-Content-Type-Options: nosniff
  Referrer-Policy: no-referrer
  Cross-Origin-Resource-Policy: same-origin
  X-Frame-Options: DENY
  Permissions-Policy: camera=(), microphone=(), geolocation=()
"""
NAMES = (*ASSETS, "engine.wasm", "_headers")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def bind_assets(stage, pause_word):
    # Digest the original templates, headers and compiled module before substituting
    # hashes. No circular dependency between the app and worker is necessary.
    def sri(name):
        return "sha256-" + b64encode(hashlib.sha256((stage / name).read_bytes()).digest()).decode()

    def bind(name, token, value):
        path = stage / name
        raw = path.read_bytes()
        if raw.count(token.encode()) != 1:
            raise ValueError(f"invalid generation template {name}")
        path.write_bytes(raw.replace(token.encode(), value.encode()))

    for name in ("app.js", "worker.js"):
        bind(name, "__WORD_MODE__", "paused" if pause_word else "active")
    generation = sha("".join(sha((stage / n).read_bytes()) for n in NAMES).encode())
    for name in ("app.js", "worker.js"):
        bind(name, "__GENERATION__", generation)
    bind("worker.js", "__WASM_SRI__", sri("engine.wasm"))
    bind("index.html", "__APP_SRI__", sri("app.js"))
    bind("index.html", "__STYLE_SRI__", sri("view.css"))


def verify(site):
    if site.resolve() != site or set(p.name for p in site.iterdir()) != set(NAMES):
        raise ValueError("unexpected files in preview site")
    for name in NAMES:
        file = site / name
        if not file.is_file() or file.is_symlink() or not file.stat().st_size:
            raise ValueError(f"invalid preview asset {name}")
    if (site / "_headers").read_text() != HEADERS:
        raise ValueError("preview policy mismatch")
    subprocess.run(["node", "-e", """
      const fs = require("node:fs");
      const moduleWasm = new WebAssembly.Module(fs.readFileSync("engine.wasm"));
      if (WebAssembly.Module.imports(moduleWasm).length) throw Error("unexpected host import");
      const {exports:w} = new WebAssembly.Instance(moduleWasm);
      for (const name of ["oo_input","oo_read","oo_result"])
        if (typeof w[name] !== "function") throw Error(name);
      if (w.oo_input(0) || w.oo_input(16*1024*1024+33)) throw Error("input bound");
      const pages = w.memory.buffer.byteLength / 65536;
      if (pages > 4096) throw Error("initial memory too large");
      try { w.memory.grow(4097 - pages); throw Error("memory limit missing"); }
      catch (e) { if (!(e instanceof RangeError)) throw e; }
    """], cwd=site, check=True)
    return {name: sha((site / name).read_bytes()) for name in NAMES}


def build():
    if OUT.resolve() != OUT:
        raise ValueError("unexpected preview target")
    OUT.mkdir(exist_ok=True, parents=True)
    subprocess.run(["cargo", "rustc", "--locked", "--offline", "--release", "--lib",
                    "--features", "ooxml-prototype", "--target", TARGET,
                    "--target-dir", str(OUT / "build"), "--",
                    "-C", "link-arg=--max-memory=268435456"], cwd=ROOT, check=True)
    # Prepare a separately validated fallback. The public PPTX build is untouched.
    for directory, pause_word in [(OUT, False), (OUT / "word-paused", True)]:
        package(directory, pause_word)


def package(directory, pause_word):
    if directory.resolve() != directory:
        raise ValueError("unexpected package destination")
    directory.mkdir(exist_ok=True)
    site = directory / "site"
    with TemporaryDirectory(dir=directory) as temp:
        stage = Path(temp)
        for name in ASSETS:
            source = ROOT / "web/ooxml" / name
            if source.resolve() != source:
                raise ValueError("unexpected asset path")
            (stage / name).write_bytes(source.read_bytes())
        (stage / "engine.wasm").write_bytes((OUT / "build" / TARGET / "release/miruplex.wasm").read_bytes())
        (stage / "_headers").write_text(HEADERS, encoding="utf-8")
        bind_assets(stage, pause_word)
        hashes = verify(stage)
        if site.is_symlink():
            raise ValueError("unexpected site path")
        site.mkdir(exist_ok=True)
        if any(p.name not in NAMES for p in site.iterdir()):
            raise ValueError("unexpected existing preview asset")
        for name in NAMES:
            (stage / name).replace(site / name)
        if verify(site) != hashes:
            raise ValueError("staged assets changed")
        archive = stage / "preview.zip"
        with ZipFile(archive, "w") as z:
            for name in NAMES:
                z.writestr(ZipInfo(name), (site / name).read_bytes(), compress_type=ZIP_DEFLATED)
        with ZipFile(archive) as z:
            if z.namelist() != list(NAMES) or any(sha(z.read(n)) != hashes[n] for n in NAMES):
                raise ValueError("archive mismatch")
        hashes["preview.zip"] = sha(archive.read_bytes())
        archive.replace(directory / "preview.zip")
        (stage / "manifest.json").write_text(json.dumps(hashes, indent=2) + "\n")
        (stage / "manifest.json").replace(directory / "manifest.json")
    print("Word paused" if pause_word else "Internal preview", hashes["preview.zip"])


def blockers(rows):
    return [r["id"] for r in rows if r["release_blocker"] or (
        r.get("target_version") == "engine-release-prototype"
        and r["priority"] == "P0" and r["status"] != "resolved")]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-release", action="store_true", help="Check the combined preview ledger only")
    if parser.parse_args().check_release:
        sys.path.insert(0, str(ROOT / "tools"))
        from cases import load_cases
        pending = blockers(load_cases())
        print(json.dumps({"blockers": pending, "approval": "separate-review-required"}))
        sys.exit(int(bool(pending)))
    build()
