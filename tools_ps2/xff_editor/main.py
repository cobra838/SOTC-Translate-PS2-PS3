"""SOTC PS2 XFF and PS3 BIN menu editor. Run this file with Python."""
import argparse
from pathlib import Path
from ui import Editor


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument('--bin', type=Path, help='PS3 spritemenu_parts BIN')
    source.add_argument('--bin-folder', type=Path, help='PS3 tables or spritemenu_parts folder')
    parser.add_argument('--elf', type=Path, help='matching PS3 ELF or SELF, required for BIN')
    parser.add_argument('--loader', type=Path, help='EBOOT.BIN for NPDRM SELF, otherwise searched beside SELF')
    source.add_argument('--xff-folder', type=Path, help='files, _definitions, or type_106 folder')
    parser.add_argument('--texture', type=Path, help='PNG, DDS or CTXR atlas to display')
    parser.add_argument('--nto-folder', type=Path, help='Search this folder and its subfolders for PS3 NTO coordinate dimensions')
    parser.add_argument('--language', choices=('ru', 'en'), default='ru', help='Interface language (default: ru)')
    args = parser.parse_args()
    if (args.bin or args.bin_folder) and not args.elf:
        parser.error('--elf is required with --bin or --bin-folder')
    if args.nto_folder is not None and not args.nto_folder.is_dir():
        parser.error(f'NTO folder not found: {args.nto_folder}')
    app = Editor(language=args.language)
    app.nto_folder = args.nto_folder.resolve() if args.nto_folder is not None else None
    if args.bin or args.bin_folder:
        app.load_project(args.bin or args.bin_folder, args.elf, args.loader)
    if args.xff_folder:
        app.load_project(args.xff_folder)
    if args.texture:
        app.load_image(args.texture)
    app.mainloop()


if __name__ == '__main__':
    main()
