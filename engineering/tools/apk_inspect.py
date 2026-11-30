#!/usr/bin/env python3
"""Read-only inventory of an authorized Godot Android export."""
import argparse
import hashlib
import json
import re
import stat
import zipfile
from collections import Counter
from pathlib import Path, PurePosixPath

MAX_ENTRY = 512 * 1024**2
MAX_TOTAL = 2 * 1024**3
MAX_ENTRIES = 200_000
SCRIPT_EXTENSIONS = {'.gd', '.gdc', '.gde', '.cs'}
RES_EXTENSIONS = {'.tscn', '.scn', '.tres', '.res', '.ctex', '.mesh', '.glb', '.gltf', '.gdshader', '.pck'}

def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1024**2), b''):
            h.update(chunk)
    return h.hexdigest()

def safe_parts(name):
    if not name or '\\' in name or name.startswith('/') or ':' in name or '\x00' in name:
        raise ValueError(f'unsafe ZIP path: {name!r}')
    parts = name.rstrip('/').split('/')
    if any(p in ('', '.', '..') or p.endswith((' ', '.')) or re.search(r'[<>"|?*\x00-\x1f]', p)
           or re.fullmatch(r'(?i:con|prn|aux|nul|com[1-9]|lpt[1-9])', p.split('.')[0]) for p in parts):
        raise ValueError(f'unsafe ZIP path: {name!r}')
    return parts

def scan(archive):
    infos = archive.infolist()
    if len(infos) > MAX_ENTRIES:
        raise ValueError('too many ZIP entries')
    seen = {}
    directories = set()
    total = 0
    for info in infos:
        parts = safe_parts(info.filename)
        key = '/'.join(parts).casefold()
        if key in seen:
            raise ValueError(f'duplicate or case-colliding ZIP entry: {info.filename}')
        seen[key] = info.is_dir()
        for i in range(1, len(parts)):
            directories.add('/'.join(parts[:i]).casefold())
        mode = (info.external_attr >> 16) & 0xFFFF
        if stat.S_IFMT(mode) not in (0, stat.S_IFREG, stat.S_IFDIR):
            raise ValueError(f'special ZIP entry: {info.filename}')
        if info.flag_bits & 1:
            raise ValueError('encrypted ZIP member; not supported')
        total += info.file_size
        if info.file_size > MAX_ENTRY or total > MAX_TOTAL:
            raise ValueError('uncompressed ZIP size limit exceeded')
    if any(key in directories and not is_dir for key, is_dir in seen.items()):
        raise ValueError('ZIP file/directory collision')
    return infos

def inspect_apk(path):
    path = Path(path)
    with zipfile.ZipFile(path) as archive:
        infos = scan(archive)
        assets = [i for i in infos if not i.is_dir() and i.filename.startswith('assets/')]
        suffix = lambda i: PurePosixPath(i.filename).suffix.lower()
        scripts = [i.filename for i in assets if suffix(i) in SCRIPT_EXTENSIONS]
        packs = [i.filename for i in assets if suffix(i) in ('.pck', '.zip')]
        resources = [i for i in assets if suffix(i) in RES_EXTENSIONS]
        godot_libs = [i.filename for i in infos if i.filename.startswith('lib/') and 'godot' in i.filename.lower()]
        return {'file': path.name, 'bytes': path.stat().st_size, 'sha256': sha256(path),
                'android_manifest': any(i.filename == 'AndroidManifest.xml' for i in infos),
                'godot_libraries': godot_libs, 'asset_count': len(assets),
                'assets_uncompressed_bytes': sum(i.file_size for i in assets),
                'extensions': dict(sorted(Counter(suffix(i) or '(none)' for i in assets).items())),
                'scripts': scripts, 'packs': packs, 'resource_count': len(resources),
                'largest_assets': [{'path':i.filename,'bytes':i.file_size} for i in sorted(assets,key=lambda x:x.file_size,reverse=True)[:20]],
                'source_restoration_complete': False}

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('apk', type=Path)
    p.add_argument('--expected-sha256')
    args = p.parse_args()
    report = inspect_apk(args.apk)
    if args.expected_sha256 and report['sha256'] != args.expected_sha256.lower():
        p.error('APK SHA-256 mismatch')
    print(json.dumps(report, ensure_ascii=False, indent=2))

if __name__ == '__main__':
    main()
