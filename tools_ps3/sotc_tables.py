"""Inspect, export, rebuild and transfer SOTC menu tables between PS2 XFF and PS3 BIN."""
from __future__ import annotations

import argparse
from collections import defaultdict
import configparser
from dataclasses import dataclass
import hashlib
import importlib.util
import math
from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parents[1]
FIELDS = {
    'flags': (0x10, 0x14, 'I'), 'menu_id': (0x14, 0x18, 'i'),
    'submenu': (0x18, 0x1C, 'i'), 'position_x': (0x1C, 0x20, 'f'),
    'position_y': (0x20, 0x24, 'f'), 'scale_x': (0x24, 0x28, 'f'),
    'scale_y': (0x28, 0x2C, 'f'), 'u': (0x2C, 0x30, 'f'),
    'v': (0x30, 0x34, 'f'), 'width': (0x34, 0x38, 'f'),
    'height': (0x38, 0x3C, 'f'), 'red': (0x3C, 0x40, 'f'),
    'green': (0x40, 0x44, 'f'), 'blue': (0x44, 0x48, 'f'),
    'alpha': (0x48, 0x4C, 'f'), 'rotation': (0x4C, 0x50, 'f'),
}
HORIZONTAL = {'u', 'width', 'position_x', 'scale_x'}
VERTICAL = {'v', 'height', 'position_y', 'scale_y'}


def xff_api():
    path = ROOT / 'tools_ps2/xff_editor/model.py'
    spec = importlib.util.spec_from_file_location('_sotc_table_xff', path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class Context:
    def __init__(self, path=None, loader=None):
        self.elf = None
        self.tables = []
        self.headers = {}
        self.names = {}
        self.texture_paths = {}
        if path:
            from sotc_self import Elf, entries, source_elf
            data, _ = source_elf(path, loader=loader)
            self.elf = Elf(data)
            self.tables = list(entries(self.elf))
            for row, payload in self.tables:
                self.headers[int(row['header_address'], 16)] = row
                self.names[int(row['hash'], 16)] = row['name']
                if row['type'] == 'texlist_def' and len(payload) >= 4:
                    self.texture_paths[int(row['hash'], 16)] = self.elf.string(struct.unpack_from('>I', payload)[0]) or ''

    def reference(self, pointer):
        if not pointer:
            return 0
        header, key, _ = struct.unpack('>3I', self.elf.read(pointer, 12))
        row = self.headers.get(header)
        if row is None or int(row['hash'], 16) != key:
            raise ValueError(f'Unresolved native reference 0x{pointer:X}')
        return key


@dataclass
class Table:
    path: Path
    data: bytes
    platform: str
    name: str
    key: int
    count: int
    start: int
    context: Context
    textures: list

    @property
    def stride(self):
        return 128 if self.platform == 'ps2' else 144

    @property
    def endian(self):
        return '<' if self.platform == 'ps2' else '>'

    def offset(self, index, field):
        left, right, _ = FIELDS[field]
        return self.start + index * self.stride + (left if self.platform == 'ps2' else right)

    def fragment(self, index):
        return struct.unpack_from(self.endian + 'I', self.data, self.start + index * self.stride + (4 if self.platform == 'ps2' else 8))[0]

    def value(self, index, field):
        return struct.unpack_from(self.endian + FIELDS[field][2], self.data, self.offset(index, field))[0]

    def identities(self):
        counts = defaultdict(int)
        result = []
        for index in range(self.count):
            key = self.fragment(index)
            counts[key] += 1
            result.append((key, counts[key]))
        return result


def read_table(path, context=None, definitions=None):
    data = path.read_bytes()
    context = context or Context()
    if data[:4] == b'xff2':
        api = xff_api()
        _, sections, section, base, header = api.read_definition(path, data)
        # The PS2 SpriteMenuPartsDef type hash, from the original definition.
        if header[2] != 1505691817:
            raise ValueError('Expected a SpriteMenuPartsDef XFF (type_106)')
        name = data[base + header[0]:data.index(b'\0', base + header[0])].decode('ascii')
        count, start = header[3], base + header[4]
        if count and (start < base or start + count * 128 > base + sections[section][2]):
            raise ValueError('Menu records exceed the XFF section')
        if definitions:
            for candidate in definitions.rglob('*.xff'):
                _, _, _, other_base, other_header = api.read_definition(candidate)
                other_data = candidate.read_bytes()
                at = other_base + other_header[0]
                context.names[other_header[1]] = other_data[at:other_data.index(b'\0', at)].decode('ascii')
        textures = [api.texture_reference(data, base, header[4] + i * 128, sections[section][2]) for i in range(count)]
        return Table(path, data, 'ps2', name, header[1], count, start, context, textures)
    if path.suffix.lower() != '.bin':
        raise ValueError('Expected an XFF or native BIN table')
    if context.elf is None:
        raise ValueError('BIN needs --elf (matching ELF or SELF) to identify its native table')
    candidates = [(row, payload) for row, payload in context.tables if row['type'] == 'spritemenu_parts' and Path(row['file']).name == path.name]
    if len(candidates) != 1:
        raise ValueError(f'Expected one native menu table named {path.name}, found {len(candidates)}')
    row, original = candidates[0]
    if len(data) != len(original):
        raise ValueError('BIN size differs from its source ELF table')
    # Native pointers and uninterpreted bytes must belong to this exact ELF.
    mask = bytearray(len(data))
    for i in range(int(row['record_count'])):
        for _, right, _ in FIELDS.values():
            mask[i * 144 + right:i * 144 + right + 4] = b'\x01' * 4
    if any(x != y and not mask[i] for i, (x, y) in enumerate(zip(data, original))):
        raise ValueError('BIN references or unknown bytes differ from this ELF. Use the matching version.')
    textures = [context.reference(struct.unpack_from('>I', data, i * 144)[0]) for i in range(int(row['record_count']))]
    return Table(path, data, 'ps3', row['name'], int(row['hash'], 16), int(row['record_count']), 0, context, textures)


def number(value, field):
    if FIELDS[field][2] == 'f':
        if math.isfinite(value):
            return format(value, '.9g')
        return 'bits:0x' + struct.pack('>f', value).hex()
    return f'0x{value:08X}' if field == 'flags' else str(value)


def document(table):
    config = configparser.ConfigParser(interpolation=None)
    config.optionxform = str
    config[table.name] = {'format': 'sotc-menu-table-v1', 'platform': table.platform, 'hash': f'0x{table.key:08X}', 'records': str(table.count), 'template_sha256': hashlib.sha256(table.data).hexdigest()}
    for i in range(table.count):
        key = table.textures[i]
        record = {'fragment_hash': f'0x{table.fragment(i):08X}', 'texture_hash': f'0x{key:08X}', 'texture_table': table.context.names.get(key, '')}
        for field in FIELDS:
            value = table.value(i, field)
            if FIELDS[field][2] == 'f' and not math.isfinite(value):
                bits = struct.unpack_from(table.endian + 'I', table.data, table.offset(i, field))[0]
                record[field] = f'bits:0x{bits:08X}'
            else:
                record[field] = number(value, field)
        config[str(i + 1)] = record
    return config


def load_document(path):
    return parse_document(path.read_text(encoding='utf-8-sig'))


def parse_document(contents):
    config = configparser.ConfigParser(interpolation=None, strict=True)
    config.optionxform = str
    config.read_string(contents)
    if config.defaults() or not config.sections():
        raise ValueError('Missing table section or unexpected DEFAULT values')
    name = config.sections()[0]
    header = config[name]
    required = {'format', 'platform', 'hash', 'records', 'template_sha256'}
    if set(header) != required or header['format'] != 'sotc-menu-table-v1':
        raise ValueError('Invalid table header')
    count = int(header['records'])
    if count < 0 or config.sections()[1:] != [str(i + 1) for i in range(count)]:
        raise ValueError('Record sections must match the original count and order')
    for i in range(count):
        if set(config[str(i + 1)]) != set(FIELDS) | {'fragment_hash', 'texture_hash', 'texture_table'}:
            raise ValueError(f'Unexpected or missing fields in record {i + 1}')
    return config


def parse_value(text, field):
    if FIELDS[field][2] != 'f':
        return int(text, 0)
    if text.startswith('bits:'):
        bits = int(text[5:], 0)
        if not 0 <= bits <= 0xFFFFFFFF:
            raise ValueError('Float bits must be a uint32')
        return ('bits', bits)
    value = float(text)
    if not math.isfinite(value):
        raise ValueError('Use bits:0xXXXXXXXX for a non-finite float')
    return value


def selected(text, allowed):
    names = {name.strip() for name in text.split(',') if name.strip()}
    if not names or names - allowed:
        raise ValueError(f'Expected fields from: {", ".join(sorted(allowed))}')
    return names


def scaling(args):
    sizes = (args.source_width, args.source_height, args.canvas_width, args.canvas_height)
    if args.auto_scale is None:
        if args.records:
            raise ValueError('--records requires --auto-scale')
        if any(value is not None for value in sizes):
            raise ValueError('Canvas dimensions require --auto-scale with an explicit field list')
        return {}, {}
    fields = selected(args.auto_scale, HORIZONTAL | VERTICAL)
    if any(value is None or value <= 0 for value in sizes):
        raise ValueError('Scaling requires positive --source-width, --source-height, --canvas-width and --canvas-height')
    sx, sy = sizes[2] / sizes[0], sizes[3] / sizes[1]
    factors = {field: sx if field in HORIZONTAL else sy for field in fields}
    records = None
    if args.records:
        records = {int(value) for value in args.records.split(',')}
        if not records or min(records) < 1:
            raise ValueError('--records uses one-based positive record numbers')
    return factors, records


def scaled(value, field, index, factors, records):
    if field not in factors or (records is not None and index + 1 not in records):
        return value
    if isinstance(value, tuple):
        raise ValueError('Cannot scale non-finite float bits')
    result = value * factors[field]
    if not math.isfinite(result):
        raise ValueError('Scaled value must be finite')
    return result


def patch(data, table, index, field, value):
    if isinstance(value, tuple):
        packed = struct.pack(table.endian + 'I', value[1])
    else:
        packed = struct.pack(table.endian + FIELDS[field][2], value)
        if FIELDS[field][2] == 'f' and not math.isfinite(struct.unpack(table.endian + 'f', packed)[0]):
            raise ValueError('Value does not fit a finite float32')
    offset = table.offset(index, field)
    data[offset:offset + 4] = packed


def build(config, target, args):
    name = config.sections()[0]
    h = config[name]
    if name != target.name or int(h['hash'], 0) != target.key or int(h['records']) != target.count or h['platform'] != target.platform:
        raise ValueError('TXT and target template identify different tables')
    if h['template_sha256'] != hashlib.sha256(target.data).hexdigest():
        raise ValueError('TXT requires the exact original template it was exported from')
    factors, records = scaling(args)
    if records and max(records) > target.count:
        raise ValueError('--records exceeds the table count')
    output = bytearray(target.data)
    for i in range(target.count):
        record = config[str(i + 1)]
        if int(record['fragment_hash'], 0) != target.fragment(i) or int(record['texture_hash'], 0) != target.textures[i]:
            raise ValueError(f'Record {i + 1}: identity and resource references cannot be changed by field editing')
        expected_name = target.context.names.get(target.textures[i], '')
        if record['texture_table'] != expected_name:
            raise ValueError(f'Record {i + 1}: texture_table is a reference label, not an editable field')
        for field in FIELDS:
            value = parse_value(record[field], field)
            patch(output, target, i, field, scaled(value, field, i, factors, records))
    return bytes(output)


def transfer(source, target, args):
    if source.name != target.name or source.key != target.key:
        raise ValueError('Source and target must identify the same table')
    fields = selected(args.fields, set(FIELDS))
    factors, records = scaling(args)
    if set(factors) - fields:
        raise ValueError('Scaled fields must also be selected by --fields')
    source_ids, target_ids = source.identities(), target.identities()
    def included(table, i):
        wanted = getattr(args, 'texture', None)
        if wanted is None:
            return True
        key = table.textures[i]
        if not table.context.names and not table.context.texture_paths:
            raise ValueError('--texture needs reference names from ELF or --definitions')
        name = table.context.names.get(key, '')
        path = table.context.texture_paths.get(key, '')
        return wanted in (name, path, Path(path).stem)
    source_selected = {identity: i for i, identity in enumerate(source_ids) if included(source, i)}
    target_selected = {identity for i, identity in enumerate(target_ids) if included(target, i)}
    if not source_selected or not target_selected:
        raise ValueError('No matching records for the selected texture')
    lookup = source_selected
    missing = target_selected - source_selected.keys()
    extra = source_selected.keys() - target_selected
    if (missing or extra) and not args.allow_unmatched:
        raise ValueError(f'Unmatched record identities: source-only {len(extra)}, target-only {len(missing)}. Review or use --allow-unmatched.')
    if records and max(records) > target.count:
        raise ValueError('--records exceeds the target count')
    output = bytearray(target.data)
    matched = 0
    for i, identity in enumerate(target_ids):
        if identity not in lookup or identity not in target_selected:
            continue
        j = lookup[identity]
        matched += 1
        for field in fields:
            value = source.value(j, field)
            if FIELDS[field][2] == 'f' and not math.isfinite(value):
                value = ('bits', struct.unpack_from(source.endian + 'I', source.data, source.offset(j, field))[0])
            patch(output, target, i, field, scaled(value, field, i, factors, records))
    print(f'Matched records: {matched}. Source-only: {len(extra)}. Target-only unchanged: {len(missing)}.')
    return bytes(output)


def write(path, data, overwrite=False):
    if path.exists() and (not overwrite or not path.is_file()):
        raise FileExistsError(f'Output exists: {path}. Use --overwrite.')
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('wb' if overwrite else 'xb') as stream:
        stream.write(data)


def config_bytes(config):
    import io
    stream = io.StringIO()
    config.write(stream)
    return stream.getvalue().encode('utf-8')


def add_scale(parser):
    for flag in ('source-width', 'source-height', 'canvas-width', 'canvas-height'):
        parser.add_argument('--' + flag, type=int)
    parser.add_argument('--auto-scale', metavar='FIELDS')
    parser.add_argument('--records', help='comma-separated target record numbers to scale')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    export = commands.add_parser('unpack', help='export a complete menu table to editable TXT')
    export.add_argument('source', type=Path)
    export.add_argument('output', type=Path)
    pack = commands.add_parser('pack', help='apply a TXT to its original XFF/BIN template')
    pack.add_argument('source', type=Path)
    pack.add_argument('template', type=Path)
    pack.add_argument('output', type=Path)
    convert = commands.add_parser('transfer', help='transfer fields in either direction between XFF and BIN')
    convert.add_argument('source', type=Path)
    convert.add_argument('template', type=Path)
    convert.add_argument('output', type=Path)
    convert.add_argument('--source-elf', type=Path)
    convert.add_argument('--target-elf', type=Path)
    convert.add_argument('--fields', default=','.join(FIELDS))
    convert.add_argument('--allow-unmatched', action='store_true')
    convert.add_argument('--texture', help='transfer only records referencing this texture table, NTO path or texture basename')
    check = commands.add_parser('verify', help='export and rebuild in memory and compare every original byte')
    check.add_argument('source', type=Path)
    info = commands.add_parser('info', help='display the table as TXT without writing files')
    info.add_argument('source', type=Path)
    for command in commands.choices.values():
        command.add_argument('--elf', type=Path, help='matching native ELF or SELF for BIN')
        command.add_argument('--loader', type=Path, help='loader for encrypted NPDRM SELF')
        command.add_argument('--definitions', type=Path, help='PS2 definitions folder for reference names')
        command.add_argument('--overwrite', action='store_true')
        add_scale(command)
    args = parser.parse_args()
    try:
        if hasattr(args, 'output'):
            for key in ('source', 'template', 'elf', 'source_elf', 'target_elf', 'loader'):
                value = getattr(args, key, None)
                if value and args.output.resolve() == value.resolve():
                    raise ValueError('Output must differ from every source and template')
        context = Context(args.elf, args.loader)
        if args.command == 'unpack' and args.output.suffix.lower() != '.txt':
            raise ValueError('unpack output must end in .txt')
        if args.command in ('pack', 'transfer') and args.output.suffix.lower() != args.template.suffix.lower():
            raise ValueError('Output extension must match the target template (.xff or .bin)')
        if args.command == 'transfer':
            source_context = Context(args.source_elf, args.loader) if args.source_elf else context
            target_context = Context(args.target_elf, args.loader) if args.target_elf else context
            source = read_table(args.source, source_context, args.definitions)
            target = read_table(args.template, target_context, args.definitions)
            result = transfer(source, target, args)
            write(args.output, result, args.overwrite)
        elif args.command == 'pack':
            target = read_table(args.template, context, args.definitions)
            write(args.output, build(load_document(args.source), target, args), args.overwrite)
        else:
            table = read_table(args.source, context, args.definitions)
            config = document(table)
            factors, records = scaling(args)
            if records and max(records) > table.count:
                raise ValueError('--records exceeds the table count')
            if args.command == 'verify':
                if factors:
                    raise ValueError('verify compares an unchanged round trip. Omit scaling options.')
                if build(parse_document(config_bytes(config).decode('utf-8')), table, args) != table.data:
                    raise ValueError('Round trip differs from the original')
                print(f'Byte-identical round trip: {table.name}, {table.count} records, {len(table.data)} bytes.')
                return
            for i in range(table.count):
                for field in factors:
                    value = scaled(parse_value(config[str(i + 1)][field], field), field, i, factors, records)
                    config[str(i + 1)][field] = number(value, field)
            result = config_bytes(config)
            if args.command == 'info':
                print(result.decode('utf-8'), end='')
                return
            else:
                write(args.output, result, args.overwrite)
        print(f'Created {args.output}')
    except (OSError, ValueError, KeyError, struct.error, OverflowError, configparser.Error) as error:
        parser.exit(1, f'Error: {error}\n')


if __name__ == '__main__':
    main()
