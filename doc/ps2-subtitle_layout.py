"""Export SOTC PS2 caption records, atlas rectangles and screen coordinates.

Offsets/fields were checked against gamecore.xff .text+0x119B8 and +0x11588,
and kernel.xff iosSetDCViewPort (.text+0x12918). No OCR or filename guessing.
"""
from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from pathlib import Path
import struct

LANGUAGES = {1: 'UK', 2: 'FR', 3: 'SP', 4: 'GE', 5: 'IT'}


@dataclass
class Definition:
    path: Path
    data: bytes
    sections: list
    header: tuple
    section: int

    @property
    def base(self):
        return self.sections[self.section][7]

    @property
    def offset(self):
        return self.header[4]


def read_definition(path):
    data = path.read_bytes()
    if data[:4] != b'xff2':
        raise ValueError(f'Expected XFF2 definition: {path}')
    symbols, strings = struct.unpack_from('<II', data, 84)
    table = struct.unpack_from('<I', data, 92)[0]
    sections = [struct.unpack_from('<8I', data, table + i * 32) for i in range(struct.unpack_from('<I', data, 64)[0])]
    matches = []
    for i in range(struct.unpack_from('<I', data, 36)[0]):
        name_offset, value, size, info, other, section = struct.unpack_from('<IIIBBH', data, symbols + i * 16)
        start = strings + name_offset
        name = data[start:data.index(b'\0', start)].decode('ascii')
        if section and info & 15 == 1 and name.startswith('SH_') and size == 40:
            header = struct.unpack_from('<10I', data, sections[section][7] + value)
            matches.append(Definition(path, data, sections, header, section))
    if len(matches) != 1:
        raise ValueError(f'Expected one SH definition: {path}')
    return matches[0]


def index_definitions(root, kind):
    result = {}
    for path in sorted((root / '_definitions' / f'type_{kind:03}').glob('*.xff')):
        definition = read_definition(path)
        key = definition.header[1]
        if key in result:
            raise ValueError(f'Duplicate SH hash: {key:#x}')
        result[key] = definition
    if not result:
        raise ValueError(f'No definitions of type {kind}')
    return result


def reference(definition, offset, expected_kind):
    word = struct.unpack_from('<I', definition.data, definition.base + offset)[0]
    cell = offset - (word & 0x3FFFF)
    if cell < 0 or cell + 12 > definition.sections[definition.section][2]:
        raise ValueError(f'Invalid relative reference in {definition.path}')
    _, name_hash, kind = struct.unpack_from('<III', definition.data, definition.base + cell)
    if kind & 0x7FF != expected_kind:
        raise ValueError(f'Expected reference type {expected_kind}, found {kind & 0x7FF}')
    return name_hash


def texture_path(definition):
    offset = struct.unpack_from('<I', definition.data, definition.base + definition.offset)[0]
    start = definition.base + offset
    path = definition.data[start:definition.data.index(b'\0', start)].decode('ascii')
    if not path.startswith('nto/') or '..' in Path(path).parts or ':' in path or '\\' in path:
        raise ValueError(f'Invalid texture path: {path}')
    return path


def dimensions(path):
    with path.open('rb') as source:
        data = source.read(512)
    table = struct.unpack_from('<I', data, 92)[0]
    base = struct.unpack_from('<I', data, table + 32 + 28)[0]
    if data[base:base + 4] != b'NTO2':
        raise ValueError(f'NTO2 section missing: {path}')
    wh = data[base + 30]
    return 1 << (wh >> 4), 1 << (wh & 15)


def export(files, output, regions_output=None, screen_height=None, language=None):
    textures = index_definitions(files, 1)
    contexts = index_definitions(files, 109)
    captions = index_definitions(files, 108)
    rows = []
    regions = {}
    sizes = {}
    for definition in sorted(captions.values(), key=lambda d: d.path.name):
        for i in range(definition.header[3]):
            offset = definition.offset + i * 24
            file_offset = definition.base + offset
            raw = definition.data[file_offset:file_offset + 24]
            ref, byte4, strip, bottom, start, end, fade_in, fade_out = struct.unpack('<IBBHffff', raw)
            context_hash = reference(definition, offset, 109)
            context = contexts[context_hash]
            for code, label in LANGUAGES.items():
                if language and label != language:
                    continue
                texture_hash = reference(context, context.offset + 4 * (code - 1), 1)
                texture = textures[texture_hash]
                name = texture_path(texture)
                if name not in sizes:
                    sizes[name] = dimensions(files / name)
                width, height = sizes[name]
                y = strip * 64
                if width < 512 or y + 64 > height:
                    raise ValueError(f'Caption strip outside texture: {name}, strip {strip}')
                row = dict(table=definition.path.stem, record=i + 1, language=label, texture=name, texture_width=width, texture_height=height)
                row.update(atlas_strip=strip, src_x=0, src_y=y, src_width=512, src_height=64, src_x1_exclusive=512, src_y1_exclusive=y + 64)
                row.update(gs_u0=0.5, gs_v0=y + 0.5, gs_u1=512.5, gs_v1=y + 64.5)
                row.update(bottom_margin=bottom, screen_x=0, screen_width=512, screen_height=64, screen_y=f'H-{bottom + 64}', screen_y1_exclusive=f'H-{bottom}')
                row.update(screen_y_at_h416=416 - bottom - 64, screen_y_at_h448=448 - bottom - 64)
                if screen_height is not None:
                    row.update(render_height=screen_height, screen_y_pixels=screen_height - bottom - 64)
                row.update(start_time=start, end_time=end, duration=end - start, fade_in_raw=fade_in, fade_out_raw=fade_out)
                row.update(fade_in_effective=0.25 if fade_in < 0 else fade_in, fade_out_effective=0.25 if fade_out < 0 else fade_out, byte4=byte4)
                row.update(source_xff=definition.path.relative_to(files).as_posix(), source_section=definition.section, record_section_offset=f'0x{offset:X}', record_file_offset=f'0x{file_offset:X}', context_hash=f'0x{context_hash:08X}', texture_hash=f'0x{texture_hash:08X}', raw_record_hex=raw.hex())
                rows.append(row)
                key = name, strip
                item = regions.setdefault(key, dict(texture=name, language=label, atlas_strip=strip, x=0, y=y, width=512, height=64, tables=set(), uses=0))
                item['tables'].add(definition.path.stem)
                item['uses'] += 1
    if not rows:
        raise ValueError('No caption records found')
    targets = [output] + ([regions_output] if regions_output else [])
    if any(path.exists() for path in targets):
        raise FileExistsError('Output already exists')
    if regions_output and output.resolve() == regions_output.resolve():
        raise ValueError('CSV outputs must be different files')
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('w', encoding='utf-8-sig', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    if regions_output:
        regions_output.parent.mkdir(parents=True, exist_ok=True)
        with regions_output.open('w', encoding='utf-8-sig', newline='') as handle:
            writer = csv.DictWriter(handle, fieldnames=('texture', 'language', 'atlas_strip', 'x', 'y', 'width', 'height', 'tables', 'uses'))
            writer.writeheader()
            for key in sorted(regions):
                item = dict(regions[key])
                item['tables'] = ';'.join(sorted(item['tables']))
                writer.writerow(item)
    print(f'Caption tables: {len(captions)}; records: {len(rows)}; textures: {len(sizes)}; unique strips: {len(regions)}')
    print(f'Output: {output}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('files', type=Path, help='extracted files directory containing nto and _definitions')
    parser.add_argument('output', type=Path, help='new CSV file')
    parser.add_argument('--regions', type=Path, help='optional CSV with unique atlas rectangles')
    parser.add_argument('--screen-height', type=int, help='render-buffer height returned by getDrawScreenHeight')
    parser.add_argument('--language', choices=tuple(LANGUAGES.values()))
    args = parser.parse_args()
    try:
        export(args.files, args.output, args.regions, args.screen_height, args.language)
    except (OSError, ValueError, KeyError, struct.error) as error:
        parser.exit(1, f'error: {error}\n')


if __name__ == '__main__':
    main()
