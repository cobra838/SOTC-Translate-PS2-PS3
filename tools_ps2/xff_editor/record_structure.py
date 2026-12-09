"""Resize SpriteMenuPartsDef arrays and rebuild XFF offsets and relocations."""
import struct

RECORD_SIZE = 128
REFERENCE_FIELDS = (0, 0x60, 0x68, 0x6C)


def word(data, offset):
    return struct.unpack_from('<I', data, offset)[0]


def put(data, offset, value):
    struct.pack_into('<I', data, offset, value)


def resize_records(data, sources, new_record=None, texture_hash=None, fragment_hash=None, template_index=None):
    """Sources are zero-based old record indices, or None for a new sprite.

    Retained records keep their fragment hashes and all non-address bytes.
    External symbol slots for deleted fragments become empty symbols.
    """
    from model import LayoutError, read_definition
    _, sections, section, base, header = read_definition('<memory>', data)
    start, count = header[4], header[3]
    end = start + count * RECORD_SIZE
    if section != 1 or sections[section][4] != 1 or header[2] != 1505691817 or header[0] - 40 != end:
        raise LayoutError('error_structure_layout')
    if any(i is not None and not 0 <= i < count for i in sources):
        raise LayoutError('error_record_bounds')
    if len(set(i for i in sources if i is not None)) != len([i for i in sources if i is not None]):
        raise LayoutError('error_structure_layout')
    if template_index is not None and not 0 <= template_index < count:
        raise LayoutError('error_record_bounds')
    if new_record is not None and len(new_record) != RECORD_SIZE:
        raise LayoutError('error_record_bounds')
    if sources.count(None) > 1 or (None in sources and new_record is None):
        raise LayoutError('error_structure_layout')
    body = data[base:base + sections[section][2]]
    if end + 40 > len(body):
        raise LayoutError('error_record_bounds')
    reference_start, reference_count = header[7], header[6]
    reference_end = reference_start + reference_count * 12
    if not 0 <= reference_start <= reference_end <= start:
        raise LayoutError('error_structure_layout')
    texture_cell = None
    extra = b''
    if None in sources:
        for cell in range(reference_start, reference_end, 12):
            if word(body, cell + 4) == texture_hash and word(body, cell + 8) & 0x7FF == 1:
                texture_cell = cell
                break
        if texture_cell is None:
            texture_cell = reference_end
            extra = struct.pack('<4I', 0, texture_hash, 1, 0)
    prefix_delta = len(extra)
    array_start = start + prefix_delta
    array_delta = (len(sources) - count) * RECORD_SIZE
    delta = prefix_delta + array_delta
    retained = {old: new for new, old in enumerate(sources) if old is not None}

    def move(offset):
        if offset < reference_end:
            return offset
        if offset < start:
            return offset + prefix_delta
        if offset < end:
            index, within = divmod(offset - start, RECORD_SIZE)
            if index not in retained:
                return None
            return array_start + retained[index] * RECORD_SIZE + within
        return offset + delta

    result_body = bytearray(body[:reference_end] + extra + body[reference_end:start])
    for index, old in enumerate(sources):
        source_offset = start + old * RECORD_SIZE if old is not None else (start + template_index * RECORD_SIZE if template_index is not None else None)
        row = bytearray(body[source_offset:source_offset + RECORD_SIZE] if old is not None else new_record)
        destination = array_start + index * RECORD_SIZE
        for relative in REFERENCE_FIELDS:
            encoded = word(row, relative)
            if old is None and relative == 0:
                target = texture_cell
                distance = destination - target
            elif encoded:
                target = source_offset + relative - (encoded & 0x3FFFF) if source_offset is not None else None
                if target is None or not 0 <= target < start:
                    raise LayoutError('error_structure_reference')
                target = move(target)
                distance = destination + relative - target
            else:
                continue
            if not 0 < distance <= 0x3FFFF:
                raise LayoutError('error_structure_reference')
            put(row, relative, (encoded & ~0x3FFFF) | distance)
        if old is None:
            put(row, 4, fragment_hash)
        result_body.extend(row)
    result_body.extend(body[end:])
    new_header = end + delta
    put(result_body, new_header + 12, len(sources))
    put(result_body, new_header + 24, reference_count + bool(extra))
    output = bytearray(data[:base] + result_body + data[base + len(body):])

    def file_offset(offset):
        if offset < base:
            return offset
        if offset >= base + len(body):
            return offset + delta
        mapped = move(offset - base)
        if mapped is None:
            raise LayoutError('error_structure_reference')
        return base + mapped

    symbol_count = word(data, 36)
    symbol_offset = word(data, 84)
    symbol_bases = word(data, 96)
    symbols = [list(struct.unpack_from('<IIIBBH', data, symbol_offset + i * 16)) for i in range(symbol_count)]
    new_symbols = [list(symbol) for symbol in symbols]
    removed_slots = set()
    groups = []
    descriptor_offset = word(data, 100)
    for i in range(word(data, 56)):
        descriptor = list(struct.unpack_from('<7I', data, descriptor_offset + i * 28))
        kind, length, target, _, _, rels, saved = descriptor
        if kind != 9:
            raise LayoutError('error_structure_layout')
        entries = []
        for n in range(length):
            offset, info = struct.unpack_from('<II', data, rels + n * 8)
            addend = word(data, saved + n * 8)
            if info & 255 != 2 or info >> 8 >= len(symbols):
                raise LayoutError('error_structure_layout')
            symbol = symbols[info >> 8]
            if target == section and start <= offset < end:
                raise LayoutError('error_structure_layout')
            relocated = symbol[5] == section
            target_offset = symbol[1] + addend if relocated else None
            # Exported fragment pointers refer to records, unlike the SH array pointer.
            deleted = relocated and start <= target_offset < end and (target_offset - start) // RECORD_SIZE not in retained
            array_pointer = target == section and offset == end + 16
            if deleted and not array_pointer:
                if target == section:
                    raise LayoutError('error_structure_reference')
                removed_slots.add((target, offset))
                put(output, file_offset(sections[target][7] + offset), 0)
                continue
            entries.append((offset, info, addend))
        groups.append((i, descriptor, entries))

    for i, symbol in enumerate(symbols):
        name, value, size, info, other, shndx = symbol
        updated = new_symbols[i]
        if (shndx, value) in removed_slots:
            updated[:] = [0] * 6
        elif shndx == section:
            if value == start and size == count * RECORD_SIZE and info & 15 == 1:
                updated[1:3] = [array_start, len(sources) * RECORD_SIZE]
            else:
                mapped = move(value)
                if mapped is None:
                    updated[:] = [0] * 6
                else:
                    updated[1] = mapped
        struct.pack_into('<IIIBBH', output, file_offset(symbol_offset) + i * 16, *updated)
        put(output, file_offset(symbol_bases) + i * 4, updated[1])

    section_table = word(data, 92)
    for index, item in enumerate(sections):
        entry = file_offset(section_table) + index * 32
        if index == section:
            put(output, entry + 8, len(result_body))
        if item[7]:
            updated = file_offset(item[7])
            put(output, entry + 28, updated)
            put(output, entry + 4, (item[1] + updated - item[7]) & 0xFFFFFFFF)
    used_relocations = set()
    for i, descriptor, entries in groups:
        kind, length, target, relptr, savedptr, rels, saved = descriptor
        for n, (offset, info, addend) in enumerate(entries):
            old_symbol = symbols[info >> 8]
            new_symbol = new_symbols[info >> 8]
            new_offset = move(offset) if target == section else offset
            if new_offset is None:
                raise LayoutError('error_structure_reference')
            if old_symbol[5] == section:
                target_offset = array_start if target == section and offset == end + 16 else move(old_symbol[1] + addend)
                if target_offset is None:
                    raise LayoutError('error_structure_reference')
                addend = target_offset - new_symbol[1]
            elif new_symbol != old_symbol:
                raise LayoutError('error_structure_reference')
            struct.pack_into('<II', output, file_offset(rels) + n * 8, new_offset, info)
            put(output, file_offset(saved) + n * 8, addend & 0xFFFFFFFF)
            # Definitions store section-relative pointers before loading.
            put(output, file_offset(sections[target][7]) + new_offset, (new_symbol[1] + addend) & 0xFFFFFFFF)
        for offset in (rels, saved):
            tail = file_offset(offset) + len(entries) * 8
            output[tail:file_offset(offset) + length * 8] = bytes((length - len(entries)) * 8)
        entry = file_offset(descriptor_offset) + i * 28
        put(output, entry + 4, len(entries))
        for field, pointer, offset in ((12, relptr, rels), (16, savedptr, saved)):
            mapped = file_offset(offset)
            put(output, entry + field, (pointer + mapped - offset) & 0xFFFFFFFF)
            put(output, entry + field + 8, mapped)
        candidates = [n for n in (target + 2, target + 1) if n < len(sections) and sections[n][4] in (4, 9) and sections[n][2] == length * 8 and n not in used_relocations]
        if not candidates:
            raise LayoutError('error_structure_layout')
        relocation_section = candidates[0]
        used_relocations.add(relocation_section)
        put(output, file_offset(section_table) + relocation_section * 32 + 8, len(entries) * 8)

    put(output, 20, len(output))
    for pointer_field, offset_field in ((32, 80), (40, 84), (44, 88), (48, 92), (52, 96), (60, 100), (68, 104), (72, 108)):
        old = word(data, offset_field)
        mapped = file_offset(old)
        put(output, offset_field, mapped)
        put(output, pointer_field, (word(data, pointer_field) + mapped - old) & 0xFFFFFFFF)
    # Preserve the loader entry's section-relative location.
    put(output, 76, move(word(data, 76)))
    read_definition('<rebuilt>', output)
    return bytes(output)


def blank_record():
    row = bytearray(RECORD_SIZE)
    struct.pack_into('<4i', row, 0x14, -1, -1, 0, 0)
    for offset in (0x24, 0x28):
        struct.pack_into('<f', row, offset, 1)
    for offset in (0x34, 0x38):
        struct.pack_into('<f', row, offset, 16)
    for offset in (0x3C, 0x40, 0x44, 0x48):
        struct.pack_into('<f', row, offset, 128)
    struct.pack_into('<3i', row, 0x70, -1, -1, -1)
    return bytes(row)
