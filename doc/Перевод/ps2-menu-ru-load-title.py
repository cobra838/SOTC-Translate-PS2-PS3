"""Build the Russian load_title_font2_uk atlas and its existing menu records."""
from pathlib import Path
from dataclasses import replace
from collections import defaultdict
import csv
import hashlib
import io
import math
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools_ps2'))
sys.path.insert(0, str(ROOT / 'tools_ps2/xff_editor'))
import sotc_menu as renderer
from model import Project, read_definition
from PIL import ImageFont

TEXTURE = 'nto/load_title_font2_uk.nto'
OFFICIAL = Path(r'X:\Game\ShadowOfTheColossus-PC1\pakN\text\shadow\_cmn\system.ru.ctxt')
strings = dict(line.split('=', 1) for line in OFFICIAL.read_text(encoding='utf-8-sig').splitlines() if '=' in line)
new_game = strings['load_title_font2.tga_1:48C0DD50']
hard_mode = strings['load_title_font2.tga_2:4BC0E209'][len(new_game):].strip()
question = strings['load_title_font2.tga_6:4FC0E855']
missing = strings['load_title_font2.tga_5:4CC0E39C']
missing_prefix = missing.rsplit(' ', 2)[0]
missing_suffix = ' '.join(missing.rsplit(' ', 2)[1:])

base_text = {
    (0, 0, 154, 14): 'Карта памяти (PS2)',
    (24, 0, 130, 14): 'карту памяти (PS2)',
    (84, 0, 70, 14): 'карты памяти (PS2)',
    (178, 0, 14, 14): '?',
    (180, 0, 8, 14): '?',
    (0, 15, 55, 14): 'не вставлена',
    (0, 15, 217, 14): 'не вставлена в разъём MEMORY CARD',
    (58, 15, 14, 14): 'в',
    (58, 15, 159, 14): 'в разъёме MEMORY CARD',
    (74, 15, 115, 14): 'Разъём',
    (74, 15, 143, 14): 'разъёме MEMORY CARD',
    (191, 15, 26, 14): 'MEMORY CARD',
    (219, 15, 10, 14): '1',
    (219, 15, 15, 14): '1.',
    (220, 15, 8, 14): '1',
    (220, 15, 14, 14): '1.',
    (236, 15, 10, 14): '2',
    (236, 15, 14, 14): '2.',
    (0, 30, 64, 14): 'Проверка',
    (67, 30, 103, 14): 'Не извлекайте',
    (172, 30, 47, 14): 'аналоговый',
    (0, 45, 196, 14): 'контроллер (DUALSHOCK®2)',
    (199, 45, 6, 14): ',',
    (0, 60, 16, 14): 'или',
    (0, 60, 210, 14): 'и не выключайте/перезапускайте консоль.',
    (230, 60, 25, 14): strings['load_title_font2.tga_7:4EC0E6C2'],
    (0, 75, 58, 14): 'Ошибка',
    (60, 75, 41, 14): '!',
    (104, 75, 43, 14): 'повторите,',
    (104, 75, 87, 14): 'Проверьте',
    (193, 75, 26, 14): 'и',
    (193, 75, 50, 14): 'и повторите',
    (222, 75, 21, 14): 'пожалуйста,',
    (-1, 90, 42, 14): 'попытку.',
    (0, 90, 41, 14): 'попытку.',
    (0, 105, 86, 23): new_game,
    (0, 105, 103, 23): new_game,
    (0, 105, 109, 23): new_game,
    (110, 105, 113, 23): strings['load_title_font2.tga_3:4AC0E076'],
    (0, 129, 64, 23): strings['load_title_font2.tga_4:4DC0E52F'],
    (112, 129, 95, 23): hard_mode,
    (0, 153, 230, 14): missing_prefix,
    (234, 153, 22, 14): strings['load_title_font2.tga_8:51C0EB7B'],
    (0, 168, 66, 14): missing_suffix,
    (0, 183, 141, 14): question.rstrip('?'),
    (0, 198, 84, 14): strings['load_title_font2.tga_0:49C0DEE3'],
    (0, 213, 73, 14): 'Ошибка загрузки!',
    (75, 213, 41, 14): 'Проверьте',
    (118, 213, 39, 14): 'повторите,',
}
overrides = {
    ('UK_LOAD_SEQUENCE_LAYOUT_MEMOCA_CHECK', 11): 'карты памяти (PS2)',
    ('UK_LOAD_SEQUENCE_LAYOUT_MEMOCA_NOTHING2', 12): 'в разъём MEMORY CARD',
    ('UK_LOAD_SEQUENCE_LAYOUT_SAVEDATA_NOTHING', 12): 'на карте памяти (PS2)',
}

def main():
    source_txt = ROOT / 'work_ps2/menu/uk/load_title_font2_uk.txt'
    target_txt = ROOT / 'work_ps2/menu/ru/load_title_font2_uk.txt'
    target_png = target_txt.with_suffix('.png')
    csv_path = ROOT / 'doc/ps2-menu-ru-load-title-font2-layout.csv'
    md_path = ROOT / 'doc/ps2-menu-ru-load-title-font2.md'
    for path in (target_txt, target_png, csv_path, md_path):
        if path.exists():
            raise FileExistsError(path)
    original_menu = renderer.read_text(source_txt)
    raw_sections = {re.match(r'\[([^\]]+)\]', section)[1]: section for section in re.split(r'(?m)(?=^\[)', source_txt.read_text(encoding='utf-8'))[1:]}
    source_blocks = {block.rect: block for block in original_menu.blocks}
    project = Project(ROOT / 'work_ps2/xff/EU')
    records = project.for_texture(TEXTURE)
    originals = {id(record): {name: record.value(name) for name in ('u', 'v', 'width', 'height', 'position_x', 'position_y', 'scale_x', 'scale_y')} for record in records}
    groups = {}
    membership = {}
    for record in records:
        old_rect = tuple(int(value) for value in record.rect)
        if tuple(old_rect) != record.rect:
            raise ValueError(f'Unexpected nonintegral crop: {record.table} {record.index}')
        text = overrides.get((record.table, record.index), base_text.get(old_rect))
        shape = None
        if text is None:
            shape = source_blocks.get(old_rect)
            if shape is None or not shape.shape:
                raise ValueError(f'Unmapped source crop {record.table} {record.index}: {old_rect}')
        title = record.table.startswith('UK_TITLE_LAYOUT_') and shape is None
        key = ('shape', shape.name) if shape else ('text', text, title)
        group = groups.setdefault(key, dict(text=text, title=title, shape=shape, records=[]))
        group['records'].append(record)
        membership[id(record)] = group

    common = replace(original_menu.blocks[0].settings, font='Lucida Sans Unicode', font_size=13.5, font_scale_x=100, bold=True, italic=False, margin_x=0, margin_y=0, letter_spacing=0, outline_width=0, glow_radius=0, overflow='error')
    font_path, font_index, bold, italic = renderer.resolve_font(common, target_txt.parent)
    scale = max(1, min(16, math.ceil(256 / common.font_size))) if bold else 1
    font = ImageFont.truetype(str(font_path), common.font_size * scale, index=font_index)
    large_settings = replace(common, font_scale_x=100, letter_spacing=0)
    stroke = round(renderer.faux_bold_radius(common.font_size) * scale) if bold else 0
    for group in groups.values():
        members = group['records']
        preferred = [record for record in members if f'{record.table}_{record.index}' in raw_sections]
        representative = (preferred or members)[0]
        group['name'] = f'{representative.table}_{representative.index}'
        if group['shape']:
            group['width'], group['height'] = group['shape'].rect[2:]
        else:
            image, offset = renderer._draw_glyph_mask(group['text'], font, large_settings, stroke, italic, return_offset=True, pixel_grid=scale)
            group['glyph_width'] = image.width // scale
            group['top'] = offset[1] // scale
            group['bottom'] = group['top'] + image.height // scale
    baseline = -min(group['top'] for group in groups.values() if not group['shape'])
    for group in groups.values():
        if group['shape']:
            continue
        padding = 6 if group['title'] else 0
        group['width'] = group['glyph_width'] + 2 + 2 * padding
        group['height'] = 28 if group['title'] else 16
        group['margin_x'] = padding + 1
        group['margin_y'] = baseline + group['top'] + padding
        if group['margin_y'] + group['bottom'] - group['top'] > group['height']:
            raise ValueError(f'Glyph exceeds common row: {group["name"]}')
    packed = False
    for width, height in ((256, 256), (512, 256), (512, 512)):
        shelves = []
        end_y = 0
        placements = {}
        for group in sorted(groups.values(), key=lambda item: (-item['height'], -item['width'], item['name'])):
            w, h = group['width'], group['height']
            if w > width:
                break
            shelf = next((shelf for shelf in shelves if h <= shelf['height'] and shelf['x'] + w <= width), None)
            if shelf is None:
                if end_y + h > height:
                    break
                shelf = dict(y=end_y, height=h + 1, x=0)
                shelves.append(shelf)
                end_y += h + 1
            placements[group['name']] = (shelf['x'], shelf['y'], w, h)
            shelf['x'] += w + 1
        else:
            packed = True
            for group in groups.values():
                group['rect'] = placements[group['name']]
            break
    if not packed:
        raise ValueError('Russian atlas does not fit')

    header = f"""texture = load_title_font2_uk
canvas_width = {width}
canvas_height = {height}
alpha = 128
color_mode = indexed
colors = 16
font = Lucida Sans Unicode
font_size = 13.5
font_scale_x = 100
bold = true
italic = false
antialias = smooth
color = #FFFFFFFF
align = left
vertical_align = top
margin_x = 0
margin_y = 0
line_spacing = 0
letter_spacing = 0
outline_width = 0
glow_mode = contour
glow_radius = 0
glow_spread = 0
glow_strength = 0.51
glow_noise = 0
glow_color = #000000FF
wrap = false
overflow = error
min_font_size = 13.5

"""
    sections = [header]
    for group in sorted(groups.values(), key=lambda item: (item['rect'][1], item['rect'][0])):
        sections.append(f'[{group["name"]}]\nrect = ' + ', '.join(map(str, group['rect'])) + '\n')
        if group['shape']:
            raw = re.sub(r'\A[^\n]*\n', '', raw_sections[group['shape'].name])
            raw = re.sub(r'(?m)^rect\s*=.*\n', '', raw, count=1)
            sections.append(raw.rstrip() + '\n\n')
        else:
            sections.append(f'margin_x = {group["margin_x"]}\nmargin_y = {group["margin_y"]}\n')
            if group['title']:
                sections.append('glow_radius = 4.75\n')
            sections.append('text =\n' + group['text'] + '\n\n')
    contents = ''.join(sections)
    menu = renderer.read_text(target_txt, contents=contents)
    image = renderer.render_menu(menu, target_txt.parent)
    png = io.BytesIO()
    image.save(png, format='PNG')

    for record in records:
        group = membership[id(record)]
        old = originals[id(record)]
        record.update(dict(zip(('u', 'v', 'width', 'height'), group['rect'])))
        if not record.table.endswith('_SP0'):
            sy = old['scale_y'] if old['scale_y'] else 1.0
            record.update({'position_y': old['position_y'] + (group['height'] - old['height']) * sy / 2})
    rows = defaultdict(list)
    for record in records:
        group = membership[id(record)]
        if group['shape'] or record.table.endswith('_SP0'):
            continue
        rows[record.table, round(originals[id(record)]['position_y'], 1)].append(record)
    text_rows = defaultdict(list)
    row_widths = {}
    for (table, y), items in rows.items():
        if all(membership[id(record)]['text'] in ('1', '1.', '2', '2.') for record in items):
            continue
        if len(items) == 1 and membership[id(items[0])]['text'] in ('Да', 'Нет'):
            continue
        items.sort(key=lambda record: originals[id(record)]['position_x'] - originals[id(record)]['width'] / 2)
        gaps = []
        for record in items:
            text = membership[id(record)]['text']
            gaps.append(0 if not gaps or text[0] in ',.!?:;' else 4)
        line_width = sum(membership[id(record)]['width'] + gap for record, gap in zip(items, gaps))
        row_widths[table, y] = line_width
        text_rows[table].append((y, items, gaps))
    for table, lines in text_rows.items():
        title = table.startswith('UK_TITLE_LAYOUT_')
        all_table_records = [record for record in project.records if record.table == table]
        window = [record for record in all_table_records if record.texture == 'nto/menu_window.nto' and record.index <= 9]
        max_width = max(row_widths[table, y] for y, _, _ in lines)
        if max_width > 474:
            raise ValueError(f'Text line too long on screen: {table}: {max_width}')
        if window:
            middle = next(record for record in window if record.index == 5)
            center = middle.value('position_x')
            required_inner = max(middle.value('width') * middle.value('scale_x'), max_width + 16)
            for record in window:
                column = (record.index - 1) % 3
                if column == 0:
                    record.update({'position_x': center - required_inner / 2 - record.value('width') / 2})
                elif column == 2:
                    record.update({'position_x': center + required_inner / 2 + record.value('width') / 2})
                else:
                    record.update({'position_x': center, 'scale_x': required_inner / record.value('width')})
        else:
            original_left = min(originals[id(record)]['position_x'] - originals[id(record)]['width'] / 2 for _, items, _ in lines for record in items)
            original_right = max(originals[id(record)]['position_x'] + originals[id(record)]['width'] / 2 for _, items, _ in lines for record in items)
            center = (original_left + original_right) / 2
        for y, items, gaps in lines:
            if title:
                cursor = min(originals[id(record)]['position_x'] - originals[id(record)]['width'] / 2 for record in items)
            else:
                cursor = center - max_width / 2
            for record, gap in zip(items, gaps):
                cursor += gap
                w = membership[id(record)]['width']
                record.update({'position_x': cursor + w / 2})
                cursor += w

    involved_paths = {record.document.path for record in records}
    documents = [document for document in project.documents if document.path in involved_paths]
    needed = {record.texture_hash for record in project.records if record.document.path in involved_paths}
    writes = {}
    source_hashes = {source_txt: hashlib.sha256(source_txt.read_bytes()).digest()}
    for document in documents:
        target = ROOT / 'work_ps2/xff/RU' / document.path.relative_to(project.root)
        if target.exists():
            raise FileExistsError(target)
        data = document.build()
        if len(data) != len(document.original):
            raise ValueError('XFF size changed')
        allowed = {offset + byte for offset in document.edits for byte in range(4)}
        differences = {i for i, (a, b) in enumerate(zip(document.original, data)) if a != b}
        if not differences <= allowed:
            raise ValueError('Unknown XFF bytes changed')
        writes[target] = data
        source_hashes[document.path] = hashlib.sha256(document.path.read_bytes()).digest()
    for path in (project.root / 'type_001').glob('*.xff'):
        data, _, _, _, head = read_definition(path)
        if head[1] not in needed:
            continue
        target = ROOT / 'work_ps2/xff/RU' / path.relative_to(project.root)
        if target.exists():
            if target.read_bytes() != data:
                raise ValueError(f'Existing texture definition differs: {target}')
        else:
            writes[target] = data
    report = []
    for record in records:
        old = originals[id(record)]
        group = membership[id(record)]
        report.append(dict(table=record.table, record=record.index, block=group['name'], text=group['text'] or '[bitmap]', old_rect=','.join(f'{old[name]:g}' for name in ('u', 'v', 'width', 'height')), new_rect=','.join(map(str, group['rect'])), old_position_x=old['position_x'], position_x=record.value('position_x'), old_position_y=old['position_y'], position_y=record.value('position_y')))
    csv_output = io.StringIO(newline='')
    writer = csv.DictWriter(csv_output, fieldnames=list(report[0]))
    writer.writeheader()
    writer.writerows(report)
    writes[target_txt] = contents.encode('utf-8')
    writes[target_png] = png.getvalue()
    writes[csv_path] = ('\ufeff' + csv_output.getvalue()).encode('utf-8')
    docs = f"""# Русское меню load_title_font2_uk

**Как повторить:** из корня репозитория запустить python doc/ps2-menu-ru-load-title.py. Скрипт читает английский TXT, таблицы work_ps2/xff/EU и официальный system.ru.ctxt из {OFFICIAL}. Готовые выходные файлы не перезаписывает.

Обработаны {len(records)} записей из {len(documents)} таблиц. У вложенных английских вырезок созданы самостоятельные русские фрагменты. Имена блоков взяты из реальных таблиц и номеров записей; все ссылки перечислены в ps2-menu-ru-load-title-font2-layout.csv.

Официальные строки: Новая игра, Загрузить игру, Параметры, (высокий уровень сложности), Да, Нет, Загрузка сохраненных данных..., Вы уверены, что хотите загрузить эту игру?, Сохраненных данных Shadow of the Colossus не обнаружено. Сообщения о картах памяти PS2 и контроллере переведены отдельно; в ремастере этих сообщений нет.

Все обычные надписи и части фраз: Lucida Sans Unicode, 13,5 px, 100%, bold=true, без автоматического уменьшения. Растеризация использует общую пиксельную сетку, базовая линия — {baseline} px. У четырёх пунктов главного меню сохранена дымка contour 4,75 / strength 0,51.

Атлас {width}×{height}, 16 цветов, альфа 128. Размеры фрагментов определены по русскому тексту. В копиях XFF обновлены вырезки и экранные позиции; рамки диалогов расширены при необходимости. Имена, хеши, число записей и прочие байты XFF сохранены. Геометрия скрытых чисел разъёмов сохраняет масштаб 0; выбор разъёма остаётся за кодом игры.

Таблицы и описания текстур добавлены в work_ps2/xff/RU. Английские файлы и ранее переведённое game_over_layout_uk не перезаписывались. PNG собран без обрезания текста. Редактор и игра не запускались.
"""
    writes[md_path] = docs.encode('utf-8')
    for path in writes:
        if path.exists():
            raise FileExistsError(path)
    for path, digest in source_hashes.items():
        if hashlib.sha256(path.read_bytes()).digest() != digest:
            raise ValueError(f'English source changed: {path}')
    for path, data in writes.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('xb') as handle:
            handle.write(data)
    print(f'CREATED: {target_txt}')
    print(f'CREATED: {target_png}; {width}x{height}; blocks={len(groups)}; source records={len(records)}; tables={len(documents)}')
    for table, lines in text_rows.items():
        for y, items, gaps in lines:
            print('ROW', table, y, ' '.join(membership[id(record)]['text'] for record in items))
    print('English source hashes unchanged; existing RU files preserved.')

if __name__ == '__main__':
    main()
