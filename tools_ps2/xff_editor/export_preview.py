"""Export PS2 XFF or PS3 BIN menu tables to PNG without opening the editor."""
import argparse
from pathlib import Path
import sys
from functools import lru_cache
from PIL import Image, ImageDraw
from model import Project, load_texture, texture_index
from menu_preview import compose
from dynamic_preview import expand_sprite_sets


@lru_cache(maxsize=32)
def preview_texture(path, name, platform, folder, context):
    return load_texture(path, logical_path=name, ps3=platform == 'ps3', resource_folder=folder, context=context)


def export_preview(xff_folder, png_folder, table, output, size=(512, 448), background='dark', ps2_alpha=True, records=None, *, project=None, paths=None):
    project = project if project is not None else Project(Path(xff_folder))
    selected = [record for record in project.records if record.table == table]
    if not selected:
        raise ValueError(f'Table not found: {table}')
    if not all(1 <= n <= 2048 for n in size):
        raise ValueError('Screen dimensions must be between 1 and 2048')
    folder = Path(png_folder)
    paths = texture_index(folder, project.platform) if paths is None else paths
    rendered, linked_missing = expand_sprite_sets(selected, project.tables)
    textures = {}
    texture_errors = []
    for name in {record.texture for record in rendered}:
        matches = paths.get(Path(name).stem.casefold(), [])
        if len(matches) > 1:
            raise ValueError(f'Ambiguous texture name: {name}')
        if matches:
            if Path(output).resolve() == matches[0].resolve():
                raise ValueError('Output must differ from the source atlas')
            try:
                textures[name] = preview_texture(matches[0], name, project.platform, folder, project.context)
            except (OSError, ValueError) as error:
                texture_errors.append(f'{name}: {error}')
    enabled = {record.index for record in selected} if records is None else set(records)
    valid = {record.index for record in selected}
    if not enabled <= valid:
        raise ValueError(f'Unknown record numbers: {sorted(enabled - valid)}')
    screen, missing, rotated = compose(rendered, textures, enabled, size, ps2_alpha)
    if background != 'transparent':
        size = screen.size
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
    return missing + linked_missing + texture_errors, rotated


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('xff_folder', type=Path)
    parser.add_argument('png_folder', type=Path)
    parser.add_argument('table', help='Table name, or output folder with --all')
    parser.add_argument('output', type=Path, nargs='?')
    parser.add_argument('--elf', type=Path, help='Matching PS3 ELF or SELF for BIN tables')
    parser.add_argument('--loader', type=Path, help='EBOOT.BIN for NPDRM SELF')
    parser.add_argument('--all', action='store_true', help='Export every table into the output folder')
    parser.add_argument('--size', type=int, nargs=2, default=(512, 448), metavar=('WIDTH', 'HEIGHT'))
    parser.add_argument('--background', choices=('dark', 'light', 'checker', 'transparent'), default='dark')
    parser.add_argument('--raw-alpha', action='store_true', help='Disable PS2 alpha expansion')
    parser.add_argument('--records', type=int, nargs='+', help='Render only these record numbers')
    args = parser.parse_args()
    if args.all and (args.output is not None or args.records is not None):
        parser.error('--all expects XFF_FOLDER PNG_FOLDER OUTPUT_FOLDER; --records is only for one table')
    if not args.all and args.output is None:
        parser.error('output PNG filename is required')
    try:
        project = Project(args.xff_folder, elf=args.elf, loader=args.loader)
        if args.all:
            folder = Path(args.table)
            if folder.resolve() == args.png_folder.resolve():
                raise ValueError('Output folder must differ from the source PNG folder')
            tables = sorted({record.table for record in project.records}, key=str.casefold)
            jobs = [(name, folder / (name + '.png')) for name in tables]
        else:
            jobs = [(args.table, args.output)]
        paths = texture_index(args.png_folder, project.platform)
        for index, (table, output) in enumerate(jobs, 1):
            missing, rotated = export_preview(args.xff_folder, args.png_folder, table, output, tuple(args.size), args.background, not args.raw_alpha, args.records, project=project, paths=paths)
            print(f'{index}/{len(jobs)} {output}', flush=True)
            if missing:
                print(f'{table}: Missing texture/table: ' + ', '.join(missing), file=sys.stderr)
            if rotated:
                print(f'{table}: Unsupported rotation in records: ' + ', '.join(map(str, rotated)), file=sys.stderr)
    except (OSError, ValueError) as error:
        parser.exit(1, f'Error: {error}\n')


if __name__ == '__main__':
    main()
