"""Selection-geometry diagnostic for menu tables.

Source evidence: sotc-decomp/src/xff/MANAGER/sprite_menu_select.c
(getSelectParts) and SpriteMenuGetMenuIdByPartsId.c: flags +0x10,
menuId +0x14 in PartsDef. Grouping and IDs come from each live XFF.
Primary-anchor ranking, ascending-ID traversal and cursor geometry are preview
rules, not an execution of GAMECORE callbacks or the complete game navigator.
"""
from dataclasses import dataclass, replace
import math
import struct


@dataclass(frozen=True)
class Item:
    anchor: int
    records: tuple
    menu_id: int = -1

def build_profile(records):
    groups = {}
    for record in records:
        flags, menu_id = struct.unpack_from('<Ii', record.document.original, record.offset + 0x10)
        if flags & 2 and 0 <= menu_id <= 1023:
            groups.setdefault(menu_id, []).append((record, flags))
    result = []
    for menu_id, members in sorted(groups.items()):
        primary = [(r, flags) for r, flags in members if not flags & 1 and not flags & 0x10]
        if not primary:
            continue
        def rank(pair):
            r, flags = pair
            role = struct.unpack_from('<I', r.document.original, r.offset + 0x78)[0]
            return (role != 1, bool(flags & 0x100), r.index)
        anchor = min(primary, key=rank)[0]
        result.append(Item(anchor.index, tuple(r.index for r, flags in members), menu_id))
    return tuple(result)

def preview_records(records, profile, index):
    selected = set(profile[index % len(profile)].records)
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
    flags = struct.unpack_from('<I', record.document.original, record.offset + 0x10)[0]
    return bool(flags & 4)

def draw_cursor(screen, records, enabled, profile, index, textures, ps2_alpha=True):
    # Reuse the normal XFF renderer: live UV, dimensions, signed scale,
    # material colour and alpha must match the editable cursor resource.
    from menu_preview import compose
    item = profile[index % len(profile)]
    anchor = next((r for r in records if r.index == item.anchor), None)
    if anchor is None or anchor.index not in enabled:
        return
    sx, sy = anchor.value('scale_x'), anchor.value('scale_y')
    if not sx or not sy or anchor.value('width') <= 0 or anchor.value('height') <= 0:
        return
    left = anchor.value('position_x') - abs(anchor.value('width') * sx) / 2
    for cursor in records:
        if not is_cursor(cursor) or cursor.index not in enabled:
            continue
        width = cursor.value('width')
        scale = cursor.value('scale_x')
        document = replace(cursor.document, edits=dict(cursor.document.edits))
        placed = replace(cursor, document=document)
        placed.update({
            'position_x': left - 3 - abs(width * scale) / 2,
            'position_y': anchor.value('position_y'),
        })
        layer, _, _ = compose([placed], textures, {placed.index}, screen.size, ps2_alpha)
        screen.alpha_composite(layer)
