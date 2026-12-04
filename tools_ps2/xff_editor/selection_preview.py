"""SpriteMenu selection placement from MANAGER func_00094D40.

PAL .text+0x95958 matches the NTSC-U calculation byte-for-byte.
Normal-mode profiles use func_00093F40/func_00094D40 availability rules.
Callbacks, runtime visibility changes and submenu activation are not executed.
"""
from dataclasses import dataclass, replace
import struct

@dataclass(frozen=True)
class Item:
    anchor: int
    records: tuple
    menu_id: int = -1

def word(record, offset, signed=False):
    return struct.unpack_from('<i' if signed else '<I', record.document.original, record.offset + offset)[0]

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
        data = bytearray(record.document.original)
        for offset in (0x3C, 0x40, 0x44):
            value = struct.unpack_from('<f', data, record.offset + offset)[0]
            struct.pack_into('<f', data, record.offset + offset, value * 0.5)
        document = replace(record.document, original=bytes(data), edits=dict(record.document.edits))
        result.append(replace(record, document=document))
    return result

def is_cursor(record):
    return bool(word(record, 0x10) & 4)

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
    if word(found, 0x10) & 0x100:
        value = (slider_values or {}).get(found.index, 0)
        shift = add(mul(mul(found.value('width'), value), 0.0625), -mul(found.value('width'), 0.5))
        x = add(x, shift)
    return x, y

def draw_cursor(screen, records, enabled, profile, index, textures, ps2_alpha=True, slider_value=0, mode=0, submenu_id=0, values=None):
    from menu_preview import compose
    item = profile[index % len(profile)]
    slots = {r.index: (values or {}).get(word(r, 0x14, True), slider_value) for r in records if word(r, 0x10) & 0x100}
    for cursor in records:
        if not is_cursor(cursor) or cursor.index not in enabled or word(cursor, 0x10) & 0x800:
            continue
        position = cursor_position(records, cursor, item.menu_id, mode, submenu_id, slots)
        if position is None:
            continue
        document = replace(cursor.document, edits=dict(cursor.document.edits))
        placed = replace(cursor, document=document)
        placed.update(dict(zip(('position_x', 'position_y'), position)))
        layer, _, _ = compose([placed], textures, {placed.index}, screen.size, ps2_alpha)
        screen.alpha_composite(layer)
