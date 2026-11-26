# sotc_nico.py

```cmd
python tools_ps2\sotc_nico.py list "path\to\game folder"
python tools_ps2\sotc_nico.py unpack "path\to\game folder" "test\nico_resources"
python tools_ps2\sotc_nico.py pack "test\nico_resources" "test\nico_rebuilt"
python tools_ps2\sotc_nico.py verify "test\nico_resources" "path\to\original game folder"
```

The input folder contains `NICO.DAT`, `xab`, `xac`, `xad`, and `xae`. Discovery is case insensitive and accepts trailing dots. Passing `NICO.DAT` directly also discovers adjacent parts.

- `files` contains named resources using their internal paths (`nto`, `nmo`, `anim`, `sound`, etc.).
- Identical copies at the same path share one editable file. Different contents at the same path are preserved under `_variants/<record number>`. `_definitions` contains XFF definitions by type and internal name.
`_unnamed` retains indexed records that have no stored filename. `manifest.json` and `layout` preserve tables, metadata, ordering, and gaps.

NTO textures remain in their game format, sotc_nico does not convert NTO to PNG.

Packing rebuilds all nested containers and updates their sizes and alignment. Top-level placement adapts the original ICO `tools/ico_archive_df.py` allocation and copy code: retain existing positions when everything fits, otherwise recalculate every position with 2048-byte alignment. All table references are updated. Output is split into the original parts, the last part may change size. Packing is independent of the original game folder. Rebuild the game image to use changed archive parts.

`verify` executes the same build path and compares every byte against the originals without writing archive copies. It saves per-part SHA256 hashes in `verification.txt`. An unchanged extraction must rebuild byte for byte.

# sotc_nto.py

Lossless NTO/XFF to PNG conversion and rebuilding; requires Pillow and numpy. Supports indexed 4/8-bit and RGBA32 textures, swizzle modes 0/1/3, and every original mipmap.

```cmd
python tools_ps2\sotc_nto.py unpack "test\nico_full\files\nto\wanda_cap_uk_op2_01.nto" "test\nto_png\wanda_cap_uk_op2_01.png"
python tools_ps2\sotc_nto.py pack "test\nto_png\wanda_cap_uk_op2_01.png" "test\nto_new\wanda_cap_uk_op2_01.nto"
python tools_ps2\sotc_nto.py unpack-dir "test\nico_full\files\nto" "test\nto_png"
python tools_ps2\sotc_nto.py pack-dir "test\nto_png" "test\nto_new"
```

Each extraction creates the base PNG, every `_mipN.png`, JSON metadata, and a `.layout.bin` sidecar. The sidecar contains only XFF/NTO headers and other non-image bytes: original pixels and palette are reconstructed from PNGs. Keep every sidecar and mipmap beside the base PNG. Unchanged conversion reproduces the entire original file byte for byte without requiring the source NTO.

Keep palette PNGs indexed (P mode), preserve dimensions and color count, and use the same palette/transparency in all mipmaps. RGBA32 uses RGBA PNGs. Changing canvas dimensions or mipmap count is currently rejected.

Default `--alpha raw` preserves original alpha bytes, including values above 128. `--alpha png` doubles 0?127 and maps 128 to 255, recording the conversion for packing; original alpha above 128 is rejected in this mode. Reverse conversion requires even alpha values or 255. `--overwrite` allows replacement. `unpack-all` and `pack-all` recurse while preserving directories.

```cmd
python tools_ps2\sotc_nto.py preview "test\nico_full\files\nto\wanda_cap_uk_op2_01.nto" "test\subtitle_view.png" --background "#232323"
```

`preview` creates a viewing image with normalized alpha; use `unpack` outputs for rebuilding.
