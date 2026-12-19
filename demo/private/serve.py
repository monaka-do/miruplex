"""Serve the frozen bundle on loopback or behind an authenticated Cloud portal."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from zipfile import ZipFile
import sys

parser = argparse.ArgumentParser()
parser.add_argument('--cloud-host', help='Exact authenticated HTTP portal hostname')
args = parser.parse_args()
with ZipFile(sys.argv[0]) as bundle:
    assets = {'/'+name: bundle.read(name) for name in bundle.namelist()
              if name not in ('__main__.py', '_headers')}
    headers = dict(line.strip().split(': ', 1) for line in
                   bundle.read('_headers').decode().split('/miruplex.wasm')[0].splitlines()
                   if line.startswith('  '))
headers['Cache-Control'] = 'private, no-store'
headers['X-Robots-Tag'] = 'noindex, nofollow'
mime = {'.wasm': 'application/wasm', '.html': 'text/html; charset=utf-8',
        '.js': 'text/javascript', '.css': 'text/css', '.woff2': 'font/woff2',
        '.png': 'image/png', '.txt': 'text/plain'}
hosts = {'127.0.0.1:3000', 'localhost:3000'}
if args.cloud_host:
    hosts.add(args.cloud_host)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        path = self.path.partition('?')[0]
        if path in ('/', '/word/'):
            path += 'index.html'
        if self.headers.get('Host') not in hosts or path not in assets:
            self.send_error(404)
            return
        data = assets[path]
        self.send_response(200)
        for key, value in headers.items():
            self.send_header(key, value)
        self.send_header('Content-Type', mime.get(Path(path).suffix, 'application/octet-stream'))
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        if self.command == 'GET':
            self.wfile.write(data)

    do_HEAD = do_GET


address = '0.0.0.0' if args.cloud_host else '127.0.0.1'
with ThreadingHTTPServer((address, 3000), Handler) as server:
    print('Miruplex private demo on port 3000', flush=True)
    server.serve_forever()
