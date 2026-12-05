# Build PS2

Unpack/pack ISO using [N4gtan/mkps2iso](https://github.com/N4gtan/mkps2iso).

```cmd
python build_ps2.py --data "..\Shadow of the Colossus (Europe, Australia) (En,Fr,De,Es,It)" --text "work_ps2\sub\ru" --menu "work_ps2\menu\ru" --xff "work_ps2\xff\EU_RU" --output "nico_new"
```

- `--data`: original game folder or `NICO.DAT` (required). Sibling archive parts are detected automatically.
- `--text`: optional subtitle folder containing TXT and/or PNG, or a single TXT/PNG. TXT-generated PNGs take precedence.
- `--menu`: optional menu folder containing TXT and/or PNG, or a single TXT/PNG. TXT-generated PNGs take precedence.
- `--xff`: optional folder with edited XFF definitions, a `type_106` folder, or a single XFF. Files replace the corresponding original resources.
- `--output`: output folder for rebuilt archive parts (default: `nico_new` beside `build_ps2.py`). Overwrites matching archive files.
- `--force`: allow text clipping when generating subtitles and menus.

PS2: [English](tools_ps2/README.en.md) | [Russian](tools_ps2/README.ru.md)
