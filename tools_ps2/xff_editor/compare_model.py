"""Read-only comparison of XFF files and definition folders."""
from dataclasses import dataclass
from pathlib import Path
import hashlib
import math
import struct
from model import Document, Record, FIELDS, read_definition, texture_reference, ps3_module

EXTRA_FIELDS = {'flags': (0x10, 'I'), 'menu_id': (0x14, 'i'), 'sub_id': (0x18, 'i'), 'red': (0x3C, 'f'), 'green': (0x40, 'f'), 'blue': (0x44, 'f'), 'alpha': (0x48, 'f'), 'rotation': (0x4C, 'f'), 'cursor_link': (0x74, 'i'), 'cursor_side': (0x78, 'i')}
COMPARE_FIELDS = {name: (offset, 'f') for name, offset in FIELDS.items()} | EXTRA_FIELDS


@dataclass
class FilePair:
    name: str
    left: object
    right: object
    status: str
    left_data: object = None
    right_data: object = None


@dataclass
class Difference:
    record: object
    field: str
    offset_left: object
    offset_right: object
    left: object
    right: object


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').digest()


def file_index(source):
    source = Path(source)
    if source.is_file():
        return {source.name.casefold(): source}
    if not source.is_dir():
        raise FileNotFoundError(source)
    result = {}
    for path in source.rglob('*'):
        if path.is_file() and path.suffix.casefold() in ('.xff', '.bin'):
            key = path.relative_to(source).as_posix().casefold()
            if key in result:
                raise ValueError(f'Duplicate relative path: {key}')
            result[key] = path
    return result


def compare_sources(left, right):
    left, right = Path(left), Path(right)
    if left.is_file() != right.is_file():
        raise ValueError('compare_same_kind')
    a, b = file_index(left), file_index(right)
    if left.is_file():
        pairs = [(left.name, left, right)]
    else:
        pairs = [(str((a.get(key) or b[key]).relative_to(left if key in a else right)), a.get(key), b.get(key)) for key in sorted(a.keys() | b.keys())]
    output = []
    for name, first, second in pairs:
        status = 'added' if first is None else 'removed' if second is None else 'same' if first.stat().st_size == second.stat().st_size and digest(first) == digest(second) else 'changed'
        output.append(FilePair(name, first, second, status))
    return output


def compare_project(project):
    pairs = []
    for document in project.documents:
        left, right = document.original, document.build()
        name = document.path.relative_to(project.root).as_posix()
        pairs.append(FilePair(name, document.path, document.path, 'changed' if left != right else 'same', left, right))
    return sorted(pairs, key=lambda pair: pair.name.casefold())


def texture_names(path, fallback=None):
    names = dict(fallback or {})
    path = Path(path)
    folder = next((parent / 'type_001' for parent in path.parents if (parent / 'type_001').is_dir()), None)
    if folder:
        for item in folder.glob('*.xff'):
            data, sections, section, base, header = read_definition(item)
            offset = struct.unpack_from('<I', data, base + header[4])[0]
            start = base + offset
            name = data[start:data.index(b'\0', start)].decode('ascii')
            names[header[1]] = name
    return names


def load_menu(path, names=None, data=None, context=None):
    if path is None:
        return None, []
    path = Path(path)
    if data is None:
        data = path.read_bytes()
    if path.suffix.casefold() == '.bin':
        if context is None:
            raise ValueError('PS3 BIN comparison requires an open PS3 project with its matching ELF/SELF')
        table = ps3_module('sotc_tables').read_table(path, context)
        if len(data) != len(table.data):
            raise ValueError('BIN size differs from the native table')
        document = Document(path, data, platform='ps3', context=context)
        records = [Record(document, i + 1, i * 144, context.texture_paths.get(key, (names or {}).get(key, context.names.get(key, f'0x{key:08X}'))), key, struct.unpack_from('>I', data, i * 144 + 8)[0]) for i, key in enumerate(table.textures)]
        return data, records
    if b'SH_SpriteMenuPartsDef' not in data:
        return data, []
    original, sections, section, base, header = read_definition(path, data)
    document = Document(path, original)
    records = []
    for i in range(header[3]):
        offset = header[4] + i * 128
        if offset + 128 > sections[section][2] or base + offset + 128 > len(data):
            raise ValueError(f'Record {i + 1} outside section: {path}')
        key = texture_reference(data, base, offset, sections[section][2])
        name = (names or {}).get(key, f'#{key:08X}')
        record = Record(document, i + 1, base + offset, name, key, struct.unpack_from('<I', data, base + offset + 4)[0])
        if not all(math.isfinite(record.value(field)) for field in FIELDS):
            raise ValueError(f'Non-finite record: {path}, {i + 1}')
        records.append(record)
    return data, records


def compare_data(left, right, left_records=(), right_records=()):
    """Known fields by record number; remaining bytes by absolute file offset."""
    a, b = left or b'', right or b''
    output = []
    covered = set()
    for first, second in zip(left_records, right_records):
        if first.texture_hash != second.texture_hash or first.texture != second.texture:
            output.append(Difference(first.index, 'texture', first.offset, second.offset, first.texture, second.texture))
        for name, (relative, kind) in COMPARE_FIELDS.items():
            x, y = first.field_offset(relative), second.field_offset(relative)
            one, two = a[x:x + 4], b[y:y + 4]
            if len(one) != 4 or len(two) != 4:
                continue
            if one != two:
                output.append(Difference(first.index, name, x, y, struct.unpack(first.document.endian + kind, one)[0], struct.unpack(second.document.endian + kind, two)[0]))
            # Relocated structures must still be fully visible in the byte comparison.
            if x == y:
                covered.update(range(x, x + 4))
    start = None
    size = max(len(a), len(b))
    for offset in range(size + 1):
        changed = offset < size and offset not in covered and a[offset:offset + 1] != b[offset:offset + 1]
        if changed and start is None:
            start = offset
        if not changed and start is not None:
            output.append(Difference(None, 'bytes', start if start < len(a) else None, start if start < len(b) else None, a[start:offset], b[start:offset]))
            start = None
    return output


def display_value(value):
    if isinstance(value, bytes):
        text = value[:24].hex(' ').upper()
        return text + (' ...' if len(value) > 24 else '')
    if isinstance(value, float):
        packed = struct.pack('<f', value)
        for precision in range(1, 10):
            text = format(value, f'.{precision}g')
            if struct.pack('<f', float(text)) == packed:
                return text
    return str(value) if value is not None else '-'
