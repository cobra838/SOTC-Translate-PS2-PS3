"""Sprite-set expansion following MANAGER func_00095218."""
from copy import copy
import struct


def word(record, offset, signed=False):
    return record.word(offset, signed)


def definition_key(record):
    if record.document.platform == 'ps3':
        pointer = record.word(0x60)
        return record.document.context.reference(pointer) if pointer else None
    offset = record.offset + 0x60
    relative = word(record, 0x60) & 0x3FFFF
    if not relative:
        return None
    cell = offset - relative
    if cell < 0 or cell + 12 > len(record.document.data):
        return None
    _, key, kind = struct.unpack_from('<III', record.document.data, cell)
    return key if kind & 0x7FF == 106 else None


def sprite_set_key(record):
    return definition_key(record) if word(record, 0x10) & 0x10 else None


def number_records(parent, children, value):
    """Numeric preview samples; live save data is supplied by the game.

    Glyph order/advance follow PAL MANAGER .text+0x96070/0x963C8.
    Time is shown in seconds; the preview starts with a zero-time sample.
    """
    flags = word(parent, 0x10)
    timed = bool(flags & 0xC000)
    alphabet = "0123456789:/-" if timed else "0123456789"
    if timed:
        hours, remainder = divmod(max(0, int(value)), 3600)
        minutes, seconds = divmod(remainder, 60)
        text = f"/{hours}:{minutes:02d}:{seconds:02d}"
    else:
        text = str(int(value))
    result = []
    x = 0.0
    for i, char in enumerate(text):
        index = alphabet.find(char)
        if index < 0 or index >= len(children):
            x += children[0].value("width") * (1 if i else 0.5)
            continue
        child = children[index]
        if i:
            x += child.value("width") * 0.5
        rendered = copy(parent)
        rendered.document = copy(parent.document)
        rendered.document.edits = parent.document.snapshot()
        rendered.texture, rendered.texture_hash = child.texture, child.texture_hash
        fields = {name: child.value(name) for name in ("u", "v", "width", "height", "scale_x", "scale_y")}
        fields["position_x"] = parent.value("position_x") + x
        fields["position_y"] = parent.value("position_y")
        rendered.update(fields)
        result.append(rendered)
        x += child.value("width") * 0.5
    return result


def sprite_variants(record, tables):
    return tuple(sorted({word(child, 8, True) for child in tables.get(sprite_set_key(record), ())}))


def expand_sprite_sets(records, tables, values=None):
    """Keep parent order and indices; synthetic records never edit source documents."""
    values = values or {}
    result = []
    missing = []
    for parent in records:
        numeric = bool(word(parent, 0x10) & 0xF000)
        key = definition_key(parent) if numeric else sprite_set_key(parent)
        if key is None:
            result.append(parent)
            continue
        children = tables.get(key)
        if children is None:
            missing.append(f'{parent.table} [{parent.index}] -> 0x{key:08X}')
            continue
        value = values.get((parent.table, parent.index), word(parent, 0xC, True))
        if numeric:
            result.extend(number_records(parent, children, value))
            continue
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
