"""Build the SOTC PS3 button color font from the original CTXR atlas."""
from io import BytesIO
from pathlib import Path
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from fontTools.colorLib.builder import buildCOLR, buildCPAL
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont, newTable
from fontTools.ttLib.tables.ttProgram import Program

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'tools_ps3'))
import ico_ctxr

SOURCE = ROOT / 'work_ps3/ctxr/EU_01.01_TR/bp_precache/nto/_ps3/button_icon_set.ctxr'
OUTPUT = Path(__file__).resolve().parent
SCALE = 48
EM = 2048
HEIGHT = 36
PADDING = 2
FAMILY = 'SOTC PS3 Buttons Color'
GLYPHS = [
    ('L1', (0, 0, 58, 40), '1', []),
    ('L2', (58, 0, 116, 40), '2', []),
    ('R1', (116, 0, 174, 40), '3', []),
    ('R2', (174, 0, 232, 40), '4', []),
    ('Triangle', (0, 40, 40, 78), 'T', [0x25B3, 0x25B2]),
    ('Circle', (40, 40, 80, 78), 'O', [0x25CB, 0x25EF]),
    ('Cross', (80, 40, 120, 78), 'X', [0x00D7, 0x2715]),
    ('Square', (120, 40, 160, 78), 'Q', [0x25A1, 0x25A0]),
    ('Analog', (160, 40, 198, 78), 'A', []),
    ('Start', (198, 40, 240, 78), 'P', []),
    ('Select', (0, 78, 40, 116), 'S', []),
    ('Dpad', (40, 78, 76, 116), 'D', []),
    ('DpadUp', (76, 78, 112, 116), 'U', [0x2191]),
    ('DpadLeft', (182, 78, 220, 116), 'L', [0x2190]),
    ('DpadDown', (148, 78, 182, 116), 'V', [0x2193]),
    ('DpadRight', (112, 78, 148, 116), 'R', [0x2192]),
    ('L3', (0, 116, 74, 154), '5', []),
    ('R3', (74, 116, 148, 154), '6', []),
]


def rectangles(mask):
    active = {}
    result = []
    for y, row in enumerate(np.asarray(mask, dtype=bool)):
        edges = np.diff(np.pad(row.astype(np.int8), (1, 1)))
        spans = list(zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)))
        current = set(spans)
        for span in list(active):
            if span not in current:
                result.append((*span, active.pop(span), y))
        for span in spans:
            active.setdefault(span, y)
    for span, start in active.items():
        result.append((*span, start, len(mask)))
    return result


def outline(mask):
    pen = TTGlyphPen(None)
    pad = (HEIGHT - mask.shape[0]) // 2
    for left, right, top, bottom in rectangles(mask):
        x0, x1 = (int((x + PADDING) * SCALE) for x in (left, right))
        y0 = (HEIGHT - pad - int(bottom)) * SCALE
        y1 = (HEIGHT - pad - int(top)) * SCALE
        pen.moveTo((x0, y0))
        pen.lineTo((x0, y1))
        pen.lineTo((x1, y1))
        pen.lineTo((x1, y0))
        pen.closePath()
    return pen.glyph()


def main():
    texture = ico_ctxr.decode_ctxr(SOURCE.read_bytes())
    atlas = Image.open(BytesIO(ico_ctxr.encode_png_preview(texture[0]))).convert('RGBA')
    if atlas.size != (256, 256):
        raise ValueError(f'Expected the 256x256 PS3 atlas, got {atlas.size}')
    rgba = np.array(atlas)
    palette, indices = np.unique(rgba.reshape(-1, 4), axis=0, return_inverse=True)
    indices = indices.reshape(rgba.shape[:2])
    glyphs = {'.notdef': TTGlyphPen(None).glyph(), 'space': TTGlyphPen(None).glyph()}
    metrics = {'.notdef': (EM // 2, 0), 'space': (SCALE * 10, 0)}
    cmap = {32: 'space', 160: 'space'}
    colors = {}
    for number, (name, rect, key, aliases) in enumerate(GLYPHS):
        crop = atlas.crop(rect)
        bbox = crop.getbbox()
        if bbox is None:
            raise ValueError(f'Empty button: {name}')
        crop = crop.crop(bbox)
        x0, y0 = rect[0] + bbox[0], rect[1] + bbox[1]
        pixels = indices[y0:y0 + crop.height, x0:x0 + crop.width]
        source = np.array(crop, dtype=np.uint16)
        visible = source[:, :, :3].max(axis=2) * source[:, :, 3] >= 64 * 255
        glyphs[name] = outline(visible)
        advance = (crop.width + PADDING * 2) * SCALE
        metrics[name] = (advance, PADDING * SCALE)
        layers = []
        present = sorted(int(v) for v in np.unique(pixels))
        translucent = [index for index in present if 0 < palette[index][3] < 255]
        opaque = [index for index in present if palette[index][3] == 255]
        opaque.sort(key=lambda index: (int(np.ptp(palette[index, :3])) > 4, sum(int(v) for v in palette[index, :3])))
        remaining = np.isin(pixels, opaque)
        # Cover opaque pixels below the later colors. Disjoint antialiased
        # color layers otherwise leave translucent seams inside the button.
        for index in translucent + opaque:
            layer = f'{name}.color{index}'
            mask = remaining if palette[index][3] == 255 else pixels == index
            glyphs[layer] = outline(mask)
            metrics[layer] = (advance, PADDING * SCALE)
            layers.append((layer, index))
            if palette[index][3] == 255:
                remaining = remaining & (pixels != index)
        colors[name] = layers
        codes = [0xE000 + number, ord(key), *aliases]
        if key.isalpha():
            codes.append(ord(key.lower()))
        for code in codes:
            if code in cmap:
                raise ValueError(f'Duplicate Unicode assignment {code:X}')
            cmap[code] = name
    for name, glyph in glyphs.items():
        glyph.recalcBounds(glyphs)
        metrics[name] = (metrics[name][0], glyph.xMin if glyph.numberOfContours else 0)
    fb = FontBuilder(EM, isTTF=True)
    fb.setupGlyphOrder(list(glyphs))
    fb.setupCharacterMap(cmap)
    fb.setupGlyf(glyphs)
    fb.setupHorizontalMetrics(metrics)
    fb.setupHorizontalHeader(ascent=1856, descent=-192, lineGap=0)
    names = dict(familyName=FAMILY, styleName='Regular', uniqueFontIdentifier=FAMILY + ' 1.001', fullName=FAMILY, psName='SOTCPS3ButtonsColor-Regular', version='Version 1.001', description='Color button icons from the original SOTC PS3 atlas. L3 and R3 include the adjacent analog stick.')
    fb.setupNameTable(names)
    fb.setupOS2(sTypoAscender=1856, sTypoDescender=-192, sTypoLineGap=0, usWinAscent=1856, usWinDescent=192, sxHeight=1728, sCapHeight=1728, fsType=0)
    fb.setupPost()
    # Keep every color layer on the same pixel grid, as in the PS2 font.
    for tag, code in (('fpgm', 'b00021'), ('prep', 'b101018e')):
        table = newTable(tag)
        table.program = Program()
        table.program.fromBytecode(bytes.fromhex(code))
        fb.font[tag] = table
    fb.font['COLR'] = buildCOLR(colors, version=0, glyphMap=fb.font.getReverseGlyphMap())
    fb.font['CPAL'] = buildCPAL([[tuple(int(c) / 255 for c in color) for color in palette]])
    target = OUTPUT / 'SOTCPS3ButtonsColor.ttf'
    if target.exists():
        with TTFont(target) as previous:
            fb.font['head'].created = previous['head'].created
            fb.font['head'].modified = previous['head'].modified
        fb.font.recalcTimestamp = False
    buffer = BytesIO()
    fb.save(buffer)
    data = buffer.getvalue()
    if not target.exists() or target.read_bytes() != data:
        target.write_bytes(data)
    lines = [FAMILY, '', 'Клавиши и Unicode-коды совпадают с PS2-шрифтом.', 'L3 и R3 включают стик и надпись.', '', 'Клавиша — Unicode — Значок']
    for number, (name, rect, key, aliases) in enumerate(GLYPHS):
        lines.append(f'{key} — U+{0xE000 + number:04X} — {name}')
    lines.extend(('', 'Цветной TTF: COLR/CPAL.'))
    (OUTPUT / 'keys.txt').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    font = ImageFont.truetype(str(target), 64)
    label = ImageFont.truetype('C:/Windows/Fonts/arial.ttf', 17)
    preview = Image.new('RGB', (900, 600), '#303030')
    draw = ImageDraw.Draw(preview)
    for i, (name, rect, key, aliases) in enumerate(GLYPHS):
        x = 10 + i % 5 * 178
        y = 10 + i // 5 * 150
        draw.text((x, y), f'{key} : {name}', font=label, fill='white')
        draw.text((x, y + 35), chr(0xE000 + i), font=font, embedded_color=True)
    preview.save(OUTPUT / 'preview.png')
    print(target)
    print('Buttons:', len(GLYPHS), 'source colors:', len(palette))


if __name__ == '__main__':
    main()
