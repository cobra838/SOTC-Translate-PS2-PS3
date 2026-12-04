"""Sprite-set expansion following MANAGER func_00095218."""
from copy import copy
import struct


def word(record, offset, signed=False):
    return struct.unpack_from('<i' if signed else '<I', record.document.original, record.offset + offset)[0]


def sprite_set_key(record):
    if not word(record, 0x10) & 0x10:
        return None
    offset = record.offset + 0x60
    relative = word(record, 0x60) & 0x3FFFF
    if not relative:
        return None
    cell = offset - relative
    if cell < 0 or cell + 12 > len(record.document.original):
        return None
    _, key, kind = struct.unpack_from('<III', record.document.original, cell)
    return key if kind & 0x7FF == 106 else None


def sprite_variants(record, tables):
    return tuple(sorted({word(child, 8, True) for child in tables.get(sprite_set_key(record), ())}))


def expand_sprite_sets(records, tables, values=None):
    """Keep parent order and indices; synthetic records never edit source documents."""
    values = values or {}
    result = []
    missing = []
    for parent in records:
        key = sprite_set_key(parent)
        if key is None:
            result.append(parent)
            continue
        children = tables.get(key)
        if children is None:
            missing.append(f'{parent.table} [{parent.index}] -> 0x{key:08X}')
            continue
        value = values.get((parent.table, parent.index), word(parent, 0xC, True))
        for child in children:
            if word(child, 8, True) != value:
                continue
            rendered = copy(parent)
            rendered.document = copy(parent.document)
            rendered.document.edits = parent.document.snapshot()
            rendered.texture = child.texture
            rendered.texture_hash = child.texture_hash
            fields = {name: child.value(name) for name in ('u', 'v', 'width', 'height', 'scale_x', 'scale_y')}
            fields['position_x'] = parent.value('position_x') + child.value('position_x')
            fields['position_y'] = parent.value('position_y') + child.value('position_y')
            rendered.update(fields)
            result.append(rendered)
    return result, missing
