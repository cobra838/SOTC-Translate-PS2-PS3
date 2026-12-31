# Build PS2

Unpack/pack ISO using [N4gtan/mkps2iso](https://github.com/N4gtan/mkps2iso).

```cmd
python build_ps2.py --data "..\Shadow of the Colossus (Europe, Australia) (En,Fr,De,Es,It)" --text "work_ps2\sub\ru" --menu "work_ps2\menu\eu_ru" --xff "work_ps2\xff\EU_RU" --output "nico_new"
```

- `--data`: original game folder or `NICO.DAT` (required). Sibling archive parts are detected automatically.
- `--text`: optional subtitle folder containing TXT and/or PNG, or a single TXT/PNG. TXT-generated PNGs take precedence.
- `--menu`: optional menu folder containing TXT and/or PNG, or a single TXT/PNG. TXT-generated PNGs take precedence.
- `--xff`: optional folder with edited XFF definitions, a `type_106` folder, or a single XFF. Files replace the corresponding original resources.
- `--output`: output folder for rebuilt archive parts (default: `nico_new` beside `build_ps2.py`). Overwrites matching archive files.
- `--force`: allow text clipping when generating subtitles and menus.

PS2: [English](tools_ps2/README.en.md) | [Russian](tools_ps2/README.ru.md)

# Build PS3

Unpack/pack `nico.psarc` using `tools_ps3/sotc_psarc.py` with [cobra838/rpsarc](https://github.com/cobra838/rpsarc).

```cmd
python build_ps3.py --data "work_ps3\nico" --text "work_ps3\sub\ru" --menu "work_ps3\menu\eu_ru" --splash "work_ps3\menu\eu_ru_splashscreen" --bin "work_ps3\bin\EU_01.01_TR" --elf "test_ps3\patch_01.01\Shadow.full.elf" --output-elf "work_ps3\Shadow.new.elf" --fix-ui-aspect --fix-slider-cursors --alpha 255
```

- `--data`: extracted SOTC PSARC folder (required). Selected CTXR files and matching copies in archive segments are overwritten in place.
- `--text`, `--menu`, `--splash`: optional folders with TXT, DDS and/or PNG, or a single file. Priority: TXT > DDS > PNG. Original filenames select the resources to replace.
- `--bin`: optional edited table folder containing type subfolders, such as `spritemenu_parts` and `sprite_caption_table`.
- `--elf`: source unpacked ELF of the same version as the BIN tables.
- `--output-elf`: output ELF with edited tables. Required with `--bin` and `--elf`. Overwrites an existing output.
- `--fix-ui-aspect`: EU 01.01 correction for menu proportions at 16:9, with factor 9/14. Keeps the options noise background tiles at their original width and corrects the main menu logo.
- `--fix-slider-cursors`: EU 01.01 correction for pointer positions at the ends of the brightness, camera speed and 3D intensity scales.
- `--alpha`: override TXT alpha during rendering. `255` builds ordinary opaque text from TXTs that still use PS2 alpha `128`.
- `--force`: allow text clipping in TXT generation.

Texture dimensions come from the replacement. CTXR format, flags and mipmap count are preserved from each original. All replacements are prepared before writing. Temporary files are removed after success and kept on error.

```cmd
python tools_ps3/sotc_psarc.py pack "work_ps3\nico" "nico_new.psarc"
```

PS3: [English](tools_ps3/README.en.md) | [Russian](tools_ps3/README.ru.md)
