"""Build the SOTC PS2 button icon color font from the original indexed atlas."""
from pathlib import Path
from io import BytesIO

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from fontTools.fontBuilder import FontBuilder
from fontTools.ttLib import TTFont, newTable
from fontTools.ttLib.tables.ttProgram import Program
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.colorLib.builder import buildCOLR, buildCPAL

ROOT = Path(__file__).resolve().parents[3]
SOURCE = ROOT / 'test/nico_full/files/nto-png4-alpha/button_icon_set.png'
OUTPUT = Path(__file__).resolve().parent
SCALE = 96
EM = 2048
GLYPHS = [
    ('L1', (0, 0, 29, 20), '1', []),
    ('L2', (29, 0, 58, 20), '2', []),
    ('R1', (58, 0, 87, 20), '3', []),
    ('R2', (87, 0, 116, 20), '4', []),
    ('Triangle', (0, 20, 20, 39), 'T', [0x25B3, 0x25B2]),
    ('Circle', (20, 20, 40, 39), 'O', [0x25CB, 0x25EF]),
    ('Cross', (40, 20, 60, 39), 'X', [0x00D7, 0x2715]),
    ('Square', (60, 20, 80, 39), 'Q', [0x25A1, 0x25A0]),
    ('Analog', (80, 20, 99, 39), 'A', []),
    ('Start', (99, 20, 120, 39), 'P', []),
    ('Select', (0, 39, 20, 58), 'S', []),
    ('Dpad', (20, 39, 38, 58), 'D', []),
    ('DpadUp', (38, 39, 56, 58), 'U', [0x2191]),
    ('DpadLeft', (91, 39, 110, 58), 'L', [0x2190]),
    ('DpadDown', (74, 39, 91, 58), 'V', [0x2193]),
    ('DpadRight', (56, 39, 74, 58), 'R', [0x2192]),
    ('L3', (0, 58, 37, 77), '5', []),
    ('R3', (37, 58, 74, 77), '6', []),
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
    pad = (18 - mask.shape[0]) // 2
    for left, right, top, bottom in rectangles(mask):
        x0, x1 = (int((x + 1) * SCALE) for x in (left, right))
        y0 = round((18 - pad - bottom) * SCALE)
        y1 = round((18 - pad - top) * SCALE)
        pen.moveTo((x0, y0))
        pen.lineTo((x0, y1))
        pen.lineTo((x1, y1))
        pen.lineTo((x1, y0))
        pen.closePath()
    return pen.glyph()


def main():
    with Image.open(SOURCE) as atlas:
        atlas.load()
        if atlas.mode != 'P':
            raise ValueError('Expected original indexed button atlas')
        rgb = atlas.getpalette()
        alphas = atlas.info['transparency']
        palette = [tuple(rgb[i * 3:i * 3 + 3]) + (alphas[i],) for i in range(len(alphas))]
        glyphs = {'.notdef': TTGlyphPen(None).glyph(), 'space': TTGlyphPen(None).glyph()}
        metrics = {'.notdef': (EM // 2, 0), 'space': (SCALE * 5, 0)}
        cmap = {32: 'space', 160: 'space'}
        colors = {}
        mapping = []
        for number, (name, rect, key, aliases) in enumerate(GLYPHS):
            crop = atlas.crop(rect)
            bbox = crop.convert('RGBA').getbbox()
            if bbox is None:
                raise ValueError(f'Empty button: {name}')
            crop = crop.crop(bbox)
            indices = np.array(crop)
            rgba = np.array(crop.convert('RGBA'), dtype=np.uint16)
            visible = rgba[:, :, :3].max(axis=2) * rgba[:, :, 3] >= 64 * 255
            glyphs[name] = outline(visible)
            advance = (crop.width + 2) * SCALE
            metrics[name] = (advance, SCALE)
            layers = []
            for index in sorted(int(v) for v in np.unique(indices)):
                if not palette[index][3]:
                    continue
                layer = f'{name}.color{index}'
                glyphs[layer] = outline(indices == index)
                metrics[layer] = (advance, SCALE)
                layers.append((layer, index))
            colors[name] = layers
            codes = [0xE000 + number, ord(key), *aliases]
            if key.isalpha():
                codes.append(ord(key.lower()))
            for code in codes:
                if code in cmap:
                    raise ValueError(f'Duplicate Unicode assignment {code:X}')
                cmap[code] = name
            mapping.append(dict(name=name, key=key, unicode=f'U+{0xE000 + number:04X}', character=chr(0xE000 + number), aliases=[chr(c) for c in aliases], rect=list(rect)))
        for name, glyph in glyphs.items():
            glyph.recalcBounds(glyphs)
            metrics[name] = (metrics[name][0], glyph.xMin if glyph.numberOfContours else 0)
        fb = FontBuilder(EM, isTTF=True)
        fb.setupGlyphOrder(list(glyphs))
        fb.setupCharacterMap(cmap)
        fb.setupGlyf(glyphs)
        fb.setupHorizontalMetrics(metrics)
        fb.setupHorizontalHeader(ascent=1856, descent=-192, lineGap=0)
        fb.setupNameTable(dict(familyName='SOTC Buttons Color', styleName='Regular', uniqueFontIdentifier='SOTC Buttons Color 1.000', fullName='SOTC Buttons Color', psName='SOTCButtonsColor-Regular', version='Version 1.000', description='Color button icons from the original SOTC PS2 atlas. L3 and R3 each include the adjacent analog circle.'))
        fb.setupOS2(sTypoAscender=1856, sTypoDescender=-192, sTypoLineGap=0, usWinAscent=1856, usWinDescent=192, sxHeight=1728, sCapHeight=1728, fsType=0)
        fb.setupPost()
        # Pixel outlines must stay on their original grid. Without native TrueType programs FreeType auto-hints each COLR layer separately.
        for tag, code in (('fpgm', 'b00021'), ('prep', 'b101018e')):
            table = newTable(tag)
            table.program = Program()
            table.program.fromBytecode(bytes.fromhex(code))
            fb.font[tag] = table
        fb.font['COLR'] = buildCOLR(colors, version=0, glyphMap=fb.font.getReverseGlyphMap())
        fb.font['CPAL'] = buildCPAL([[tuple(c / 255 for c in rgba) for rgba in palette]])
        target = OUTPUT / 'SOTCButtonsColor.ttf'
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
        lines = ['SOTC Buttons Color', '', '\u041a\u043b\u0430\u0432\u0438\u0448\u0438:', '1 = L1; 2 = L2; 3 = R1; 4 = R2; 5 = L3; 6 = R3', 'T = \u25b3; O = \u25cb; X = \u00d7; Q = \u25a1', 'A = Analog; P = START; S = SELECT; D = D-pad', 'U = \u2191; L = \u2190; V = \u2193; R = \u2192', '', '1 2 3 4 T O X Q A P S D U L V R 5 6', '', '\u0412 L3 \u0438 R3 \u043a\u0440\u0443\u0436\u043e\u043a \u0438 \u043d\u0430\u0434\u043f\u0438\u0441\u044c \u0441\u043e\u0441\u0442\u0430\u0432\u043b\u044f\u044e\u0442 \u043e\u0434\u0438\u043d \u0433\u043b\u0438\u0444.', '\u0426\u0432\u0435\u0442\u043d\u043e\u0439 TTF: COLR/CPAL. \u041f\u0440\u043e\u0433\u0440\u0430\u043c\u043c\u0430 \u0434\u043e\u043b\u0436\u043d\u0430 \u043f\u043e\u0434\u0434\u0435\u0440\u0436\u0438\u0432\u0430\u0442\u044c \u0446\u0432\u0435\u0442\u043d\u044b\u0435 \u0448\u0440\u0438\u0444\u0442\u044b.']
        lines += ['', 'Unicode:'] + [f"{item['unicode']} {item['character']} = {item['name']} ({item['key']})" for item in mapping]
        (OUTPUT / 'keys.txt').write_text('\n'.join(lines) + '\n', encoding='utf-8-sig')
    font = ImageFont.truetype(str(target), 64)
    label = ImageFont.truetype('C:/Windows/Fonts/arial.ttf', 17)
    preview = Image.new('RGB', (900, 4 * 150), '#303030')
    draw = ImageDraw.Draw(preview)
    for i, item in enumerate(mapping):
        x = 10 + i % 5 * 178
        y = 10 + i // 5 * 150
        draw.text((x, y), f"{item['key']} : {item['name']}", font=label, fill='white')
        draw.text((x, y + 35), item['character'], font=font, embedded_color=True)
    preview.save(OUTPUT / 'preview.png')
    print(target)
    print('Buttons:', len(mapping), 'glyphs with color layers:', len(colors))


if __name__ == '__main__':
    main()
