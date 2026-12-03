"""SOTC PS2 menu XFF rectangle editor. Run this file with Python."""
import argparse
from pathlib import Path
from ui import Editor


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--xff-folder', type=Path, help='files, _definitions, or type_106 folder')
    parser.add_argument('--texture', type=Path, help='PNG atlas to display')
    parser.add_argument('--language', choices=('ru', 'en'), default='ru', help='Interface language (default: ru)')
    args = parser.parse_args()
    app = Editor(language=args.language)
    if args.xff_folder:
        app.load_project(args.xff_folder)
    if args.texture:
        app.load_image(args.texture)
    app.mainloop()


if __name__ == '__main__':
    main()
