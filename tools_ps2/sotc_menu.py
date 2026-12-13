"""Generate a SOTC PS2 menu or subtitle-atlas PNG from UTF-8 text on a new transparent canvas.

Global settings before the first [block]:
output_mode (atlas): atlas produces one texture from all blocks. separate produces one PNG per [filename.png] block.
packing (none): split arranges the left and right halves of a rendered text image above and below each other inside rect.
split_width (256), split_height (48): Width and height of each half for packing=split. Canvas dimensions remain the final output dimensions.
texture (required for atlas): Output name, with no extension or ending in .nto or .png. Output is always PNG; no source image or NTO is opened.
canvas_width (512), canvas_height (256): Logical canvas dimensions in pixels.
palette_cycle (empty): explicit indexed palette, transparent entry first; maps text horizontally through its visible entries for NTO palette animation.
strip_width (0): 0 keeps the canvas layout. A positive width cuts the finished canvas into vertical strips and stacks them top to bottom, as in ICO subtitles.
For scei_C_l use canvas_width = 512, canvas_height = 16, strip_width = 128: output is 128x64.
Rectangles and text placement refer to the logical canvas, before packing.
color_mode (indexed): indexed uses a palette; rgba saves pixels without a palette.
colors (16): Palette size, 16 or 256; ignored when color_mode = rgba.
alpha (128): Output PNG alpha for fully opaque pixels, integer 0..255. 128 keeps PS2 alpha; 255 uses ordinary PNG alpha. Applies to the whole sheet, including shapes, outline and glow. Color AA still specifies opacity 0..255.
--alpha N: Override alpha from TXT for this run; integer 0..255.

Each [block] requires rect = X, Y, W, H.
Text blocks use text = followed by their text.
Rectangle blocks use shape = rectangle and color = #RRGGBBAA, without text =.
Rectangles fill every pixel of rect, replacing RGBA even where alpha is zero.
Polyline blocks use shape = polyline, points = X,Y; X,Y; ... and stroke_width = 1.
Points are relative to rect; fractional coordinates and widths are supported.
Polylines use color and antialiasing; they do not close automatically.
Polygon blocks use shape = polygon and points to draw a closed filled figure.
For polylines and polygons, antialias = none preserves hard pixel edges.
Bitmap blocks use shape = bitmap, pixel_palette = #RRGGBBAA; ... and pixels = followed by rows of hexadecimal palette indices (a dot means index 0).
Bitmap pixels retain their palette colors; canvas scaling uses nearest-neighbor sampling.
Shapes may use repeat = N and repeat_step = DX, DY (integer pixels).
N includes the first copy; all copies must fit the canvas.
Font, alignment, margins, outline and glow do not affect shapes.
Shape colors are reserved in the palette after PS2 alpha normalization.
Text continues up to the next [block]; settings after text = are literal text.
A comment may follow a [block] header. Blank lines at text edges are ignored.
Before text =, blank lines and whole-line # or ; comments are ignored.

Style settings may be global or per block; a block overrides only its own keys:
font (Arial): System name or font file path relative to the TXT.
font_size (15): Pixel size, including fractions such as 13.5.
button_font (empty): Font file or system name for inline {R1}, {Triangle}, {L3}, etc.; button glyphs use their embedded colors.
button_font_size (0): Button size in pixels; 0 follows font_size. Shrinking a block also shrinks buttons proportionally.
button_offset_y (0): Vertical button shift in pixels; positive moves down. Buttons otherwise align to the text's capital-letter height.
font_scale_x (100): Horizontal scale in percent.
bold, italic (false): Request the face or synthesize the missing style. Synthetic bold uses size-dependent fractional contour expansion rendered with oversampling.
antialias (smooth): Text edge coverage: sharp (Sharp), crisp (Crisp), smooth (Smooth), strong (Strong), none (no smoothing). PhotoCraft coverage curves; Pillow still rasterizes the glyphs. Inline button glyphs keep their original alpha.
text_blur (0): Gaussian blur radius in canvas pixels for text only, before outline and glow. Inline buttons stay sharp. Placement and line spacing keep their unblurred bounds.
embedded_color (false): Use a font's embedded colors. Its palette supplies RGB; color AA controls overall opacity. Works globally or per text block.
color (#FFFFFFFF): Text or rectangle fill RGBA, in #RRGGBBAA format.
align (center): left/center/right within rect.
vertical_align (center): top/center/bottom within rect.
margin_x, margin_y (0): Signed placement; with center, positive shifts right/down; with left/right/top/bottom, an inset from that edge.
line_spacing (2): Signed gap between outlined line boxes in bounds mode; added to the font line height in baseline mode.
line_spacing_mode (bounds): bounds measures line_spacing between outlined line boxes; baseline uses a constant baseline-to-baseline step independent of the text.
letter_spacing (0): Extra spacing before horizontal scaling; may be negative.
outline_width (1), outline_color (#000000FF): Outline radius/color.
glow_mode (gaussian): contour fades outward from the nearest glyph boundary without accumulating neighboring shadows; gaussian expands and blurs the combined antialiased glyph coverage taken before text_blur; distance uses radial falloff with accumulated opacity where separate contours overlap.
glow_radius (2), glow_color (#000000C0): Gaussian blur radius or distance falloff width, in pixels; radius 0 disables glow.
glow_spread (0): Additional halo expansion in integer pixels: square before Gaussian blur, radial before distance falloff; does not change outline width.
glow_strength (1): Multiplier for halo density before glow_color opacity; values above 1 darken the halo without reducing its reach.
glow_noise (0): Repeatable opacity variation in the halo, 0..100 percent, without pixel dropout. Glyphs and outline are protected; 0 disables it.
Glow does not affect alignment or fit; it is clipped to rect.
wrap (false): Wrap at spaces within rect. Explicit newlines are preserved.
continue_to (empty, text blocks only): Continue the rendered text in the named record. The receiving record keeps its own text and style and draws it after the incoming image. Linked rects must have equal heights.
overflow (error): error or shrink; --force permits clipping to rect.
min_font_size (1): Minimum size for shrink, including fractions.
debug_bounds (false): Draw a red 1-pixel border on rect's outermost valid pixels, inside rect; it overwrites those pixels and is included in the final palette.

Blocks are drawn in TXT order: rectangles replace pixels; text and polylines alpha-composite.
Each block is clipped to its rect. No original textures or game tables are loaded.
--export-txt OUTPUT writes scaled settings without rendering;
--canvas-width/--canvas-height use the input canvas as reference.
--auto-scale "rect, points, repeat_step, font_size, min_font_size, margin_x, margin_y, letter_spacing, line_spacing, text_blur, outline_width, glow_radius, glow_spread, stroke_width"
X/Y coordinates and spacing scale per axis. Fonts, effects and strokes use the smaller ratio. Integer values and rect edges are rounded.
--overwrite permits replacing the output TXT, never the source.

TXT parsing, block rendering and palette generation copied from ICO tools/ico_menu.py.
Font and text helpers copied from ICO tools/ico_subtitles.py.
"""
from __future__ import annotations
import argparse
from collections import Counter
from dataclasses import dataclass, fields, replace
import math
from pathlib import Path
import re
import sys
import os
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

@dataclass
class Settings:
    canvas_width: int = 512
    canvas_height: int = 48
    debug_bounds: bool = False
    font: str = 'Arial'
    font_size: float = 18.0
    font_scale_x: float = 100.0
    bold: bool = False
    italic: bool = False
    antialias: str = 'smooth'
    text_blur: float = 0.0
    embedded_color: bool = False
    button_font: str = ''
    button_font_size: float = 0.0
    button_offset_y: int = 0
    alpha: int = 128
    color_mode: str = 'indexed'
    background: str = '#00000000'
    color: str = '#FFFFFFFF'
    align: str = 'center'
    vertical_align: str = 'center'
    margin_x: int = 8
    margin_y: int = 2
    line_spacing: int = 2
    line_spacing_mode: str = 'bounds'
    letter_spacing: float = 0.0
    outline_width: int = 1
    outline_color: str = '#000000FF'
    glow_mode: str = 'gaussian'
    glow_radius: float = 2.0
    glow_spread: int = 0
    glow_strength: float = 1.0
    glow_noise: float = 0.0
    glow_color: str = '#000000C0'
    packing: str = 'none'
    split_width: int = 256
    split_height: int = 48
    wrap: bool = False
    overflow: str = 'error'
    min_font_size: float = 1.0
SCALE_STYLE_KEYS = {'font_size', 'min_font_size', 'button_font_size', 'button_offset_y', 'margin_x', 'margin_y', 'letter_spacing', 'line_spacing', 'text_blur', 'outline_width', 'glow_radius', 'glow_spread', 'split_width', 'split_height'}

def scale_parameters(source_size, target_size, parameters: str | None, extra_keys=()) -> tuple[set[str], float, float]:
    if target_size is None and parameters is None:
        return (set(), 1.0, 1.0)
    if target_size is None or any((v is None or v <= 0 for v in target_size)) or (not parameters) or (not parameters.strip()):
        raise ValueError('provide positive --canvas-width and --canvas-height, and --auto-scale')
    names = {name.strip() for name in parameters.split(',')}
    unknown = names - SCALE_STYLE_KEYS - set(extra_keys)
    if unknown:
        raise ValueError(f"unknown --auto-scale parameter(s): {', '.join((repr(n) for n in sorted(unknown)))}")
    if any((v <= 0 for v in source_size)):
        raise ValueError('source canvas dimensions must be positive')
    return (names, target_size[0] / source_size[0], target_size[1] / source_size[1])

def scale_style(settings: Settings, names: set[str], sx: float, sy: float) -> Settings:
    values = {}
    for key in names & SCALE_STYLE_KEYS:
        factor = sx if key in ('margin_x', 'letter_spacing', 'split_width') else sy if key in ('margin_y', 'line_spacing', 'button_offset_y', 'split_height') else min(sx, sy)
        original = getattr(settings, key)
        value = original * factor
        if not math.isfinite(value):
            raise ValueError(f'{key} must be finite')
        values[key] = round(value) if isinstance(original, int) else value
    return replace(settings, **values)

def rgba(value: str) -> tuple[int, int, int, int]:
    if not re.fullmatch('#[0-9a-fA-F]{8}', value):
        raise ValueError(f'expected #RRGGBBAA, got {value!r}')
    return tuple((int(value[i:i + 2], 16) for i in (1, 3, 5, 7)))

def output_name(name: str) -> str:
    if re.search('[<>:"/\\\\|?*\\x00-\\x1f]', name) or name.endswith((' ', '.')) or name in ('.png', '..png') or (name.split('.')[0].upper() in {'CON', 'PRN', 'AUX', 'NUL', *(f'COM{i}' for i in range(1, 10)), *(f'LPT{i}' for i in range(1, 10))}):
        raise ValueError(f'invalid output filename: {name!r}')
    return name

def installed_font_paths() -> list[Path]:
    paths: set[Path] = set()
    if os.name == 'nt':
        import winreg
        system = Path(os.environ.get('WINDIR', 'C:\\Windows')) / 'Fonts'
        local = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'Microsoft/Windows/Fonts'
        roots = [system, local]
        for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            try:
                with winreg.OpenKey(hive, 'SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\Fonts') as key:
                    for index in range(winreg.QueryInfoKey(key)[1]):
                        _, value, _ = winreg.EnumValue(key, index)
                        if isinstance(value, str):
                            p = Path(os.path.expandvars(value))
                            paths.update([p] if p.is_absolute() else [root / p for root in roots])
            except OSError:
                continue
    else:
        roots = [Path('/usr/share/fonts'), Path('/usr/local/share/fonts'), Path('/Library/Fonts'), Path('/System/Library/Fonts'), Path.home() / '.fonts', Path.home() / '.local/share/fonts', Path.home() / 'Library/Fonts']
    for root in roots:
        if root.is_dir():
            paths.update((p for p in root.rglob('*') if p.is_file()))
    return sorted((p for p in paths if p.suffix.lower() in ('.ttf', '.otf', '.ttc') and p.is_file()))

def system_fonts():
    for path in installed_font_paths():
        for index in range(64 if path.suffix.lower() == '.ttc' else 1):
            try:
                font = ImageFont.truetype(str(path), 16, index=index)
            except OSError:
                break
            family, style = font.getname()
            yield (family, style, path, index)

def style_flags(style: str) -> tuple[bool, bool]:
    style = style.casefold()
    return ('bold' in style or 'black' in style or 'heavy' in style, 'italic' in style or 'oblique' in style)

def resolve_font(settings: Settings, base: Path) -> tuple[Path, int, bool, bool]:
    value = settings.font
    if Path(value).suffix.lower() in ('.ttf', '.otf', '.ttc'):
        path = Path(value).expanduser()
        path = path if path.is_absolute() else base / path
        if not path.is_file():
            raise ValueError(f'font file not found: {path}')
        font = ImageFont.truetype(str(path), settings.font_size)
        bold, italic = style_flags(font.getname()[1])
        return (path, 0, settings.bold and (not bold), settings.italic and (not italic))
    requested = ' '.join(value.casefold().split())
    matches = []
    for family, style, path, index in system_fonts():
        family_key = ' '.join(family.casefold().split())
        full_key = ' '.join(f'{family} {style}'.casefold().split())
        if requested not in (family_key, full_key):
            continue
        bold, italic = style_flags(style)
        extra_style = re.sub('\\b(regular|roman|normal|book|bold|italic|oblique)\\b', '', style.casefold()).strip()
        score = 10 * (int(bold != settings.bold) + int(italic != settings.italic))
        score += bool(extra_style)
        if requested == full_key:
            score = -1
        matches.append((score, str(path), index, bold, italic))
    if not matches:
        raise ValueError(f'system font not found: {value!r}; use --list-fonts')
    _, path, index, bold, italic = min(matches)
    return (Path(path), index, settings.bold and (not bold), settings.italic and (not italic))

def letter_positions(text: str, font: ImageFont.FreeTypeFont, spacing: float):
    for i, char in enumerate(text):
        yield (char, float(font.getlength(text[:i + 1]) - font.getlength(char)) + i * spacing)

def faux_bold_radius(size: float) -> float:
    # PhotoCraft crates/text/src/render.rs, revision 9d9cce18e364d344cbc707b096d4bea4623eadbe.
    return max(size / 72.0, min(size / 40.0, 0.45))


def _draw_glyph_mask(text, font, settings, stroke, synthetic_italic, return_offset=False, pixel_grid=1):
    pieces = list(letter_positions(text, font, settings.letter_spacing)) if settings.letter_spacing else [(text, 0)]
    if settings.embedded_color:
        measure = ImageDraw.Draw(Image.new('RGBA', (1, 1)))
        bounds = [measure.textbbox((0, 0), part, font=font, anchor='ls', stroke_width=stroke, embedded_color=True) for part, _ in pieces]
    else:
        bounds = [tuple(font.getbbox(part, anchor='ls', stroke_width=stroke)) for part, _ in pieces]
    left = math.floor(min((box[0] + x for box, (_, x) in zip(bounds, pieces))))
    right = math.ceil(max((box[2] + x for box, (_, x) in zip(bounds, pieces))))
    top, bottom = (min((b[1] for b in bounds)), max((b[3] for b in bounds)))
    # Keep the baseline on the final pixel grid before oversampled rendering.
    # Tight, independently rounded line boxes would rescale each phrase by a
    # slightly different factor when reduced to the target font size.
    if pixel_grid > 1:
        left = math.floor(left / pixel_grid) * pixel_grid
        right = math.ceil(right / pixel_grid) * pixel_grid
        top = math.floor(top / pixel_grid) * pixel_grid
        bottom = math.ceil(bottom / pixel_grid) * pixel_grid
    padding = 2 * pixel_grid
    image = Image.new('RGBA' if settings.embedded_color else 'L', (max(1, right - left + 2 * padding), max(1, bottom - top + 2 * padding)))
    draw = ImageDraw.Draw(image)
    for part, x in pieces:
        fill = (*rgba(settings.color)[:3], 255) if settings.embedded_color else 255
        draw.text((padding - left + x, padding - top), part, font=font, anchor='ls', fill=fill, stroke_width=0 if settings.embedded_color else stroke, stroke_fill=fill, embedded_color=settings.embedded_color)
    if settings.embedded_color and stroke:
        # Keep the font palette when synthesizing bold; Pillow's text stroke
        # otherwise paints the entire color glyph with the stroke color.
        expanded = Image.merge('RGBA', tuple(channel.filter(ImageFilter.MaxFilter(2 * stroke + 1)) for channel in image.split()))
        keep = image.getchannel('A').point([0] + [255] * 255)
        body = Image.composite(image, expanded, keep)
        body.putalpha(expanded.getchannel('A'))
        image = body
    if synthetic_italic:
        shear = 0.22
        extra = math.ceil(image.height * shear)
        image = image.transform((image.width + extra, image.height), Image.Transform.AFFINE, (1, shear, -shear * (image.height - 1), 0, 1, 0), resample=Image.Resampling.BICUBIC)
    box = image.getbbox()
    if box and pixel_grid > 1:
        box = (math.floor(box[0] / pixel_grid) * pixel_grid, math.floor(box[1] / pixel_grid) * pixel_grid, math.ceil(box[2] / pixel_grid) * pixel_grid, math.ceil(box[3] / pixel_grid) * pixel_grid)
    offset = (left - padding + box[0], top - padding + box[1]) if box else (0, 0)
    image = image.crop(box) if box else Image.new(image.mode, (1, max(1, math.ceil(font.size))))
    return (image, offset) if return_offset else image


def _glyph_mask(text: str, font: ImageFont.FreeTypeFont, settings: Settings, synthetic_bold: bool, synthetic_italic: bool, return_offset=False):
    if not text:
        image = Image.new('RGBA' if settings.embedded_color else 'L', (1, max(1, math.ceil(font.size))))
        return (image, (0, -font.getmetrics()[0])) if return_offset else image
    if synthetic_bold:
        # Render the fractional contour expansion before reducing to canvas pixels.
        # Cap the oversampling factor for large text to avoid multiplying its memory use.
        scale = max(1, min(16, math.ceil(256 / font.size)))
        large_font = font.font_variant(size=font.size * scale)
        large_settings = replace(settings, font_scale_x=100, letter_spacing=settings.letter_spacing * scale)
        stroke = round(faux_bold_radius(font.size) * scale)
        image, offset = _draw_glyph_mask(text, large_font, large_settings, stroke, synthetic_italic, return_offset=True, pixel_grid=scale)
        width = max(1, round(image.width * settings.font_scale_x / (100 * scale)))
        height = max(1, round(image.height / scale))
        image = image.resize((width, height), Image.Resampling.BOX)
        offset = (round(offset[0] * settings.font_scale_x / (100 * scale)), round(offset[1] / scale))
        return (image, offset) if return_offset else image
    image, offset = _draw_glyph_mask(text, font, settings, 0, synthetic_italic, return_offset=True)
    if settings.font_scale_x != 100:
        scaled_width = max(1, round(image.width * settings.font_scale_x / 100))
        large_font = font.font_variant(size=font.size * 4)
        large_settings = replace(settings, font_scale_x=100, letter_spacing=settings.letter_spacing * 4)
        large_mask = _glyph_mask(text, large_font, large_settings, synthetic_bold, synthetic_italic)
        image = large_mask.resize((scaled_width, image.height), Image.Resampling.BOX)
        offset = (round(offset[0] * settings.font_scale_x / 100), offset[1])
    return (image, offset) if return_offset else image


def antialias_glyph(image: Image.Image, mode: str) -> Image.Image:
    # PhotoCraft crates/text/src/render.rs::shape_antialias_coverage,
    # revision 625dc57e815ec121a929217df0834c73fd55eef6.
    # Apply once at output resolution, before text opacity, outline and glow.
    if mode == 'smooth':
        return image
    if mode == 'none':
        table = [255 if a >= 128 else 0 for a in range(256)]
    else:
        exponent = {'sharp': 2.2, 'crisp': 1.35, 'strong': 0.55}[mode]
        table = [round(255 * (a / 255) ** exponent) for a in range(256)]
    if image.mode == 'RGBA':
        image = image.copy()
        image.putalpha(image.getchannel('A').point(table))
        return image
    return image.point(table)


def glyph_mask(text: str, font: ImageFont.FreeTypeFont, settings: Settings, synthetic_bold: bool, synthetic_italic: bool, return_offset=False):
    image, offset = _glyph_mask(text, font, settings, synthetic_bold, synthetic_italic, return_offset=True)
    image = antialias_glyph(image, settings.antialias)
    return (image, offset) if return_offset else image


BUTTON_NAMES = ('L1', 'L2', 'R1', 'R2', 'Triangle', 'Circle', 'Cross', 'Square', 'Analog', 'Start', 'Select', 'Dpad', 'DpadUp', 'DpadLeft', 'DpadDown', 'DpadRight', 'L3', 'R3')
BUTTON_CODES = {name.casefold(): chr(0xE000 + i) for i, name in enumerate(BUTTON_NAMES)}
BUTTON_CODES.update({name: BUTTON_CODES['dpad' + name] for name in ('up', 'left', 'down', 'right')})
BUTTON_TOKEN = re.compile(r'\{([A-Za-z0-9_]+)\}')


def mixed_glyph(text, font, settings, bold, italic, button_font, separate=False, return_offset=False):
    runs = []
    start = 0
    for match in BUTTON_TOKEN.finditer(text):
        if match.start() > start:
            runs.append((text[start:match.start()], False))
        name = match[1].replace('_', '').casefold()
        if name not in BUTTON_CODES:
            raise ValueError(f'Unknown button: {match[0]}')
        runs.append((BUTTON_CODES[name], True))
        start = match.end()
    if start < len(text):
        runs.append((text[start:], False))
    if not runs:
        runs.append((text, False))
    placed = []
    run_buttons = []
    cursor = 0.0
    count = 0
    cap = font.getbbox('H', anchor='ls')
    for part, is_button in runs:
        if not part:
            continue
        if count:
            cursor += settings.letter_spacing
        selected = button_font if is_button else font
        run_settings = replace(settings, font_scale_x=100, letter_spacing=0 if is_button else settings.letter_spacing, embedded_color=True if is_button else settings.embedded_color)
        scale = max(1, min(16, math.ceil(256 / font.size))) if bold and not is_button else 1
        large = selected.font_variant(size=selected.size * scale)
        large_settings = replace(run_settings, letter_spacing=run_settings.letter_spacing * scale)
        stroke = round(faux_bold_radius(font.size) * scale) if bold and not is_button else 0
        image, offset = _draw_glyph_mask(part, large, large_settings, stroke, italic and not is_button, return_offset=True)
        if scale != 1:
            image = image.resize((max(1, round(image.width / scale)), max(1, round(image.height / scale))), Image.Resampling.BOX)
            offset = (offset[0] / scale, offset[1] / scale)
        if not is_button:
            image = antialias_glyph(image, settings.antialias)
        if image.mode != 'RGBA':
            colored = Image.new('RGBA', image.size, (*rgba(settings.color)[:3], 255))
            colored.putalpha(image)
            image = colored
        dy = 0
        if is_button:
            bounds = selected.getbbox(part, anchor='ls')
            dy = (cap[1] + cap[3] - bounds[1] - bounds[3]) / 2 + settings.button_offset_y * font.size / settings.font_size
        placed.append((image, round(cursor + offset[0]), round(dy + offset[1])))
        run_buttons.append(is_button)
        cursor += selected.getlength(part) + run_settings.letter_spacing * max(0, len(part) - 1)
        count += len(part)
    if not placed:
        empty = Image.new('RGBA', (1, max(1, math.ceil(font.size))))
        result = (empty, empty.copy(), empty.copy()) if separate else empty
        return (result, (0, -font.getmetrics()[0])) if return_offset else result
    left = min(x for _, x, _ in placed)
    right = max(x + image.width for image, x, _ in placed)
    top = min(y for _, _, y in placed)
    bottom = max(y + image.height for image, _, y in placed)
    result = Image.new('RGBA', (max(1, right - left), max(1, bottom - top)))
    text_image = Image.new('RGBA', result.size) if separate else None
    button_image = Image.new('RGBA', result.size) if separate else None
    for (image, x, y), is_button in zip(placed, run_buttons):
        position = (x - left, y - top)
        result.alpha_composite(image, position)
        if separate:
            (button_image if is_button else text_image).alpha_composite(image, position)
    box = result.getbbox()
    offset = (left + box[0], top + box[1]) if box else (0, -font.getmetrics()[0])
    result = result.crop(box) if box else Image.new('RGBA', (1, max(1, math.ceil(font.size))))
    if separate:
        text_image = text_image.crop(box) if box else Image.new('RGBA', result.size)
        button_image = button_image.crop(box) if box else Image.new('RGBA', result.size)
    if settings.font_scale_x != 100:
        result = result.resize((max(1, round(result.width * settings.font_scale_x / 100)), result.height), Image.Resampling.BOX)
        if separate:
            text_image = text_image.resize(result.size, Image.Resampling.BOX)
            button_image = button_image.resize(result.size, Image.Resampling.BOX)
    result = (result, text_image, button_image) if separate else result
    return (result, offset) if return_offset else result


def line_glyph(text, font, settings, bold, italic, button_font, return_offset=False):
    if button_font is not None:
        return mixed_glyph(text, font, settings, bold, italic, button_font, return_offset=return_offset)
    return glyph_mask(text, font, settings, bold, italic, return_offset=return_offset)

def wrapped_lines(text: str, font: ImageFont.FreeTypeFont, settings: Settings, bold: bool, italic: bool, width: int, button_font=None) -> list[str]:
    lines = []
    for line in text.split('\n'):
        if not settings.wrap or not line.strip():
            lines.append(line)
            continue
        current = ''
        for word in line.split():
            candidate = f'{current} {word}' if current else word
            mask = line_glyph(candidate, font, settings, bold, italic, button_font)
            if current and mask.width + 2 * settings.outline_width > width:
                lines.append(current)
                current = word
            else:
                current = candidate
        lines.append(current)
    return lines

def aligned(space: int, size: int, alignment: str) -> int:
    if alignment in ('left', 'top'):
        return 0
    return (space - size) // 2 if alignment == 'center' else space - size



def effect_noise(mask: Image.Image, percent: float, origin=(0, 0)) -> Image.Image:
    """Adapted from PhotoCraft effects/paint.rs::hash_noise and noise.
    Revision 625dc57e815ec121a929217df0834c73fd55eef6.
    Use its continuous opacity jitter throughout, without falloff pixel dropout.
    """
    if percent == 0:
        return mask
    amount = percent / 100.0
    ox, oy = origin
    pixels = bytearray(mask.tobytes())
    for i, alpha in enumerate(pixels):
        if not alpha:
            continue
        x, y = ox + i % mask.width, oy + i // mask.width
        h = ((x * 0x8DA6B343) & 0xFFFFFFFF) ^ ((y * 0xD8163841) & 0xFFFFFFFF) ^ 0x9E3779B9
        h ^= h >> 15
        h = (h * 0x2C1B3C6D) & 0xFFFFFFFF
        h ^= h >> 12
        n = (h & 0xFFFF) / 65536.0
        value = alpha / 255.0
        value *= 1.0 + (n - 0.5) * 2.0 * amount
        pixels[i] = max(1, round(min(1.0, value) * 255))
    return Image.frombytes('L', mask.size, bytes(pixels))

def distance_glow(mask: Image.Image, radius: float, spread: int) -> Image.Image:
    """Radial max of glyph coverage with a linear falloff, preserving soft edges."""
    result = Image.new('L', mask.size)
    if not mask.getbbox():
        return result
    reach = radius + spread
    limit_x = min(mask.width - 1, math.ceil(reach))
    limit_y = min(mask.height - 1, math.ceil(reach))
    tables = {}
    for dy in range(-limit_y, limit_y + 1):
        for dx in range(-limit_x, limit_x + 1):
            weight = max(0.0, 1.0 - max(0.0, math.hypot(dx, dy) - spread) / radius)
            if not weight:
                continue
            if weight not in tables:
                tables[weight] = [round(a * weight) for a in range(256)]
            shifted = Image.new('L', mask.size)
            shifted.paste(mask, (dx, dy))
            result = ImageChops.lighter(result, shifted.point(tables[weight]))
    return result


def contour_glow(mask: Image.Image, radius: float, spread: int) -> Image.Image:
    # Fit to the fading contour in original menu/subtitle NTO pixels.
    # Unlike a blur, density does not depend on stroke thickness or neighbors.
    result = Image.new('L', mask.size)
    if radius <= 0 or not mask.getbbox():
        return result
    seed = mask.point([0] * 3 + [255] * 253)
    reach = math.ceil(radius + spread)
    tail = math.exp(-2)
    for dy in range(-min(reach, mask.height - 1), min(reach, mask.height - 1) + 1):
        for dx in range(-min(reach, mask.width - 1), min(reach, mask.width - 1) + 1):
            distance = max(0.0, math.hypot(dx, dy) - spread)
            if distance >= radius:
                continue
            opacity = round(255 * (math.exp(-2 * distance / radius) - tail) / (1 - tail))
            shifted = Image.new('L', mask.size)
            shifted.paste(seed, (dx, dy))
            result = ImageChops.lighter(result, shifted.point([0] + [opacity] * 255))
    return result


def mask_fragments(mask: Image.Image):
    """Yield 8-connected mask fragments before text blur and outline expansion."""
    width, height = mask.size
    data = mask.tobytes()
    seen = bytearray(len(data))
    for start, alpha in enumerate(data):
        if not alpha or seen[start]:
            continue
        seen[start] = 1
        pending, points = [start], []
        left, right = start % width, start % width
        top, bottom = start // width, start // width
        while pending:
            i = pending.pop()
            points.append(i)
            x, y = i % width, i // width
            left, right = min(left, x), max(right, x)
            top, bottom = min(top, y), max(bottom, y)
            for ny in range(max(0, y - 1), min(height, y + 2)):
                for nx in range(max(0, x - 1), min(width, x + 2)):
                    j = ny * width + nx
                    if data[j] and not seen[j]:
                        seen[j] = 1
                        pending.append(j)
        size = (right - left + 1, bottom - top + 1)
        fragment = bytearray(size[0] * size[1])
        for i in points:
            fragment[(i // width - top) * size[0] + i % width - left] = data[i]
        yield Image.frombytes('L', size, bytes(fragment)), (left, top)


def overlapping_distance_glow(edge_mask, masks, positions, top, pad, body_width, settings):
    """Accumulate neighboring contours without extending the original halo support."""
    base = distance_glow(edge_mask, settings.glow_radius, settings.glow_spread)
    fragments = []
    for line_y, (fill, _) in zip(positions, masks):
        x = pad + aligned(body_width, fill.width, settings.align)
        y = pad + line_y - top
        for fragment, (fx, fy) in mask_fragments(fill):
            fragments.append((fragment, x + fx, y + fy))
    if len(fragments) < 2:
        return base
    accumulated = Image.new('L', edge_mask.size)
    border = math.ceil(settings.glow_radius + settings.glow_spread + 4 * settings.text_blur) + settings.outline_width + 1
    for fragment, x, y in fragments:
        size = (fragment.width + 2 * border, fragment.height + 2 * border)
        seed = Image.new('L', size)
        seed.paste(fragment, (border, border))
        if settings.text_blur:
            seed = seed.filter(ImageFilter.GaussianBlur(settings.text_blur))
        if settings.outline_width:
            seed = seed.filter(ImageFilter.MaxFilter(2 * settings.outline_width + 1))
        box = (x - border, y - border, x + fragment.width + border, y + fragment.height + border)
        # Each seed stays within the actual combined mask, preserving its reach.
        seed = ImageChops.darker(seed, edge_mask.crop(box))
        halo = distance_glow(seed, settings.glow_radius, settings.glow_spread)
        accumulated.paste(ImageChops.screen(accumulated.crop(box), halo), box[:2])
    result = ImageChops.lighter(base, accumulated)
    protected = edge_mask.point([0] + [255] * 255)
    return Image.composite(base, result, protected)

def text_layer(text: str, font: ImageFont.FreeTypeFont, settings: Settings, bold: bool, italic: bool, width: int, button_font=None, canvas_rect=None) -> tuple[Image.Image, tuple[int, int, int, int], tuple[int, int, int, int] | None]:
    """Return the effect layer, placement box, and visible text/outline bounds."""
    lines = wrapped_lines(text, font, settings, bold, italic, width, button_font)
    colored_text = settings.embedded_color or button_font is not None
    radius = settings.outline_width
    masks = []
    baseline_offsets = []
    color_lines = []
    split_lines = []
    separate_buttons = settings.text_blur > 0 and button_font is not None
    for line in lines:
        if separate_buttons:
            images, offset = mixed_glyph(line, font, settings, bold, italic, button_font, separate=True, return_offset=True)
            glyph, text_image, button_image = images
            split_lines.append((text_image, button_image))
        else:
            glyph, offset = line_glyph(line, font, settings, bold, italic, button_font, return_offset=True)
        baseline_offsets.append(offset[1] - radius)
        color_lines.append(glyph if colored_text else None)
        if colored_text:
            glyph = glyph.getchannel('A')
        body = Image.new('L', (glyph.width + 2 * radius, glyph.height + 2 * radius))
        body.paste(glyph, (radius, radius))
        outline = body.filter(ImageFilter.MaxFilter(2 * radius + 1)) if radius else body
        masks.append((body, outline))
    glow_pad = settings.glow_spread if settings.glow_radius else 0
    glow_reach = settings.glow_radius * (4 if settings.glow_mode == 'gaussian' else 1)
    pad = math.ceil(glow_reach) + glow_pad + math.ceil(settings.text_blur * 4) + 2
    body_width = max((m.width for m, _ in masks))
    if settings.line_spacing_mode == 'baseline':
        # Tight glyph crops retain their original baseline offsets.
        line_advance = font.font.height + 2 * radius + settings.line_spacing
        positions = [i * line_advance + offset for i, offset in enumerate(baseline_offsets)]
    else:
        positions = []
        cursor = 0
        for fill, _ in masks:
            positions.append(cursor)
            cursor += fill.height + settings.line_spacing
    top = min(positions)
    bottom = max(y + fill.height for y, (fill, _) in zip(positions, masks))
    body_height = bottom - top
    size = (body_width + 2 * pad, body_height + 2 * pad)
    fill_mask, edge_mask = (Image.new('L', size), Image.new('L', size))
    color_fill = Image.new('RGBA', size) if colored_text else None
    text_fill = Image.new('RGBA', size) if separate_buttons else None
    button_fill = Image.new('RGBA', size) if separate_buttons else None
    for i, (line_y, (fill, edge), color_line) in enumerate(zip(positions, masks, color_lines)):
        x = pad + aligned(body_width, fill.width, settings.align)
        y = pad + line_y - top
        region = (x, y, x + fill.width, y + fill.height)
        fill_mask.paste(ImageChops.lighter(fill_mask.crop(region), fill), (x, y))
        edge_mask.paste(ImageChops.lighter(edge_mask.crop(region), edge), (x, y))
        if color_line is not None:
            color_fill.alpha_composite(color_line, (x + radius, y + radius))
        if separate_buttons:
            text_image, button_image = split_lines[i]
            text_fill.alpha_composite(text_image, (x + radius, y + radius))
            button_fill.alpha_composite(button_image, (x + radius, y + radius))
    # Preserve coverage at glyph edges; a binary silhouette makes the shadow too dense.
    glow_silhouette = fill_mask.copy() if settings.glow_mode == 'gaussian' and settings.glow_radius else None
    if settings.text_blur:
        blur = ImageFilter.GaussianBlur(settings.text_blur)
        if color_fill is not None:
            # Premultiplication prevents black fringes from transparent RGB pixels.
            source = text_fill if separate_buttons else color_fill
            color_fill = source.convert('RGBa').filter(blur).convert('RGBA')
            if separate_buttons:
                color_fill.alpha_composite(button_fill)
            fill_mask = color_fill.getchannel('A')
        else:
            fill_mask = fill_mask.filter(blur)
        edge_mask = fill_mask.filter(ImageFilter.MaxFilter(2 * radius + 1)) if radius else fill_mask
    result = Image.new('RGBA', size)
    layers = []
    if settings.glow_radius:
        glow_mask = edge_mask
        if settings.glow_mode == 'contour':
            glow_mask = contour_glow(fill_mask, settings.glow_radius, settings.glow_spread)
        elif settings.glow_mode == 'distance':
            glow_mask = overlapping_distance_glow(edge_mask, masks, positions, top, pad, body_width, settings)
        else:
            glow_mask = glow_silhouette
            if settings.glow_spread:
                glow_mask = glow_mask.filter(ImageFilter.MaxFilter(2 * settings.glow_spread + 1))
            glow_mask = glow_mask.filter(ImageFilter.GaussianBlur(settings.glow_radius))
        if settings.glow_strength != 1:
            glow_mask = glow_mask.point([round(min(255, a * settings.glow_strength)) for a in range(256)])
        if settings.glow_noise:
            origin = (-pad, -pad)
            if canvas_rect is not None:
                rx, ry, _, rh = canvas_rect
                height = rh if settings.vertical_align == 'center' else rh - 2 * settings.margin_y
                origin = (rx + settings.margin_x + aligned(width, body_width, settings.align) - pad, ry + settings.margin_y + aligned(height, body_height, settings.vertical_align) - pad)
            noisy = effect_noise(glow_mask, settings.glow_noise, origin)
            # Noise belongs outside the glyph and its outline, including AA pixels.
            protected = edge_mask.point([0] + [255] * 255)
            glow_mask = Image.composite(glow_mask, noisy, protected)
        layers.append((glow_mask, rgba(settings.glow_color), False))
    if radius:
        layers.append((edge_mask, rgba(settings.outline_color), True))
    if not colored_text:
        layers.append((fill_mask, rgba(settings.color), True))
    ink_boxes = []
    for mask, color, is_text in layers:
        layer = Image.new('RGBA', size, color)
        alpha = mask.point([round(a * color[3] / 255) for a in range(256)])
        layer.putalpha(alpha)
        if is_text:
            box = alpha.getbbox()
            if box:
                ink_boxes.append(box)
        result = Image.alpha_composite(result, layer)
    if color_fill is not None:
        opacity = rgba(settings.color)[3]
        alpha = color_fill.getchannel('A').point([round(a * opacity / 255) for a in range(256)])
        color_fill.putalpha(alpha)
        box = alpha.getbbox()
        if box:
            ink_boxes.append(box)
        result = Image.alpha_composite(result, color_fill)
    ink_box = (min((b[0] for b in ink_boxes)), min((b[1] for b in ink_boxes)), max((b[2] for b in ink_boxes)), max((b[3] for b in ink_boxes))) if ink_boxes else None
    return (result, (pad, pad, pad + body_width, pad + body_height), ink_box)

def rgba_png(image: Image.Image, alpha_max: int=128) -> Image.Image:
    image = image.copy()
    image.putalpha(image.getchannel('A').point([(128 if a == 255 else a // 2) if alpha_max == 128 else a * alpha_max // 255 for a in range(256)]))
    return image

def add_export_arguments(parser, extra_keys=()) -> None:
    allowed = SCALE_STYLE_KEYS | set(extra_keys)
    available = ', '.join(sorted(allowed))

    def parameter_list(value):
        if not value.strip() or {name.strip() for name in value.split(',')} - allowed:
            raise argparse.ArgumentTypeError(available)
        return value
    parser.add_argument('--export-txt', type=Path, help='write scaled settings to a new TXT instead of rendering')
    parser.add_argument('--canvas-width', type=int, help='export target width; use with --canvas-height; input canvas is the reference')
    parser.add_argument('--canvas-height', type=int, help='export target height; use with --canvas-width')
    parser.add_argument('--auto-scale', nargs='?', const='', type=parameter_list, metavar='PARAMETERS', help='comma-separated parameters to scale during export (required)')

def txt_sections(contents: str, menu: bool) -> list[tuple[dict[str, int], int]]:
    """Locate settings without treating subtitle/menu text as assignments."""
    lines = contents.splitlines(keepends=True)
    sections = []
    keys = {}
    insert_at = None
    in_text = False
    header = '\\[[^\\]\\r\\n]+\\].*' if menu else '\\[[^\\]\\r\\n]+\\.(?:png|dds)\\].*'
    for i, line in enumerate(lines):
        if re.fullmatch(header, line.strip(), re.IGNORECASE):
            sections.append((keys, i if insert_at is None else insert_at))
            keys, insert_at, in_text = ({}, None, not menu)
        elif not in_text and line.strip() and (not line.lstrip().startswith(('#', ';'))):
            key, sep, _ = line.partition('=')
            if sep:
                key = key.strip()
                if menu and sections and (key == 'text'):
                    in_text, insert_at = (True, i)
                else:
                    keys[key] = i
    sections.append((keys, len(lines) if insert_at is None else insert_at))
    return sections

def rewrite_txt(source: Path, target: Path, updates: list[dict], *, menu: bool=False, overwrite: bool=False) -> None:
    """Write calculated values, preserving text, formatting and file-font references."""
    if target.resolve() == source.resolve():
        raise ValueError('output TXT must differ from the source TXT')
    if target.exists() and (not overwrite):
        raise FileExistsError(f'output already exists: {target}; use --overwrite')
    raw = source.read_bytes()
    contents = raw.decode('utf-8-sig')
    lines = contents.splitlines(keepends=True)
    newline = '\r\n' if '\r\n' in contents else '\n'
    inserts = {}
    for section, (keys, insert_at) in enumerate(txt_sections(contents, menu)):
        values = dict(updates[section]) if section < len(updates) else {}
        for font_key in ('font', 'button_font'):
            if font_key not in keys or source.parent.resolve() == target.parent.resolve():
                continue
            font = Path(lines[keys[font_key]].partition('=')[2].strip().strip('"\'')).expanduser()
            if font.suffix.lower() in ('.ttf', '.otf', '.ttc') and not font.is_absolute():
                absolute = (source.parent / font).resolve()
                values[font_key] = Path(os.path.relpath(absolute, target.parent.resolve())).as_posix()
        for key, value in values.items():
            if isinstance(value, tuple):
                value = '; '.join((f'{x!r}, {y!r}' for x, y in value)) if key == 'points' else ', '.join(map(str, value))
            elif isinstance(value, float):
                value = str(int(value)) if value.is_integer() else repr(value)
            if key in keys:
                i = keys[key]
                match = re.fullmatch('([ \\t]*\\w+[ \\t]*=[ \\t]*)(.*?)([ \\t]*)(\\r?\\n)?', lines[i])
                lines[i] = f"{match[1]}{value}{match[3]}{match[4] or ''}"
            else:
                inserts.setdefault(insert_at, []).append(f'{key} = {value}{newline}')
    result = []
    for i in range(len(lines) + 1):
        if i in inserts:
            if result and (not result[-1].endswith(('\n', '\r'))):
                result.append(newline)
            result.extend(inserts[i])
        if i < len(lines):
            result.append(lines[i])
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open('wb' if overwrite else 'xb') as stream:
        stream.write((b'\xef\xbb\xbf' if raw.startswith(b'\xef\xbb\xbf') else b'') + ''.join(result).encode('utf-8'))
    print(f'Created {target} (scaled settings)')
STYLE_KEYS = {field.name for field in fields(Settings)} - {'canvas_width', 'canvas_height', 'background', 'alpha', 'color_mode'}
SHEET_KEYS = {'texture', 'canvas_width', 'canvas_height', 'colors', 'alpha', 'color_mode', 'strip_width', 'palette_cycle', 'output_mode'}

@dataclass
class Block:
    name: str
    rect: tuple[int, int, int, int]
    settings: Settings
    text: str
    shape: str | None = None
    points: tuple[tuple[float, float], ...] = ()
    stroke_width: float = 1.0
    repeat: int = 1
    repeat_step: tuple[int, int] = (0, 0)
    pixel_palette: tuple[tuple[int, int, int, int], ...] = ()
    continue_to: str = ''

@dataclass
class Menu:
    filename: str
    width: int
    height: int
    colors: int | None
    blocks: list[Block]
    alpha: int = 128
    color_mode: str = 'indexed'
    strip_width: int = 0
    palette_cycle: tuple = ()

def value_for(key: str, value: str, settings: Settings):
    if len(value) >= 2 and value[0] in '"\'' and (value[-1] == value[0]):
        value = value[1:-1]
    kind = type(getattr(settings, key))
    if kind is bool:
        if value.lower() not in ('true', 'false'):
            raise ValueError(f'{key} expects true or false')
        return value.lower() == 'true'
    return kind(value)

def validate_style(s: Settings) -> None:
    if s.packing not in ('none', 'split'):
        raise ValueError('packing must be none or split')
    if s.packing == 'split' and min(s.split_width, s.split_height) < 1:
        raise ValueError('split_width and split_height must be positive')
    for key in ('font_size', 'min_font_size', 'font_scale_x', 'letter_spacing', 'text_blur', 'glow_radius', 'glow_spread', 'glow_strength', 'glow_noise'):
        if not math.isfinite(getattr(s, key)):
            raise ValueError(f'{key} must be finite')
    if not 0 <= s.glow_noise <= 100:
        raise ValueError('glow_noise must be between 0 and 100')
    if not math.isfinite(s.button_font_size) or s.button_font_size < 0 or 0 < s.button_font_size < 1:
        raise ValueError('button_font_size must be 0 or at least 1')
    if s.font_size < 1 or not 1 <= s.min_font_size <= s.font_size:
        raise ValueError('font_size must be >= 1 and min_font_size between 1 and font_size')
    if s.font_scale_x <= 0:
        raise ValueError('font_scale_x must be positive')
    if s.text_blur < 0 or s.outline_width < 0 or s.glow_radius < 0 or s.glow_spread < 0 or s.glow_strength < 0:
        raise ValueError('text_blur, outline_width, glow_radius, glow_spread and glow_strength must be nonnegative')
    for key, allowed in (('line_spacing_mode', ('bounds', 'baseline')), ('glow_mode', ('gaussian', 'distance', 'contour')), ('antialias', ('smooth', 'sharp', 'crisp', 'strong', 'none')), ('align', ('left', 'center', 'right')), ('vertical_align', ('top', 'center', 'bottom')), ('overflow', ('error', 'shrink'))):
        if getattr(s, key) not in allowed:
            raise ValueError(f"{key} must be one of {', '.join(allowed)}")
    for key in ('color', 'outline_color', 'glow_color'):
        rgba(getattr(s, key))
    if not s.font.strip():
        raise ValueError('font must not be empty')

def read_text(path: Path, *, contents: str | None=None, canvas_size=None, scale_keys: str | None=None, updates: list | None=None) -> Menu:
    defaults = Settings(font_size=15.0, margin_x=0, margin_y=0)
    sheet = {'texture': '', 'canvas_width': 512, 'canvas_height': 256, 'colors': 16, 'alpha': 128, 'color_mode': 'indexed', 'strip_width': 0, 'palette_cycle': '', 'output_mode': 'atlas'}
    assigned = set()
    names = set()
    raw_blocks = []
    current = None
    in_text = False
    contents = path.read_text(encoding='utf-8-sig') if contents is None else contents
    for number, line in enumerate(contents.splitlines(), 1):
        header = re.fullmatch('\\[([^\\]\\r\\n]+)\\].*', line.strip())
        if header:
            name = header[1].strip()
            if not name or name.casefold() in names:
                raise ValueError(f'line {number}: empty or duplicate block name {name!r}')
            names.add(name.casefold())
            current = {'name': name, 'settings': replace(defaults), 'rect': None, 'assigned': set(), 'lines': [], 'has_text': False, 'shape': None, 'points': (), 'stroke_width': 1.0, 'repeat': 1, 'repeat_step': (0, 0), 'pixel_palette': (), 'continue_to': ''}
            raw_blocks.append(current)
            in_text = False
            continue
        if in_text:
            current['lines'].append(line)
            continue
        if not line.strip() or line.lstrip().startswith(('#', ';')):
            continue
        key, sep, value = line.partition('=')
        key, value = (key.strip(), value.strip())
        try:
            if not sep:
                raise ValueError('expected key = value before text =')
            used = assigned if current is None else current['assigned']
            if key in used:
                raise ValueError(f'repeated setting {key}')
            if key in ('text', 'pixels') and current is not None:
                if key == 'pixels' and current['shape'] != 'bitmap':
                    raise ValueError('pixels requires shape = bitmap')
                if key == 'text' and current['shape'] == 'bitmap':
                    raise ValueError('bitmap requires pixels instead of text')
                current['has_text'] = in_text = True
                if value:
                    current['lines'].append(value)
            elif key == 'continue_to' and current is not None:
                current['continue_to'] = value.strip("\"'")
            elif key == 'shape' and current is not None:
                if value not in ('rectangle', 'polyline', 'polygon', 'bitmap'):
                    raise ValueError('shape must be rectangle, polyline, polygon or bitmap')
                current['shape'] = value
            elif key == 'pixel_palette' and current is not None:
                current['pixel_palette'] = tuple(rgba(v.strip()) for v in value.split(';'))
                if not 1 <= len(current['pixel_palette']) <= 16:
                    raise ValueError('pixel_palette requires 1..16 RGBA colors')
            elif key == 'points' and current is not None:
                points = tuple((tuple((float(v.strip()) for v in pair.split(','))) for pair in value.split(';')))
                if len(points) < 2 or any((len(pair) != 2 for pair in points)):
                    raise ValueError('points requires at least two X,Y pairs separated by semicolons')
                if any((not math.isfinite(v) for pair in points for v in pair)):
                    raise ValueError('points must be finite')
                current['points'] = points
            elif key == 'stroke_width' and current is not None:
                current['stroke_width'] = float(value)
                if not math.isfinite(current['stroke_width']) or current['stroke_width'] <= 0:
                    raise ValueError('stroke_width must be finite and positive')
            elif key == 'repeat' and current is not None:
                current['repeat'] = int(value)
                if current['repeat'] < 1:
                    raise ValueError('repeat must be positive')
            elif key == 'repeat_step' and current is not None:
                step = tuple((int(v.strip()) for v in value.split(',')))
                if len(step) != 2:
                    raise ValueError('repeat_step requires DX, DY')
                current['repeat_step'] = step
            elif key == 'rect' and current is not None:
                parts = tuple((int(v.strip()) for v in value.split(',')))
                if len(parts) != 4:
                    raise ValueError('rect requires X, Y, W, H')
                current['rect'] = parts
            elif key in STYLE_KEYS:
                settings = defaults if current is None else current['settings']
                setattr(settings, key, value_for(key, value, settings))
            elif key in SHEET_KEYS and current is None:
                if key in ('texture', 'color_mode', 'colors', 'palette_cycle', 'output_mode'):
                    sheet[key] = value.strip('"\'')
                else:
                    sheet[key] = int(value)
            else:
                raise ValueError(f'unknown or misplaced setting {key!r}')
            used.add(key)
        except ValueError as exc:
            raise ValueError(f'line {number}: {exc}') from exc
    if sheet['output_mode'] not in ('atlas', 'separate'):
        raise ValueError('output_mode must be atlas or separate')
    name = sheet['texture']
    if not name or Path(name).suffix.lower() not in ('', '.nto', '.png'):
        raise ValueError('texture must be a name without an extension, or end in .nto or .png')
    output_name(name)
    width, height = (sheet['canvas_width'], sheet['canvas_height'])
    names, sx, sy = scale_parameters((width, height), canvas_size, scale_keys, {'rect', 'points', 'repeat_step', 'stroke_width', 'strip_width'})
    if canvas_size is not None:
        width, height = canvas_size
    if width < 1 or height < 1:
        raise ValueError('canvas_width and canvas_height must be positive')
    strip_width = sheet['strip_width']
    if 'strip_width' in names:
        strip_width = round(strip_width * sx)
    if strip_width < 0 or strip_width > width or (sheet['strip_width'] and not strip_width):
        raise ValueError('strip_width must be 0 or between 1 and canvas_width')
    if sheet['color_mode'] not in ('indexed', 'rgba'):
        raise ValueError('color_mode must be indexed or rgba')
    if sheet['color_mode'] == 'indexed':
        sheet['colors'] = int(sheet['colors'])
        if sheet['colors'] not in (16, 256):
            raise ValueError('colors must be 16 or 256')
    else:
        sheet['colors'] = None
    if not 0 <= sheet['alpha'] <= 255:
        raise ValueError('alpha must be between 0 and 255')
    if not raw_blocks:
        raise ValueError('no [block] sections found')
    validate_style(defaults)
    if updates is not None:
        if not names:
            raise ValueError('--export-txt requires --canvas-width, --canvas-height and --auto-scale')
        scaled = scale_style(defaults, names, sx, sy)
        updates.append(dict(canvas_width=width, canvas_height=height, **({'strip_width': strip_width} if 'strip_width' in names else {}), **{key: getattr(scaled, key) for key in sorted(names & SCALE_STYLE_KEYS)}))
    blocks = []
    for raw in raw_blocks:
        name = raw['name']
        if raw['rect'] is None:
            raise ValueError(f'[{name}]: rect is required')
        if raw['shape'] and raw['shape'] != 'bitmap' and raw['has_text']:
            raise ValueError(f'[{name}]: shape and text cannot be combined')
        if not raw['shape'] and not raw['has_text'] and name.casefold() not in {b['continue_to'].casefold() for b in raw_blocks if b['continue_to']}:
            raise ValueError(f'[{name}]: text or shape is required')
        if raw['shape'] in ('polyline', 'polygon') and (not raw['points']):
            raise ValueError(f'[{name}]: {raw["shape"]} requires points')
        if raw['shape'] == 'polygon' and len(raw['points']) < 3:
            raise ValueError(f'[{name}]: polygon requires at least three points')
        if raw['shape'] not in ('polyline', 'polygon') and 'points' in raw['assigned']:
            raise ValueError(f'[{name}]: points require shape = polyline or polygon')
        if raw['shape'] != 'polyline' and 'stroke_width' in raw['assigned']:
            raise ValueError(f'[{name}]: stroke_width requires shape = polyline')
        if not raw['shape'] and raw['assigned'] & {'repeat', 'repeat_step'}:
            raise ValueError(f'[{name}]: repeat and repeat_step require a shape')
        if raw['shape'] == 'bitmap':
            rows = [line.strip() for line in raw['lines'] if line.strip()]
            bw, bh = raw['rect'][2:]
            if not raw['has_text'] or not raw['pixel_palette']:
                raise ValueError(f'[{name}]: bitmap requires pixel_palette and pixels')
            if not rows or not rows[0] or any(len(row) != len(rows[0]) for row in rows):
                raise ValueError(f'[{name}]: bitmap rows must form a nonempty rectangle')
            for row in rows:
                if any(c not in '.0123456789abcdefABCDEF' or (0 if c == '.' else int(c, 16)) >= len(raw['pixel_palette']) for c in row):
                    raise ValueError(f'[{name}]: invalid bitmap palette index')
            raw['lines'] = rows
        elif raw['pixel_palette']:
            raise ValueError(f'[{name}]: pixel_palette requires shape = bitmap')
        raw['settings'] = scale_style(raw['settings'], names, sx, sy)
        if 'rect' in names:
            x, y, w, h = raw['rect']
            left, top = (round(x * sx), round(y * sy))
            raw['rect'] = (left, top, round((x + w) * sx) - left, round((y + h) * sy) - top)
        if 'points' in names:
            raw['points'] = tuple(((x * sx, y * sy) for x, y in raw['points']))
        if 'repeat_step' in names:
            dx, dy = raw['repeat_step']
            raw['repeat_step'] = (round(dx * sx), round(dy * sy))
        if 'stroke_width' in names:
            raw['stroke_width'] *= min(sx, sy)
        if raw['repeat'] > 1 and raw['repeat_step'] == (0, 0):
            raise ValueError(f'[{name}]: repeated shapes need a nonzero repeat_step')
        x, y, w, h = raw['rect']
        dx, dy = raw['repeat_step']
        last_x = x + (raw['repeat'] - 1) * dx
        last_y = y + (raw['repeat'] - 1) * dy
        if min(x, last_x) < 0 or min(y, last_y) < 0 or w < 1 or (h < 1) or (max(x, last_x) + w > width) or (max(y, last_y) + h > height):
            raise ValueError(f'[{name}]: rect and all copies must be inside the {width}x{height} canvas')
        try:
            if raw['shape']:
                rgba(raw['settings'].color)
            else:
                validate_style(raw['settings'])
        except ValueError as exc:
            raise ValueError(f'[{name}]: {exc}') from exc
        if updates is not None:
            values = {key: getattr(raw['settings'], key) for key in names & SCALE_STYLE_KEYS & raw['assigned']}
            for key in names & {'rect', 'points', 'repeat_step', 'stroke_width'}:
                if key in raw['assigned'] or (key == 'stroke_width' and raw['shape'] == 'polyline'):
                    values[key] = raw[key]
            updates.append(values)
        lines = raw['lines']
        while lines and (not lines[0].strip()):
            lines.pop(0)
        while lines and (not lines[-1].strip()):
            lines.pop()
        blocks.append(Block(name, raw['rect'], raw['settings'], '\n'.join(lines), raw['shape'], raw['points'], raw['stroke_width'], raw['repeat'], raw['repeat_step'], raw['pixel_palette'], raw['continue_to']))
    text_chains(blocks)
    cycle = tuple(rgba(value.strip()) for value in sheet['palette_cycle'].split(';') if value.strip())
    if cycle and (sheet['color_mode'] != 'indexed' or len(cycle) != sheet['colors'] or cycle[0][3] != 0 or any(color[3] == 0 for color in cycle[1:])):
        raise ValueError('palette_cycle requires indexed mode, colors entries, transparent entry 0 and visible remaining entries')
    return Menu(Path(sheet['texture']).with_suffix('.png').name, width, height, sheet['colors'], blocks, sheet['alpha'], sheet['color_mode'], strip_width, cycle)

def render_block(block: Block, font_spec, force: bool, button_font_spec=None) -> tuple[Image.Image, float]:
    s = block.settings
    _, _, w, h = block.rect
    if not block.shape and s.packing == 'split':
        if w < s.split_width or h < 2 * s.split_height:
            raise ValueError('rect must fit split_width by 2 * split_height pixels')
        source = replace(block, rect=(0, 0, 2 * s.split_width, s.split_height), settings=replace(s, packing='none'))
        tile, size = render_block(source, font_spec, force, button_font_spec)
        packed = Image.new('RGBA', (w, h))
        packed.paste(tile.crop((0, 0, s.split_width, s.split_height)), (0, 0))
        packed.paste(tile.crop((s.split_width, 0, 2 * s.split_width, s.split_height)), (0, s.split_height))
        packed.info.update(tile.info)
        return packed, size
    tile = Image.new('RGBA', (w, h), rgba(s.background))
    size = s.font_size
    if block.shape == 'rectangle':
        tile.paste(rgba(s.color), (0, 0, w, h))
    elif block.shape == 'bitmap':
        rows = block.text.splitlines()
        data = bytes(channel for row in rows for c in row for channel in block.pixel_palette[0 if c == '.' else int(c, 16)])
        tile = Image.frombytes('RGBA', (len(rows[0]), len(rows)), data)
        tile = tile.resize((w, h), Image.Resampling.NEAREST)
    elif block.shape in ('polyline', 'polygon'):
        scale = 1 if s.antialias == 'none' else 8
        mask = Image.new('L', (w * scale, h * scale))
        points = [(round(x * scale), round(y * scale)) for x, y in block.points]
        if block.shape == 'polygon':
            ImageDraw.Draw(mask).polygon(points, fill=255)
        else:
            ImageDraw.Draw(mask).line(points, fill=255, width=max(1, round(block.stroke_width * scale)), joint='curve')
        mask = mask.resize((w, h), Image.Resampling.BOX)
        color = rgba(s.color)
        tile.paste(color, (0, 0, w, h))
        tile.putalpha(mask.point([round(a * color[3] / 255) for a in range(256)]))
    elif block.text:
        path, index, bold, italic = font_spec
        width = w if s.align == 'center' else w - 2 * s.margin_x
        height = h if s.vertical_align == 'center' else h - 2 * s.margin_y
        lower = s.min_font_size if s.overflow == 'shrink' else s.font_size
        for step in range(math.ceil(s.font_size - lower) + 1):
            size = max(lower, s.font_size - step)
            font = ImageFont.truetype(str(path), size, index=index)
            button_font = None
            if button_font_spec is not None:
                button_path, button_index, _, _ = button_font_spec
                button_size = s.button_font_size * size / s.font_size if s.button_font_size else size
                button_font = ImageFont.truetype(str(button_path), button_size, index=button_index)
            layer, box, ink = text_layer(block.text, font, s, bold, italic, width, button_font, canvas_rect=block.rect)
            x = s.margin_x + aligned(width, box[2] - box[0], s.align) - box[0]
            y = s.margin_y + aligned(height, box[3] - box[1], s.vertical_align) - box[1]
            outside = {} if ink is None else {'left': max(0, -(x + ink[0])), 'top': max(0, -(y + ink[1])), 'right': max(0, x + ink[2] - w), 'bottom': max(0, y + ink[3] - h)}
            if not any(outside.values()):
                break
        else:
            edges = ', '.join((f'{side}={n}px' for side, n in outside.items() if n))
            message = f'text/outline outside rect ({edges}) at font_size={size:g}'
            if not force:
                raise ValueError(message + '; adjust settings, use overflow=shrink or --force')
            tile.info['text_overflow'] = [{'block': block.name, 'outside': {edge: amount for edge, amount in outside.items() if amount}}]
            print(f'Warning: [{block.name}]: {message}; clipped to rect', file=sys.stderr)
        if s.glow_radius:
            effect = layer.getchannel('A').getbbox()
            if effect is not None:
                effect_outside = {'left': max(0, -(x + effect[0])), 'top': max(0, -(y + effect[1])), 'right': max(0, x + effect[2] - w), 'bottom': max(0, y + effect[3] - h)}
                edges = {edge: amount for edge, amount in effect_outside.items() if amount > outside.get(edge, 0)}
                if edges:
                    tile.info['glow_overflow'] = [{'block': block.name, 'outside': edges}]
        tile.alpha_composite(layer, (x, y))
    if s.debug_bounds:
        ImageDraw.Draw(tile).rectangle((0, 0, w - 1, h - 1), outline=(255, 0, 0, 255))
    return (tile, size)


def neutral_palette(image: Image.Image, count: int, fixed_colors, normalize_alpha):
    """Keep foreground RGB while fitting its coverage separately from shadow shades."""
    def pixels(raw):
        return zip(raw[0::4], raw[1::4], raw[2::4], raw[3::4])
    raw = image.tobytes()
    frequencies = Counter(pixels(raw))
    candidates = [(0, 0, 0, 0)]
    for r, g, b, a in fixed_colors:
        a = normalize_alpha(a)
        pixel = (r, g, b, a) if a else (0, 0, 0, 0)
        if pixel in frequencies and pixel not in candidates:
            candidates.append(pixel)
    reserved = set(candidates)
    brightest = max((max(pixel[:3]) for pixel in frequencies if pixel[3]), default=255)
    def role(pixel):
        if max(pixel[:3]) <= 2:
            return 'shadow'
        if min(pixel[:3]) >= brightest - 2:
            return 'foreground'
        return 'mixed'
    # Bitmap white (254/254) and text white (255/255) are effectively
    # the same solid endpoint. Reuse it instead of wasting an edge shade.
    fixed_equivalents = {}
    foreground_fixed = [pixel for pixel in candidates if pixel[3] >= 253 and role(pixel) == 'foreground']
    for pixel in frequencies:
        if pixel not in reserved and pixel[3] >= 253 and role(pixel) == 'foreground':
            nearby = [fixed for fixed in foreground_fixed if max(abs(a - b) for a, b in zip(pixel, fixed)) <= 1]
            if nearby:
                fixed_equivalents[pixel] = min(nearby)
    pools = {}
    for pixel, frequency in frequencies.items():
        if pixel not in reserved and pixel not in fixed_equivalents:
            pools.setdefault(role(pixel), Counter())[pixel] = frequency
    available = count - len(candidates)
    if not pools:
        return image
    # Fixed bitmap colours already provide coverage for their roles. Counting them avoids spending extra slots on shadows while text edges get only one.
    fixed_roles = Counter(role(pixel) for pixel in candidates if pixel[3])
    slots = {key: 0 if fixed_roles[key] else 1 for key in pools}
    if available < sum(slots.values()):
        return None
    priorities = {'foreground': 0.55, 'shadow': 0.25, 'mixed': 0.20}
    for _ in range(available - sum(slots.values())):
        eligible = [key for key in pools if slots[key] < len(pools[key])]
        if not eligible:
            break
        key = max(eligible, key=lambda key: priorities[key] / (fixed_roles[key] + slots[key] + 1))
        slots[key] += 1
    for key, frequencies_in_pool in pools.items():
        if not slots[key]:
            continue
        data = b''.join(bytes(pixel) * frequency for pixel, frequency in frequencies_in_pool.items())
        source = Image.frombytes('RGBA', (len(data) // 4, 1), data)
        alpha = source.getchannel('A')
        if key == 'mixed':
            luminance = ImageChops.multiply(source.getchannel('R'), alpha)
            encoded = Image.merge('RGB', (luminance, alpha, Image.new('L', source.size)))
        else:
            encoded = alpha.convert('RGB')
        reduced = encoded.quantize(colors=slots[key], method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
        groups = {}
        for (index, pixel), frequency in Counter(zip(reduced.tobytes(), pixels(data))).items():
            groups.setdefault(index, Counter())[pixel] = frequency
        for group in groups.values():
            total = sum(group.values())
            total_alpha = sum(pixel[3] * frequency for pixel, frequency in group.items())
            a = normalize_alpha(round(total_alpha / total))
            rgb = tuple(round(sum(pixel[channel] * pixel[3] * frequency for pixel, frequency in group.items()) / total_alpha) for channel in range(3))
            candidate = (*rgb, a) if a else (0, 0, 0, 0)
            if candidate not in candidates:
                candidates.append(candidate)
    def features(pixel):
        r, g, b, a = pixel
        return (r * a, g * a, b * a, 255 * a)
    encoded_candidates = [(pixel, features(pixel)) for pixel in candidates]
    mapping = {}
    for pixel in frequencies:
        if pixel in reserved:
            best = pixel
        elif pixel in fixed_equivalents:
            best = fixed_equivalents[pixel]
        elif role(pixel) in ('foreground', 'shadow'):
            # A translucent white edge must stay white on both dark and light backgrounds.
            eligible = [candidate for candidate in candidates if candidate[3] and role(candidate) == role(pixel)]
            if eligible:
                best = min(eligible, key=lambda candidate: (abs(pixel[3] - candidate[3]), sum(abs(pixel[c] - candidate[c]) for c in range(3))))
                if pixel[3] < best[3] / 2:
                    best = (0, 0, 0, 0)
            else:
                value = features(pixel)
                best, _ = min(encoded_candidates, key=lambda item: sum((x - y) ** 2 for x, y in zip(value, item[1])))
        else:
            value = features(pixel)
            best, _ = min(encoded_candidates, key=lambda item: sum((x - y) ** 2 for x, y in zip(value, item[1])))
        mapping[pixel] = bytes(best)
    return Image.frombytes('RGBA', image.size, b''.join(mapping[pixel] for pixel in pixels(raw)))


def indexed_png(image: Image.Image, count: int, fixed_colors=(), alpha_max: int=128) -> Image.Image:

    def normalize_alpha(a):
        return (255 if a == 255 else a // 2 * 2) if alpha_max == 128 else a

    def normalize(im):
        pixels = bytearray(im.tobytes())
        pixels[3::4] = bytes((normalize_alpha(a) for a in pixels[3::4]))
        for i in range(0, len(pixels), 4):
            if pixels[i + 3] == 0:
                pixels[i:i + 3] = b'\x00\x00\x00'
        return Image.frombytes('RGBA', im.size, bytes(pixels))
    image = normalize(image)

    def pixels(im):
        raw = im.tobytes()
        return zip(raw[0::4], raw[1::4], raw[2::4], raw[3::4])
    colors = set(pixels(image))
    chromatic = {pixel for pixel in colors if pixel[3] and max(pixel[:3]) - min(pixel[:3]) > 2}
    if len(colors | {(0, 0, 0, 0)}) > count and 0 < len(chromatic) <= count // 4:
        # Reserve small icon palettes separately from neutral text and halo shades.
        neutral = Image.frombytes('RGBA', image.size, b''.join(bytes((0, 0, 0, 0) if pixel in chromatic else pixel) for pixel in pixels(image)))
        neutral_fixed = [pixel for pixel in fixed_colors if max(pixel[:3]) - min(pixel[:3]) <= 2]
        reduced = neutral_palette(neutral, count - len(chromatic), neutral_fixed, normalize_alpha)
        if reduced is not None:
            image = Image.frombytes('RGBA', image.size, b''.join(bytes(original if original in chromatic else grey) for original, grey in zip(pixels(image), pixels(reduced))))
            colors = set(pixels(image))
    if len(colors | {(0, 0, 0, 0)}) > count and all(max(pixel[:3]) - min(pixel[:3]) <= 2 for pixel in colors):
        reduced = neutral_palette(image, count, fixed_colors, normalize_alpha)
        if reduced is not None:
            image = reduced
            colors = set(pixels(image))
    if len(colors | {(0, 0, 0, 0)}) > count:
        candidates = [(0, 0, 0, 0)]
        for r, g, b, a in fixed_colors:
            a = normalize_alpha(a)
            pixel = (r, g, b, a) if a else (0, 0, 0, 0)
            if pixel in colors and pixel not in candidates:
                candidates.append(pixel)
        if len(candidates) > count:
            raise ValueError('rectangle colors exceed the palette; use colors = 256')
        single_rgb = len({pixel[:3] for pixel in colors if pixel[3]}) == 1
        groups = {}
        available = count - len(candidates)
        if available:
            source = image
            # Reserved colors already have entries; omit them from palette fitting.
            reserved = set(candidates)
            remaining = b''.join((bytes(pixel) for pixel in pixels(image) if pixel not in reserved))
            source = Image.frombytes('RGBA', (len(remaining) // 4, 1), remaining)
            if single_rgb:
                reduced = source.getchannel('A').convert('RGB').quantize(colors=available, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
            elif all(max(pixel[:3]) - min(pixel[:3]) <= 2 for pixel in colors):
                # Keep both visible intensity and opacity for near-neutral text/halos.
                # RGBA octree fitting can collapse a noisy halo to a few alpha bands.
                alpha = source.getchannel('A')
                luminance = ImageChops.multiply(source.getchannel('R'), alpha)
                encoded = Image.merge('RGB', (luminance, alpha, Image.new('L', source.size)))
                reduced = encoded.quantize(colors=available, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
            else:
                reduced = source.quantize(colors=available, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE)
            for (index, pixel), frequency in Counter(zip(reduced.tobytes(), pixels(source))).items():
                groups.setdefault(index, Counter())[pixel] = frequency
        for group in groups.values():
            opaque = [pixel for pixel in group if pixel[3] == 255]
            if opaque:
                candidate = max(opaque, key=group.get)
            else:
                rgb_counts = Counter()
                for pixel, frequency in group.items():
                    rgb_counts[pixel[:3]] += frequency * pixel[3]
                rgb = max(rgb_counts, key=rgb_counts.get)
                samples = [(pixel[3], frequency) for pixel, frequency in group.items() if pixel[:3] == rgb]
                alpha = round(sum((a * n for a, n in samples)) / sum((n for _, n in samples)))
                alpha = normalize_alpha(alpha)
                candidate = (*rgb, alpha) if alpha else (0, 0, 0, 0)
            if candidate not in candidates:
                candidates.append(candidate)
        def features(pixel):
            r, g, b, a = pixel
            return (r * a, g * a, b * a, 255 * a)
        encoded_candidates = [(candidate, features(candidate)) for candidate in candidates]
        mapping = {}
        for pixel in colors:
            # Compare premultiplied RGBA together; RGB-first matching loses alpha.
            source_features = features(pixel)
            best, _ = min(encoded_candidates, key=lambda item: sum((x - y) ** 2 for x, y in zip(source_features, item[1])))
            mapping[pixel] = bytes(best)
        image = Image.frombytes('RGBA', image.size, b''.join((mapping[pixel] for pixel in pixels(image))))
        print(f'Palette: reduced rendered colors to fit {count} entries')
    palette = {(0, 0, 0, 0): 0}
    indices = bytearray()
    for pixel in pixels(image):
        if pixel not in palette:
            palette[pixel] = len(palette)
        indices.append(palette[pixel])
    entries = list(palette) + [(0, 0, 0, 0)] * (count - len(palette))
    result = Image.frombytes('P', image.size, bytes(indices))
    result.putpalette([c for entry in entries for c in entry[:3]])
    result.info['transparency'] = bytes(((128 if entry[3] == 255 else entry[3] // 2) if alpha_max == 128 else entry[3] * alpha_max // 255 for entry in entries))
    return result

def pack_strips(canvas: Image.Image, strip_width: int) -> Image.Image:
    # Generalized from ICO tools/ico_subtitles.py::render crop/paste packing.
    if strip_width == 0:
        return canvas
    if strip_width < 1 or strip_width > canvas.width:
        raise ValueError('strip_width must be between 1 and canvas width')
    packed = Image.new(canvas.mode, (strip_width, math.ceil(canvas.width / strip_width) * canvas.height))
    if canvas.mode == 'P':
        packed.putpalette(canvas.getpalette())
        packed.info.update(canvas.info)
    for i, left in enumerate(range(0, canvas.width, strip_width)):
        packed.paste(canvas.crop((left, 0, min(left + strip_width, canvas.width), canvas.height)), (0, i * canvas.height))
    return packed


def text_chains(blocks):
    by_name = {block.name.casefold(): block for block in blocks}
    incoming = set()
    for block in blocks:
        if not block.continue_to:
            continue
        key = block.continue_to.casefold()
        target = by_name.get(key)
        if target is None:
            raise ValueError(f'[{block.name}]: continue_to target {block.continue_to!r} does not exist')
        if block.settings.packing != 'none' or target.settings.packing != 'none':
            raise ValueError(f'[{block.name}]: continue_to cannot be combined with packing')
        if block.shape or target.shape:
            raise ValueError(f'[{block.name}]: continue_to requires text records')
        if key in incoming:
            raise ValueError(f'[{target.name}]: multiple continue_to sources')
        if block.rect[3] != target.rect[3]:
            raise ValueError(f'[{block.name}]: linked rects must have equal heights')
        incoming.add(key)
    chains = []
    visited = set()
    for root in blocks:
        if root.name.casefold() in incoming:
            continue
        chain = []
        block = root
        while True:
            key = block.name.casefold()
            if key in visited:
                raise ValueError(f'[{block.name}]: continue_to cycle')
            visited.add(key)
            chain.append(block)
            if not block.continue_to:
                break
            block = by_name[block.continue_to.casefold()]
        if len(chain) > 1:
            chains.append(chain)
    if len(visited) != len(blocks):
        raise ValueError('continue_to cycle')
    return chains


def render_text_chain(chain, render):
    width = sum(block.rect[2] for block in chain)
    height = chain[0].rect[3]
    image = Image.new('RGBA', (width, height))
    offset = cursor = 0
    sizes = {}
    for block in chain:
        start = max(offset, cursor)
        if block.text:
            if start >= width:
                raise ValueError(f'[{block.name}]: no space remains for this record after incoming text')
            virtual = replace(block, rect=(block.rect[0], block.rect[1], width - start, height), continue_to='')
            tile, size = render(virtual)
            image.alpha_composite(tile, (start, 0))
            bounds = tile.getchannel('A').getbbox()
            if bounds:
                cursor = start + bounds[2]
            sizes[block.name.casefold()] = size
        else:
            sizes[block.name.casefold()] = block.settings.font_size
        offset += block.rect[2]
    result = {}
    offset = 0
    for block in chain:
        result[block.name.casefold()] = (image.crop((offset, 0, offset + block.rect[2], height)), sizes[block.name.casefold()])
        offset += block.rect[2]
    return result


def render_menu(menu: Menu, base: Path, force: bool=False, *, fonts=None) -> Image.Image:
    canvas = Image.new('RGBA', (menu.width, menu.height))
    problems = []
    warnings = []
    fonts = {} if fonts is None else fonts
    fixed_colors = []
    def render_single(block):
        s = block.settings
        key = (s.font, s.bold, s.italic)
        try:
            if not block.shape and key not in fonts:
                fonts[key] = resolve_font(s, base)
                print(f'Font: {fonts[key][0]} (face {fonts[key][1]})')
            button_spec = None
            tokens = list(BUTTON_TOKEN.finditer(block.text)) if not block.shape else []
            if tokens and s.button_font:
                button_key = (s.button_font, False, False)
                if button_key not in fonts:
                    fonts[button_key] = resolve_font(replace(s, font=s.button_font, bold=False, italic=False), base)
                button_spec = fonts[button_key]
            elif any(match[1].replace('_', '').casefold() in BUTTON_CODES for match in tokens):
                raise ValueError('button_font is required for inline button tokens')
            tile, size = render_block(block, fonts.get(key), force, button_spec)
            problems.extend(tile.info.get('text_overflow', []))
            warnings.extend(tile.info.get('glow_overflow', []))
        except (OSError, ValueError) as exc:
            raise ValueError(f'[{block.name}]: {exc}') from exc
        return tile, size

    chains = text_chains(menu.blocks)
    linked = {block.name.casefold(): chain for chain in chains for block in chain}
    rendered = {}
    for block in menu.blocks:
        key = block.name.casefold()
        if key in linked:
            if key not in rendered:
                rendered.update(render_text_chain(linked[key], render_single))
            tile, size = rendered[key]
        else:
            tile, size = render_single(block)
        s = block.settings
        if block.shape:
            for copy in range(block.repeat):
                position = (block.rect[0] + copy * block.repeat_step[0], block.rect[1] + copy * block.repeat_step[1])
                if block.shape == 'rectangle':
                    canvas.paste(tile, position)
                else:
                    canvas.alpha_composite(tile, position)
            if block.shape == 'bitmap':
                fixed_colors.extend(block.pixel_palette)
            else:
                fixed_colors.append(rgba(s.color))
            print(f'[{block.name}]: rect={block.rect}, shape={block.shape}')
        else:
            canvas.alpha_composite(tile, block.rect[:2])
            print(f'[{block.name}]: rect={block.rect}, font_size={size:g}')
    if menu.palette_cycle:
        # Preserve palette indices, including duplicate endpoint colors: the NTO
        # runtime rotates these entries, so ordinary quantization loses the effect.
        palette = menu.palette_cycle
        coverage = canvas.getchannel('A').tobytes()
        indices = bytes(1 + min(len(palette) - 2, (i % menu.width) * (len(palette) - 1) // menu.width) if a >= 128 else 0 for i, a in enumerate(coverage))
        image = Image.frombytes('P', canvas.size, indices)
        image.putpalette([c for entry in palette for c in entry[:3]])
        image.info['transparency'] = bytes(round(entry[3] * menu.alpha / 255) for entry in palette)
    elif menu.color_mode == 'rgba':
        image = rgba_png(canvas, menu.alpha)
    else:
        image = indexed_png(canvas, menu.colors, fixed_colors, menu.alpha)
    image = pack_strips(image, menu.strip_width)
    image.info['text_overflow'] = problems
    image.info['glow_overflow'] = warnings
    return image

def output_mode(contents):
    preamble = re.split(r'^\s*\[', contents, maxsplit=1, flags=re.M)[0]
    modes = re.findall(r'^output_mode\s*=\s*(.*?)\s*$', preamble, re.M)
    if len(modes) > 1:
        raise ValueError('repeated setting output_mode')
    mode = modes[0].strip('"\'') if modes else 'atlas'
    if mode not in ('atlas', 'separate'):
        raise ValueError('output_mode must be atlas or separate')
    return mode


def read_batch(path: Path, *, contents=None):
    defaults = {}
    entries = []
    current = None
    in_text = False
    names = set()
    known = STYLE_KEYS | SHEET_KEYS | {'background', 'rect'}
    contents = path.read_text(encoding='utf-8-sig') if contents is None else contents
    for number, line in enumerate(contents.splitlines(), 1):
        header = re.fullmatch(r'\[([^\]]+\.(?:png|dds))\].*', line.strip(), re.IGNORECASE)
        if header:
            name = output_name(header[1].strip())
            name = Path(name).with_suffix('.png').name
            if name.casefold() in names:
                raise ValueError(f'line {number}: duplicate output name {name!r}')
            names.add(name.casefold())
            current = {'name': name, 'settings': {}, 'lines': []}
            entries.append(current)
            in_text = False
            continue
        if in_text:
            current['lines'].append(line)
            continue
        if not line.strip() or line.lstrip().startswith(('#', ';')):
            continue
        key, sep, value = line.partition('=')
        key, value = key.strip(), value.strip()
        if current is not None and (not sep or key == 'text'):
            in_text = True
            if key == 'text' and sep:
                if value:
                    current['lines'].append(value)
            else:
                current['lines'].append(line)
            continue
        if not sep or key not in known:
            raise ValueError(f'line {number}: unknown setting {key!r}')
        target = defaults if current is None else current['settings']
        if key in target:
            raise ValueError(f'line {number}: repeated setting {key}')
        target[key] = value
    if not entries:
        raise ValueError('No [filename.png] blocks found')
    menus = []
    for entry in entries:
        values = {**defaults, **entry['settings']}
        values.pop('output_mode', None)
        background_color = values.pop('background', '#00000000')
        rgba(background_color)
        width, height = int(values.get('canvas_width', '256')), int(values.get('canvas_height', '128'))
        rect = values.pop('rect', f'0, 0, {width}, {height}')
        values.update(texture=entry['name'], canvas_width=str(width), canvas_height=str(height))
        values.setdefault('colors', '256')
        text = '\n'.join(entry['lines']).strip('\n')
        contents = '\n'.join(f'{key} = {value}' for key, value in values.items())
        contents += f'\n[subtitle]\nrect = {rect}\ntext =\n{text}\n'
        menu = read_text(path, contents=contents)
        menu.blocks[0].settings.background = background_color
        menus.append(menu)
    return menus


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('source', type=Path, help='UTF-8 menu TXT')
    parser.add_argument('output', nargs='?', type=Path, help='output folder (default: beside the TXT)')
    parser.add_argument('--alpha', type=int, metavar='0..255', help='override alpha from TXT')
    parser.add_argument('--overwrite', action='store_true', help='replace the output PNG')
    parser.add_argument('--force', action='store_true', help='allow text clipping to each rect')
    add_export_arguments(parser, {'rect', 'points', 'repeat_step', 'stroke_width', 'strip_width'})
    args = parser.parse_args()
    try:
        if args.export_txt:
            if args.output is not None or args.force or args.alpha is not None:
                raise ValueError('--export-txt accepts scaling options and --overwrite; omit rendering options')
        elif args.canvas_width is not None or args.canvas_height is not None or args.auto_scale is not None:
            raise ValueError('scaling command-line options require --export-txt')
        contents = args.source.read_text(encoding='utf-8-sig')
        if output_mode(contents) == 'separate':
            if args.export_txt:
                raise ValueError('output_mode=separate does not support --export-txt')
            menus = read_batch(args.source, contents=contents)
            folder = args.output or args.source.parent
            for menu in menus:
                target = folder / menu.filename
                if target.exists() and (not args.overwrite or not target.is_file()):
                    raise ValueError(f'output already exists: {target}')
            images = []
            fonts = {}
            for menu in menus:
                if args.alpha is not None:
                    if not 0 <= args.alpha <= 255:
                        raise ValueError('alpha must be between 0 and 255')
                    menu.alpha = args.alpha
                images.append(render_menu(menu, args.source.parent, args.force, fonts=fonts))
            folder.mkdir(parents=True, exist_ok=True)
            for menu, image in zip(menus, images):
                target = folder / menu.filename
                with target.open('wb' if args.overwrite else 'xb') as stream:
                    image.save(stream, format='PNG', **({'bits': 4 if menu.colors == 16 else 8} if image.mode == 'P' else {}))
                print(f'Created {target} ({image.width}x{image.height})')
            return
        updates = [] if args.export_txt else None
        canvas_size = (args.canvas_width, args.canvas_height) if args.export_txt else None
        menu = read_text(args.source, canvas_size=canvas_size, scale_keys=args.auto_scale, updates=updates)
        if args.alpha is not None:
            if not 0 <= args.alpha <= 255:
                raise ValueError('alpha must be between 0 and 255')
            menu.alpha = args.alpha
        if args.export_txt:
            rewrite_txt(args.source, args.export_txt, updates, menu=True, overwrite=args.overwrite)
            return
        folder = args.output or args.source.parent
        target = folder / menu.filename
        if target.exists() and (not args.overwrite or not target.is_file()):
            raise ValueError(f'output already exists: {target}; use --overwrite')
        image = render_menu(menu, args.source.parent, args.force)
        folder.mkdir(parents=True, exist_ok=True)
        with target.open('wb' if args.overwrite else 'xb') as stream:
            image.save(stream, format='PNG', **{'bits': 4 if menu.colors == 16 else 8} if image.mode == 'P' else {})
        mode = 'RGBA' if menu.color_mode == 'rgba' else f'{menu.colors} colors'
        print(f'Created {target} ({image.width}x{image.height}, {mode})')
    except (OSError, ValueError) as exc:
        parser.exit(1, f'Error: {exc}\n')
if __name__ == '__main__':
    main()
