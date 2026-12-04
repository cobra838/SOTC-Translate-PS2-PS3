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
from PIL import ImageDraw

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

def draw_cursor(screen, records, enabled, profile, index):
    item = profile[index % len(profile)]
    anchor = next((r for r in records if r.index == item.anchor), None)
    if anchor is None or anchor.index not in enabled:
        return
    sx, sy = anchor.value('scale_x'), anchor.value('scale_y')
    if not sx or not sy:
        return
    width, height = anchor.value('width'), anchor.value('height')
    if width <= 0 or height <= 0:
        return
    left = screen.width / 2 + anchor.value('position_x') - abs(width * sx) / 2
    cy = screen.height / 2 + anchor.value('position_y')
    tip = math.floor(left - 3)
    y = round(cy)
    ImageDraw.Draw(screen).polygon([(tip - 6, y - 4), (tip, y), (tip - 6, y + 4)], fill='white')
