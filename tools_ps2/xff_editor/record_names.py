"""Named SpriteMenuPartsDef exports and the game's MakeStrHashValue."""
import struct


def hash_name(name):
    value = 0
    data = name.encode('ascii')
    if name == 'NULL':
        return 0
    for parity in (0, 1):
        for char in data[parity::2]:
            value = (value * 77 + char - 45) & 0xFFFFFFFF
    return value


def symbols(data):
    start, strings = struct.unpack_from('<II', data, 84)
    result = []
    for i in range(struct.unpack_from('<I', data, 36)[0]):
        fields = struct.unpack_from('<IIIBBH', data, start + i * 16)
        offset = strings + fields[0]
        name = data[offset:data.index(b'\0', offset)].decode('ascii')
        result.append((name, fields))
    return result


def names_by_offset(data, table):
    from model import read_definition
    _, sections, section, base, header = read_definition('<names>', data)
    prefix = 'SpriteMenuPartsDef_' + table + '_'
    result = {}
    for name, fields in symbols(data):
        _, value, size, info, _, shndx = fields
        if not name.startswith(prefix) or info != 0x11 or size != 4 or shndx >= len(sections):
            continue
        if shndx == 0 or value + 4 > sections[shndx][2]:
            continue
        offset = struct.unpack_from('<I', data, sections[shndx][7] + value)[0]
        if header[4] <= offset < header[4] + header[3] * 128 and (offset - header[4]) % 128 == 0:
            short = name[len(prefix):]
            if hash_name(short) == struct.unpack_from('<I', data, base + offset + 4)[0]:
                result[base + offset] = short
    return result


def add_export(data, table, name, record_index):
    """Add the same sdata alias, ELF symbol and R_MIPS_32 relocation as originals."""
    from model import LayoutError, read_definition
    from record_structure import word, put
    _, sections, section, base, header = read_definition('<export>', data)
    sym = symbols(data)
    if not 0 <= record_index < header[3]:
        raise LayoutError('error_record_bounds')
    data_section = next((fields[5] for symbol, fields in sym if symbol.startswith('SpriteMenuPartsDef_' + table + '_') and fields[5] and fields[5] != section), None)
    if data_section is None:
        # Empty tables retain their original sdata section after all aliases are removed.
        names_start = word(data, 80)
        section_names = word(data, 104)
        for i in range(len(sections)):
            offset = names_start + word(data, section_names + i * 4)
            if data[offset:data.index(b'\0', offset)] == b'.sdata':
                data_section = i
                break
    if data_section is None or sections[data_section][4] != 1:
        raise LayoutError('error_structure_layout')
    section_symbol = next((i for i, (_, fields) in enumerate(sym) if fields[5] == section and fields[3] & 15 == 3), None)
    if section_symbol is None:
        raise LayoutError('error_structure_reference')
    descriptors = []
    for i in range(word(data, 56)):
        descriptors.append(list(struct.unpack_from('<7I', data, word(data, 100) + i * 28)))
    candidates = [i for i, desc in enumerate(descriptors) if desc[2] == data_section]
    if not candidates:
        raise LayoutError('error_structure_layout')
    group = max(candidates, key=lambda i: (descriptors[i][1], i))
    descriptor = descriptors[group]
    count, rels, saved = descriptor[1], descriptor[5], descriptor[6]
    alias = sections[data_section][2]
    record_offset = header[4] + record_index * 128
    name_bytes = ('SpriteMenuPartsDef_' + table + '_' + name).encode('ascii') + b'\0'
    strings = word(data, 88)
    strings_section = next((i for i, item in enumerate(sections) if item[4] == 3 and i != 7), None)
    if strings_section is None:
        raise LayoutError('error_structure_layout')
    string_size = sections[strings_section][2]
    old_symbols = word(data, 36)
    symbol_entry = struct.pack('<IIIBBH', string_size, alias, 4, 0x11, 0, data_section)
    changes = []

    def replace(offset, length, payload, multiple=4):
        # Preserve following blocks' alignment, including original padding.
        payload += bytes((length - len(payload)) % multiple)
        changes.append((offset, length, payload))

    def append(offset, length, extra, multiple=4):
        replace(offset, length, data[offset:offset + length] + extra, multiple)

    append(word(data, 96), old_symbols * 4, struct.pack('<I', alias), 16)
    append(sections[data_section][7], alias, struct.pack('<I', record_offset))
    append(word(data, 84), old_symbols * 16, symbol_entry)
    append(strings, string_size, name_bytes)
    new_rel = struct.pack('<II', alias, (section_symbol << 8) | 2)
    addend = record_offset - sym[section_symbol][1][1]
    if count:
        append(rels, count * 8, new_rel)
        append(saved, count * 8, struct.pack('<II', addend, 0))
    else:
        # Zero-length groups can share offsets with other relocation tables.
        replace(len(data), 0, new_rel + struct.pack('<II', addend, 0))
    changes.sort()
    result = bytearray()
    position = 0
    for offset, length, payload in changes:
        if offset < position:
            raise LayoutError('error_structure_layout')
        result.extend(data[position:offset])
        result.extend(payload)
        position = offset + length
    result.extend(data[position:])

    def moved(offset):
        delta = 0
        for start, length, payload in changes:
            if offset < start:
                break
            if offset < start + length:
                return offset + delta
            delta += len(payload) - length
        return offset + delta

    for ptr, off in ((32, 80), (40, 84), (44, 88), (48, 92), (52, 96), (60, 100), (68, 104), (72, 108)):
        old = word(data, off)
        put(result, off, moved(old))
        put(result, ptr, (word(data, ptr) + moved(old) - old) & 0xFFFFFFFF)
    put(result, 20, len(result))
    put(result, 36, old_symbols + 1)
    for i, item in enumerate(sections):
        target = moved(word(data, 92)) + i * 32
        if item[7]:
            put(result, target + 28, moved(item[7]))
            put(result, target + 4, (item[1] + moved(item[7]) - item[7]) & 0xFFFFFFFF)
        if i == data_section:
            put(result, target + 8, alias + 4)
        elif item[4] == 2:
            put(result, target + 8, (old_symbols + 1) * 16)
        elif i == strings_section:
            put(result, target + 8, string_size + len(name_bytes))
    for i, desc in enumerate(descriptors):
        target = moved(word(data, 100)) + i * 28
        for pointer_field, old in ((12, desc[5]), (16, desc[6])):
            destination = moved(old)
            if i == group and count == 0:
                destination = len(result) - 16 + (8 if pointer_field == 16 else 0)
            put(result, target + pointer_field, (desc[pointer_field // 4] + destination - old) & 0xFFFFFFFF)
            put(result, target + pointer_field + 8, destination)
        if i == group:
            put(result, target + 4, count + 1)
    # The nonempty relocation group uses the sdata RELA section.
    put(result, moved(word(data, 92)) + (data_section + 1) * 32 + 8, (count + 1) * 8)
    return bytes(result)
