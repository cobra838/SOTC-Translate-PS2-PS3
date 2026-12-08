"""Export native SOTC PS3 resource tables from a decrypted ELF.

Each .bin contains the original big-endian record array. tables.csv retains
native headers and addresses. Packing replaces record arrays in a copy of the
matching original ELF. Record counts, pointers and sizes are not relocated.
"""
from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
import hashlib
from pathlib import Path, PurePosixPath
import re
import struct
import sys


@dataclass
class Segment:
    address: int
    offset: int
    file_size: int
    memory_size: int
    flags: int


class Elf:
    def __init__(self, path):
        self.path = Path(path)
        self.data = self.path.read_bytes()
        if self.data[:6] != b'\x7fELF\x02\x02' or len(self.data) < 64:
            raise ValueError('Expected a decrypted ELF64 big-endian file')
        if struct.unpack_from('>H', self.data, 18)[0] != 21:
            raise ValueError('Expected PowerPC64')
        phoff = struct.unpack_from('>Q', self.data, 32)[0]
        stride, count = struct.unpack_from('>HH', self.data, 54)
        if stride < 56 or phoff + count * stride > len(self.data):
            raise ValueError('Invalid ELF program headers')
        self.segments = []
        for i in range(count):
            kind, flags, offset, address, _, size, memory, _ = struct.unpack_from('>II6Q', self.data, phoff + i * stride)
            if kind == 1:
                if size > memory or offset + size > len(self.data):
                    raise ValueError('Invalid ELF load segment')
                self.segments.append(Segment(address, offset, size, memory, flags))

    def locate(self, address, size):
        if size < 0:
            raise ValueError('Negative data size')
        for segment in self.segments:
            if segment.address <= address and address + size <= segment.address + segment.memory_size:
                relative = address - segment.address
                offset = segment.offset + relative if relative + size <= segment.file_size else None
                return segment, relative, offset
        raise ValueError(f'Unmapped ELF address 0x{address:X}, size 0x{size:X}')

    def offset(self, address, size):
        _, _, offset = self.locate(address, size)
        if offset is None:
            raise ValueError(f'Address 0x{address:X} is zero-filled memory')
        return offset

    def read(self, address, size):
        if not size:
            return b''
        segment, relative, _ = self.locate(address, size)
        stored = max(0, min(size, segment.file_size - relative))
        at = segment.offset + relative
        return self.data[at:at + stored] + bytes(size - stored)

    def string(self, address):
        try:
            segment, relative, at = self.locate(address, 1)
        except ValueError:
            return None
        if at is None:
            return None
        limit = min(at + 512, segment.offset + segment.file_size)
        end = self.data.find(b'\0', at, limit)
        if end < 0:
            return None
        try:
            return self.data[at:end].decode('ascii')
        except UnicodeDecodeError:
            return None

    def function(self, address):
        if not address:
            return True
        try:
            code, toc = struct.unpack('>2I', self.read(address, 8))
            segment, _, _ = self.locate(code, 4)
            self.locate(toc, 1)
            return bool(segment.flags & 1)
        except ValueError:
            return False

    def definitions(self):
        result = []
        seen = set()
        for segment in self.segments:
            if not segment.flags & 2:
                continue
            for at in range(segment.offset, segment.offset + segment.file_size - 47, 4):
                head = struct.unpack_from('>12I', self.data, at)
                stride, count, array = head[3], head[10], head[11]
                if not 0 < stride <= 65536 or not 0 < count <= 50000:
                    continue
                name = self.string(head[0])
                if name is None or re.fullmatch(r'[a-z][a-z0-9_]{2,60}', name) is None:
                    continue
                if not self.function(head[1]) or not self.function(head[2]):
                    continue
                address = segment.address + at - segment.offset
                try:
                    pointers = struct.unpack(f'>{count}I', self.read(array, count * 4))
                    tables = []
                    for pointer in pointers:
                        header = self.read(pointer, 40)
                        values = struct.unpack('>10I', header)
                        table_name = self.string(values[0])
                        if values[2] != address or not table_name:
                            raise ValueError('Registry type or name mismatch')
                        size = values[3] * stride
                        if size:
                            self.locate(values[4], size)
                        tables.append(dict(name=table_name, header_address=pointer, header=header, count=values[3], address=values[4]))
                except (ValueError, struct.error):
                    continue
                if address not in seen:
                    seen.add(address)
                    result.append(dict(name=name, address=address, stride=stride, tables=tables))
        if not result:
            raise ValueError('No native definition registries found')
        return result


COLUMNS = ('type', 'name', 'hash', 'record_count', 'record_size', 'descriptor_address', 'header_address', 'header_file_offset', 'records_address', 'records_file_offset', 'storage', 'file', 'sha256', 'header_hex')


def safe_name(name):
    result = ''.join(f'%{ord(c):02X}' if c in '<>:"/\\|?*%' or ord(c) < 32 else c for c in name)
    while result.endswith((' ', '.')):
        result = result[:-1] + f'%{ord(result[-1]):02X}'
    if result.split('.')[0].upper() in {'CON', 'PRN', 'AUX', 'NUL'} | {f'{p}{i}' for p in ('COM', 'LPT') for i in range(1, 10)}:
        result = '%' + f'{ord(result[0]):02X}' + result[1:]
    return result


def entries(elf):
    used = set()
    for definition in elf.definitions():
        for table in definition['tables']:
            size = definition['stride'] * table['count']
            payload = elf.read(table['address'], size)
            offset = None
            if size:
                try:
                    offset = elf.offset(table['address'], size)
                except ValueError:
                    pass
            filename = f"{definition['name']}/{safe_name(table['name'])}.bin"
            if filename.casefold() in used:
                filename = f"{definition['name']}/_variants/{table['header_address']:08X}/{safe_name(table['name'])}.bin"
            if filename.casefold() in used:
                raise ValueError('Duplicate table address')
            used.add(filename.casefold())
            row = {}
            row['type'] = definition['name']
            row['name'] = table['name']
            row['hash'] = f"0x{struct.unpack_from('>I', table['header'], 4)[0]:08X}"
            row['record_count'] = str(table['count'])
            row['record_size'] = str(definition['stride'])
            row['descriptor_address'] = f"0x{definition['address']:X}"
            row['header_address'] = f"0x{table['header_address']:X}"
            row['header_file_offset'] = f"0x{elf.offset(table['header_address'], 40):X}"
            row['records_address'] = f"0x{table['address']:X}"
            row['records_file_offset'] = '' if offset is None else f'0x{offset:X}'
            row['storage'] = 'empty' if not size else 'file' if offset is not None else 'zero_fill'
            row['file'] = filename
            row['sha256'] = hashlib.sha256(payload).hexdigest()
            row['header_hex'] = table['header'].hex()
            yield row, payload


def member(folder, name):
    parts = PurePosixPath(name).parts
    if not parts or PurePosixPath(name).is_absolute() or any(p in ('.', '..') or ':' in p or '\\' in p for p in parts):
        raise ValueError(f'Unsafe table path: {name}')
    return folder.joinpath(*parts)


def unpack(source, output):
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        raise ValueError('Output must be a new or empty folder')
    elf = Elf(source)
    rows = list(entries(elf))
    output.mkdir(parents=True, exist_ok=True)
    for row, payload in rows:
        path = member(output, row['file'])
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)
    with (output / 'tables.csv').open('w', encoding='utf-8', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=COLUMNS, lineterminator='\n')
        writer.writeheader()
        writer.writerows(row for row, _ in rows)
    (output / 'source.sha256').write_text(hashlib.sha256(elf.data).hexdigest() + '\n', encoding='ascii', newline='\n')
    print(f'Exported {len(rows)} tables in {len(set(row["type"] for row, _ in rows))} types to {output}')


def rebuild(folder, source):
    elf = Elf(source)
    expected_hash = (folder / 'source.sha256').read_text(encoding='ascii').strip()
    if hashlib.sha256(elf.data).hexdigest() != expected_hash:
        raise ValueError('Original ELF does not match this export')
    expected = list(entries(elf))
    with (folder / 'tables.csv').open(encoding='utf-8', newline='') as stream:
        actual = list(csv.DictReader(stream))
    if actual != [row for row, _ in expected]:
        raise ValueError('tables.csv must match the original ELF export')
    result = bytearray(elf.data)
    edits = []
    changed = 0
    for row, original in expected:
        data = member(folder, row['file']).read_bytes()
        if len(data) != len(original):
            raise ValueError(f"Table size changed: {row['file']}")
        if data == original:
            continue
        if row['storage'] != 'file':
            raise ValueError(f"Cannot patch zero-filled memory: {row['file']}")
        offset = int(row['records_file_offset'], 16)
        end = offset + len(data)
        for previous_offset, previous_end, previous_data, previous_name in edits:
            low, high = max(offset, previous_offset), min(end, previous_end)
            if low < high and data[low - offset:high - offset] != previous_data[low - previous_offset:high - previous_offset]:
                raise ValueError(f"Conflicting edits in shared records: {previous_name} and {row['file']}")
        edits.append((offset, end, data, row['file']))
        result[offset:end] = data
        changed += 1
    return bytes(result), changed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    command = commands.add_parser('unpack')
    command.add_argument('source', type=Path)
    command.add_argument('output', type=Path)
    for name in ('pack', 'verify'):
        command = commands.add_parser(name)
        command.add_argument('folder', type=Path)
        command.add_argument('source', type=Path, help='matching original decrypted ELF')
        if name == 'pack':
            command.add_argument('output', type=Path)
    args = parser.parse_args()
    try:
        if args.command == 'unpack':
            unpack(args.source, args.output)
        else:
            if args.command == 'pack' and args.output.resolve() == args.source.resolve():
                raise ValueError('Output must differ from the original ELF')
            if args.command == 'pack' and args.output.exists():
                raise FileExistsError(args.output)
            data, changed = rebuild(args.folder, args.source)
            if args.command == 'verify':
                if changed:
                    raise ValueError(f'{changed} tables differ from the original')
                print('All exported tables match. Rebuilt ELF is byte-identical.')
            else:
                args.output.parent.mkdir(parents=True, exist_ok=True)
                with args.output.open('xb') as stream:
                    stream.write(data)
                print(f'Created {args.output}. Changed tables: {changed}')
    except (OSError, ValueError, struct.error) as error:
        parser.exit(1, f'Error: {error}\n')


if __name__ == '__main__':
    main()
