"""W7: local-only delivery controls, not a production authentication service."""
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from secrets import compare_digest, token_hex
from threading import Thread

from playwright.sync_api import expect, sync_playwright

from check import SITE, sample

MIME = {"index.html": "text/html", "word.css": "text/css", "word.js": "text/javascript",
        "worker.js": "text/javascript", "word.wasm": "application/wasm"}
CSP = ("default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self'; "
       "connect-src 'self'; style-src 'self'; base-uri 'none'; form-action 'none'; "
       "frame-ancestors 'none'")


def version(bundle):
    return sha256(b"".join(sha256(bundle[name]).digest() for name in sorted(MIME))).hexdigest()


def main():
    assert {p.name for p in SITE.iterdir()} == set(MIME)
    assert all(not (SITE/name).is_symlink() for name in MIME)
    original = {name: (SITE/name).read_bytes() for name in MIME}
    revision = version(original)
    prefix = f"/{revision}/"
    paths = {prefix+name: name for name in MIME}
    token = token_hex(32)
    active = original
    seen = set()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            bundle = active
            name = paths.get(self.path)
            if self.headers.get("Host") != host or not name:
                status = 404
            elif not compare_digest(self.headers.get("Cookie", "").encode(), f"local={token}".encode()):
                status = 403
            elif bundle is None or version(bundle) != revision:
                status = 503
            else:
                seen.add(name)
                status = 200
            body = bundle[name] if status == 200 else b"Unavailable"
            self.send_response(status)
            self.send_header("Content-Type", MIME[name] if status == 200 else "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "private, no-store")
            self.send_header("Content-Security-Policy", CSP)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.end_headers()
            self.wfile.write(body)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server, sync_playwright() as pw:
        host = f"127.0.0.1:{server.server_port}"
        origin = f"http://{host}"
        url = origin+prefix
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
            context = browser.new_context(service_workers="block")
            context.route("**/*", lambda route: route.continue_()
                          if route.request.url.startswith(origin+"/") else route.abort())
            request = context.request
            for name in MIME:
                assert request.get(url+name).status == 403
            context.add_cookies([dict(name="local", value=token, url=origin+"/",
                                      httpOnly=True, sameSite="Strict")])
            assert request.get(origin+"/previous/word.js").status == 404
            assert request.get(url+"sample.docx").status == 404
            for name, mime in MIME.items():
                reply = request.get(url+name)
                assert reply.status == 200 and reply.body() == original[name]
                assert reply.headers["content-type"] == mime
                assert reply.headers["x-content-type-options"] == "nosniff"
                assert reply.headers["cache-control"] == "private, no-store"
                assert reply.headers["content-security-policy"] == CSP
                assert reply.headers["x-frame-options"] == "DENY"
            page = context.new_page()

            def open_sample():
                seen.clear()
                assert page.goto(url+"index.html").status == 200
                page.locator("input").set_input_files(dict(
                    name="sample.docx", mimeType="application/octet-stream", buffer=sample()))
                expect(page.locator("article h1")).to_have_text("海辺の図書室　春の活動報告")
                assert seen == set(MIME)

            open_sample()
            active = original | {"worker.js": original["worker.js"] + b"\n"}
            for name in MIME:
                assert request.get(url+name).status == 503
            active = None
            assert page.goto(url+"index.html").status == 503
            assert request.get(url+"word.wasm").status == 503
            active = original
            open_sample()
            browser.close()
            print("PASS W7 loopback / headers / denied / mixed generation / stop / restore", revision)
        finally:
            server.shutdown()


if __name__ == "__main__":
    main()
