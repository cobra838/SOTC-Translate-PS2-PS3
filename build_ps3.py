"""Build translated SOTC CTXR files in an extracted PSARC and apply BIN tables to an ELF."""
from __future__ import annotations

import argparse
from collections import defaultdict
from pathlib import Path
import shutil
import subprocess
import sys
import uuid

import numpy as np
from PIL import Image

from tools_ps3 import ico_ctxr

ROOT = Path(__file__).resolve().parent
WORK_PREFIX = "work_build_ps3_"
ASSET_SUFFIXES = {".txt", ".dds", ".png"}


def run_tool(name: str, *arguments: str | Path) -> None:
    command = [sys.executable, "-B", str(ROOT / "tools_ps3" / name)]
    command.extend(str(arg) for arg in arguments)
    print("\n> " + subprocess.list2cmdline(command), flush=True)
    subprocess.run(command, check=True)


def prepare_assets(source: Path, output: Path, args: argparse.Namespace) -> dict[str, Path]:
    files = sorted(source.iterdir()) if source.is_dir() else [source]
    assets = {}
    # TXT takes precedence over DDS, and DDS over its PNG preview.
    for extension in (".png", ".dds"):
        seen = set()
        for path in files:
            if not path.is_file() or path.suffix.casefold() != extension:
                continue
            key = path.stem.casefold()
            if key in seen:
                raise ValueError(f"Duplicate texture name: {path}")
            seen.add(key)
            assets[key] = path
    generated = {}
    texts = [path for path in files if path.is_file() and path.suffix.casefold() == ".txt"]
    for index, path in enumerate(texts):
        folder = output / str(index)
        options = ["--force"] if args.force else []
        if args.alpha is not None:
            options.extend(("--alpha", str(args.alpha)))
        run_tool("sotc_menu.py", path, folder, *options)
        results = sorted(folder.glob("*.dds"))
        if not results:
            raise ValueError(f"TXT did not produce DDS textures: {path}")
        for result in results:
            key = result.stem.casefold()
            if key in generated:
                raise ValueError(f"Several TXTs produce the same texture: {result.name}")
            generated[key] = result
    for key, path in generated.items():
        if key in assets:
            print(f"Using TXT-generated DDS instead of {assets[key]}", flush=True)
        assets[key] = path
    if not assets:
        raise ValueError(f"No TXT, DDS or PNG files found: {source}")
    return assets


def pack_asset(source: Path, original_data: bytes) -> bytes:
    original = ico_ctxr.decode_ctxr(original_data)
    if original.ctxr_version != ico_ctxr.SOTC_VERSION:
        raise ValueError(f"Original CTXR is not a SOTC texture: {source.name}")
    opaque = original.ctxr_format in (0x9E, 0xBE)
    if source.suffix.casefold() == ".dds":
        decoded = ico_ctxr.decode_dds(source.read_bytes(), ctxr_format=original.ctxr_format)
        base = decoded[0]
    else:
        with Image.open(source) as png:
            base = np.array(png.convert("RGBA"), dtype=np.uint8)
        if not opaque:
            alpha = base[:, :, 3].astype(np.uint16)
            base[:, :, 3] = ((alpha * 128 + 127) // 255).astype(np.uint8)
        decoded = None
    if opaque and not np.all(base[:, :, 3] == 255):
        raise ValueError(f"Original CTXR is opaque: {source.name}")
    images = ico_ctxr.Texture(ctxr_format=original.ctxr_format, ctxr_version=original.ctxr_version, additional_flags=original.additional_flags)
    if decoded is not None and len(decoded) >= len(original):
        images.extend(decoded[:len(original)])
    else:
        current = Image.fromarray(base)
        sizes = ico_ctxr.dimensions(current.width, current.height, len(original), linear=original.ctxr_format == 0xBE)
        for size in sizes:
            if current.size != size:
                current = current.resize(size, Image.Resampling.BOX)
            images.append(np.array(current, dtype=np.uint8))
    return ico_ctxr.encode_ctxr(images)


def resource_index(data: Path) -> dict[tuple[str, str], list[Path]]:
    result = defaultdict(list)
    for path in sorted(data.rglob("*")):
        if not path.is_file() or path.suffix.casefold() != ".ctxr":
            continue
        parts = tuple(part.casefold() for part in path.relative_to(data).parts)
        if len(parts) < 3 or parts[-2] != "_ps3":
            continue
        if parts[-3] == "nto":
            result[("nto", path.stem.casefold())].append(path)
        elif parts[-3] == "bp_splashscreens":
            result[("splash", path.stem.casefold())].append(path)
    return result


def stage_assets(assets: dict[str, Path], group: str, paths: dict, args: argparse.Namespace, work: Path, changes: dict[Path, Path]) -> None:
    for name, source in assets.items():
        targets = paths.get((group, name), [])
        if not targets:
            raise FileNotFoundError(f"No original {group}/_ps3/{name}.ctxr in {args.data}")
        packed = {}
        for target in targets:
            target = target.resolve()
            if not target.is_relative_to(args.data):
                raise ValueError(f"Target is outside the resource folder: {target}")
            if target in changes:
                raise ValueError(f"Duplicate replacement: {target}")
            original = target.read_bytes()
            header = original[:ico_ctxr.HEADER_SIZE]
            if header not in packed:
                packed[header] = pack_asset(source, original)
            staged = work / "replacement" / target.relative_to(args.data)
            staged.parent.mkdir(parents=True, exist_ok=True)
            staged.write_bytes(packed[header])
            changes[target] = staged


def stage_elf(args: argparse.Namespace, work: Path, changes: dict[Path, Path]) -> None:
    from tools_ps3.sotc_self import Elf, patch_tables

    original = Elf(args.elf)
    result, count = patch_tables(args.bin, original)
    if args.fix_ui_aspect:
        from tools_ps3.sotc_ui_aspect import patch

        result = patch(Elf(result), 9 / 14)
        print("Applied EU 01.01 menu proportions correction for 16:9", flush=True)
    if args.fix_slider_cursors:
        from tools_ps3.sotc_ui_aspect import patch_slider_cursors

        result = patch_slider_cursors(Elf(result))
        print("Applied EU 01.01 slider cursor correction", flush=True)
    staged = work / "tables.elf"
    staged.write_bytes(result)
    changes[args.output_elf] = staged
    print(f"Prepared ELF with {count} changed tables: {args.output_elf}", flush=True)


def build(args: argparse.Namespace, work: Path) -> dict[Path, Path]:
    changes = {}
    paths = resource_index(args.data) if any((args.text, args.menu, args.splash)) else {}
    for key, group in (("text", "nto"), ("menu", "nto"), ("splash", "splash")):
        source = getattr(args, key)
        if source is not None:
            assets = prepare_assets(source, work / (key + "_dds"), args)
            stage_assets(assets, group, paths, args, work, changes)
    if args.bin is not None:
        stage_elf(args, work, changes)
    return changes


def remove_work(work: Path) -> None:
    resolved = work.resolve(strict=True)
    if work.is_symlink() or work.is_junction() or resolved.parent != ROOT.resolve() or not resolved.name.startswith(WORK_PREFIX):
        raise ValueError(f"Refusing to remove unexpected directory: {work}")
    shutil.rmtree(resolved)


def validate(args: argparse.Namespace) -> None:
    for key in ("data", "text", "menu", "splash", "bin", "elf", "output_elf"):
        value = getattr(args, key)
        if value is not None:
            setattr(args, key, value.expanduser().resolve())
    if not args.data.is_dir():
        raise NotADirectoryError(f"Extracted SOTC resource folder not found: {args.data}")
    if not any((args.text, args.menu, args.splash, args.bin)):
        raise ValueError("Provide --text, --menu, --splash and/or --bin")
    for key in ("text", "menu", "splash"):
        source = getattr(args, key)
        if source is not None and not (source.is_dir() or source.is_file() and source.suffix.casefold() in ASSET_SUFFIXES):
            raise ValueError(f"--{key} requires a TXT/DDS/PNG folder or a single TXT/DDS/PNG: {source}")
    if args.alpha is not None and not 0 <= args.alpha <= 255:
        raise ValueError("--alpha must be between 0 and 255")
    if args.bin is not None:
        if not args.bin.is_dir():
            raise NotADirectoryError(f"BIN table folder not found: {args.bin}")
        if args.elf is None or args.output_elf is None:
            raise ValueError("--bin requires --elf and --output-elf")
        if not args.elf.is_file():
            raise FileNotFoundError(f"Source ELF not found: {args.elf}")
        same_elf = args.output_elf == args.elf or args.output_elf.exists() and args.output_elf.samefile(args.elf)
        if same_elf or args.output_elf.is_relative_to(args.bin):
            raise ValueError("--output-elf must differ from the source ELF and be outside the BIN folder")
        if args.output_elf.exists() and not args.output_elf.is_file():
            raise IsADirectoryError(args.output_elf)
        if args.output_elf.suffix.casefold() != ".elf":
            raise ValueError("--output-elf must end in .elf")
    elif args.elf is not None or args.output_elf is not None:
        raise ValueError("--elf and --output-elf require --bin")
    if args.fix_slider_cursors and args.bin is None:
        raise ValueError("--fix-slider-cursors requires --bin, --elf and --output-elf")
    if args.fix_ui_aspect and args.bin is None:
        raise ValueError("--fix-ui-aspect requires --bin, --elf and --output-elf")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True, help="extracted SOTC PSARC folder, with original CTXR files overwritten in place")
    parser.add_argument("--text", type=Path, help="subtitle TXT/DDS/PNG folder or one file")
    parser.add_argument("--menu", type=Path, help="menu TXT/DDS/PNG folder or one file, with TXT > DDS > PNG priority")
    parser.add_argument("--splash", type=Path, help="splashscreen TXT/DDS/PNG folder or one file")
    parser.add_argument("--bin", type=Path, help="edited table folder containing type subfolders, from the matching ELF version")
    parser.add_argument("--elf", type=Path, help="source unpacked ELF for --bin")
    parser.add_argument("--output-elf", type=Path, help="output ELF with edited tables, overwriting an existing output")
    parser.add_argument("--fix-ui-aspect", action="store_true", help="EU 01.01: correct menu proportions for 16:9 using factor 9/14")
    parser.add_argument("--fix-slider-cursors", action="store_true", help="EU 01.01: keep slider pointers within the scale ends")
    parser.add_argument("--alpha", type=int, help="override alpha in TXT generation, 0..255")
    parser.add_argument("--force", action="store_true", help="allow text clipping in TXT generation")
    args = parser.parse_args()
    work = None
    try:
        validate(args)
        work = ROOT / (WORK_PREFIX + uuid.uuid4().hex)
        work.mkdir()
        print(f"Build directory: {work}", flush=True)
        changes = build(args, work)
        for target in changes:
            target.parent.mkdir(parents=True, exist_ok=True)
        for target, source in changes.items():
            shutil.copy2(source, target)
            label = target.relative_to(args.data) if target.is_relative_to(args.data) else target
            print(f"Updated {label}", flush=True)
        print(f"\nUpdated {len(changes)} files.", flush=True)
        remove_work(work)
        print("Temporary build files removed.")
        return 0
    except (OSError, ValueError, KeyError, ImportError, subprocess.CalledProcessError, KeyboardInterrupt) as error:
        message = "Interrupted" if isinstance(error, KeyboardInterrupt) else str(error)
        print(f"\nError: {message}", file=sys.stderr)
        if work is not None and work.exists():
            print(f"Intermediate files kept: {work}", file=sys.stderr)
        return 130 if isinstance(error, KeyboardInterrupt) else 1


if __name__ == "__main__":
    raise SystemExit(main())
