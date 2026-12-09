"""Read, edit and resize SpriteMenuPartsDef XFFs.

Definition/reference decoding follows doc/ps2-subtitle_layout.py.
The 128-byte menu record layout follows doc/ps2-menu_layout.py.
"""
from dataclasses import dataclass, field
import math
from pathlib import Path
import struct
import tempfile
import os
from record_names import hash_name, names_by_offset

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


def texture_reference(data, base, offset, section_size):
    word = struct.unpack_from('<I', data, base + offset)[0]
    cell = offset - (word & 0x3FFFF)
    if cell < 0 or cell + 12 > section_size:
        raise LayoutError('error_reference')
    _, key, kind = struct.unpack_from('<III', data, base + cell)
    if kind & 0x7FF != 1:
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
        return struct.unpack('<f', self.edits.get(offset, self.data[offset:offset + 4]))[0]

    def patch(self, offset, value):
        value = float(value)
        if not math.isfinite(value):
            raise LayoutError('error_finite')
        packed = struct.pack('<f', value)
        if not math.isfinite(struct.unpack('<f', packed)[0]):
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

    def value(self, name):
        return self.document.number(self.offset + EDIT_FIELDS[name])

    @property
    def rect(self):
        return tuple(self.value(name) for name in ('u', 'v', 'width', 'height'))

    @property
    def dirty(self):
        return (self.document.working is not None and self.document.working != self.document.original) or any(self.offset <= offset < self.offset + 128 for offset in self.document.edits)

    def update(self, values):
        previous = self.document.snapshot()
        try:
            for name, value in values.items():
                if name in COLOR_FIELDS:
                    value = float(value)
                    if math.isfinite(value):
                        value = max(0.0, min(255.0, value))
                self.document.patch(self.offset + EDIT_FIELDS[name], value)
        except Exception:
            self.document.edits = previous
            raise


class Project:
    def __init__(self, folder):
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
        if not self.documents:
            raise LayoutError('error_no_records')
        self.textures = sorted({record.texture for record in self.records} or set(self.texture_names.values()), key=str.casefold)

    def reload_document(self, document):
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
    def __init__(self, selected, records):
        self.selected = selected
        self.records = list(records)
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
                    record.update(values)
                else:
                    linked = dict(crop)
                    linked.update({name: record.value(name) + offset for name, offset in delta.items()})
                    record.update(linked)
        except Exception:
            for document, edits in current:
                document.edits = edits
            raise

    def reset(self):
        defaults = {}
        for name in LINKED_DELTA_FIELDS:
            offset = self.selected.offset + FIELDS[name]
            defaults[name] = struct.unpack_from('<f', self.selected.document.data, offset)[0]
        self.update(defaults)
        for record in self.records:
            for name, offset in EDIT_FIELDS.items():
                if record is self.selected or name in CROP_FIELDS:
                    record.document.edits.pop(record.offset + offset, None)

    def restore(self):
        for document, edits in self.before:
            document.edits = dict(edits)
