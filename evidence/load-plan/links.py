"""Offline checks for inline references used in docs/rebuild/release."""
import re
from urllib.parse import unquote, urlsplit


def headings(path):
    """GitHub-style IDs for the ATX headings used in the release plan."""
    seen = set()
    fence = None
    for line in path.read_text(encoding='utf-8').splitlines():
        if fence:
            if re.fullmatch(r' {0,3}' + fence[0] + '{' + str(len(fence)) + r',}\s*', line):
                fence = None
            continue
        marker = re.match(r' {0,3}(`{3,}|~{3,})', line)
        if marker:
            fence = marker[1]
            continue
        header = re.match(r' {0,3}#{1,6}\s+(.+)', line)
        if not header:
            continue
        title = re.sub(r'\s+#+\s*$', '', header[1]).strip().lower()
        base = re.sub(r'[^\w -]', '', title).replace(' ', '-')
        slug = base
        index = 0
        while slug in seen:
            index += 1
            slug = f'{base}-{index}'
        seen.add(slug)
    return seen


def valid_reference(root, source, ref):
    if not ref or re.search(r'[\s\x00-\x1f\x7f\\]|%(?![0-9a-fA-F]{2})', ref):
        return False
    url = urlsplit(ref)
    if url.scheme:
        if url.scheme not in ('http', 'https') or not url.hostname or url.username is not None:
            return False
        # Reading port also validates the number and range. Never request the URL.
        if url.port == 0 or url.netloc.endswith(':'):
            return False
        if ':' in url.hostname:  # bracketed IPv6, validated by urlsplit
            return True
        host = url.hostname.removesuffix('.').encode('idna').decode('ascii')
        return len(host) <= 253 and all(
            re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', part)
            for part in host.split('.'))

    name = unquote(url.path, errors='strict')
    if url.netloc or ref.startswith('/') or name.startswith('/') or url.query or '\x00' in name:
        return False
    target = (source.parent / name if name else source).resolve()
    if not target.is_relative_to(root):
        return False
    if name.endswith('/'):
        return target.is_dir() and '#' not in ref
    if not target.is_file():
        return False
    if '#' not in ref:
        return bool(name)
    anchor = unquote(url.fragment, errors='strict')
    lines = re.fullmatch(r'L([1-9][0-9]*)(?:-L([1-9][0-9]*))?', anchor)
    if lines:
        with target.open('rb') as stream:
            return int(lines[1]) <= int(lines[2] or lines[1]) <= sum(1 for _ in stream)
    return bool(anchor) and target.suffix == '.md' and anchor in headings(target)


def check_links(root, source):
    for ref in re.findall(r'\]\(([^)]*)\)', source.read_text(encoding='utf-8')):
        try:
            if valid_reference(root, source, ref):
                continue
        except (ValueError, OSError, RuntimeError) as exc:
            raise ValueError(f'{source.name}: {ref}') from exc
        raise ValueError(f'{source.name}: {ref}')
