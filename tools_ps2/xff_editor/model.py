"""Read and edit PS2 XFF and native PS3 BIN menu tables. Resize PS2 XFF records.

Definition/reference decoding follows doc/ps2-subtitle_layout.py.
The 128-byte menu record layout follows doc/ps2-menu_layout.py.
"""
from dataclasses import dataclass, field
import math
from pathlib import Path
import struct
import tempfile
import os
import importlib
import hashlib
from functools import lru_cache
import re
import sys
from record_names import hash_name, names_by_offset

def ps3_module(name):
    folder = str(Path(__file__).resolve().parents[2] / 'tools_ps3')
    if folder not in sys.path:
        sys.path.append(folder)
    try:
        return importlib.import_module(name)
    except SystemExit as error:
        raise ValueError(str(error)) from error


def nto_dimensions(path):
    data = Path(path).read_bytes()
    if len(data) < 112 or data[:4] not in (b'xff\0', b'xff2'):
        raise ValueError('Expected an XFF-wrapped NTO')
    count = struct.unpack_from('<I', data, 64)[0]
    sections = struct.unpack_from('<I', data, 92)[0]
    if sections + count * 32 > len(data):
        raise ValueError('Invalid NTO section table')
    for i in range(count):
        base = struct.unpack_from('<I', data, sections + i * 32 + 28)[0]
        if data[base:base + 4] == b'NTO2' and base + 32 <= len(data):
            value = data[base + 30]
            return 1 << (value & 15), 1 << (value >> 4)
    raise ValueError('NTO2 section not found')


def resource_root(path):
    path = Path(path).resolve()
    folder = path if path.is_dir() else path.parent
    parents = (folder, *folder.parents)
    for parent in parents:
        if (parent / 'bp_nico.dat').is_file() or (parent / '__manifest.json').is_file():
            return parent
    for parent in parents:
        descriptors = parent / 'nto'
        if descriptors.is_dir() and any(path.is_file() for path in descriptors.glob('*.nto')):
            return parent
    return folder


@lru_cache(maxsize=256)
def resource_digest(path, size, modified):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').digest()


class TexturePaths(dict):
    def get(self, name, default=None):
        candidates = super().get(name)
        if candidates is None:
            return default
        if len(candidates) < 2:
            return candidates
        unique = {}
        for path in candidates:
            stat = path.stat()
            digest = resource_digest(str(path), stat.st_size, stat.st_mtime_ns)
            unique.setdefault(digest, path)
        return list(unique.values())


@lru_cache(maxsize=8)
def resource_catalog(folder):
    folder = Path(folder)
    images, descriptors = {}, {}
    for directory, folders, files in os.walk(folder):
        folders[:] = [name for name in folders if name != '.git']
        for name in files:
            path = Path(directory) / name
            suffix = path.suffix.casefold()
            if suffix == '.nto':
                descriptors.setdefault(path.stem.casefold(), []).append(path)
            elif suffix in ('.png', '.dds', '.ctxr'):
                images.setdefault(path.stem.casefold(), []).append(path)
    return images, descriptors


def load_texture(path, logical_path=None, ps3=False, nto_path=None, resource_folder=None, context=None, nto_folder=None):
    from PIL import Image
    path = Path(path)
    raw_alpha = False
    if path.suffix.casefold() == '.ctxr':
        images = ps3_module('ico_ctxr').decode_ctxr(path.read_bytes())
        image = Image.fromarray(images[0])
        raw_alpha = images.ctxr_format == 0x85
    elif path.suffix.casefold() == '.dds':
        try:
            images = ps3_module('ico_ctxr').decode_dds(path.read_bytes())
            image = Image.fromarray(images[0])
            raw_alpha = images.ctxr_format == 0x85
        except ValueError:
            with Image.open(path) as source:
                image = source.convert('RGBA')
    else:
        with Image.open(path) as source:
            image = source.convert('RGBA')
    image.info['ps3_raw_alpha'] = raw_alpha
    if ps3 and logical_path:
        folder = Path(nto_folder).resolve() if nto_folder is not None else resource_root(resource_folder or path)
        _, descriptors = resource_catalog(str(folder))
        names = [path.stem.casefold(), Path(logical_path).stem.casefold()]
        candidates = [Path(nto_path)] if nto_path else []
        for name in dict.fromkeys(names):
            candidates = candidates or descriptors.get(name, [])
        if not candidates:
            raise LayoutError('error_ps3_nto', texture=path.name)
        dimensions = {nto_dimensions(candidate) for candidate in candidates}
        if len(dimensions) != 1:
            raise LayoutError('error_ps3_nto_conflict', texture=path.name)
        image.info['logical_size'] = dimensions.pop()
        image.info['nto_path'] = str(candidates[0])
    return image


def texture_index(folder, platform='ps2'):
    folder = Path(folder)
    if not folder.is_dir():
        return {}
    if platform == 'ps3':
        root = resource_root(folder)
        paths, _ = resource_catalog(str(root))
        suffixes = ('.ctxr', '.dds', '.png')
    else:
        paths = {}
        suffixes = ('.png', '.dds', '.ctxr')
        for path in folder.iterdir():
            if path.suffix.casefold() in suffixes and path.is_file():
                paths.setdefault(path.stem.casefold(), []).append(path)
    result = TexturePaths() if platform == 'ps3' else {}
    for name, candidates in paths.items():
        rank = lambda path: (path.parent != folder, suffixes.index(path.suffix.casefold()))
        best = min(map(rank, candidates))
        result[name] = sorted(path for path in candidates if rank(path) == best)
    return result


class ErrorMessage:
    def __init__(self, message_key, **values):
        self.message_key = message_key
        self.values = values
        super().__init__(message_key, values)


class LayoutError(ErrorMessage, ValueError):
    pass


class OutputExistsError(ErrorMessage, FileExistsError):
    pass


FIELDS = {'u': 0x2C, 'v': 0x30, 'width': 0x34, 'height': 0x38, 'position_x': 0x1C, 'position_y': 0x20, 'scale_x': 0x24, 'scale_y': 0x28}
COLOR_FIELDS = {'red': 0x3C, 'green': 0x40, 'blue': 0x44, 'alpha': 0x48}
EDIT_FIELDS = FIELDS | COLOR_FIELDS


def read_definition(path, data=None):
    if data is None:
        data = path.read_bytes()
    if data[:4] != b'xff2':
        raise LayoutError('error_expected_xff', path=path)
    symbols, strings = struct.unpack_from('<II', data, 84)
    table = struct.unpack_from('<I', data, 92)[0]
    sections = [struct.unpack_from('<8I', data, table + i * 32) for i in range(struct.unpack_from('<I', data, 64)[0])]
    matches = []
    for i in range(struct.unpack_from('<I', data, 36)[0]):
        name_offset, value, size, info, other, section = struct.unpack_from('<IIIBBH', data, symbols + i * 16)
        start = strings + name_offset
        name = data[start:data.index(b'\0', start)].decode('ascii')
        if section and info & 15 == 1 and name.startswith('SH_') and size == 40:
            base = sections[section][7]
            header = struct.unpack_from('<10I', data, base + value)
            matches.append((data, sections, section, base, header))
    if len(matches) != 1:
        raise LayoutError('error_definition', path=path)
    return matches[0]


def texture_reference(data, base, offset, section_size, expected_kind=1):
    word = struct.unpack_from('<I', data, base + offset)[0]
    cell = offset - (word & 0x3FFFF)
    if cell < 0 or cell + 12 > section_size:
        raise LayoutError('error_reference')
    _, key, kind = struct.unpack_from('<III', data, base + cell)
    if kind & 0x7FF != expected_kind:
        raise LayoutError('error_reference_type', kind=kind & 0x7FF)
    return key


def atomic_write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    name = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=path.name + '.', suffix='.tmp', delete=False) as handle:
            name = handle.name
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(name, path)
        name = None
    finally:
        if name is not None:
            Path(name).unlink(missing_ok=True)


@dataclass
class Document:
    path: Path
    original: bytes
    edits: dict = field(default_factory=dict)
    working: bytes | None = None
    platform: str = 'ps2'
    context: object = None
    kind: str = 'menu'

    @property
    def endian(self):
        return '>' if self.platform == 'ps3' else '<'

    @property
    def stride(self):
        if self.kind == 'caption':
            return 28 if self.platform == 'ps3' else 24
        return 144 if self.platform == 'ps3' else 128

    @property
    def dirty(self):
        return bool(self.edits) or (self.working is not None and self.working != self.original)

    @property
    def data(self):
        return self.original if self.working is None else self.working

    def state(self):
        return self.working, self.snapshot()

    def restore(self, state):
        self.working, edits = state
        self.edits = dict(edits)

    def number(self, offset):
        return struct.unpack(self.endian + 'f', self.edits.get(offset, self.data[offset:offset + 4]))[0]

    def patch(self, offset, value):
        value = float(value)
        if not math.isfinite(value):
            raise LayoutError('error_finite')
        packed = struct.pack(self.endian + 'f', value)
        if not math.isfinite(struct.unpack(self.endian + 'f', packed)[0]):
            raise LayoutError('error_float_range')
        if packed == self.data[offset:offset + 4]:
            self.edits.pop(offset, None)
        else:
            self.edits[offset] = packed

    def snapshot(self):
        return dict(self.edits)

    def build(self):
        data = bytearray(self.data)
        for offset, packed in self.edits.items():
            data[offset:offset + 4] = packed
        return bytes(data)

    def check_source(self):
        if self.path.read_bytes() != self.original:
            raise LayoutError('error_source_changed', path=self.path)

    def save(self):
        self.check_source()
        output = self.build()
        if self.dirty:
            atomic_write(self.path, output)
            self.original = output
            self.working = None
            self.edits.clear()


@dataclass
class Record:
    document: Document
    index: int
    offset: int
    texture: str
    texture_hash: int
    fragment_hash: int
    name: str = ''

    @property
    def table(self):
        return self.document.path.stem

    def field_offset(self, relative):
        # Native PS3 references expand the record head and the sprite-set link.
        shift = (16 if relative >= 0x64 else 4 if relative >= 4 else 0) if self.document.platform == 'ps3' else 0
        return self.offset + relative + shift

    def word(self, relative, signed=False):
        return struct.unpack_from(self.document.endian + ('i' if signed else 'I'), self.document.data, self.field_offset(relative))[0]

    def scalar(self, relative):
        return self.document.number(self.field_offset(relative))

    def value(self, name):
        return self.scalar(EDIT_FIELDS[name])

    @property
    def rect(self):
        return tuple(self.value(name) for name in ('u', 'v', 'width', 'height'))

    @property
    def dirty(self):
        return (self.document.working is not None and self.document.working != self.document.original) or any(self.offset <= offset < self.offset + self.document.stride for offset in self.document.edits)

    def update(self, values):
        previous = self.document.snapshot()
        try:
            for name, value in values.items():
                if name in COLOR_FIELDS:
                    value = float(value)
                    if math.isfinite(value):
                        value = max(0.0, min(255.0, value))
                self.document.patch(self.field_offset(EDIT_FIELDS[name]), value)
        except Exception:
            self.document.edits = previous
            raise


CAPTION_FIELDS = {'atlas_strip': (5, 'B'), 'bottom_margin': (6, 'H'), 'start_time': (8, 'f'), 'end_time': (12, 'f'), 'fade_in': (16, 'f'), 'fade_out': (20, 'f')}


@dataclass
class CaptionRecord(Record):
    def caption_offset(self, name):
        relative, _ = CAPTION_FIELDS[name]
        return self.offset + relative + (4 if self.document.platform == 'ps3' else 0)

    def value(self, name):
        if name in CAPTION_FIELDS:
            _, fmt = CAPTION_FIELDS[name]
            offset = self.caption_offset(name)
            if fmt == 'f':
                return self.document.number(offset)
            size = struct.calcsize(fmt)
            data = self.document.edits.get(offset, self.document.data[offset:offset + size])
            return struct.unpack(self.document.endian + fmt, data)[0]
        values = {'u': 0, 'v': self.value('atlas_strip') * 64, 'width': 512, 'height': 64,
            'position_x': 0, 'position_y': -self.value('bottom_margin') - 32,
            'scale_x': 1, 'scale_y': 1, 'red': 128, 'green': 128, 'blue': 128, 'alpha': 128}
        return values[name]

    def word(self, relative, signed=False):
        return -1 if relative in (0x14, 0x18, 0x70) else 0

    def scalar(self, relative):
        return 0 if relative == 0x4C else self.value(next(name for name, offset in EDIT_FIELDS.items() if offset == relative))

    def update(self, values):
        before = self.document.snapshot()
        try:
            for name, value in values.items():
                if name == 'v':
                    name, value = 'atlas_strip', float(value) / 64
                elif name == 'position_y':
                    name, value = 'bottom_margin', -float(value) - 32
                if name not in CAPTION_FIELDS:
                    if float(value) != self.value(name):
                        raise LayoutError('error_caption_field', name=name)
                    continue
                relative, fmt = CAPTION_FIELDS[name]
                offset = self.caption_offset(name)
                if fmt == 'f':
                    self.document.patch(offset, value)
                else:
                    value = float(value)
                    if not math.isfinite(value) or not value.is_integer() or not 0 <= value <= (255 if fmt == 'B' else 65535):
                        raise LayoutError('error_caption_integer', name=name, maximum=255 if fmt == 'B' else 65535)
                    packed = struct.pack(self.document.endian + fmt, int(value))
                    if packed == self.document.data[offset:offset + len(packed)]:
                        self.document.edits.pop(offset, None)
                    else:
                        self.document.edits[offset] = packed
        except Exception:
            self.document.edits = before
            raise


class Project:
    def __init__(self, folder, elf=None, loader=None):
        self.platform = 'ps3' if elf is not None else 'ps2'
        self.context = None
        self.source_elf = Path(elf).resolve() if elf is not None else None
        if elf is not None:
            self.load_ps3(Path(folder).resolve(), self.source_elf, loader)
            return
        folder = Path(folder).resolve()
        candidates = [folder / '_definitions', folder, folder.parent]
        self.root = next((path for path in candidates if (path / 'type_001').is_dir() and (path / 'type_106').is_dir()), None)
        if self.root is None:
            raise LayoutError('error_folder')
        textures = {}
        for path in sorted((self.root / 'type_001').glob('*.xff')):
            data, sections, section, base, header = read_definition(path)
            offset = struct.unpack_from('<I', data, base + header[4])[0]
            start = base + offset
            name = data[start:data.index(b'\0', start)].decode('ascii')
            if not name.startswith('nto/') or '..' in Path(name).parts or ':' in name or '\\' in name:
                raise LayoutError('error_texture_path', path=path)
            if header[1] in textures:
                raise LayoutError('error_duplicate_hash', hash=header[1])
            textures[header[1]] = name
        if not textures:
            raise LayoutError('error_no_textures')
        self.texture_names = textures
        self.documents = []
        self.records = []
        self.tables = {}
        for path in sorted((self.root / 'type_106').glob('*.xff')):
            try:
                data, sections, section, base, header = read_definition(path)
                document = Document(path, data)
                self.documents.append(document)
                record_names = names_by_offset(data, path.stem)
                table_records = []
                self.tables[header[1]] = table_records
                for index in range(header[3]):
                    offset = header[4] + index * 128
                    if offset + 128 > sections[section][2] or base + offset + 128 > len(data):
                        raise LayoutError('error_record_bounds')
                    key = texture_reference(data, base, offset, sections[section][2])
                    record = Record(document, index + 1, base + offset, textures[key], key, struct.unpack_from('<I', data, base + offset + 4)[0], record_names.get(base + offset, ''))
                    if not all(math.isfinite(record.value(name)) for name in FIELDS):
                        raise LayoutError('error_non_finite')
                    self.records.append(record)
                    table_records.append(record)
            except (ValueError, KeyError, struct.error) as error:
                raise LayoutError('error_file', path=path, reason=error) from error
        contexts = {}
        for path in sorted((self.root / 'type_109').glob('*.xff')):
            data, sections, section, base, header = read_definition(path)
            symbols = struct.unpack_from('<I', data, 84)[0]
            sizes = []
            for i in range(struct.unpack_from('<I', data, 36)[0]):
                _, value, size, _, _, symbol_section = struct.unpack_from('<IIIBBH', data, symbols + i * 16)
                if symbol_section == section and value == header[4] and size:
                    sizes.append(size)
            if len(set(sizes)) != 1 or sizes[0] % 4:
                raise LayoutError('error_definition', path=path)
            contexts[header[1]] = [texture_reference(data, base, header[4] + i * 4, sections[section][2]) for i in range(sizes[0] // 4)]
        for path in sorted((self.root / 'type_108').glob('*.xff')):
            data, sections, section, base, header = read_definition(path)
            document = Document(path, data, kind='caption')
            records = []
            for index in range(header[3]):
                relative = header[4] + index * 24
                context = texture_reference(data, base, relative, sections[section][2], 109)
                for language_index, key in enumerate(contexts[context]):
                    label = f'{path.stem}_{index + 1}'
                    if len(contexts[context]) == 5:
                        label += ' · ' + ('UK', 'FR', 'SP', 'GE', 'IT')[language_index]
                    record = CaptionRecord(document, len(records) + 1, base + relative, textures[key], key, 0, label)
                    records.append(record)
            self.documents.append(document)
            self.records.extend(records)
            self.tables[header[1]] = records
        if not self.documents:
            raise LayoutError('error_no_records')
        self.textures = sorted({record.texture for record in self.records} or set(self.texture_names.values()), key=str.casefold)

    def load_ps3(self, source, elf, loader):
        api = ps3_module('sotc_tables')
        self.context = api.Context(elf, loader)
        self.root = source.parent if source.is_file() else source
        folder = source / 'spritemenu_parts' if source.is_dir() and (source / 'spritemenu_parts').is_dir() else source
        paths = [source] if source.is_file() else sorted(folder.rglob('*.bin'))
        native = {Path(row['file']).name: row for row, _ in self.context.tables if row['type'] == 'spritemenu_parts'}
        self.texture_names = dict(self.context.texture_paths)
        self.documents, self.records, self.tables = [], [], {}
        for path in paths:
            if path.name not in native:
                continue
            table = api.read_table(path, self.context)
            document = Document(path, table.data, platform='ps3', context=self.context)
            self.documents.append(document)
            records = self.ps3_records(document, table)
            self.records.extend(records)
            self.tables[table.key] = records
        caption_folder = source / 'sprite_caption_table' if source.is_dir() else source.parent
        if source.is_dir() and source.name == 'sprite_caption_table':
            caption_folder = source
        elif source.is_dir() and source.name == 'spritemenu_parts':
            caption_folder = source.parent / 'sprite_caption_table'
        caption_rows = {Path(row['file']).name: row for row, _ in self.context.tables if row['type'] == 'sprite_caption_table'}
        caption_paths = [source] if source.is_file() else sorted(caption_folder.glob('*.bin'))
        for path in caption_paths:
            row = caption_rows.get(path.name)
            if row is None:
                continue
            data = path.read_bytes()
            if len(data) != int(row['record_count']) * 28:
                raise LayoutError('error_record_bounds')
            document = Document(path, data, platform='ps3', context=self.context, kind='caption')
            records = []
            for index in range(int(row['record_count'])):
                offset = index * 28
                context_key = self.context.reference(struct.unpack_from('>I', data, offset)[0])
                context_row, payload = next((r, b) for r, b in self.context.tables if r['type'] == 'tex_context' and int(r['hash'], 16) == context_key)
                candidates = (self.root / context_row['file'], self.root / Path(context_row['file']).name)
                context_path = next((p for p in candidates if p.is_file()), None)
                if context_path:
                    payload = context_path.read_bytes()
                key = self.context.reference(struct.unpack_from('>I', payload)[0])
                texture = self.texture_names[key]
                records.append(CaptionRecord(document, index + 1, offset, texture, key, 0, f'{path.stem}_{index + 1}'))
            self.documents.append(document)
            self.records.extend(records)
            self.tables[int(row['hash'], 16)] = records
        if not self.documents:
            raise LayoutError('error_no_bin_records')
        if self.context is not None:
            for row, payload in self.context.tables:
                if row['type'] == 'spritemenu_parts' and int(row['hash'], 16) not in self.tables:
                    candidates = (self.root / row['file'], self.root / Path(row['file']).name)
                    sibling = next((path for path in candidates if path.is_file()), None)
                    if sibling is not None:
                        table = api.read_table(sibling, self.context)
                    else:
                        keys = [self.context.reference(struct.unpack_from('>I', payload, i * 144)[0]) for i in range(int(row['record_count']))]
                        table = api.Table(self.root / row['file'], payload, 'ps3', row['name'], int(row['hash'], 16), int(row['record_count']), 0, self.context, keys)
                    document = Document(table.path, table.data, platform='ps3', context=self.context)
                    self.tables[table.key] = self.ps3_records(document, table)
        fragments = {record.fragment_hash for records in self.tables.values() for record in records}
        names = {}
        for match in re.finditer(rb'[A-Za-z_][A-Za-z0-9_]{1,127}\x00', self.context.elf.data):
            name = match[0][:-1].decode('ascii')
            key = hash_name(name)
            if key in fragments:
                names.setdefault(key, set()).add(name)
        for records in self.tables.values():
            for record in records:
                candidates = names.get(record.fragment_hash, ())
                if len(candidates) == 1:
                    record.name = next(iter(candidates))
        self.textures = sorted({record.texture for record in self.records} or set(self.texture_names.values()), key=str.casefold)

    def ps3_records(self, document, table):
        records = []
        for index, key in enumerate(table.textures):
            texture = self.texture_names.setdefault(key, self.context.names.get(key, f'0x{key:08X}'))
            record = Record(document, index + 1, index * 144, texture, key, table.fragment(index))
            if not all(math.isfinite(record.value(name)) for name in FIELDS):
                raise LayoutError('error_non_finite')
            records.append(record)
        return records

    def reload_document(self, document):
        if document.platform == 'ps3':
            old = [record for record in self.records if record.document is document]
            for record in old:
                if not all(math.isfinite(record.value(name)) for name in EDIT_FIELDS):
                    raise LayoutError('error_non_finite')
            return old
        data, sections, section, base, header = read_definition(document.path, document.data)
        records = []
        record_names = names_by_offset(data, document.path.stem)
        for index in range(header[3]):
            offset = header[4] + index * 128
            if offset + 128 > sections[section][2]:
                raise LayoutError('error_record_bounds')
            key = texture_reference(data, base, offset, sections[section][2])
            records.append(Record(document, index + 1, base + offset, self.texture_names[key], key, struct.unpack_from('<I', data, base + offset + 4)[0], record_names.get(base + offset, '')))
        by_document = {id(item): [] for item in self.documents}
        for record in self.records:
            by_document[id(record.document)].append(record)
        by_document[id(document)] = records
        self.records = [record for item in self.documents for record in by_document[id(item)]]
        self.tables[header[1]] = records
        self.textures = sorted({record.texture for record in self.records} or set(self.texture_names.values()), key=str.casefold)
        return records

    def validate_record_name(self, document, name):
        if not isinstance(name, str) or not name or any(ord(char) < 33 or ord(char) > 126 for char in name) or name == 'NULL':
            raise LayoutError('error_fragment_name')
        key = hash_name(name)
        for record in self.records:
            if record.document is document and record.fragment_hash == key:
                if record.name != name:
                    raise LayoutError('error_fragment_collision')
        return key

    def create_record(self, document, texture, name=None, template=None):
        if document.kind == 'caption':
            raise LayoutError('error_caption_structure')
        if self.platform == 'ps3':
            raise LayoutError('error_ps3_structure')
        from record_structure import blank_record, resize_records
        if document not in self.documents:
            raise LayoutError('error_record_bounds')
        records = [record for record in self.records if record.document is document]
        if template is not None and template not in records:
            raise LayoutError('error_record_bounds')
        key = next((key for key, name in self.texture_names.items() if name == texture), None)
        if key is None:
            raise LayoutError('error_reference')
        if name is None and template is not None:
            name = template.name
        fragment_hash = self.validate_record_name(document, name)
        data = document.build()
        row = data[template.offset:template.offset + 128] if template is not None else blank_record()
        output = resize_records(data, list(range(len(records))) + [None], row, key, fragment_hash, template.index - 1 if template is not None else None)
        from record_names import add_export
        output = add_export(output, document.path.stem, name, len(records))
        document.working = output
        document.edits.clear()
        return self.reload_document(document)[-1]

    def delete_record(self, record):
        if isinstance(record, CaptionRecord):
            raise LayoutError('error_caption_structure')
        if self.platform == 'ps3':
            raise LayoutError('error_ps3_structure')
        from record_structure import resize_records
        if record not in self.records:
            raise LayoutError('error_record_bounds')
        document = record.document
        records = [item for item in self.records if item.document is document]
        sources = [i for i in range(len(records)) if i != record.index - 1]
        output = resize_records(document.build(), sources)
        document.working = output
        document.edits.clear()
        return self.reload_document(document)

    @property
    def dirty_documents(self):
        return [document for document in self.documents if document.dirty]

    def for_texture(self, texture):
        return [record for record in self.records if record.texture == texture]

    def save(self):
        documents = self.dirty_documents
        for document in documents:
            document.check_source()
        for document in documents:
            document.save()
        return len(documents)

    def save_copies(self, folder):
        folder = Path(folder).resolve()
        documents = self.dirty_documents
        targets = [(document, folder / document.path.relative_to(self.root)) for document in documents]
        for document, target in targets:
            if target == document.path.resolve() or target.exists():
                raise OutputExistsError('error_output_exists', path=target)
        for document, target in targets:
            atomic_write(target, document.build())
        return len(targets)


CROP_FIELDS = frozenset(('u', 'v', 'width', 'height'))
LINKED_DELTA_FIELDS = frozenset(('position_x', 'position_y', 'scale_x', 'scale_y'))


class EditGroup:
    def __init__(self, selected, records, compensate_uv=False, compensate_width=False):
        self.selected = selected
        self.records = list(records)
        self.compensate_uv = compensate_uv
        self.compensate_width = compensate_width
        documents = {id(record.document): record.document for record in self.records}
        self.before = [(document, document.snapshot()) for document in documents.values()]

    def update(self, values):
        current = [(document, document.snapshot()) for document, _ in self.before]
        crop = {name: value for name, value in values.items() if name in CROP_FIELDS}
        delta = {}
        for name, value in values.items():
            if name in LINKED_DELTA_FIELDS:
                delta[name] = float(value) - self.selected.value(name)
        try:
            for record in self.records:
                if record is self.selected:
                    linked = dict(values)
                else:
                    linked = dict(crop)
                    linked.update({name: record.value(name) + offset for name, offset in delta.items()})
                dx = dy = 0.0
                if self.compensate_uv:
                    dx = (float(crop.get('u', record.value('u'))) - record.value('u')) * record.value('scale_x')
                    dy = (float(crop.get('v', record.value('v'))) - record.value('v')) * record.value('scale_y')
                if self.compensate_width and 'width' in crop:
                    dx += (float(crop['width']) - record.value('width')) * record.value('scale_x')
                if dx:
                    linked['position_x'] = linked.get('position_x', record.value('position_x')) + dx
                if dy:
                    linked['position_y'] = linked.get('position_y', record.value('position_y')) + dy
                record.update(linked)
        except Exception:
            for document, edits in current:
                document.edits = edits
            raise

    def reset(self):
        if isinstance(self.selected, CaptionRecord):
            for record in self.records:
                for name in CAPTION_FIELDS:
                    record.document.edits.pop(record.caption_offset(name), None)
            return
        defaults = {}
        for name in LINKED_DELTA_FIELDS:
            offset = self.selected.field_offset(FIELDS[name])
            defaults[name] = struct.unpack_from(self.selected.document.endian + 'f', self.selected.document.data, offset)[0]
        self.update(defaults)
        for record in self.records:
            for name, offset in EDIT_FIELDS.items():
                if record is self.selected or name in CROP_FIELDS:
                    record.document.edits.pop(record.field_offset(offset), None)

    def restore(self):
        for document, edits in self.before:
            document.edits = dict(edits)
