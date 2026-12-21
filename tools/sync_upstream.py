#!/usr/bin/env python3
"""Rebuild the allowlisted Forge vendor tree from pinned local Git blobs.

Usage: python tools/sync_upstream.py --check [--source PATH]
       python tools/sync_upstream.py --write [--source PATH]
Default source: ~/forge-media. Never fetches, checks out, or executes upstream.
For an update review the upstream diff, refresh patches and import allowlist,
then change the locked commit, run --write, --check and the vendor tests.
Uniform CRLF checkouts of canonical LF text do not count as vendor drift.
"""

import argparse
import ast
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def relative(text):
    p = PurePosixPath(text)
    if not re.fullmatch(r'[A-Za-z0-9_./-]+', text) or p.is_absolute() or any(
            token in ('', '.', '..') for token in text.split('/')):
        raise ValueError(f'not a portable relative path: {text!r}')
    return p


def inventory(root, *, cache=False):
    files = set()
    if root.is_symlink():
        raise ValueError(f'symlink tree: {root}')
    for path in root.rglob('*'):
        rel = path.relative_to(root).as_posix()
        if path.is_symlink():
            raise ValueError(f'symlink in {root.name}: {rel}')
        if path.is_dir():
            continue
        if cache and path.parent.name == '__pycache__' and path.suffix == '.pyc':
            continue
        if not path.is_file():
            raise ValueError(f'not a regular file: {path}')
        files.add(rel)
    return files


def git(cwd, *args, data=None):
    proc = subprocess.run(['git', '--no-replace-objects', *args], cwd=cwd, input=data,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    if proc.returncode:
        raise ValueError(f"git {args[0]}: {proc.stderr.decode(errors='replace').strip()}")
    return proc.stdout


def imports(source):
    return sorted({ast.unparse(node) for node in ast.walk(ast.parse(source))
                   if isinstance(node, (ast.Import, ast.ImportFrom))})


def canonical_lf(data):
    crlf = data.count(b'\r\n')
    if crlf and crlf == data.count(b'\n'):
        return data.replace(b'\r\n', b'\n')
    return data


def same_checkout(actual, expected):
    return actual == expected or b'\r' not in expected and canonical_lf(actual) == expected


def build(source, stage):
    lock = json.loads((ROOT / 'upstream.lock').read_text(encoding='utf-8'))
    commit = lock['commit']
    if lock['schema'] != 1 or not re.fullmatch(r'[0-9a-f]{40}', commit):
        raise ValueError('invalid lock schema or commit')
    if not re.fullmatch(r'https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+\.git', lock['url']):
        raise ValueError('invalid upstream URL')
    git(source, 'cat-file', '-e', commit + '^{commit}')
    expected = set()
    patches = set()
    available_patches = inventory(ROOT / 'patches')
    for entry in lock['files']:
        src, dst = relative(entry['source']), relative(entry['destination'])
        if dst.as_posix() in expected:
            raise ValueError(f'duplicate destination {dst}')
        expected.add(dst.as_posix())
        p = stage / dst
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(git(source, 'cat-file', 'blob', f'{commit}:{src}'))
        if name := entry.get('patch'):
            patch = relative(name)
            if patch.suffix != '.patch' or name in patches or name not in available_patches:
                raise ValueError(f'invalid or duplicate patch {patch}')
            patches.add(name)
            # Accept a single plain unified diff for this entry only. Reject
            # rename/add/remove/mode metadata and all other destination paths.
            payload = canonical_lf((ROOT / 'patches' / patch).read_bytes())
            lines = payload.split(b'\n')
            headers = [line for line in lines if line.startswith((b'--- ', b'+++ '))]
            if headers != [f'--- a/{dst}'.encode(), f'+++ b/{dst}'.encode()] or lines[:2] != headers:
                raise ValueError(f'patch target mismatch: {patch}')
            git(stage, 'apply', '--whitespace=nowarn', '-', data=payload)
    if available_patches != patches:
        raise ValueError('patches/ does not match the reviewed patch allowlist')
    if inventory(stage) != expected:
        raise ValueError('patched tree does not match the allowlist')
    for entry in lock['files']:
        name = entry['destination']
        if name.endswith('.py') and imports((stage / name).read_bytes()) != entry['imports']:
            raise ValueError(f'unreviewed import change: {name}')
    return expected


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check', action='store_true')
    mode.add_argument('--write', action='store_true')
    parser.add_argument('--source', type=Path, default=Path.home() / 'forge-media')
    args = parser.parse_args(argv)
    vendor = ROOT / 'vendor'
    try:
        with tempfile.TemporaryDirectory(prefix='forge-sync-') as tmp:
            stage = Path(tmp)
            expected = build(args.source.resolve(), stage)
            actual = inventory(vendor, cache=True)
            extra = actual - expected
            if extra:
                raise ValueError(f'unallowlisted vendor files (review/remove manually): {sorted(extra)}')
            changed = sorted(name for name in expected if name not in actual or not
                             same_checkout((vendor / name).read_bytes(), (stage / name).read_bytes()))
            if args.check and changed:
                raise ValueError(f'vendor drift/missing files: {changed}')
            if args.write:
                for name in changed:
                    p = vendor / name
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_bytes((stage / name).read_bytes())
            print(f'Vendor {"synced" if args.write else "verified"}: {len(expected)} allowlisted files')
            return 0
    except (OSError, ValueError, SyntaxError, KeyError, TypeError) as exc:
        print(f'sync_upstream: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
