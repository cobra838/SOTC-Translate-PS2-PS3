# SOTC PS3 tools

Run commands from the repository root.

## sotc_psarc.py

Unpack and rebuild `nico.psarc` using [rpsarc](https://github.com/cobra838/rpsarc).

```cmd
python tools_ps3\sotc_psarc.py unpack "nico.psarc" "work_build\ps3\nico" --rpsarc rpsac.exe
python tools_ps3\sotc_psarc.py pack "work_build\ps3\nico" "nico_new.psarc" --rpsarc rpsac.exe
```

- `list FOLDER` lists resources and their archive names.
- `verify FOLDER SOURCE` compares with the original extraction.
- `--rpsarc FILE` sets the rpsarc path if it is not in PATH.
- `--jobs N` sets the thread count for unpacking and verification, default 4.
- `--temp-dir FOLDER` sets the temporary rpsarc extraction folder.

Identical segment copies are combined. Packing restores their original archive names.

## ico_ctxr.py

Convert CTXR ↔ DDS while preserving alpha, flags and all mipmap levels.

```cmd
python tools_ps3\ico_ctxr.py unpack "image.ctxr" "image.dds"
python tools_ps3\ico_ctxr.py pack "image.dds" "image_new.ctxr"
```

- `unpack-dir` extracts files from a folder.
- `pack-dir` packs files from a folder.
- `unpack-all` extracts subfolders and preserves paths.
- `--png` exports a base-level PNG preview instead of DDS when unpacking.
- `--overwrite` replaces outputs.
- `--texture-lod` enables TEXTURE_LOD when packing.
- `--ctxr-format 85|9e|be` selects ARGB, opaque RGB or opaque linear RGB when packing.

## sotc_menu.py

Generate menu and subtitle DDS files from TXT.

```cmd
python tools_ps3\sotc_menu.py "work_ps3\menu\eu_ru\pause_font3_uk.txt" "work_build\ps3\menu_dds" --overwrite
```

- `--png` outputs PNG instead of DDS.
- `--mipmaps N` sets the DDS level count, including the base, default full chain.
- `--alpha N` sets alpha 0–255.
- `--overwrite` replaces outputs.
- `--force` allows text clipping.
- `--export-txt FILE` saves a rescaled TXT instead of rendering.
- `--canvas-width W` sets the target width for TXT export.
- `--canvas-height H` sets the target height for TXT export.
- `--auto-scale "PARAMETERS"` selects comma-separated parameters to rescale, together with the target width and height.

Convert the generated DDS to CTXR with `ico_ctxr.py pack`.

## sotc_self.py

The script handles ELF and SELF. ELF contains the program, while SELF is a container with an ELF, section headers and signature data.

The `verify` mode checks whether the rebuilt SELF matches the original byte for byte. Identical uncompressed data can produce different compressed bytes with different zlib implementations or settings.

Extract tables from an ELF and apply edited BIN tables to a new ELF.

```cmd
python tools_ps3\sotc_self.py info "Shadow.elf"
python tools_ps3\sotc_self.py unpack "Shadow.elf" "work_build\ps3\tables" --translation
python tools_ps3\sotc_self.py pack "work_build\ps3\tables" "Shadow.elf" "work_build\ps3\Shadow.new.elf"
```

- `info ELF` lists table types and their counts.
- `unpack ELF FOLDER` extracts all tables into subfolders by type.
- `unpack ELF OUTPUT.elf` saves the ELF instead of extracting tables.
- `pack INPUT SOURCE.elf OUTPUT.elf` applies BIN files from the INPUT folder to the source ELF. INPUT can also be an edited ELF file.
- `--translation` when unpacking selects `spritemenu_parts`, `spritemenu_layer`, `spritemenu_anim`, `sprite_caption_table`, `tex_context` and related texture definitions.
- `--type TYPE` when unpacking filters by type. Can be repeated.
- `--name PATTERN` when unpacking filters by case-sensitive name, for example `"UK_*"`. Can be repeated.
- `--keep-elf FILE` when unpacking or packing also saves the ELF.
- `--zlib FILE` in `pack` and `verify` selects the zlib library used for compression. The compression level is 6. Without `--zlib`, the script uses Python's zlib. On Windows, when Python uses zlib-ng, it first looks for `zlib1.dll` beside GCC found in PATH. Different implementations can produce different compressed bytes from identical uncompressed data.
- `--sign-revision 0A` sets the revision of the signing key to `0A` for the output SELF. If this parameter is omitted, the revision from the original SELF is used.

The `--translation`, `--type` and `--name` filters are combined. Keep the subfolder structure and BIN sizes when packing. Tables and the source ELF must belong to the same game version.

The process is described in [self.md](../doc_ps3/self.md).

## sotc_tables.py

Edit XFF/BIN table fields through TXT and transfer them between PS2 and PS3.

```cmd
python tools_ps3\sotc_tables.py unpack "TABLE.bin" "work_build\ps3\table.txt" --elf "Shadow.elf"
python tools_ps3\sotc_tables.py pack "work_build\ps3\table.txt" "TABLE.bin" "work_build\ps3\TABLE.new.bin" --elf "Shadow.elf"
python tools_ps3\sotc_tables.py transfer "TABLE.xff" "TABLE.bin" "work_build\ps3\TABLE.new.bin" --target-elf "Shadow.elf"
```

- `info FILE` prints table fields.
- `verify FILE` checks byte-exact rebuilding.
- `--elf FILE` selects the matching ELF for BIN tables.
- `--source-elf FILE` selects the source BIN's ELF for transfer.
- `--target-elf FILE` selects the target BIN's ELF for transfer.
- `--definitions FOLDER` selects the PS2 `type_001` folder for texture names.
- `--fields "u,v,width,height"` transfers only the listed fields.
- `--texture NAME` transfers only records using this texture.
- `--allow-unmatched` allows records without a match during transfer.
- `--overwrite` replaces outputs.

TXT format and field scaling: [table-tools.md](../doc_ps3/table-tools.md).

## sotc_ui_aspect.py

Correct horizontal UI proportions in 16:9 for EU 01.01.

```cmd
python tools_ps3\sotc_ui_aspect.py "test_ps3\patch_01.01\Shadow.full.elf" "work_build\ps3\Shadow.wide.elf"
```

- `--factor N` sets the horizontal factor, default 9/14.

## xff_editor

The same editor in `tools_ps2` supports PS3 tables.

```cmd
python tools_ps2\xff_editor\main.py --bin-folder "work_ps3\bin\EU_01.01_TR" --elf "test_ps3\patch_01.01\Shadow.full.elf" --texture "work_ps3\menu\png\eu_ru\pause_font3_uk.png" --nto-folder "work_ps3\ctxr\EU_01.01_TR"
```

- `--bin-folder FOLDER` opens a table folder or `spritemenu_parts`.
- `--bin FILE` opens one BIN instead of a folder.
- `--elf FILE` selects an ELF of the same version as the tables.
- `--texture FILE` opens a PNG, DDS or CTXR atlas.
- `--nto-folder FOLDER` searches this folder and its subfolders for NTO coordinate dimensions.
- `--language ru|en` selects the interface language.

Also pass `--elf` to `tools_ps2\xff_editor\export_preview.py`. Export example: [tools_ps2](../tools_ps2/README.en.md#xff_editorexport_previewpy).

# Notes

- Extracted menu and subtitle textures: `nto\_ps3` and `bp_precache\nto\_ps3`, including copies inside segment folders.
- Splashscreens: `bp_splashscreens\_ps3`.
- Russian menu TXTs: `work_ps3\menu\eu_ru`.
- Russian subtitle TXTs: `work_ps3\sub\ru`.
- Russian splashscreen TXTs: `work_ps3\menu\eu_ru_splashscreen`.
- Edited 01.01 BIN tables: `work_ps3\bin\EU_01.01_TR`.
- Build textures and ELF: [build_ps3.py](../README.md#build-ps3).
