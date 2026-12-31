# SOTC PS2 tools

Run commands from the repository root.

## sotc_nico.py

Unpack and rebuild `NICO.DAT` and its adjacent archive parts.

```cmd
python tools_ps2\sotc_nico.py unpack "NICO.DAT" "work_build\nico"
python tools_ps2\sotc_nico.py pack "work_build\nico" "work_build\nico_new"
```

- A game folder can be used instead of `NICO.DAT`. Other parts are found alongside it.
- `list SOURCE` lists resources.
- `verify FOLDER SOURCE` compares the rebuild with the original game.

## sotc_nto.py

Convert NTO ↔ PNG.

```cmd
python tools_ps2\sotc_nto.py unpack "work_build\nico\files\nto\pause_font3_uk.nto" "work_build\textures\pause_font3_uk.png"
python tools_ps2\sotc_nto.py pack "work_build\textures\pause_font3_uk.png" "work_build\nto\pause_font3_uk.nto"
```

- `unpack-dir` extracts files from a folder.
- `pack-dir` packs files from a folder.
- `unpack-all` extracts subfolders and preserves paths.
- `pack-all` packs subfolders and preserves paths.
- `--alpha raw|png` when unpacking keeps raw alpha or rescales 128 → 255.
- `--overwrite` replaces outputs.
- `preview NTO PNG` creates a viewing image.
- `--background "#232323"` sets the background for `preview`.

## sotc_menu.py

Generate menu and subtitle PNGs from TXT.

```cmd
python tools_ps2\sotc_menu.py "work_ps2\menu\eu_ru\pause_font3_uk.txt" "work_ps2\menu\png\eu_ru" --alpha 255 --overwrite
```

- `--alpha N` sets alpha 0–255.
- `--overwrite` replaces outputs.
- `--force` allows text clipping.
- `--export-txt FILE` saves a rescaled TXT instead of rendering.
- `--canvas-width W` sets the target width for TXT export.
- `--canvas-height H` sets the target height for TXT export.
- `--auto-scale "PARAMETERS"` selects comma-separated parameters to rescale, together with the target width and height.

## xff_editor/main.py

Edit XFF tables, preview menus and create texture TXTs.

```cmd
python tools_ps2\xff_editor\main.py --xff-folder "work_ps2\xff\EU_RU" --texture "work_ps2\menu\png\eu_ru\pause_font3_uk.png"
```

- `--xff-folder FOLDER` selects a `files`, `_definitions` or `type_106` folder.
- `--texture FILE` opens an atlas image.
- `--language ru|en` selects the interface language.

## xff_editor/export_preview.py

Save a composed menu as PNG.

```cmd
python tools_ps2\xff_editor\export_preview.py "work_ps2\xff\EU_RU" "work_ps2\menu\png\eu_ru" "UK_GAME_OVER_LAYOUT_GAME_OVER" "work_build\preview.png"
```

- `--all` takes an output folder instead of the table name and PNG filename.
- `--size W H` sets the image size, default 512×448.
- `--background dark|light|checker|transparent` selects the background.
- `--records N ...` renders only the selected records.
- `--raw-alpha` disables PS2 alpha expansion.

# Notes

- Extracted menu and subtitle textures: `work_build\nico\files\nto`.
- Extracted tables: `work_build\nico\files\_definitions`.
- Identical resource copies are combined. Distinct versions are in `files\_variants`.
- Russian menu TXTs: `work_ps2\menu\eu_ru` and `work_ps2\menu\us_ru`.
- Russian subtitle TXTs: `work_ps2\sub\ru`.
- Build the game from TXT, PNG and XFF: [build_ps2.py](../README.md#build-ps2).
