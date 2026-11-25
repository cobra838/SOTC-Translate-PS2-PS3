"""List, unpack and rebuild the complete SOTC PS2 NICO.DAT archive."""
from __future__ import annotations
import argparse
import bisect
import hashlib
import json
from pathlib import Path, PurePosixPath
import struct
import shutil
from dataclasses import dataclass

BLOCK = 4 * 1024 * 1024
SECTOR = 2048


def member(root, name):
    parts = PurePosixPath(name).parts
    if not parts or PurePosixPath(name).is_absolute() or any(p in ('.', '..') or ':' in p or '\\' in p for p in parts):
        raise ValueError(f'Unsafe path: {name}')
    path = root.joinpath(*parts).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError(f'Path outside destination: {name}')
    return path


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


class Archive:
    def __init__(self, source):
        first = source
        if not first.is_file():
            raise ValueError(f'Input archive is not a file: {first}')
        siblings = {p.name.lower().rstrip('.'): p for p in first.parent.iterdir() if p.is_file()}
        self.paths = [first]
        missing = False
        for name in ('xab', 'xac', 'xad', 'xae'):
            if name not in siblings:
                missing = True
            elif missing:
                raise ValueError('Missing intermediate archive part')
            else:
                self.paths.append(siblings[name])
        self.sizes = [p.stat().st_size for p in self.paths]
        self.starts = [0]
        for size in self.sizes:
            self.starts.append(self.starts[-1] + size)
        self.size = self.starts[-1]
        self.handles = [p.open('rb') for p in self.paths]

    def close(self):
        for handle in self.handles:
            handle.close()

    def read(self, offset, size):
        if offset < 0 or size < 0 or offset + size > self.size:
            raise ValueError('Record exceeds available archive parts')
        result = bytearray()
        while size:
            i = bisect.bisect_right(self.starts, offset) - 1
            length = min(size, self.starts[i + 1] - offset)
            self.handles[i].seek(offset - self.starts[i])
            block = self.handles[i].read(length)
            if len(block) != length:
                raise EOFError('Short archive read')
            result.extend(block)
            size -= length
            offset += length
        return bytes(result)


class Header:
    def __init__(self, archive, languages):
        self.data = archive.read(0, min(1024 * 1024, archive.size))
        self.pos = 0
        self.rows = []
        self.record('boot.bin')
        self.record('root.seg')
        count = self.u()
        if count != 2:
            raise ValueError('Unsupported segment type table')
        for name in self.names(count):
            count = self.u()
            indices = [self.u('H') for _ in range(count)]
            normal, localized = self.u(), self.u()
            if normal + localized != count:
                raise ValueError('Invalid segment counts')
            for i in range(normal):
                self.record(f'{name}/files/{i:04}.seg')
            for i in range(localized):
                for language in range(languages):
                    self.record(f'{name}/localized/{i:03}/lang{language + 1:02}.seg')
            if any((v & 0x7fff) >= (localized if v & 0x8000 else normal) for v in indices):
                raise ValueError('Invalid segment index')
        count = self.u()
        if count > 100:
            raise ValueError('Invalid map count')
        for _ in range(count):
            name = self.take(self.u()).rstrip(b'\0').decode('ascii')
            counts = [self.u() for _ in range(3)]
            if any(c > 100000 for c in counts):
                raise ValueError('Invalid map sizes')
            for kind, count in zip((2, 1, 0), counts):
                for variant in range(2):
                    for i in range(count):
                        self.record(f'maps/{name}/{kind}/{variant}/{i:04}.bin')
            self.take(self.u() * 12)
        for category in ('adpcm', 'direct'):
            count = self.u()
            if count > 100000:
                raise ValueError('Invalid file count')
            for i in range(count):
                self.record(f'{category}/{i:04}.bin')
        count = self.u()
        if count > 1000:
            raise ValueError('Invalid special table')
        if count:
            for name in self.names(count):
                count, size = self.u(), self.u()
                if size != count * 16:
                    raise ValueError('Unsupported special table layout')
                for i in range(count):
                    self.take(8)
                    self.record(f'special/{name}/{i:04}.bin')
        for row in self.rows:
            if row['size'] and (row['offset'] < self.pos or row['offset'] + row['size'] > archive.size):
                raise ValueError('Invalid file extent')
        self.data = self.data[:self.pos]
        self.languages = languages

    def take(self, size):
        if size < 0 or self.pos + size > len(self.data):
            raise ValueError('Invalid header length')
        block = self.data[self.pos:self.pos + size]
        self.pos += size
        return block

    def u(self, fmt='I'):
        return struct.unpack('<' + fmt, self.take(struct.calcsize('<' + fmt)))[0]

    def names(self, count):
        values = self.take(self.u()).rstrip(b'\0').split(b'\0')
        if len(values) != count:
            raise ValueError('Invalid name table')
        return [v.decode('ascii') for v in values]

    def record(self, name):
        field = self.pos
        sector, size = self.u(), self.u()
        self.rows.append(dict(name=name, field=field, offset=sector * SECTOR, size=size))


def read_header(archive):
    candidates = []
    for languages in range(1, 9):
        try:
            candidates.append(Header(archive, languages))
        except (ValueError, UnicodeError, struct.error):
            pass
    if len(candidates) != 1:
        raise ValueError('Archive header is unsupported or ambiguous')
    return candidates[0]


def copy_range(archive, offset, size, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('xb') as target:
        while size:
            length = min(size, BLOCK)
            target.write(archive.read(offset, length))
            offset += length
            size -= length


def list_archive(source):
    archive = Archive(source)
    try:
        header = read_header(archive)
        for row in header.rows:
            print(f'{row["offset"]:012x} {row["size"]:12} {row["name"]}')
    finally:
        archive.close()


def unpack(source, folder):
    if folder.exists() and (not folder.is_dir() or any(folder.iterdir())):
        raise FileExistsError(f'Output must be a new or empty folder: {folder}')
    archive = Archive(source)
    try:
        header = read_header(archive)
        groups = {}
        for row in header.rows:
            if row['size']:
                groups.setdefault((row['offset'], row['size']), []).append(row)
        cursor = header.pos
        for (offset, size), rows in sorted(groups.items()):
            if offset < cursor:
                raise ValueError(f'Overlapping records at {offset:#x}')
            cursor = offset + size
        folder.mkdir(parents=True, exist_ok=True)
        (folder / 'layout/gaps').mkdir(parents=True)
        (folder / 'layout/header.bin').write_bytes(header.data)
        chunks = [dict(path='layout/header.bin', offset=0, size=header.pos)]
        cursor = header.pos
        for i, ((offset, size), rows) in enumerate(sorted(groups.items())):
            if offset > cursor:
                path = f'layout/gaps/{i:05}.bin'
                copy_range(archive, cursor, offset - cursor, folder / path)
                chunks.append(dict(path=path, offset=cursor, size=offset - cursor))
            path = 'files/' + rows[0]['name']
            copy_range(archive, offset, size, member(folder, path))
            chunks.append(dict(path=path, offset=offset, size=size, fields=[r['field'] for r in rows]))
            cursor = offset + size
            if i % 100 == 0:
                print(f'{i + 1}/{len(groups)} files', flush=True)
        if cursor < archive.size:
            path = 'layout/tail.bin'
            copy_range(archive, cursor, archive.size - cursor, folder / path)
            chunks.append(dict(path=path, offset=cursor, size=archive.size - cursor))
        parts = [dict(name=p.name, size=s) for p, s in zip(archive.paths, archive.sizes)]
        save(folder / 'manifest.json', dict(format='sotc-nico-v2', parts=parts, records=header.rows, chunks=chunks))
        print(f'Unpacked ALL {len(header.rows)} records, {len(groups)} unique nonempty files, {archive.size} bytes')
    finally:
        archive.close()


@dataclass(frozen=True)
class Entry:
    index: int
    name: str
    offset: int
    size: int
    fields: tuple[int, ...]


class HeaderSource:
    def __init__(self, data, size):
        self.data = data
        self.size = size

    def read(self, offset, size):
        return self.data[offset:offset + size]


def prepare_pack(folder):
    manifest = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))
    if manifest.get('format') != 'sotc-nico-v2':
        raise ValueError('Unsupported manifest')
    parts = manifest['parts']
    if not parts or any(not isinstance(p['size'], int) or p['size'] < 0 for p in parts):
        raise ValueError('Invalid archive parts')
    if len({p['name'].casefold() for p in parts}) != len(parts):
        raise ValueError('Duplicate archive part names')
    for part in parts:
        member(folder, part['name'])
        if Path(part['name']).name != part['name']:
            raise ValueError('Invalid archive part name')
    old_size = sum(p['size'] for p in parts)
    header = (folder / 'layout/header.bin').read_bytes()
    parsed = read_header(HeaderSource(header, old_size))
    if manifest['records'] != parsed.rows or parsed.data != header:
        raise ValueError('Manifest does not match NICO.DAT header')
    chunks = manifest['chunks']
    if not chunks or chunks[0] != dict(path='layout/header.bin', offset=0, size=len(header)):
        raise ValueError('Invalid header chunk')
    groups = {}
    for row in parsed.rows:
        if row['size']:
            groups.setdefault((row['offset'], row['size']), []).append(row)
    rows = []
    gaps = []
    prefix = bytearray(header)
    cursor = len(header)
    for chunk in chunks[1:]:
        if chunk['offset'] != cursor or chunk['size'] < 0:
            raise ValueError('Invalid archive layout')
        path = member(folder, chunk['path'])
        if 'fields' in chunk:
            key = (cursor, chunk['size'])
            references = groups.pop(key, None)
            if references is None or chunk['fields'] != [r['field'] for r in references]:
                raise ValueError('Manifest fields do not match header')
            if chunk['path'] != 'files/' + references[0]['name']:
                raise ValueError('Manifest filename does not match header')
            rows.append(Entry(len(rows), references[0]['name'], cursor, chunk['size'], tuple(chunk['fields'])))
            gaps.append(None)
        else:
            if not path.is_relative_to((folder / 'layout').resolve()) or path.stat().st_size != chunk['size']:
                raise ValueError('Invalid layout gap')
            if rows:
                if gaps[-1] is not None:
                    raise ValueError('Duplicate layout gap')
                gaps[-1] = path
            else:
                prefix.extend(path.read_bytes())
        cursor += chunk['size']
    if cursor != old_size or groups or not rows:
        raise ValueError('Incomplete archive layout')
    for index, row in enumerate(rows):
        next_offset = rows[index + 1].offset if index + 1 < len(rows) else old_size
        size = 0 if gaps[index] is None else gaps[index].stat().st_size
        if size != next_offset - row.offset - row.size:
            raise ValueError(f'Layout gap size mismatch at {index}')
    expected = {member(folder / 'files', row.name) for row in rows}
    actual = {p.resolve() for p in (folder / 'files').rglob('*') if p.is_file()}
    if actual != expected:
        raise ValueError('Files folder must contain exactly the extracted files')
    return bytes(prefix), rows, gaps, old_size, parts


class SplitWriter:
    def __init__(self, output, parts):
        self.output = output
        self.parts = parts
        self.index = 0
        self.part_size = 0
        self.position = 0
        self.target = member(output, parts[0]['name']).open('xb')

    def tell(self):
        return self.position

    def write(self, block):
        original_size = len(block)
        while block:
            if self.index < len(self.parts) - 1 and self.part_size == self.parts[self.index]['size']:
                self.target.close()
                self.index += 1
                self.part_size = 0
                self.target = member(self.output, self.parts[self.index]['name']).open('xb')
            length = len(block)
            if self.index < len(self.parts) - 1:
                length = min(length, self.parts[self.index]['size'] - self.part_size)
            self.target.write(block[:length])
            block = block[length:]
            self.part_size += length
            self.position += length
        return original_size

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.target.close()


def build(folder, destination_factory):
    prefix, rows, gaps, old_size, parts = prepare_pack(folder)
    paths = [member(folder / "files", row.name) for row in rows]
    sizes = [path.stat().st_size for path in paths]
    if any(not 0 < size <= 0xFFFFFFFF for size in sizes):
        raise ValueError("invalid extracted file size")
    fits = all(
        sizes[index] <= (rows[index + 1].offset if index + 1 < len(rows) else old_size) - row.offset
        for index, row in enumerate(rows)
    )
    if fits:
        positions = [row.offset for row in rows]
        result_size = old_size
    else:
        positions = []
        cursor = len(prefix)
        for size in sizes:
            cursor = (cursor + SECTOR - 1) // SECTOR * SECTOR
            positions.append(cursor)
            cursor += size
        result_size = (cursor + SECTOR - 1) // SECTOR * SECTOR
    if any(position // SECTOR > 0xFFFFFFFF for position in positions):
        raise ValueError("NICO.DAT exceeds 32-bit sector limit")
    header = bytearray(prefix)
    for index, size in enumerate(sizes):
        for field in rows[index].fields:
            struct.pack_into("<II", header, field, positions[index] // SECTOR, size)
    with destination_factory(parts) as destination:
        destination.write(header)
        for index, row in enumerate(rows):
            pad_to(destination, positions[index])
            with paths[index].open("rb") as payload:
                shutil.copyfileobj(payload, destination, BLOCK)
            if destination.tell() != positions[index] + sizes[index]:
                raise ValueError(f"file changed during packing: {paths[index]}")
            next_offset = positions[index + 1] if index + 1 < len(rows) else result_size
            if fits and sizes[index] == row.size and gaps[index] is not None:
                with gaps[index].open("rb") as gap:
                    shutil.copyfileobj(gap, destination, BLOCK)
            else:
                pad_to(destination, next_offset)
        pad_to(destination, result_size)
    return old_size, result_size, fits, len(rows)


def pad_to(destination, offset: int) -> None:
    remaining = offset - destination.tell()
    if remaining < 0:
        raise ValueError("archive layout overlap")
    while remaining:
        length = min(remaining, BLOCK)
        destination.write(b"\0" * length)
        remaining -= length


def pack(folder: Path, output: Path) -> None:
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        raise FileExistsError(f'Output must be a new or empty folder: {output}')

    def destination_factory(parts):
        output.mkdir(parents=True, exist_ok=True)
        return SplitWriter(output, parts)

    old_size, result_size, fits, count = build(folder, destination_factory)
    print(f'Packed {count} files to {output} ({result_size} bytes)')
    if not fits:
        print(f'Offsets recalculated; archive size {old_size} -> {result_size} bytes')



def verify(folder, source):
    archive = Archive(source)
    digest = hashlib.sha256()

    class CompareWriter:
        def __init__(self):
            self.offset = 0

        def tell(self):
            return self.offset

        def write(self, block):
            if archive.read(self.offset, len(block)) != block:
                raise ValueError(f'Byte comparison failed at {self.offset:#x}')
            digest.update(block)
            self.offset += len(block)
            return len(block)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    destination = CompareWriter()
    try:
        build(folder, lambda parts: destination)
        if destination.tell() != archive.size:
            raise ValueError('Rebuilt size differs from original')
        print(f'PASS: {archive.size} bytes compared; SHA256 {digest.hexdigest()}')
    finally:
        archive.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    listing = commands.add_parser('list', help='list every archive record')
    listing.add_argument('archive', type=Path)
    for command in ('unpack', 'pack', 'verify'):
        sub = commands.add_parser(command)
        sub.add_argument('source', type=Path)
        sub.add_argument('output', type=Path)
    args = parser.parse_args()
    try:
        if args.command == 'list':
            list_archive(args.archive)
        elif args.command == 'unpack':
            unpack(args.source, args.output)
        elif args.command == 'pack':
            pack(args.source, args.output)
        else:
            verify(args.source, args.output)
    except (OSError, EOFError, ValueError, KeyError, struct.error) as error:
        parser.exit(1, f'error: {error}\n')


if __name__ == '__main__':
    main()
