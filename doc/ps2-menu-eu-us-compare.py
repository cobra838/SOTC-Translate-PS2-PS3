"""Compare original PAL/USA menu tables and current Russian atlas dimensions."""
import csv
import sys
from pathlib import Path
from collections import defaultdict, Counter
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'tools_ps2'), str(ROOT / 'tools_ps2/xff_editor')]
from model import Project
from dynamic_preview import word
import sotc_menu
import sotc_nto


def tables(project, prefix):
    result = defaultdict(list)
    for r in project.records:
        if r.table.startswith(prefix):
            result[r.table[len(prefix):]].append(r)
    return result


def write_csv(name, fields, rows):
    with (ROOT / 'doc' / name).open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def main():
    eu = tables(Project(ROOT / 'test/nico_full_EU/files/_definitions'), 'UK_')
    us = tables(Project(ROOT / 'test/nico_full_US/files/_definitions'), 'US_')
    ru = tables(Project(ROOT / 'work_ps2/xff/EU_RU'), 'UK_')
    fields = ['table', 'EU_records', 'US_records', 'RU_records', 'same_record_count', 'same_UV_in_order', 'matched_fragment_ID', 'US_unmatched_records', 'status']
    rows = []
    for name in sorted(eu.keys() | us.keys()):
        a, b, translated = eu.get(name, []), us.get(name, []), ru.get(name, [])
        available = Counter((r.fragment_hash, word(r, 8)) for r in translated)
        matched = 0
        missing = []
        for r in b:
            key = (r.fragment_hash, word(r, 8))
            if available[key]:
                available[key] -= 1
                matched += 1
            else:
                missing.append(str(r.index))
        equal_count = bool(a and b and len(a) == len(b))
        equal_uv = equal_count and all(x.rect == y.rect for x, y in zip(a, b))
        rows.append(dict(zip(fields, [name, len(a), len(b), len(translated), equal_count, equal_uv, matched, ' '.join(missing), 'EU_ONLY' if not b else 'US_ONLY' if not a else 'COMPARE_RECORDS'])))
    write_csv('ps2-menu-eu-us-tables.csv', fields, rows)
    fields = ['table', 'US_record', 'fragment_hash', 'variant_ID', 'US_texture', 'US_rect', 'EU_record', 'EU_texture', 'EU_rect', 'RU_record', 'RU_texture', 'RU_rect', 'same_flags', 'same_menuID', 'same_subID', 'same_cursor_link', 'same_origin']
    rows = []
    for name, records in sorted(us.items()):
        candidates = defaultdict(list)
        originals = defaultdict(list)
        for r in ru.get(name, []):
            candidates[(r.fragment_hash, word(r, 8))].append(r)
        for r in eu.get(name, []):
            originals[(r.fragment_hash, word(r, 8))].append(r)
        for r in records:
            key = (r.fragment_hash, word(r, 8))
            original = originals[key].pop(0) if originals[key] else None
            translated = candidates[key].pop(0) if candidates[key] else None
            values = [name, r.index, f'0x{r.fragment_hash:08X}', word(r, 8, True), r.texture, str(r.rect), original.index if original else '', original.texture if original else '', str(original.rect) if original else '', translated.index if translated else '', translated.texture if translated else '', str(translated.rect) if translated else '']
            values += [word(r, off) == word(original, off) if original else '' for off in [0x10, 0x14, 0x18, 0x74, 0x70]]
            rows.append(dict(zip(fields, values)))
    write_csv('ps2-menu-eu-us-records.csv', fields, rows)
    mapping = {'bonus_font': [], 'controller_alert_uk': ['controller_alert'], 'end_uk': ['end_e'], 'game_over_layout_uk': ['game_over_layout_e'], 'load_title_font2_uk': ['load_title_font2_us'], 'ntsc_pal_alert_uk': [], 'ntsc_pal_select_en2': [], 'option_font2_uk': ['option_font2_e'], 'pause_font3_uk': ['pause_font3_e'], 'progressive_alert_uk': ['progressive_alert_e', 'progressive_alert_us', 'progressive_alert_j'], 'save_font2_uk': ['save_font2_us'], 'save_point_font3_uk': ['save_point_font3_us'], 'time_attack_font_uk': ['time_attack_font_us']}
    fields = ['EU_RU_TXT', 'US_texture', 'RU_width', 'RU_height', 'US_width', 'US_height', 'RU_colors', 'US_bpp', 'same_dimensions', 'original_EU_width', 'original_EU_height', 'same_original_EU_US_dimensions', 'RU_resized_from_original_EU', 'action']
    rows = []
    for source, targets in mapping.items():
        txt = ROOT / 'work_ps2/menu/ru' / (source + '.txt')
        menu = sotc_menu.read_text(txt)
        eu_path = ROOT / 'test/nico_full_EU/files/nto' / (source + '.nto')
        eu_doc = sotc_nto.read_document(eu_path.read_bytes())
        ew, eh = eu_doc['levels'][0]['width'], eu_doc['levels'][0]['height']
        for target in targets or ['']:
            if target:
                p = ROOT / 'test/nico_full_US/files/nto' / (target + '.nto')
                d = sotc_nto.read_document(p.read_bytes())
                w, h = d['levels'][0]['width'], d['levels'][0]['height']
                same = (w, h) == (menu.width, menu.height)
                values = [str(txt.relative_to(ROOT)), target, menu.width, menu.height, w, h, menu.colors, d['bpp'], same, ew, eh, (ew, eh) == (w, h), (menu.width, menu.height) != (ew, eh), 'VERIFY_REGIONS_AND_XFF' if same else 'RELAYOUT_TO_US_SIZE']
            else:
                values = [str(txt.relative_to(ROOT)), '', menu.width, menu.height, '', '', menu.colors, '', '', ew, eh, '', (menu.width, menu.height) != (ew, eh), 'NO_DIRECT_US_COUNTERPART']
            rows.append(dict(zip(fields, values)))
    write_csv('ps2-menu-eu-us-textures.csv', fields, rows)
    print('Written comparison CSVs: tables, records, textures')


if __name__ == '__main__':
    main()
