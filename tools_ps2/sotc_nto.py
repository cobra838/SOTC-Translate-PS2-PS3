"""SOTC PS2 NTO/XFF <-> PNG, following ICO ico_tm2.py's needs_json model.

Known geometry/header fields are reconstructed from PNGs and mipmaps.
Only nondefault settings and original non-image field differences use JSON.
No binary sidecars or original source texture are needed for packing.
NTO dimensions use width in the low nibble and height in the high nibble.
Pixel address mapping: https://github.com/Lenbok/dormin/blob/master/swizzle.c
"""
from __future__ import annotations

import argparse
from functools import lru_cache
import json
import math
import re
from pathlib import Path
import struct

import numpy as np
from PIL import Image, ImageColor

FORMAT = 'sotc-nto-png'

# Offsets relative to NTO2, verified against MANAGER.XFF texture routines.
NTO_PARAMETERS = {
    'animation': {
        'time_offset': (0x20, 'f', 0.0),
        'time_scale': (0x24, 'f', 1.0),
        'u_scroll_speed': (0x28, 'i', 0),
        'v_scroll_speed': (0x2C, 'i', 0),
        'u_oscillation_amplitude': (0x30, 'i', 0),
        'v_oscillation_amplitude': (0x34, 'i', 0),
        'u_amplitude_variation': (0x38, 'i', 0),
        'v_amplitude_variation': (0x3C, 'i', 0),
        'u_amplitude_period': (0x40, 'f', 0.0),
        'v_amplitude_period': (0x44, 'f', 0.0),
        'u_oscillation_period': (0x48, 'f', 3.0),
        'v_oscillation_period': (0x4C, 'f', 3.0),
        'u_period_variation': (0x50, 'f', 0.0),
        'v_period_variation': (0x54, 'f', 0.0),
        'u_period_variation_period': (0x58, 'f', 0.0),
        'v_period_variation_period': (0x5C, 'f', 0.0),
        'palette_start': (0x60, 'I', 0),
        'palette_end': (0x64, 'I', 0),
        'palette_interval': (0x68, 'I', 0),
        'palette_step': (0x6C, 'i', 0),
        'palette_interpolation': (0x70, 'I', 1),
    },
    'sampling': {
        'mag_filter': (0x74, 'I', 1),
        'min_filter': (0x78, 'I', 4),
        'texture_function': (0x7C, 'I', 0),
        'alpha_test': (0x80, 'I', 5),
        'alpha_reference': (0x84, 'I', 64),
        'alpha_fail': (0x88, 'I', 1),
        'z_test_always': (0x8C, 'I', 0),
        'lod_bias': (0x90, 'i', -50),
        'lod_scale': (0x94, 'I', 0),
    },
}


def read_parameters(header):
    result = {}
    for group, fields in NTO_PARAMETERS.items():
        values = {}
        for name, (offset, fmt, default) in fields.items():
            raw = header[offset:offset + 4]
            value = struct.unpack('<' + fmt, raw)[0]
            if fmt == 'f' and not math.isfinite(value):
                continue  # Preserve non-finite bit patterns through nto_fields.
            if raw != struct.pack('<' + fmt, default):
                values[name] = value
        if values:
            result[group] = values
    return result


def write_parameters(header, settings):
    for group, fields in NTO_PARAMETERS.items():
        values = settings.get(group, {})
        if not isinstance(values, dict):
            raise ValueError(f'{group} settings must be an object')
        for name, value in values.items():
            if name not in fields:
                raise ValueError(f'Unknown {group} setting: {name}')
            offset, fmt, _ = fields[name]
            if fmt == 'f' and not math.isfinite(value):
                raise ValueError(f'{group}.{name} must be finite')
            struct.pack_into('<' + fmt, header, offset, value)


@lru_cache(maxsize=128)
def addresses(width, height, bpp, swizzle):
    count = width * height
    if swizzle == 0 or bpp == 32:
        return np.arange(count, dtype=np.int64).reshape(height, width)
    if swizzle != 1:
        raise ValueError(f'Unsupported swizzle mode: {swizzle}')
    y, x = np.indices((height, width), dtype=np.int64)
    swap = (((y + 2) >> 2) & 1) * 4
    row = (((y & ~3) >> 1) + (y & 1)) & 7
    if bpp == 8:
        result = (y & ~15) * width + (x & ~15) * 2
        result += row * width * 2 + ((x + swap) & 7) * 4 + ((y >> 1) & 1) + ((x >> 2) & 2)
    else:
        pages_horizontal = (width + 127) // 128
        pitch = max(width, 128)
        page = (y // 128) * pages_horizontal + x // 128
        location = (page // pages_horizontal) * 32 * pitch * 2 + (page % pages_horizontal) * 64 * 4
        location += (((x & 127) & ~31) >> 1) * pitch + ((y & 127) & ~15) * 2
        location += row * pitch * 2 + ((x + swap) & 7) * 4 + ((x >> 3) & 3)
        result = location * 2 + ((y >> 1) & 1)
    if int(result.max()) >= count or len(np.unique(result)) != count:
        raise ValueError(f'Unsupported swizzle dimensions: {width}x{height}/{bpp}')
    return result


def read_document(data):
    if len(data) < 0x70 or data[:4] not in (b'xff\0', b'xff2'):
        raise ValueError('Expected an XFF-wrapped NTO')
    if struct.unpack_from('<I', data, 20)[0] != len(data):
        raise ValueError('XFF size does not match file length')
    count = struct.unpack_from('<I', data, 64)[0]
    table = struct.unpack_from('<I', data, 92)[0]
    if count != 2 or table + count * 32 > len(data):
        raise ValueError('Unsupported XFF section table')
    section = table + 32
    section_size = struct.unpack_from('<I', data, section + 8)[0]
    base = struct.unpack_from('<I', data, section + 28)[0]
    if base + 32 > len(data) or data[base:base + 4] != b'NTO2':
        raise ValueError('NTO2 section not found')
    pixel, palette = struct.unpack_from('<II', data, base + 20)
    kind, mip, dimensions, swizzle = data[base + 28:base + 32]
    if kind not in (0, 0x13, 0x14):
        raise ValueError(f'Unsupported NTO pixel format: {kind:#x}')
    bpp = {0: 32, 0x13: 8, 0x14: 4}[kind]
    width, height = 1 << (dimensions & 15), 1 << (dimensions >> 4)
    levels = mip >> 4
    if not 1 <= levels <= max(width, height).bit_length():
        raise ValueError('Invalid mipmap count')
    document = dict(format=FORMAT, file_size=len(data), bpp=bpp, swizzle=swizzle, alpha='raw', levels=[])
    offset = base + pixel
    for i in range(levels):
        w, h = width >> i, height >> i
        if not w or not h or w * h * bpp % 8:
            raise ValueError('Invalid mipmap dimensions')
        addresses(w, h, bpp, (swizzle >> i) & 1)
        size = w * h * bpp // 8
        document['levels'].append(dict(width=w, height=h, offset=offset, size=size))
        offset += size
    if offset != base + palette:
        raise ValueError('Unexpected gap or size in mipmap data')
    document['palette_offset'] = offset
    document['palette_size'] = 0 if bpp == 32 else (1 << bpp) * 4
    if base + section_size > len(data) or offset + document['palette_size'] > base + section_size:
        raise ValueError('Texture data exceeds its XFF section')
    return document


def image_path(base, level):
    return base if level == 0 else base.with_name(f'{base.stem}_mip{level}.png')


def palette_position(index: int, bpp: int) -> int:
    if bpp == 4:
        return index
    # PS2 CSM1 swaps the second and third groups of eight colors in each 32.
    return (index & 0xE7) | ((index & 8) << 1) | ((index & 16) >> 1)


def palette_bytes(image, colors):
    # Adapted from ICO tools/ico_tm2.py: png_palette, preserving palette indexes.
    values = image.getpalette()
    if values is None or len(values) < colors * 3:
        raise ValueError(f'PNG needs {colors} palette entries')
    alpha = [255] * colors
    transparency = image.info.get('transparency')
    if isinstance(transparency, int):
        if transparency < colors:
            alpha[transparency] = 0
    elif isinstance(transparency, bytes):
        alpha[:min(colors, len(transparency))] = transparency[:colors]
    elif transparency is not None:
        raise ValueError('Unsupported PNG transparency')
    return bytes(c for i in range(colors) for c in (*values[i * 3:i * 3 + 3], alpha[i]))


def convert_alpha(values, mode, inverse=False):
    values = np.array(values, dtype=np.uint8, copy=True)
    if mode == 'raw':
        return values
    if mode != 'png':
        raise ValueError('Unknown alpha mode')
    alpha = values[..., 3].astype(np.uint16)
    if inverse:
        if np.any((alpha != 255) & ((alpha & 1) != 0)):
            raise ValueError('PNG alpha must be even or 255 for exact PS2 conversion')
        values[..., 3] = np.where(alpha == 255, 128, alpha // 2)
    else:
        values[..., 3] = np.minimum(alpha * 2, 255)
    return values



def alpha_runs(values):
    alpha = values[..., 3].ravel()
    if not len(alpha):
        return []
    edges = np.concatenate(([0], np.flatnonzero(alpha[1:] != alpha[:-1]) + 1, [len(alpha)]))
    return [[int(start), int(end - start), int(alpha[start])] for start, end in zip(edges[:-1], edges[1:]) if alpha[start] > 128]


def read_alpha_overflow(data, document):
    result = {}
    if document['bpp'] == 32:
        levels = {}
        for i, level in enumerate(document['levels']):
            values = np.frombuffer(data, dtype=np.uint8, count=level['size'], offset=level['offset']).reshape(-1, 4)
            runs = alpha_runs(values)
            if runs:
                levels[str(i)] = runs
        if levels:
            result['levels'] = levels
    else:
        values = np.frombuffer(data, dtype=np.uint8, count=document['palette_size'], offset=document['palette_offset']).reshape(-1, 4)
        runs = alpha_runs(values)
        if runs:
            result['palette'] = runs
    return result


def restore_alpha_overflow(values, runs):
    alpha = values.reshape(-1, 4)[:, 3]
    previous_end = 0
    for start, length, value in runs:
        if any(type(v) is not int for v in (start, length, value)):
            raise ValueError('Alpha overflow runs must contain integers')
        end = start + length
        if start < previous_end or length <= 0 or end > len(alpha) or not 128 < value <= 255:
            raise ValueError('Invalid alpha overflow run')
        part = alpha[start:end]
        # Preserve an original overflow only while PNG alpha is still 255.
        # Transparent/translucent edits remain edits.
        part[part == 128] = value
        previous_end = end
    return values

def decode_levels(data, document):
    bpp, swizzle = document['bpp'], document['swizzle']
    palette = None
    if bpp != 32:
        start = document['palette_offset']
        palette = np.frombuffer(data[start:start + document['palette_size']], dtype=np.uint8).reshape(-1, 4)
        # Same palette_position mapping as ICO ico_tm2.py; NTO CLUTs use CSM1.
        palette = palette[[palette_position(i, bpp) for i in range(1 << bpp)]]
        palette = convert_alpha(palette, document['alpha'])
    images = []
    for i, level in enumerate(document['levels']):
        w, h, offset, size = (level[k] for k in ('width', 'height', 'offset', 'size'))
        raw = np.frombuffer(data, dtype=np.uint8, count=size, offset=offset)
        if bpp == 32:
            image = Image.fromarray(convert_alpha(raw.reshape(h, w, 4), document['alpha']))
        else:
            if bpp == 4:
                indices = np.empty(w * h, dtype=np.uint8)
                # Native PS2 4 bpp order.
                indices[0::2], indices[1::2] = raw & 15, raw >> 4
            else:
                indices = raw
            pixels = indices[addresses(w, h, bpp, (swizzle >> i) & 1)]
            image = Image.frombytes('P', (w, h), pixels.tobytes())
            image.putpalette(palette[:, :3].tobytes())
            image.info['transparency'] = palette[:, 3].tobytes()
        images.append(image)
    return images


def load_images(source):
    # Same file-level convention as ICO find_file_levels: base + _mipN PNGs.
    paths = {0: source}
    pattern = re.compile(re.escape(source.stem) + r'_mip([1-9][0-9]*)\.png', re.IGNORECASE)
    for path in source.parent.iterdir():
        match = pattern.fullmatch(path.name)
        if match and path.is_file():
            number = int(match.group(1))
            if number in paths:
                raise ValueError('Duplicate mipmap level')
            paths[number] = path
    if set(paths) != set(range(len(paths))):
        raise ValueError('Mipmap levels must be contiguous')
    with source.open('rb') as handle:
        header = handle.read(26)
    if len(header) != 26 or header[:8] != b'\x89PNG\r\n\x1a\n':
        raise ValueError('Expected a PNG file')
    images = []
    for path in (paths[i] for i in range(len(paths))):
        with Image.open(path) as image:
            if image.format != 'PNG' or image.mode not in ('P', 'RGB', 'RGBA'):
                raise ValueError(f'Indexed or RGB/RGBA PNG required: {path}')
            image.load()
            images.append(image.copy())
    bpp = (4 if header[24] <= 4 else 8) if images[0].mode == 'P' else 32
    return images, bpp


def encode_images(images, bpp, swizzle=0, alpha='raw', alpha_overflow=None):
    alpha_overflow = alpha_overflow or {}
    if alpha_overflow and alpha != 'png':
        raise ValueError('Alpha overflow settings require alpha = png')
    if not isinstance(swizzle, int) or not 0 <= swizzle <= 255:
        raise ValueError('Swizzle must be an 8-bit mipmap mask')
    width, height = images[0].size
    if any(n < 1 or n > 32768 or n & (n - 1) for n in (width, height)):
        raise ValueError('NTO dimensions must be powers of two up to 32768')
    if not 1 <= len(images) <= min(15, max(width, height).bit_length()):
        raise ValueError('Invalid mipmap count')
    palette = None
    pixels = bytearray()
    for i, image in enumerate(images):
        if image.size != (width >> i, height >> i):
            raise ValueError('Mipmap dimensions must halve at every level')
        if bpp == 32:
            if image.mode not in ('RGB', 'RGBA'):
                raise ValueError('RGB/RGBA PNG required for all levels')
            rgba = convert_alpha(np.array(image.convert('RGBA')), alpha, inverse=True)
            restore_alpha_overflow(rgba, alpha_overflow.get('levels', {}).get(str(i), []))
            encoded = rgba.tobytes()
        else:
            if image.mode != 'P':
                raise ValueError('Indexed PNG required for all levels')
            current = palette_bytes(image, 1 << bpp)
            rgba = convert_alpha(np.frombuffer(current, dtype=np.uint8).reshape(-1, 4), alpha, inverse=True)
            # The mapping is its own inverse. Overflow positions refer to the
            # stored CLUT, so restore those alpha bytes after the permutation.
            rgba = rgba[[palette_position(i, bpp) for i in range(1 << bpp)]]
            restore_alpha_overflow(rgba, alpha_overflow.get('palette', []))
            current = rgba.tobytes()
            if palette is not None and palette != current:
                raise ValueError('Every mipmap must use the same palette')
            palette = current
            values = np.array(image, dtype=np.uint8)
            if int(values.max()) >= 1 << bpp or values.size * bpp % 8:
                raise ValueError('PNG indices or dimensions do not fit bit depth')
            linear = np.empty(values.size, dtype=np.uint8)
            linear[addresses(image.width, image.height, bpp, (swizzle >> i) & 1).ravel()] = values.ravel()
            if bpp == 8:
                encoded = linear.tobytes()
            else:
                encoded = (linear[0::2] | (linear[1::2] << 4)).tobytes()
        pixels.extend(encoded)
    return bytes(pixels), palette or b''


def make_headers(name, width, height, bpp, count, swizzle, pixels, palette, runtime_base=0, section_address=0, parameters=None, symbol_size=None):
    stem = Path(name).stem.encode('ascii')
    filename = (Path(name).stem + '.nto').encode('ascii') + b'\0'
    base = (0x102 + len(stem) + 1 + 15) & ~15
    body = bytearray(176)
    body[:4] = b'NTO2'
    struct.pack_into('<6I', body, 4, 3, 0, 0, 32, 176, 176 + len(pixels))
    body[28:32] = bytes(({4: 0x14, 8: 0x13, 32: 0}[bpp], count << 4, ((height.bit_length() - 1) << 4) | (width.bit_length() - 1), swizzle))
    for fields in NTO_PARAMETERS.values():
        for offset, fmt, default in fields.values():
            struct.pack_into('<' + fmt, body, offset, default)
    write_parameters(body, parameters or {})
    body.extend(pixels)
    body.extend(palette)
    footer = bytearray(filename)
    footer.extend(bytes((-len(body) - len(footer) - base) % 4))
    section_size = len(body) + len(filename)
    total = base + len(body) + len(footer)
    header = bytearray(base)
    header[:4] = b'xff\0'
    struct.pack_into('<I', header, 12, 1)
    struct.pack_into('<I', header, 20, total)
    struct.pack_into('<I', header, 36, 3)
    struct.pack_into('<I', header, 64, 2)
    offsets = (196, 196, 256, 120, 184, 196, 112, 244)
    struct.pack_into('<8I', header, 80, *offsets)
    # The first offset table holds relocated pointers; the second holds offsets.
    for field, offset in zip((32, 40, 44, 48, 52, 60, 68, 72), offsets):
        struct.pack_into('<I', header, field, runtime_base + offset)
    struct.pack_into('<2I', header, 112, 0, 1)
    struct.pack_into('<I', header, 132, 1)
    struct.pack_into('<I', header, 136, 8)
    struct.pack_into('<I', header, 152, section_address)
    struct.pack_into('<I', header, 156, runtime_base + base)
    struct.pack_into('<I', header, 160, section_size)
    struct.pack_into('<I', header, 164, 16)
    struct.pack_into('<I', header, 168, 1)
    struct.pack_into('<I', header, 180, base)
    struct.pack_into('<4I', header, 212, 1, 0, 0, 0x00010003)
    struct.pack_into('<4I', header, 228, 2, 0, section_size if symbol_size is None else symbol_size, 0x00010011)
    header[244:253] = b'\0.rodata\0'
    header[258:258 + len(stem) + 1] = stem + b'\0'
    return header, body, footer


def nonstandard_words(original, expected):
    if len(original) != len(expected):
        raise ValueError('Unsupported NTO/XFF layout length')
    return {f'0x{i:02X}': original[i:i + 4].hex() for i in range(0, len(original), 4) if original[i:i + 4] != expected[i:i + 4]}


def apply_words(target, words, label):
    seen = set()
    for position, value in words.items():
        offset = int(position, 0)
        value = bytes.fromhex(value)
        if offset < 0 or offset % 4 or not 0 < len(value) <= 4 or offset + len(value) > len(target) or offset in seen:
            raise ValueError(f'Invalid {label} field at {position}')
        target[offset:offset + len(value)] = value
        seen.add(offset)


def build_texture(images, bpp, name, settings=None):
    settings = settings or {}
    swizzle = settings.get('swizzle', 0)
    alpha = settings.get('alpha', 'raw')
    pixels, palette = encode_images(images, bpp, swizzle, alpha, settings.get('alpha_overflow'))
    width, height = images[0].size
    header, body, footer = make_headers(name, width, height, bpp, len(images), swizzle, pixels, palette, settings.get('runtime_base', 0), settings.get('section_address', 0), settings, settings.get('symbol_size'))
    apply_words(header, settings.get('xff_fields', {}), 'XFF')
    nto_header = bytearray(body[:176])
    apply_words(nto_header, settings.get('nto_fields', {}), 'NTO')
    body[:176] = nto_header
    apply_words(footer, settings.get('footer_fields', {}), 'footer')
    result = bytes(header) + bytes(body) + bytes(footer)
    parsed = read_document(result)
    parsed_sizes = [(level['width'], level['height']) for level in parsed['levels']]
    if (parsed['bpp'], parsed['swizzle'], parsed_sizes) != (bpp, swizzle, [image.size for image in images]):
        raise ValueError('Saved nonstandard fields conflict with texture geometry')
    return result


def needs_json(document, images, name):
    # Same decision as ICO needs_json: known defaults are reconstructed;
    # only settings that differ from those defaults need a sidecar.
    settings = document['settings']
    if document['name'] != name:
        return True
    if settings.get('alpha', 'raw') != 'raw' or settings.get('swizzle', 0) != 0:
        return True
    if settings.get('runtime_base', 0) or settings.get('section_address', 0) or 'symbol_size' in settings:
        return True
    if any(settings.get(group) for group in NTO_PARAMETERS):
        return True
    return any(settings.get(key) for key in ('xff_fields', 'nto_fields', 'footer_fields'))


def describe_texture(data, name, alpha='raw'):
    document = read_document(data)
    document['alpha'] = alpha
    overflow = read_alpha_overflow(data, document) if alpha == 'png' else {}
    images = decode_levels(data, document)
    base = struct.unpack_from('<I', data, 180)[0]
    runtime_base = struct.unpack_from('<I', data, 32)[0] - 196
    section_address = struct.unpack_from('<I', data, 152)[0]
    if not 0 <= runtime_base <= 0xFFFFFFFF:
        raise ValueError('Unsupported XFF runtime base')
    pixels, palette = encode_images(images, document['bpp'], document['swizzle'], alpha, overflow)
    parameters = read_parameters(data[base:base + 176])
    symbol_size = struct.unpack_from('<I', data, 236)[0]
    header, body, footer = make_headers(name, images[0].width, images[0].height, document['bpp'], len(images), document['swizzle'], pixels, palette, runtime_base, section_address, parameters, symbol_size)
    if len(header) != base or struct.unpack_from('<8I', data, 80) != (196, 196, 256, 120, 184, 196, 112, 244):
        raise ValueError('Unsupported XFF name/offset layout')
    settings = {}
    for key, value, default in [('swizzle', document['swizzle'], 0), ('alpha', alpha, 'raw'), ('runtime_base', runtime_base, 0), ('section_address', section_address, 0)]:
        if value != default:
            settings[key] = value
    if overflow:
        settings['alpha_overflow'] = overflow
    settings.update(parameters)
    if symbol_size != struct.unpack_from('<I', header, 160)[0]:
        settings['symbol_size'] = symbol_size
    regions = [('xff_fields', data[:base], header), ('nto_fields', data[base:base + 176], body[:176]), ('footer_fields', data[document['palette_offset'] + document['palette_size']:], footer)]
    for key, original, expected in regions:
        differences = nonstandard_words(original, expected)
        if differences:
            settings[key] = differences
    metadata = dict(format=FORMAT, name=name, settings=settings)
    if build_texture(images, document['bpp'], name, settings) != data:
        raise ValueError('Texture layout contains unhandled differences')
    return metadata, images, document['bpp']


def unpack_file(source, output, alpha='raw', overwrite=False, quiet=False):
    document, images, bpp = describe_texture(source.read_bytes(), source.name, alpha)
    metadata = document if needs_json(document, images, output.with_suffix('.nto').name) else None
    targets = [image_path(output, i) for i in range(len(images))]
    json_path = output.with_suffix('.json')
    if source.resolve() in {p.resolve() for p in targets + [json_path]}:
        raise ValueError('Output would overwrite source')
    if not overwrite and any(p.exists() for p in targets + [json_path]):
        raise FileExistsError(f'Output already exists for {output}; use --overwrite')
    output.parent.mkdir(parents=True, exist_ok=True)
    for target, image in zip(targets, images):
        with target.open('wb' if overwrite else 'xb') as handle:
            image.save(handle, format='PNG', bits=bpp if image.mode == 'P' else 8)
    if metadata is not None:
        json_path.write_text(json.dumps(metadata, indent=2) + '\n', encoding='utf-8')
    elif overwrite and json_path.is_file():
        json_path.unlink()
    if not quiet:
        print(f'Unpacked {source} -> {output}; JSON: {metadata is not None}')


def pack_png(source):
    images, bpp = load_images(source)
    path = source.with_suffix('.json')
    if not path.exists():
        return build_texture(images, bpp, source.with_suffix('.nto').name)
    document = json.loads(path.read_text(encoding='utf-8'))
    if document.get('format') != FORMAT:
        raise ValueError('Unsupported NTO metadata format')
    name = document['name']
    if Path(name).name != name or not name.lower().endswith('.nto'):
        raise ValueError('Invalid source texture name')
    return build_texture(images, bpp, name, document['settings'])


def pack_file(source, output, overwrite=False):
    if source.resolve() == output.resolve():
        raise ValueError('Input and output must differ')
    if output.exists() and not overwrite:
        raise FileExistsError(f'Output already exists: {output}')
    data = pack_png(source)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('wb' if overwrite else 'xb') as handle:
        handle.write(data)
    print(f'Packed {source} -> {output}')


def preview(source, output, background=None, overwrite=False):
    data = source.read_bytes()
    document = read_document(data)
    image = decode_levels(data, document)[0].convert('RGBA')
    rgba = np.array(image)
    rgba[:, :, 3] = np.minimum(rgba[:, :, 3].astype(np.uint16) * 2, 255)
    image = Image.fromarray(rgba)
    if background:
        canvas = Image.new('RGBA', image.size, ImageColor.getrgb(background)[:3] + (255,))
        canvas.alpha_composite(image)
        image = canvas.convert('RGB')
    if source.resolve() == output.resolve() or output.exists() and not overwrite:
        raise FileExistsError(f'Output already exists or matches input: {output}')
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('wb' if overwrite else 'xb') as handle:
        image.save(handle, format='PNG')


def png_inputs(source, recursive=False):
    paths = source.rglob('*') if recursive else source.iterdir()
    pngs = [p for p in paths if p.is_file() and p.suffix.lower() == '.png']
    names = {p.with_suffix('').as_posix().casefold() for p in pngs}
    result = []
    for path in pngs:
        match = re.fullmatch(r'(.+)_mip[1-9][0-9]*', path.stem, re.IGNORECASE)
        if match and (path.parent / match.group(1)).as_posix().casefold() in names:
            continue
        result.append(path)
    return sorted(result)


def batch(source, output, packing=False, recursive=False, alpha='raw', overwrite=False):
    if packing:
        inputs = png_inputs(source, recursive)
    else:
        paths = source.rglob('*') if recursive else source.iterdir()
        inputs = sorted(p for p in paths if p.is_file() and p.suffix.lower() == '.nto')
    if not inputs:
        raise ValueError('No supported input files found')
    for path in inputs:
        target = output / path.relative_to(source).with_suffix('.nto' if packing else '.png')
        if packing:
            pack_file(path, target, overwrite)
        else:
            unpack_file(path, target, alpha, overwrite)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    for name in ('unpack', 'pack', 'unpack-dir', 'pack-dir', 'unpack-all', 'pack-all', 'preview'):
        sub = commands.add_parser(name)
        sub.add_argument('source', type=Path)
        sub.add_argument('output', type=Path)
        sub.add_argument('--overwrite', action='store_true')
        if name.startswith('unpack'):
            sub.add_argument('--alpha', choices=('raw', 'png'), default='raw')
        if name == 'preview':
            sub.add_argument('--background')
    args = parser.parse_args()
    try:
        if args.command == 'unpack':
            unpack_file(args.source, args.output, args.alpha, args.overwrite)
        elif args.command == 'pack':
            pack_file(args.source, args.output, args.overwrite)
        elif args.command == 'preview':
            preview(args.source, args.output, args.background, args.overwrite)
        else:
            batch(args.source, args.output, args.command.startswith('pack'), args.command.endswith('all'), getattr(args, 'alpha', 'raw'), args.overwrite)
    except (OSError, ValueError, KeyError, TypeError, struct.error) as error:
        parser.exit(1, f'error: {error}\n')


if __name__ == '__main__':
    main()
