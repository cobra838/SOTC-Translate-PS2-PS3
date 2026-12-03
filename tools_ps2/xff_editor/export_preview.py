"""Export one menu XFF table to PNG without opening the editor."""
import argparse
from pathlib import Path
import sys
from PIL import Image, ImageDraw
from model import Project
from menu_preview import compose


def export_preview(xff_folder, png_folder, table, output, size=(512, 448), background='dark', ps2_alpha=True, records=None):
    project = Project(Path(xff_folder))
    selected = [record for record in project.records if record.table == table]
    if not selected:
        raise ValueError(f'Table not found: {table}')
    if not all(1 <= n <= 2048 for n in size):
        raise ValueError('Screen dimensions must be between 1 and 2048')
    folder = Path(png_folder)
    paths = {}
    for path in folder.iterdir():
        if path.is_file() and path.suffix.casefold() == '.png':
            paths.setdefault(path.stem.casefold(), []).append(path)
    textures = {}
    for name in {record.texture for record in selected}:
        matches = paths.get(Path(name).stem.casefold(), [])
        if len(matches) > 1:
            raise ValueError(f'Ambiguous PNG name: {name}')
        if matches:
            if Path(output).resolve() == matches[0].resolve():
                raise ValueError('Output must differ from the source atlas')
            with Image.open(matches[0]) as source:
                textures[name] = source.convert('RGBA')
    enabled = {record.index for record in selected} if records is None else set(records)
    valid = {record.index for record in selected}
    if not enabled <= valid:
        raise ValueError(f'Unknown record numbers: {sorted(enabled - valid)}')
    screen, missing, rotated = compose(selected, textures, enabled, size, ps2_alpha)
    if background != 'transparent':
        color = '#ffffff' if background == 'light' else '#181d25'
        canvas = Image.new('RGBA', size, color)
        if background == 'checker':
            canvas.paste('#b8b8b8', (0, 0, *size))
            draw = ImageDraw.Draw(canvas)
            for y in range(0, size[1], 12):
                for x in range(0, size[0], 12):
                    if (x // 12 + y // 12) % 2:
                        draw.rectangle((x, y, x + 11, y + 11), fill='#e8e8e8')
        canvas.alpha_composite(screen)
        screen = canvas
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    screen.save(output, format='PNG')
    return missing, rotated


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('xff_folder', type=Path)
    parser.add_argument('png_folder', type=Path)
    parser.add_argument('table', help='Exact XFF table name, without .xff')
    parser.add_argument('output', type=Path)
    parser.add_argument('--size', type=int, nargs=2, default=(512, 448), metavar=('WIDTH', 'HEIGHT'))
    parser.add_argument('--background', choices=('dark', 'light', 'checker', 'transparent'), default='dark')
    parser.add_argument('--raw-alpha', action='store_true', help='Disable PS2 alpha expansion')
    parser.add_argument('--records', type=int, nargs='+', help='Render only these record numbers')
    args = parser.parse_args()
    try:
        missing, rotated = export_preview(args.xff_folder, args.png_folder, args.table, args.output, tuple(args.size), args.background, not args.raw_alpha, args.records)
    except (OSError, ValueError) as error:
        parser.exit(1, f'Error: {error}\n')
    print(args.output)
    if missing:
        print('Missing PNG: ' + ', '.join(missing), file=sys.stderr)
    if rotated:
        print('Unsupported rotation in records: ' + ', '.join(map(str, rotated)), file=sys.stderr)


if __name__ == '__main__':
    main()
