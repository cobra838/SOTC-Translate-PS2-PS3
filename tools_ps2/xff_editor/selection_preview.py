"""SpriteMenu selection placement from PS2 MANAGER and native PS3 rendering.

PAL .text+0x95958 matches the NTSC-U calculation byte-for-byte.
Normal-mode profiles use func_00093F40/func_00094D40 availability rules.
Callbacks, runtime visibility changes and submenu activation are not executed.
PS3 uses scaled slider spans and additional fragment offsets in selected layers.
"""
from dataclasses import dataclass, replace
import struct

@dataclass(frozen=True)
class Item:
    anchor: int
    records: tuple
    menu_id: int = -1

def word(record, offset, signed=False):
    return record.word(offset, signed)

def f32(value):
    return struct.unpack('<f', struct.pack('<f', value))[0]

def mul(a, b):
    return f32(f32(a) * f32(b))

def add(a, b):
    return f32(f32(a) + f32(b))

def build_profile(records):
    groups = {}
    for record in records:
        flags, menu_id = word(record, 0x10), word(record, 0x14, True)
        if flags & 2 and 0 <= menu_id <= 1023:
            groups.setdefault(menu_id, []).append(record)
    result = []
    for menu_id, members in sorted(groups.items()):
        eligible = [r for r in members if (word(r, 0x10) & 0xC02) == 2 and word(r, 0x18, True) == -1]
        if eligible:
            result.append(Item(eligible[0].index, tuple(r.index for r in members), menu_id))
    return tuple(result)

def submenu_values(records, menu_id):
    values = set()
    for r in records:
        if not word(r, 0x10) & 2 or word(r, 0x14, True) != menu_id:
            continue
        sub = word(r, 0x18, True)
        if sub < 0:
            continue
        if word(r, 0x10) & 0x100:
            return tuple(range(17))
        if not word(r, 0x10) & 0xC00:
            values.add(sub)
    return tuple(sorted(values))

def change_submenu(records, menu_id, value, amount):
    values = submenu_values(records, menu_id)
    if not values:
        return value
    slider = any(word(r, 0x10) & 0x100 and word(r, 0x14, True) == menu_id for r in records)
    index = values.index(value) if value in values else 0
    index = max(0, min(len(values) - 1, index + amount)) if slider else (index + amount) % len(values)
    return values[index]

def preview_records(records, profile, index, mode=0, submenu_id=0):
    menu_id = profile[index % len(profile)].menu_id
    selected = {r.index for r in records if word(r, 0x10) & 2
                and word(r, 0x14, True) == menu_id
                and word(r, 0x18, True) == (submenu_id if mode == 0x200 else -1)}
    captions = {n for item in profile for n in item.records}
    result = []
    for record in records:
        if is_cursor(record):
            continue
        if record.index not in captions or record.index in selected:
            result.append(record)
            continue
        document = replace(record.document, edits=dict(record.document.edits))
        dimmed = replace(record, document=document)
        dimmed.update({name: record.value(name) * 0.5 for name in ('red', 'green', 'blue')})
        result.append(dimmed)
    return result

def is_cursor(record):
    return bool(word(record, 0x10) & 4)

def ps3_cursor_offset(record):
    context = record.document.context
    if context is None or context.elf is None:
        return 0
    cached = getattr(context, '_selection_cursor_offsets', None)
    if cached is None:
        elf = context.elf
        names = ('TIMEATTACK_RETRY', 'TIMEATTACK_TIMEATTACK_END', 'REPLAYMODE_RETRY', 'REPLAYMODE_KAISOU', 'OPTIONS_MODORU', 'OPTIONS_RESET', 'OPTIONS_MODORU2')
        matrix = {}
        marker = names[0].encode('ascii') + b'\0'
        start = 0
        while not matrix:
            at = elf.data.find(marker, start)
            if at < 0:
                break
            start = at + len(marker)
            for segment in elf.segments:
                if not segment.offset <= at < segment.offset + segment.file_size:
                    continue
                address = segment.address + at - segment.offset
                pointer = struct.pack('>I', address)
                offset = 0
                while True:
                    candidate = elf.data.find(pointer, offset)
                    if candidate < 0:
                        break
                    offset = candidate + 4
                    if candidate % 4 or candidate + len(names) * 32 > len(elf.data):
                        continue
                    rows = [struct.unpack_from('>I7i', elf.data, candidate + i * 32) for i in range(len(names))]
                    try:
                        matches = all(elf.string(row[0]) == name for row, name in zip(rows, names))
                    except ValueError:
                        matches = False
                    if matches:
                        matrix = {name: row[1:] for name, row in zip(names, rows)}
                        break
        layers = {}
        for row, payload in context.tables:
            if row['type'] != 'spritemenu_layer':
                continue
            stride = int(row['record_size'])
            for at in range(0, len(payload), stride):
                pointer, _, key = struct.unpack_from('>3I', payload, at)
                if key not in (0xA0CD4757, 0x92FF64D5, 0xC9F1A2AD, 0xDCBF17C0, 0x9A1DD412):
                    continue
                table = context.names.get(context.reference(pointer))
                if table:
                    layers.setdefault(table, set()).add(key)
        cached = matrix, layers
        context._selection_cursor_offsets = cached
    matrix, layers = cached
    keys = layers.get(record.table, set())
    if keys & {0xA0CD4757, 0x92FF64D5, 0xC9F1A2AD, 0xDCBF17C0}:
        column = {'UK': 0, 'FR': 1, 'GE': 2, 'IT': 3, 'SP': 4, 'JP': 5, 'US': 6}.get(record.table.split('_', 1)[0])
        values = matrix.get(record.name)
        if values is not None and column is not None:
            return values[column]
    if 0x9A1DD412 in keys and record.name == 'TIMEATTACK_TIMEATTACK_END':
        return 2
    return 0


def cursor_position(records, cursor, menu_id, mode=0, submenu_id=0, slider_values=None):
    """The placement path in func_00094D40 for a valid current selection.

    mode is the game's 0/0x200 mode; slider_values maps record index to slot.wC.
    Cursor own X/Y are never added. All geometry reads live unsaved values.
    """
    target = word(cursor, 0x14, True)
    found = None
    for record in records:
        flags = word(record, 0x10)
        if not flags & 2:
            continue
        item_id = word(record, 0x14, True)
        sub_id = word(record, 0x18, True)
        link = word(record, 0x74, True)
        if sub_id == -1:
            if mode != 0 or item_id != menu_id or link != target:
                continue
        else:
            if link != target:
                continue
            if not (mode == 0x200 and item_id == menu_id and sub_id == submenu_id):
                if not flags & 0x100:
                    continue
        found = record
        break
    if found is None:
        return None

    side = word(found, 0x78)
    if side not in (0, 2, 3):
        side = 1
    x, y = f32(found.value('position_x')), f32(found.value('position_y'))
    # Keep C expression order, signed scale and single-precision operations.
    if side == 0:
        y = add(y, -mul(mul(found.value('scale_y'), found.value('height')), 0.5))
    elif side == 2:
        x = add(x, mul(mul(found.value('scale_x'), found.value('width')), 0.5))
    elif side == 3:
        y = add(y, mul(mul(found.value('scale_y'), found.value('height')), 0.5))
    else:
        x = add(x, -mul(mul(found.value('scale_x'), found.value('width')), 0.5))

    dx = dy = 0.0
    if side == 0:
        dy = -mul(mul(cursor.value('height'), 0.5), cursor.value('scale_y'))
    elif side == 2:
        dx = mul(mul(cursor.value('width'), 0.5), cursor.value('scale_x'))
    elif side == 3:
        dy = mul(mul(cursor.value('height'), 0.5), cursor.value('scale_y'))
    else:
        dx = -mul(mul(cursor.value('width'), 0.5), cursor.value('scale_x'))
    x, y = add(x, dx), add(y, dy)
    if found.document.platform == 'ps3':
        x = add(x, ps3_cursor_offset(found))
    if word(found, 0x10) & 0x100:
        value = (slider_values or {}).get(found.index, 0)
        span = found.value('width')
        if found.document.platform == 'ps3':
            span = mul(span, found.value('scale_x'))
            context = found.document.context
            elf = context.elf if context is not None else None
            # Recognize the inline EU 01.01 correction in the loaded ELF.
            try:
                inset = elf is not None and elf.read(0x2CFD60, 8) == bytes.fromhex('ec0b033ced40537a')
            except ValueError:
                inset = False
            if inset:
                span = add(span, -mul(cursor.value('width'), cursor.value('scale_x')))
                shift = mul(span, add(mul(value, 0.0625), -0.5))
            else:
                shift = add(mul(mul(span, value), 0.0625), -mul(span, 0.5))
        else:
            shift = add(mul(mul(span, value), 0.0625), -mul(span, 0.5))
        x = add(x, shift)
    return x, y

def draw_cursor(screen, records, enabled, profile, index, textures, ps2_alpha=True, slider_value=0, mode=0, submenu_id=0, values=None):
    from menu_preview import compose
    item = profile[index % len(profile)]
    slots = {r.index: (values or {}).get(word(r, 0x14, True), slider_value) for r in records if word(r, 0x10) & 0x100}
    placed_records = []
    for cursor in records:
        if not is_cursor(cursor) or cursor.index not in enabled or word(cursor, 0x10) & 0x800:
            continue
        position = cursor_position(records, cursor, item.menu_id, mode, submenu_id, slots)
        if position is None:
            continue
        document = replace(cursor.document, edits=dict(cursor.document.edits))
        placed = replace(cursor, document=document)
        placed.update(dict(zip(('position_x', 'position_y'), position)))
        layer, _, _ = compose([placed], textures, {placed.index}, screen.info.get('coordinate_size', screen.size), ps2_alpha, render_scale=screen.info.get('render_scale', 1))
        screen.alpha_composite(layer)
        placed_records.append(placed)
    return placed_records
