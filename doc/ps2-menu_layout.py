'''Export original SpriteMenuPartsDef records for the 74 translation menu textures.'''
from __future__ import annotations
import argparse
from collections import Counter
import csv
import importlib.util
import math
from pathlib import Path
import struct
import sys

REQUESTED = '''end_fr end_ge end_it end_sp end_uk
bonus_font_fr bonus_font_it bonus_font_sp bonus_font_ge bonus_font
controller_alert_fr controller_alert_GE controller_alert_it controller_alert_sp controller_alert_uk
game_over_layout_fr game_over_layout_ge game_over_layout_it game_over_layout_sp game_over_layout_uk
load_title_font2_fr load_title_font2_GE load_title_font2_it load_title_font2_sp load_title_font2_uk
ntsc_pal_select_fr ntsc_pal_select_ge ntsc_pal_select_it ntsc_pal_select_sp ntsc_pal_select_en2
ntsc_pal_alert_fa ntsc_pal_alert_ge ntsc_pal_alert_it ntsc_pal_alert_sp ntsc_pal_alert_uk
option_font2_fr option_font2_GE option_font2_it option_font_sp option_font2_uk
pause_font3_fr pause_font_GE pause_font3_it pause_font_sp pause_font3_uk
progressive_alert_fr progressive_alert_GE progressive_alert_it progressive_alert_sp progressive_alert_uk
save_font2_fr save_font2_GE save_font2_it save_font2_sp save_font2_uk
save_point_font3_fr save_point_font3_ge save_point_font3_it save_point_font_sp save_point_font3_uk
scee_logo_fr scee_logo_ge scee_logo_it scee_logo_sp scee_logo_uk
time_attack_font_fr time_attack_font_GE time_attack_font_it time_attack_font_SP time_attack_font_uk
number_set_uk number_set2_uk number_set_10x14_uk choose_language'''.split()
COMMON = {'number_set_uk', 'number_set2_uk', 'number_set_10x14_uk', 'choose_language'}


def helpers():
    path = Path(__file__).with_name('ps2-subtitle_layout.py')
    spec = importlib.util.spec_from_file_location('_sotc_layout_helpers', path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def dimensions(path):
    with path.open('rb') as source:
        header = source.read(112)
        table = struct.unpack_from('<I', header, 92)[0]
        source.seek(table + 32)
        section = struct.unpack('<8I', source.read(32))
        source.seek(section[7])
        nto = source.read(32)
    if nto[:4] != b'NTO2':
        raise ValueError(f'NTO2 section missing: {path}')
    value = nto[30]
    return 1 << (value & 15), 1 << (value >> 4)


def texture_language(stem):
    stem = stem.lower()
    if stem in COMMON:
        return 'COMMON'
    special = {'bonus_font': 'UK', 'ntsc_pal_select_en2': 'UK', 'ntsc_pal_alert_fa': 'FR'}
    if stem in special:
        return special[stem]
    return {'fr': 'FR', 'ge': 'GE', 'it': 'IT', 'sp': 'SP', 'uk': 'UK'}[stem.rsplit('_', 1)[1]]


def number(value):
    return int(value) if value.is_integer() else value


def export(files, output):
    if output.exists():
        raise FileExistsError(f'Output already exists: {output}')
    wanted = {name.casefold() for name in REQUESTED}
    if len(wanted) != 74:
        raise ValueError('Expected 74 distinct requested textures')
    api = helpers()
    textures = api.index_definitions(files, 1)
    names = {key: api.texture_path(value) for key, value in textures.items()}
    sizes = {}
    rows = []
    for path in sorted((files / '_definitions' / 'type_106').glob('*.xff')):
        definition = api.read_definition(path)
        for index in range(definition.header[3]):
            offset = definition.offset + index * 128
            if offset + 128 > definition.sections[definition.section][2]:
                raise ValueError(f'Record exceeds section: {path}, record {index + 1}')
            texture_hash = api.reference(definition, offset, 1)
            texture = names[texture_hash]
            stem = Path(texture).stem
            if stem.casefold() not in wanted:
                continue
            if texture not in sizes:
                sizes[texture] = dimensions(files / texture)
            width, height = sizes[texture]
            file_offset = definition.base + offset
            raw = definition.data[file_offset:file_offset + 128]
            position_x, position_y, scale_x, scale_y, u, v, w, h, red, green, blue, alpha, rotation = struct.unpack_from('<13f', raw, 0x1C)
            values = (position_x, position_y, scale_x, scale_y, u, v, w, h, red, green, blue, alpha, rotation)
            if not all(math.isfinite(value) for value in values):
                raise ValueError(f'Non-finite layout field: {path}, record {index + 1}')
            row = dict(table=path.stem, record=index + 1, texture_language=texture_language(stem), texture=texture, texture_width=width, texture_height=height)
            row.update(src_x=number(u), src_y=number(v), src_width=number(w), src_height=number(h), src_x1_exclusive=number(u + w), src_y1_exclusive=number(v + h))
            row.update(src_outside_texture=int(u < 0 or v < 0 or u + w > width or v + h > height))
            row.update(position_x=number(position_x), position_y=number(position_y), scale_x=number(scale_x), scale_y=number(scale_y), rotation=number(rotation))
            row.update(color_r=number(red), color_g=number(green), color_b=number(blue), color_alpha=number(alpha))
            row.update(source_xff=path.relative_to(files).as_posix(), source_section=definition.section, record_section_offset=f'0x{offset:X}', record_file_offset=f'0x{file_offset:X}')
            row.update(table_hash=f'0x{definition.header[1]:08X}', fragment_hash=f'0x{struct.unpack_from("<I", raw, 4)[0]:08X}', texture_hash=f'0x{texture_hash:08X}', reference_word=f'0x{struct.unpack_from("<I", raw)[0]:08X}', raw_record_hex=raw.hex())
            rows.append(row)
    found = {Path(row['texture']).stem.casefold() for row in rows}
    missing = wanted - found
    if missing:
        raise ValueError(f'Requested textures without records: {sorted(missing)}')
    rows.sort(key=lambda row: (row['texture'].casefold(), row['source_xff'], row['record']))
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('x', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    counts = Counter(row['texture'] for row in rows)
    print(f'Textures: {len(counts)}; source tables: {len({row["table"] for row in rows})}; records: {len(rows)}')
    print(f'Original records outside texture bounds: {sum(row["src_outside_texture"] for row in rows)}')
    print(f'Output: {output}')
    for name in sorted(counts):
        print(f'{name}: {counts[name]}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('files', type=Path, help='extracted files directory with nto and _definitions')
    parser.add_argument('output', type=Path, help='new menu layout CSV')
    args = parser.parse_args()
    try:
        export(args.files, args.output)
    except (OSError, ValueError, KeyError, struct.error) as error:
        parser.exit(1, f'error: {error}\n')


if __name__ == '__main__':
    main()
