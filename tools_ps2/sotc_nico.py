"""Unpack all SOTC PS2 archive parts to named resources and rebuild them losslessly.

Input is the game folder (or NICO.DAT). Nested segments and resource bundles are
opened automatically. Original names are used wherever the archive stores them.
"""
from __future__ import annotations

import argparse
import bisect
from dataclasses import dataclass
import hashlib
import io
import json
import shutil
import struct
import tempfile
from pathlib import Path, PurePosixPath

BLOCK = 1024 * 1024
SECTOR = 2048
FORMAT = 'sotc-nico-resources-v3'
PART_NAMES = ('nico.dat', 'xab', 'xac', 'xad', 'xae')


def member(root: Path, name: str) -> Path:
    parts = PurePosixPath(name).parts
    if not parts or PurePosixPath(name).is_absolute():
        raise ValueError(f'Unsafe path: {name}')
    if any(p in ('.', '..') or ':' in p or '\\' in p for p in parts):
        raise ValueError(f'Unsafe path: {name}')
    return root.joinpath(*parts)


def save(path: Path, value) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def empty_destination(folder: Path) -> None:
    if folder.exists() and (not folder.is_dir() or any(folder.iterdir())):
        raise FileExistsError(f'Output must be a new or empty folder: {folder}')


class Archive:
    def __init__(self, source: Path):
        directory = source if source.is_dir() else source.parent
        siblings = {}
        for path in directory.iterdir():
            if path.is_file():
                key = path.name.lower().rstrip('.')
                if key in PART_NAMES:
                    if key in siblings:
                        raise ValueError(f'Duplicate archive part: {key}')
                    siblings[key] = path
        if source.is_dir():
            if 'nico.dat' not in siblings:
                raise FileNotFoundError(f'NICO.DAT not found in {source}')
            first = siblings['nico.dat']
        else:
            first = source
            if not first.is_file():
                raise FileNotFoundError(first)
        self.paths = [first]
        missing = False
        for name in PART_NAMES[1:]:
            if name not in siblings:
                missing = True
            elif missing:
                raise ValueError(f'Missing intermediate archive part before {name}')
            else:
                self.paths.append(siblings[name])
        self.sizes = [p.stat().st_size for p in self.paths]
        if any(size <= 0 for size in self.sizes):
            raise ValueError('Empty archive part')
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
            raise ValueError('Record exceeds available archive parts; check for missing parts')
        result = bytearray()
        while size:
            i = bisect.bisect_right(self.starts, offset) - 1
            length = min(size, self.starts[i + 1] - offset)
            handle = self.handles[i]
            handle.seek(offset - self.starts[i])
            block = handle.read(length)
            if len(block) != length:
                raise EOFError('Short archive read')
            result.extend(block)
            size -= length
            offset += length
        return bytes(result)


class HeaderSource:
    def __init__(self, data, size):
        self.data = data
        self.size = size

    def read(self, offset, size):
        return self.data[offset:offset + size]


class Header:
    def __init__(self, archive, languages):
        self.data = archive.read(0, min(1024 * 1024, archive.size))
        self.pos = 0
        self.rows = []
        self.record('boot')
        self.record('root')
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
                self.record(f'{name}/files/{i:04}')
            for i in range(localized):
                for language in range(languages):
                    self.record(f'{name}/localized/{i:03}/lang{language + 1:02}')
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
                        self.record(f'maps/{name}/{kind}/{variant}/{i:04}')
            self.take(self.u() * 12)
        for category in ('adpcm', 'direct'):
            count = self.u()
            if count > 100000:
                raise ValueError('Invalid file count')
            for i in range(count):
                self.record(f'{category}/{i:04}')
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
                    self.record(f'special/{name}/{i:04}')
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



def pad_to(destination, offset: int) -> None:
    remaining = offset - destination.tell()
    if remaining < 0:
        raise ValueError("archive layout overlap")
    while remaining:
        length = min(remaining, BLOCK)
        destination.write(b"\0" * length)
        remaining -= length



class ResourceStore:
    def __init__(self, root):
        self.root = root
        self.versions = {}
        self.files = {}
        self.context = '00000'
        self.current = {}

    def put(self, name, data, role='resource'):
        # The stored filename is retained in bundle headers. Escape Windows-only filename restrictions in the editable tree, as ICO does for parent paths.
        parts = PurePosixPath(name).parts
        if not parts or name.startswith('/') or '\\' in name:
            raise ValueError(f'Invalid resource name: {name!r}')
        escaped = []
        for part in parts:
            if part == '..':
                part = '__parent__'
            part = ''.join(f'%{ord(c):02X}' if c in '<>:"|?*%' else c for c in part)
            if part.endswith((' ', '.')):
                part = part[:-1] + f'%{ord(part[-1]):02X}'
            escaped.append(part)
        name = '/'.join(escaped)
        key = name.casefold()
        digest = hashlib.sha256(data).hexdigest()
        versions = self.versions.setdefault(key, {})
        if digest in versions:
            self.current[versions[digest]] = data
            return versions[digest]
        path = 'files/' + name
        if versions:
            path = f'files/_variants/{self.context}/{name}'
            serial = 1
            while path.casefold() in self.files:
                path = f'files/_variants/{self.context}_{serial}/{name}'
                serial += 1
        target = member(self.root, path)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open('xb') as handle:
            handle.write(data)
        self.current[path] = data
        versions[digest] = path
        self.files[path.casefold()] = dict(path=path, size=len(data), sha256=digest, role=role)
        return path


def definition(data, pos, store, kind):
    if pos + 8 > len(data):
        raise ValueError('Short definition header')
    name_size, xff_size = struct.unpack_from('<II', data, pos)
    start = pos + 8 + name_size
    end = start + xff_size
    if not name_size or end > len(data):
        raise ValueError('Invalid definition size')
    raw_name = data[pos + 8:start]
    if not raw_name.endswith(b'\0') or data[start:start + 4] not in (b'xff2', b'xff\0'):
        raise ValueError('Invalid named XFF definition')
    name = raw_name.rstrip(b'\0').decode('ascii')
    path = store.put(f'_definitions/{kind}/{name}.xff', data[start:end], 'definition')
    return dict(prefix=data[pos:start].hex(), file=path), end


def payload_records(data, pos, count, base, map_format, compact):
    records = []
    for _ in range(count):
        record_size = (8 if compact else 16) if map_format else (16 if compact else 20)
        if pos + record_size > len(data):
            raise ValueError('Short resource record')
        if map_format:
            _, path_size = struct.unpack_from('<2I', data, pos)
            padding_size, size = (0, 0) if compact else struct.unpack_from('<2I', data, pos + 8)
        else:
            _, _, path_size, size = struct.unpack_from('<4I', data, pos)
            padding_size = 0 if compact else struct.unpack_from('<I', data, pos + 16)[0]
        name_start = pos + record_size
        name_end = name_start + path_size
        padding_start = name_end + (4 if map_format and compact else 0)
        if not path_size or padding_start > len(data):
            raise ValueError('Invalid resource record size')
        raw_name = data[name_start:name_end]
        if not raw_name.endswith(b'\0'):
            raise ValueError('Unterminated resource filename')
        name = raw_name[:-1].decode('ascii')
        if map_format and compact:
            size = struct.unpack_from('<I', data, name_end)[0]
        start = padding_start + padding_size
        end = start + size
        if end > len(data):
            raise ValueError('Invalid resource record size')
        extra_padding = 0
        if not compact:
            if (base + start) % SECTOR:
                raise ValueError(f'Resource alignment is unsupported: {name}')
            minimum_padding = -(base + padding_start) % SECTOR
            extra_padding = padding_size - minimum_padding
            if extra_padding < 0 or extra_padding % SECTOR:
                raise ValueError('Invalid resource padding')
        records.append((pos, padding_start, start, end, name, extra_padding))
        pos = end
    if pos != len(data):
        raise ValueError('Unparsed bytes at end of resource bundle')
    return records


def decode_payload(data, base, store, map_format=False):
    if len(data) < 8:
        raise ValueError('Short resource bundle')
    count, name_size = struct.unpack_from('<II', data)
    pos = 12 if map_format else 8 + name_size
    if count > 100000 or pos > len(data):
        raise ValueError('Invalid resource bundle header')
    # Validate the entire layout before extracting any files.
    candidates = []
    errors = []
    for compact in (False, True):
        try:
            records = payload_records(data, pos, count, base, map_format, compact)
            candidates.append((compact, records))
        except (ValueError, struct.error) as error:
            errors.append(str(error))
    if not candidates:
        raise ValueError('Unsupported resource bundle layout: ' + '; '.join(errors))
    if count and len(candidates) != 1:
        raise ValueError('Ambiguous resource bundle layout')
    compact, records = candidates[0]
    result = dict(kind='bundle', prefix=data[:pos].hex(), entries=[], map_format=map_format)
    if compact:
        result['compact'] = True
    for record_start, padding_start, start, end, name, extra_padding in records:
        padding = data[padding_start:start]
        path = store.put(name, data[start:end])
        item = dict(prefix=data[record_start:padding_start].hex(), file=path, padding_size=len(padding), extra_padding=extra_padding)
        if any(padding):
            item['padding'] = padding.hex()
        result['entries'].append(item)
    return result


def decode_segment(data, store):
    if len(data) < 4:
        raise ValueError('Short segment')
    count = struct.unpack_from('<I', data)[0]
    table_end = 4 + count * 16
    if count > 100000 or table_end > len(data):
        raise ValueError('Invalid segment table')
    rows = [struct.unpack_from('<4I', data, 4 + i * 16) for i in range(count)]
    payload_pos = table_end + sum(row[2] for row in rows)
    if payload_pos + sum(row[3] for row in rows) != len(data):
        raise ValueError('Segment size does not match its table')
    result = dict(kind='segment', table=data[:table_end].hex(), entries=[])
    pos = table_end
    for kind, _, definition_size, payload_size in rows:
        entry, end = definition(data, pos, store, f'type_{kind:03}')
        if end - pos != definition_size:
            raise ValueError('Definition size does not match segment table')
        if payload_size:
            entry['payload'] = decode_payload(data[payload_pos:payload_pos + payload_size], payload_pos, store)
        result['entries'].append(entry)
        pos = end
        payload_pos += payload_size
    return result


def decode_boot(data, store):
    result = dict(kind='boot', modules=[], entries=[])
    pos = 0
    for name in ('csv_root', 'sheet_types'):
        if pos + 4 > len(data):
            raise ValueError('Short boot module header')
        size = struct.unpack_from('<I', data, pos)[0]
        module = data[pos + 4:pos + 4 + size]
        if len(module) != size or module[:4] != b'xff2':
            raise ValueError('Invalid boot XFF module')
        result['modules'].append(store.put(f'_definitions/boot/{name}.xff', module, 'definition'))
        pos += 4 + size
    count = struct.unpack_from('<I', data, pos)[0]
    result['count'] = data[pos:pos + 4].hex()
    pos += 4
    for _ in range(count):
        entry, pos = definition(data, pos, store, 'types')
        result['entries'].append(entry)
    if pos != len(data):
        raise ValueError('Unparsed bytes at end of boot data')
    return result


def read_resource(root, path):
    if isinstance(root, ResourceStore):
        return root.current[path]
    return member(root, path).read_bytes()


def rebuild_definition(entry, root):
    prefix = bytearray.fromhex(entry['prefix'])
    payload = read_resource(root, entry['file'])
    if not payload or len(payload) > 0xFFFFFFFF:
        raise ValueError(f'Invalid definition size: {entry["file"]}')
    struct.pack_into('<I', prefix, 4, len(payload))
    return bytes(prefix) + payload


def rebuild(recipe, root, base=0):
    kind = recipe['kind']
    if kind == 'raw':
        return read_resource(root, recipe['file'])
    if kind == 'bundle':
        result = bytearray.fromhex(recipe['prefix'])
        for entry in recipe['entries']:
            prefix = bytearray.fromhex(entry['prefix'])
            payload = read_resource(root, entry['file'])
            compact = recipe.get('compact', False)
            padding_size = 0 if compact else -(base + len(result) + len(prefix)) % SECTOR
            padding_size += entry['extra_padding']
            if len(payload) > 0xFFFFFFFF:
                raise ValueError('Resource exceeds 32-bit size limit')
            if compact:
                size_field = len(prefix) - 4 if recipe.get('map_format') else 12
                struct.pack_into('<I', prefix, size_field, len(payload))
            else:
                sizes = (padding_size, len(payload)) if recipe.get('map_format') else (len(payload), padding_size)
                size_field = 8 if recipe.get('map_format') else 12
                struct.pack_into('<II', prefix, size_field, *sizes)
            padding = bytes(padding_size)
            if 'padding' in entry:
                padding = bytes.fromhex(entry['padding'])
                if len(padding) != padding_size:
                    raise ValueError('Cannot resize nonzero resource padding')
            result.extend(prefix)
            result.extend(padding)
            result.extend(payload)
        return bytes(result)
    if kind == 'segment':
        table = bytearray.fromhex(recipe['table'])
        definitions = [rebuild_definition(entry, root) for entry in recipe['entries']]
        pos = len(table) + sum(map(len, definitions))
        payloads = []
        for i, (entry, definition_bytes) in enumerate(zip(recipe['entries'], definitions)):
            payload = b''
            if 'payload' in entry:
                payload = rebuild(entry['payload'], root, pos)
            struct.pack_into('<II', table, 4 + i * 16 + 8, len(definition_bytes), len(payload))
            payloads.append(payload)
            pos += len(payload)
        return bytes(table) + b''.join(definitions) + b''.join(payloads)
    if kind == 'boot':
        result = bytearray()
        for path in recipe['modules']:
            module = read_resource(root, path)
            result.extend(struct.pack('<I', len(module)))
            result.extend(module)
        result.extend(bytes.fromhex(recipe['count']))
        for entry in recipe['entries']:
            result.extend(rebuild_definition(entry, root))
        return bytes(result)
    raise ValueError(f'Unknown container kind: {kind}')


def decode_entry(data, name, store):
    if name == 'boot':
        return decode_boot(data, store)
    if name == 'root' or name.startswith(('stage/', 'stagetexseg_def/')):
        return decode_segment(data, store)
    if name.startswith('maps/'):
        return decode_payload(data, 0, store, map_format=True)
    # These records carry no original filename in the top-level directory. Keep their indexes, rather than inventing a supposed source filename.
    extension = '.bin'
    if data[:4] in (b'xff\0', b'xff2'):
        extension = '.xff'
    elif data[:4] == b'\x00\x00\x01\xba':
        extension = '.pss'
    return dict(kind='raw', file=store.put(f'_unnamed/{name}{extension}', data))


def copy_range(archive, offset, size, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('xb') as target:
        while size:
            length = min(size, BLOCK)
            target.write(archive.read(offset, length))
            offset += length
            size -= length


def unpack(source: Path, folder: Path) -> None:
    empty_destination(folder)
    archive = Archive(source)
    try:
        header = read_header(archive)
        groups = {}
        for row in header.rows:
            if row['size']:
                groups.setdefault((row['offset'], row['size']), []).append(row)
        groups = sorted(groups.items())
        cursor = header.pos
        for (offset, size), rows in groups:
            if offset < cursor:
                raise ValueError('Overlapping archive records')
            cursor = offset + size
        folder.mkdir(parents=True, exist_ok=True)
        (folder / 'layout/gaps').mkdir(parents=True)
        (folder / 'layout/header.bin').write_bytes(header.data)
        store = ResourceStore(folder)
        entries = []
        cursor = header.pos
        for i, ((offset, size), rows) in enumerate(groups):
            gap = None
            if offset > cursor:
                gap = f'layout/gaps/{i:05}.bin'
                copy_range(archive, cursor, offset - cursor, folder / gap)
            data = archive.read(offset, size)
            store.context = f'{i:05}'
            store.current = {}
            try:
                recipe = decode_entry(data, rows[0]['name'], store)
                if rebuild(recipe, store) != data:
                    raise ValueError('Nested reconstruction differs from original')
            except (ValueError, struct.error, UnicodeError) as error:
                raise ValueError(f'{rows[0]["name"]} at {offset:#x}: {error}') from error
            entry = dict(offset=offset, size=size, fields=[r['field'] for r in rows], names=[r['name'] for r in rows], recipe=recipe, gap_before=gap)
            entries.append(entry)
            cursor = offset + size
            if (i + 1) % 100 == 0 or i == 0:
                print(f'{i + 1}/{len(groups)} containers; {len(store.files)} extracted files', flush=True)
        tail = None
        if cursor < archive.size:
            tail = 'layout/tail.bin'
            copy_range(archive, cursor, archive.size - cursor, folder / tail)
        parts = [dict(name=p.name, size=s) for p, s in zip(archive.paths, archive.sizes)]
        manifest = dict(format=FORMAT, parts=parts, records=header.rows, entries=entries, tail=tail, files=list(store.files.values()))
        save(folder / 'manifest.json', manifest)
        print(f'Unpacked {len(entries)} containers into {len(store.files)} named/unnamed files in {folder}')
    finally:
        archive.close()


@dataclass(frozen=True)
class Entry:
    index: int
    name: str
    offset: int
    size: int
    fields: tuple[int, ...]


def prepare_pack(folder):
    manifest = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))
    if manifest.get('format') != FORMAT:
        raise ValueError('This folder uses an older extraction format; unpack again with this script')
    parts = manifest['parts']
    if not parts or any(not isinstance(p['size'], int) or p['size'] <= 0 for p in parts):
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
    references = {}
    for row in parsed.rows:
        if row['size']:
            references.setdefault((row['offset'], row['size']), []).append(row)
    entries = manifest['entries']
    rows = []
    gaps = []
    prefix = bytearray(header)
    cursor = len(header)
    for i, item in enumerate(entries):
        offset, size = item['offset'], item['size']
        group = references.pop((offset, size), None)
        if group is None or item['fields'] != [r['field'] for r in group] or item['names'] != [r['name'] for r in group]:
            raise ValueError('Manifest entry does not match archive table')
        if offset < cursor:
            raise ValueError('Overlapping archive records')
        gap = item['gap_before']
        gap_path = None if gap is None else member(folder, gap)
        gap_size = 0 if gap_path is None else gap_path.stat().st_size
        if gap_size != offset - cursor:
            raise ValueError('Layout gap size mismatch')
        if gap_path is not None and not gap.startswith('layout/'):
            raise ValueError('Invalid layout path')
        if i == 0:
            if gap_path is not None:
                prefix.extend(gap_path.read_bytes())
        else:
            gaps.append(gap_path)
        rows.append(Entry(i, group[0]['name'], offset, size, tuple(item['fields'])))
        cursor = offset + size
    if references or not rows:
        raise ValueError('Incomplete archive manifest')
    tail = manifest['tail']
    tail_path = None if tail is None else member(folder, tail)
    if tail is not None and not tail.startswith('layout/'):
        raise ValueError('Invalid layout tail')
    if (0 if tail_path is None else tail_path.stat().st_size) != old_size - cursor:
        raise ValueError('Archive tail size mismatch')
    gaps.append(tail_path)
    expected = set()
    for item in manifest['files']:
        name = item['path']
        if not name.startswith('files/'):
            raise ValueError('Invalid resource path')
        member(folder, name)
        key = name.casefold()
        if key in expected:
            raise ValueError('Duplicate manifest filename')
        expected.add(key)
    actual = set()
    for path in (folder / 'files').rglob('*'):
        if path.is_symlink() or path.is_junction():
            raise ValueError(f'Resource links are unsupported: {path}')
        if path.is_file():
            actual.add(path.relative_to(folder).as_posix().casefold())
    if expected != actual:
        raise ValueError('Files folder must contain exactly the extracted resources')
    return bytes(prefix), rows, gaps, old_size, parts, entries


def build(folder, destination_factory):
    prefix, rows, gaps, old_size, parts, entries = prepare_pack(folder)
    with tempfile.TemporaryDirectory(prefix='work_build_nico_', dir=folder.parent) as temporary:
        temporary = Path(temporary)
        paths = []
        for i, item in enumerate(entries):
            recipe = item['recipe']
            if recipe['kind'] == 'raw':
                path = member(folder, recipe['file'])
            else:
                path = temporary / f'{i:05}.bin'
                path.write_bytes(rebuild(recipe, folder))
            paths.append(path)
            if (i + 1) % 1000 == 0:
                print(f'Rebuilt {i + 1}/{len(entries)} nested containers', flush=True)
        sizes = [path.stat().st_size for path in paths]
        if any(not 0 < size <= 0xFFFFFFFF for size in sizes):
            raise ValueError('Invalid extracted file size')
        # Allocation and the write loop below are adapted directly from ICO's tools/ico_archive_df.py. SOTC stores sectors rather than byte offsets.
        # A special map entry can start several consecutive stream blocks.
        # Its table size covers only the first block; the following blocks are retained in the extracted gap/tail. Never discard those bytes.
        positions = []
        gap_layout = []
        cursor = len(prefix)
        for row, size, gap in zip(rows, sizes, gaps):
            positions.append(cursor)
            gap_size = 0 if gap is None else gap.stat().st_size
            old_padding = -(row.offset + row.size) % SECTOR
            if gap_size < old_padding:
                # The physical file may end before a full padding sector.
                old_padding = gap_size
                new_padding = max(0, row.size + gap_size - size)
            else:
                allocation = max((row.size + SECTOR - 1) // SECTOR * SECTOR, (size + SECTOR - 1) // SECTOR * SECTOR)
                new_padding = allocation - size
            if gap is not None and old_padding:
                with gap.open('rb') as original_gap:
                    if any(original_gap.read(old_padding)):
                        raise ValueError('Nonzero bytes in sector-alignment padding')
            gap_layout.append((old_padding, new_padding))
            cursor += size + new_padding + gap_size - old_padding
        result_size = cursor
        fits = positions == [row.offset for row in rows] and result_size == old_size
        if any(position // SECTOR > 0xFFFFFFFF for position in positions):
            raise ValueError('NICO.DAT exceeds 32-bit sector limit')
        header = bytearray(prefix)
        for index, size in enumerate(sizes):
            for field in rows[index].fields:
                struct.pack_into('<II', header, field, positions[index] // SECTOR, size)
        with destination_factory(parts) as destination:
            destination.write(header)
            for index, row in enumerate(rows):
                pad_to(destination, positions[index])
                with paths[index].open('rb') as payload:
                    shutil.copyfileobj(payload, destination, BLOCK)
                if destination.tell() != positions[index] + sizes[index]:
                    raise ValueError(f'File changed during packing: {paths[index]}')
                old_padding, new_padding = gap_layout[index]
                pad_to(destination, destination.tell() + new_padding)
                if gaps[index] is not None:
                    with gaps[index].open('rb') as gap:
                        gap.seek(old_padding)
                        shutil.copyfileobj(gap, destination, BLOCK)
                next_offset = positions[index + 1] if index + 1 < len(rows) else result_size
                if destination.tell() != next_offset:
                    raise ValueError('Preserved stream layout size mismatch')
            pad_to(destination, result_size)
        return old_size, result_size, fits, len(rows)


def pack(folder: Path, output: Path) -> None:
    empty_destination(output)

    def destination_factory(parts):
        output.mkdir(parents=True, exist_ok=True)
        return SplitWriter(output, parts)

    old_size, result_size, fits, count = build(folder, destination_factory)
    print(f'Packed {count} containers into {output} ({result_size} bytes)')
    if not fits:
        print(f'Offsets recalculated; archive size {old_size} -> {result_size} bytes')


def verify(folder: Path, source: Path) -> None:
    archive = Archive(source)
    digests = [hashlib.sha256() for _ in archive.paths]

    class CompareWriter:
        def __init__(self):
            self.offset = 0

        def tell(self):
            return self.offset

        def write(self, block):
            if archive.read(self.offset, len(block)) != block:
                raise ValueError(f'Byte comparison failed at {self.offset:#x}')
            pos = self.offset
            remaining = block
            while remaining:
                i = bisect.bisect_right(archive.starts, pos) - 1
                size = min(len(remaining), archive.starts[i + 1] - pos)
                digests[i].update(remaining[:size])
                remaining = remaining[size:]
                pos += size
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
        lines = [f'PASS: {archive.size} bytes rebuilt and compared with original archive parts.']
        for path, size, digest in zip(archive.paths, archive.sizes, digests):
            lines.append(f'{path.name}: {size} bytes; SHA256 {digest.hexdigest()}')
        report = '\n'.join(lines) + '\n'
        (folder / 'verification.txt').write_text(report, encoding='utf-8')
        print(report, end='')
    finally:
        archive.close()


def list_archive(source: Path) -> None:
    archive = Archive(source)

    class ListingStore:
        def put(self, name, data, role='resource'):
            print(f'{len(data):12}  {name}')
            return name

    try:
        header = read_header(archive)
        seen = set()
        store = ListingStore()
        for row in header.rows:
            key = (row['offset'], row['size'])
            if row['size'] and key not in seen:
                seen.add(key)
                decode_entry(archive.read(*key), row['name'], store)
    finally:
        archive.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    listing = commands.add_parser('list', help='list resources inside all archive parts')
    listing.add_argument('source', type=Path, help='game folder or NICO.DAT')
    extracting = commands.add_parser('unpack', help='unpack all nested containers to named files')
    extracting.add_argument('source', type=Path, help='game folder or NICO.DAT')
    extracting.add_argument('folder', type=Path, help='new or empty output folder')
    packing = commands.add_parser('pack', help='rebuild all archive parts from extracted resources')
    packing.add_argument('folder', type=Path)
    packing.add_argument('output', type=Path, help='new or empty output folder')
    checking = commands.add_parser('verify', help='rebuild and compare every byte without writing archive copies')
    checking.add_argument('folder', type=Path)
    checking.add_argument('source', type=Path, help='original game folder or NICO.DAT')
    args = parser.parse_args()
    try:
        if args.command == 'list':
            list_archive(args.source)
        elif args.command == 'unpack':
            unpack(args.source, args.folder)
        elif args.command == 'pack':
            pack(args.folder, args.output)
        else:
            verify(args.folder, args.source)
    except (OSError, EOFError, ValueError, KeyError, struct.error, UnicodeError) as error:
        parser.exit(1, f'error: {error}\n')


if __name__ == '__main__':
    main()
