"""Read and rebuild SOTC PSARC resources using their resource paths.

Use https://github.com/cobra838/rpsarc to pack and unpack PSARC files. This script can combine identical resource copies into a single file and restore the original archive names."""
from __future__ import annotations

import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tempfile


MANIFEST = '__manifest.json'


def member(root, name):
    parts = PurePosixPath(name).parts
    if not parts or PurePosixPath(name).is_absolute():
        raise ValueError(f'Invalid resource path: {name}')
    if any(p in ('.', '..') or ':' in p or '\\' in p for p in parts):
        raise ValueError(f'Invalid resource path: {name}')
    return root.joinpath(*parts)


def resource_path(name):
    parts = PurePosixPath(name).parts
    if len(parts) > 1 and re.fullmatch(r'[0-9]{8}', parts[0]):
        return '/'.join(parts[1:])
    return '/'.join(parts)


def read_manifest(root):
    document = json.loads((root / MANIFEST).read_text(encoding='utf-8'))
    if document.get('profile', 'ps3') != 'ps3':
        raise ValueError('Expected a PS3 PSARC manifest')
    files = document.get('files')
    if not isinstance(files, list):
        raise ValueError('Missing PSARC file list')
    names = set()
    for entry in files:
        member(root, entry['path'])
        name = entry.get('name', entry['path'])
        if name in names:
            raise ValueError(f'Duplicate archive name: {name}')
        names.add(name)
    return document


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def analyze(source, document, jobs):
    paths = list(dict.fromkeys(entry['path'] for entry in document['files']))
    def inspect(name):
        path = member(source, name)
        return name, (path.stat().st_size, digest(path))
    hashes = {}
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        for i, (name, value) in enumerate(pool.map(inspect, paths), 1):
            hashes[name] = value
            if i % 10000 == 0:
                print(f'Checked {i}/{len(paths)} source files', flush=True)
    return hashes


def unpack_folder(source, output, jobs):
    if not source.is_dir():
        raise ValueError('Source must be a PSARC extraction containing __manifest.json')
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        raise FileExistsError(f'Output must be a new or empty folder: {output}')
    document = read_manifest(source)
    hashes = analyze(source, document, jobs)
    groups = defaultdict(list)
    for entry in document['files']:
        groups[resource_path(entry['path'])].append(entry)
    copies = {}
    mapping = {}
    conflicts = 0
    for logical, items in groups.items():
        versions = defaultdict(list)
        for item in items:
            versions[hashes[item['path']]].append(item)
        conflicts += len(versions) > 1
        for values in versions.values():
            original = values[0]['path']
            target = logical if len(versions) == 1 else original
            member(output, target)
            key = target.casefold()
            if key in copies and copies[key][0] != target:
                raise ValueError(f'Case collision: {target}')
            if key in copies and hashes[copies[key][1]] != hashes[original]:
                raise ValueError(f'Resource collision: {target}')
            copies[key] = (target, original)
            for item in values:
                mapping[item['path']] = target
    required = sum(hashes[original][0] for _, original in copies.values())
    parent = output.parent
    while not parent.exists():
        parent = parent.parent
    if shutil.disk_usage(parent).free < required:
        raise ValueError(f'Not enough free space for {required} bytes')
    output.mkdir(parents=True, exist_ok=True)
    for i, (target, original) in enumerate(copies.values(), 1):
        path = member(output, target)
        path.parent.mkdir(parents=True, exist_ok=True)
        with member(source, original).open('rb') as src, path.open('xb') as dst:
            shutil.copyfileobj(src, dst, 1024 * 1024)
        if i % 2000 == 0:
            print(f'Wrote {i}/{len(copies)} resources', flush=True)
    rebuilt = dict(document)
    rebuilt['files'] = []
    for entry in document['files']:
        item = dict(entry)
        item['name'] = entry.get('name', entry['path'])
        item['path'] = mapping[entry['path']]
        rebuilt['files'].append(item)
    (output / MANIFEST).write_text(json.dumps(rebuilt, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
    print(f'{len(document["files"])} archive entries -> {len(copies)} resource files. Distinct-content paths: {conflicts}')



def rpsarc_executable(executable):
    resolved = str(executable.resolve()) if executable else shutil.which('rpsarc')
    if not resolved:
        raise ValueError('Set --rpsarc or add rpsarc to PATH')
    if not Path(resolved).is_file():
        raise FileNotFoundError(resolved)
    return resolved


def unpack(source, output, jobs, executable=None, temp_dir=None):
    if source.is_dir():
        return unpack_folder(source, output, jobs)
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        raise FileExistsError(f'Output must be a new or empty folder: {output}')
    with source.open('rb') as stream:
        if stream.read(4) != b'PSAR':
            raise ValueError('Expected a PSARC archive or extracted folder')
    executable = rpsarc_executable(executable)
    parent = Path(temp_dir or tempfile.gettempdir()).resolve()
    if not parent.is_dir():
        raise ValueError(f'Temporary directory does not exist: {parent}')
    with tempfile.TemporaryDirectory(prefix='sotc_psarc_', dir=parent) as temporary:
        root = Path(temporary).resolve()
        if not root.is_relative_to(parent) or root == parent:
            raise ValueError('Invalid temporary extraction path')
        raw = root / 'extracted'
        subprocess.run([executable, 'x', str(source.resolve()), str(raw)], check=True)
        unpack_folder(raw, output, jobs)


def verify(folder, source, jobs):
    document = read_manifest(folder)
    original = read_manifest(source)
    if len(document['files']) != len(original['files']):
        raise ValueError('Archive entry count changed')
    hashes = analyze(folder, document, jobs)
    def check(pair):
        item, expected = pair
        actual_meta = {k: v for k, v in item.items() if k != 'path'}
        expected_meta = {k: v for k, v in expected.items() if k != 'path'}
        expected_meta['name'] = expected.get('name', expected['path'])
        if actual_meta != expected_meta:
            raise ValueError(f'Archive metadata changed: {expected["path"]}')
        path = member(source, expected['path'])
        if (path.stat().st_size, digest(path)) != hashes[item['path']]:
            raise ValueError(f'Resource differs: {expected["path"]}')
        return expected['path']
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        for i, _ in enumerate(pool.map(check, zip(document['files'], original['files'])), 1):
            if i % 10000 == 0:
                print(f'Verified {i}/{len(document["files"])} archive entries', flush=True)
    print('All archive names, settings and resource bytes match the source extraction.')


def pack(folder, output, executable):
    document = read_manifest(folder)
    for name in dict.fromkeys(item['path'] for item in document['files']):
        if not member(folder, name).is_file():
            raise FileNotFoundError(member(folder, name))
    if output.exists():
        raise FileExistsError(output)
    executable = rpsarc_executable(executable)
    output.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([executable, 'c', str((folder / MANIFEST).resolve()), str(output.resolve())], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    command = commands.add_parser('unpack', help='extract a PSARC or read an extraction and combine identical segment copies')
    command.add_argument('source', type=Path)
    command.add_argument('output', type=Path)
    command.add_argument('--jobs', type=int, default=4)
    command.add_argument('--rpsarc', type=Path)
    command.add_argument('--temp-dir', type=Path, help='parent directory for temporary rpsarc extraction')
    command = commands.add_parser('pack', help='build a PSARC with its original archive names')
    command.add_argument('folder', type=Path)
    command.add_argument('output', type=Path)
    command.add_argument('--rpsarc', type=Path)
    command = commands.add_parser('verify', help='compare resource bytes and restored names with a source extraction')
    command.add_argument('folder', type=Path)
    command.add_argument('source', type=Path)
    command.add_argument('--jobs', type=int, default=4)
    command = commands.add_parser('list', help='show resource paths and their archive names')
    command.add_argument('folder', type=Path)
    args = parser.parse_args()
    try:
        if getattr(args, 'jobs', 1) < 1:
            raise ValueError('--jobs must be positive')
        if args.command == 'unpack':
            unpack(args.source, args.output, args.jobs, args.rpsarc, args.temp_dir)
        elif args.command == 'verify':
            verify(args.folder, args.source, args.jobs)
        elif args.command == 'pack':
            pack(args.folder, args.output, args.rpsarc)
        else:
            document = read_manifest(args.folder)
            for item in document['files']:
                print(f'{item["path"]} <- {item.get("name", item["path"])}')
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        parser.exit(1, f'Error: {error}\n')


if __name__ == '__main__':
    main()
