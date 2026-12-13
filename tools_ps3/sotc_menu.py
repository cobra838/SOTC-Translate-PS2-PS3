"""Generate SOTC PS3 menu DDS from the TXT settings used by tools_ps2/sotc_menu.py.

DDS uses RGBA16_FLOAT and BOX-filtered mipmaps, with a full chain by default.
Pack the DDS with ico_ctxr.py to create a SOTC CTXR.
Non-power-of-two opaque images require mipmaps = 1 and use linear RGB CTXR.

mipmaps: number of levels including the base. Omitted means a full chain.
--mipmaps N overrides the TXT setting.
--png writes a base-level PNG preview instead of DDS.
--alpha N overrides TXT alpha (0..255).
PNG alpha 255 becomes DDS alpha 1.0 and CTXR alpha 128.
output_mode = separate creates one texture per [filename.png] or [filename.dds] block.
packing = none draws the complete text on the final canvas without splitting.
Alignment, margins, fonts and effects use the shared renderer settings.
--overwrite replaces output. --force allows text clipping.
--export-txt writes scaled settings without rendering.
"""
from __future__ import annotations

import argparse
import importlib.util
from pathlib import Path
import sys

import ico_ctxr
import numpy as np
from PIL import Image


renderer_path = Path(__file__).resolve().parents[1] / 'tools_ps2/sotc_menu.py'
renderer_spec = importlib.util.spec_from_file_location('_sotc_ps2_menu', renderer_path)
menu_renderer = importlib.util.module_from_spec(renderer_spec)
sys.modules[renderer_spec.name] = menu_renderer
renderer_spec.loader.exec_module(menu_renderer)


def encode_menu_dds(canvas: Image.Image, count: int) -> bytes:
    current = canvas.convert('RGBA')
    linear = bool(current.width & (current.width - 1) or current.height & (current.height - 1))
    if linear and (count != 1 or current.getchannel('A').getextrema() != (255, 255)):
        raise ValueError('non-power-of-two images require mipmaps = 1 and a fully opaque canvas')
    levels = ico_ctxr.Texture(ctxr_format=0xBE if linear else 0x85, ctxr_version=ico_ctxr.SOTC_VERSION)
    for width, height in ico_ctxr.dimensions(current.width, current.height, count, linear=linear):
        if current.size != (width, height):
            current = current.resize((width, height), Image.Resampling.BOX)
        rgba = np.array(current, dtype=np.uint8)
        if not linear:
            alpha = rgba[:, :, 3].astype(np.uint16)
            rgba[:, :, 3] = ((alpha * 128 + 127) // 255).astype(np.uint8)
        levels.append(rgba)
    return ico_ctxr.encode_dds(levels)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('source', type=Path, help='menu TXT')
    parser.add_argument('output', nargs='?', type=Path, help='output folder (default: beside TXT)')
    parser.add_argument('--png', action='store_true', help='write base PNG instead of DDS')
    parser.add_argument('--mipmaps', type=int, help='override mipmaps from TXT (default: full chain)')
    parser.add_argument('--alpha', type=int, metavar='0..255', help='override alpha from TXT')
    parser.add_argument('--overwrite', action='store_true', help='replace output')
    parser.add_argument('--force', action='store_true', help='allow text clipping')
    menu_renderer.add_export_arguments(parser, {'rect', 'points', 'repeat_step', 'stroke_width', 'strip_width'})
    args = parser.parse_args()
    try:
        if args.export_txt:
            if args.output is not None or args.force or args.alpha is not None or args.png or args.mipmaps is not None:
                raise ValueError('--export-txt accepts scaling options and --overwrite. Omit rendering options')
        elif args.canvas_width is not None or args.canvas_height is not None or args.auto_scale is not None:
            raise ValueError('scaling command-line options require --export-txt')
        if args.png and args.mipmaps is not None:
            raise ValueError('--mipmaps applies to DDS, not --png')
        lines = args.source.read_text(encoding='utf-8-sig').splitlines()
        mipmaps = None
        for index, line in enumerate(lines):
            if line.strip().startswith('['):
                break
            key, sep, value = line.partition('=')
            if sep and key.strip() == 'mipmaps':
                if mipmaps is not None:
                    raise ValueError(f'line {index + 1}: repeated setting mipmaps')
                try:
                    mipmaps = int(value.strip())
                except ValueError:
                    raise ValueError(f'line {index + 1}: mipmaps must be an integer') from None
                lines[index] = ''
        contents = '\n'.join(lines)
        separate = menu_renderer.output_mode(contents) == 'separate'
        updates = [] if args.export_txt else None
        canvas_size = (args.canvas_width, args.canvas_height) if args.export_txt else None
        if separate:
            if args.export_txt:
                raise ValueError('output_mode=separate does not support --export-txt')
            menus = menu_renderer.read_batch(args.source, contents=contents)
        else:
            menus = [menu_renderer.read_text(args.source, contents=contents, canvas_size=canvas_size, scale_keys=args.auto_scale, updates=updates)]
        if args.export_txt:
            menu_renderer.rewrite_txt(args.source, args.export_txt, updates, menu=True, overwrite=args.overwrite)
            return 0
        folder = args.output or args.source.parent
        plans = []
        for menu in menus:
            if args.alpha is not None:
                if not 0 <= args.alpha <= 255:
                    raise ValueError('alpha must be between 0 and 255')
                menu.alpha = args.alpha
            count = args.mipmaps if args.mipmaps is not None else mipmaps
            if count is None:
                count = max(menu.width, menu.height).bit_length()
            if not args.png:
                linear = bool(menu.width & (menu.width - 1) or menu.height & (menu.height - 1))
                ico_ctxr.dimensions(menu.width, menu.height, count, linear=linear)
                if linear and count != 1:
                    raise ValueError('non-power-of-two images require mipmaps = 1')
            target = folder / Path(menu.filename).with_suffix('.png' if args.png else '.dds')
            if target.exists() and (not args.overwrite or not target.is_file()):
                raise ValueError(f'output already exists: {target}. Use --overwrite')
            plans.append((menu, target, count))
        results = []
        fonts = {}
        for menu, target, count in plans:
            canvas = menu_renderer.render_menu(menu, args.source.parent, args.force, fonts=fonts)
            data = None if args.png else encode_menu_dds(canvas, count)
            results.append((menu, target, count, canvas if args.png else None, data))
        folder.mkdir(parents=True, exist_ok=True)
        for menu, target, count, canvas, data in results:
            with target.open('wb' if args.overwrite else 'xb') as stream:
                if args.png:
                    canvas.save(stream, format='PNG', **({'bits': 4 if menu.colors == 16 else 8} if canvas.mode == 'P' else {}))
                else:
                    stream.write(data)
            detail = 'PNG' if args.png else f'DDS RGBA16_FLOAT, {count} levels'
            print(f'Created {target} ({menu.width}x{menu.height}, {detail})')
        return 0
    except (OSError, ValueError) as exc:
        print(f'Error: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
