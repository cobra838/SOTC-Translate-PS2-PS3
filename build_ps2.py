"""Build SOTC PS2 archive parts from translated TXT/PNG resources and XFFs.

The ISO is assembled separately, as in ICO's build.py workflow.
TXT-generated PNGs take precedence over PNGs in the same input folder.
All intermediate files are created in a new work_build_ps2_* directory.
"""
from __future__ import annotations

import argparse
import importlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
TOOLS = ROOT / "tools_ps2"
WORK_PREFIX = "work_build_ps2_"


def run_tool(name: str, *arguments: str | Path) -> None:
    command = [sys.executable, "-B", str(TOOLS / name)]
    command.extend(str(arg) for arg in arguments)
    print("\n> " + subprocess.list2cmdline(command), flush=True)
    subprocess.run(command, check=True)


def tool_module(name: str):
    location = str(TOOLS)
    if location not in sys.path:
        sys.path.insert(0, location)
    return importlib.import_module(name)


def copy_existing(source: Path, destination: Path) -> None:
    if not destination.is_file():
        raise FileNotFoundError(f"Original resource not found: {destination}")
    shutil.copy2(source, destination)


def prepare_pngs(source: Path, output: Path, force: bool = False):
    """ICO prepare_pngs workflow, using SOTC's renderer and relative font paths."""
    paths = sorted(source.iterdir()) if source.is_dir() else [source]
    if source.is_file() and source.suffix.lower() == ".png":
        paths.extend(sorted(source.parent.glob(source.stem + "_mip*.png")))
        if source.with_suffix(".json").is_file():
            paths.append(source.with_suffix(".json"))
    texts = [path for path in paths if path.is_file() and path.suffix.lower() == ".txt"]
    generated = output.with_name(output.name + "_generated")
    rendered = {}
    if texts:
        renderer = tool_module("sotc_menu")
        for path in texts:
            menu = renderer.read_text(path)
            key = menu.filename.casefold()
            if key in rendered:
                raise ValueError(f"Several TXTs produce the same PNG: {menu.filename}")
            rendered[key] = "png" if menu.alpha > 128 else "raw"
            sidecar = path.parent / Path(menu.filename).with_suffix(".json")
            if source.is_file() and sidecar.is_file():
                paths.append(sidecar)
            run_tool("sotc_menu.py", path, generated, *(["--force"] if force else []))
    output.mkdir(parents=True)
    names = {}
    for path in paths:
        if path.is_file() and path.suffix.lower() in (".png", ".json"):
            key = path.name.casefold()
            if key in names:
                raise ValueError(f"Duplicate input filename: {path.name}")
            names[key] = path.name
            shutil.copy2(path, output / path.name)
    if rendered:
        for path in sorted(generated.iterdir()):
            if path.is_file() and path.suffix.lower() == ".png":
                target = output / names.get(path.name.casefold(), path.name)
                if target.exists():
                    print(f"Using TXT-generated PNG instead of {source / path.name}", flush=True)
                shutil.copy2(path, target)
    if not any(path.suffix.lower() == ".png" for path in output.iterdir()):
        raise ValueError(f"No TXT or PNG textures found: {source}")
    return output, rendered


def original_members(resources: Path):
    manifest = json.loads((resources / "manifest.json").read_text(encoding="utf-8"))
    return manifest, {item["path"].casefold(): item["path"] for item in manifest["files"]}


def pack_textures(source: Path, rendered: dict, resources: Path, members: dict, replaced: set) -> None:
    nto = tool_module("sotc_nto")
    for png in nto.png_inputs(source):
        key = ("files/nto/" + png.with_suffix(".nto").name).casefold()
        if key not in members:
            raise ValueError(f"Texture is not present in the original archives: {png.name}")
        member = members[key]
        if member in replaced:
            raise ValueError(f"Texture supplied more than once: {member}")
        target = resources / member
        metadata, _, _ = nto.describe_texture(target.read_bytes(), target.name, "raw")
        settings = dict(metadata["settings"])
        sidecar = png.with_suffix(".json")
        if sidecar.exists():
            document = json.loads(sidecar.read_text(encoding="utf-8"))
            if document.get("format") != nto.FORMAT:
                raise ValueError(f"Unsupported NTO metadata: {sidecar}")
            if document.get("name", "").casefold() != target.name.casefold():
                raise ValueError(f"NTO metadata names a different texture: {sidecar}")
            for name, value in document["settings"].items():
                if isinstance(value, dict) and isinstance(settings.get(name), dict):
                    settings[name] = settings[name] | value
                else:
                    settings[name] = value
        if png.name.casefold() in rendered:
            settings["alpha"] = rendered[png.name.casefold()]
            # A freshly rendered image has no original overflow samples.
            settings.pop("alpha_overflow", None)
        images, bpp = nto.load_images(png)
        data = nto.build_texture(images, bpp, target.name, settings)
        target.write_bytes(data)
        replaced.add(member)
        print(f"Packed texture: {target.name}", flush=True)


def copy_xffs(source: Path, resources: Path, members: dict) -> int:
    paths = sorted(source.rglob("*")) if source.is_dir() else [source]
    paths = [path for path in paths if path.is_file() and path.suffix.lower() == ".xff"]
    if not paths:
        raise ValueError(f"No XFF files found: {source}")
    known = {}
    for key, name in members.items():
        if key.startswith("files/_definitions/") and key.endswith(".xff"):
            known.setdefault(Path(name).name.casefold(), []).append(name)
    targets = set()
    for path in paths:
        if source.is_file():
            relative = Path(path.parent.name) / path.name
        else:
            relative = path.relative_to(source)
            if source.name.lower().startswith("type_"):
                relative = Path(source.name) / relative
            if relative.parts and relative.parts[0].lower() == "_definitions":
                relative = Path(*relative.parts[1:])
        key = ("files/_definitions/" + relative.as_posix()).casefold()
        target_name = members.get(key)
        if target_name is None:
            candidates = known.get(path.name.casefold(), [])
            if len(candidates) != 1:
                raise ValueError(f"XFF is absent or ambiguous in the original archives: {path}")
            target_name = candidates[0]
        if target_name in targets:
            raise ValueError(f"XFF supplied more than once: {target_name}")
        copy_existing(path, resources / target_name)
        targets.add(target_name)
    print(f"XFF files copied: {len(targets)}", flush=True)
    return len(targets)


def build(args: argparse.Namespace, work: Path) -> Path:
    resources = work / "resources"
    sources = []
    for option in ("text", "menu"):
        source = getattr(args, option)
        if source is not None:
            sources.append(prepare_pngs(source, work / (option + "_png"), args.force))
    run_tool("sotc_nico.py", "unpack", args.data, resources)
    manifest, members = original_members(resources)
    replaced = set()
    for source, rendered in sources:
        pack_textures(source, rendered, resources, members, replaced)
    if args.xff is not None:
        copy_xffs(args.xff, resources, members)
    result = work / "archives"
    run_tool("sotc_nico.py", "pack", resources, result)
    for part in manifest["parts"]:
        path = result / part["name"]
        if not path.is_file() or path.stat().st_size == 0:
            raise ValueError(f"The archive packer did not produce a nonempty result: {path}")
    return result


def publish(source: Path, output: Path) -> None:
    output.mkdir(parents=True, exist_ok=True)
    parts = sorted(path for path in source.iterdir() if path.is_file())
    names = {path.name.casefold() for path in parts}
    known = {"nico.dat", "xab", "xac", "xad", "xae"}
    for existing in output.iterdir():
        if existing.name.casefold().rstrip(".") in known and existing.name.casefold() not in names:
            raise ValueError(f"Output contains an archive part from another build: {existing}; choose another output folder")
    for part in parts:
        destination = output / part.name
        if destination.exists() and not destination.is_file():
            raise IsADirectoryError(destination)
    for part in parts:
        shutil.copyfile(part, output / part.name)


def remove_work(work: Path) -> None:
    resolved = work.resolve(strict=True)
    if work.is_symlink() or work.is_junction() or resolved.parent != ROOT.resolve() or not resolved.name.startswith(WORK_PREFIX):
        raise ValueError(f"Refusing to remove unexpected directory: {work}")
    shutil.rmtree(resolved)


def validate(args: argparse.Namespace) -> None:
    for key in ("data", "text", "menu", "xff", "output"):
        value = getattr(args, key)
        if value is not None:
            setattr(args, key, value.expanduser().resolve())
    if not args.data.is_dir() and not args.data.is_file():
        raise FileNotFoundError(f"Original game folder or NICO.DAT not found: {args.data}")
    if not any((args.text, args.menu, args.xff)):
        raise ValueError("Provide --text, --menu and/or --xff")
    for key in ("text", "menu"):
        source = getattr(args, key)
        if source is not None and not (source.is_dir() or source.is_file() and source.suffix.lower() in (".txt", ".png")):
            raise ValueError(f"--{key} requires a TXT/PNG folder or a single TXT/PNG: {source}")
    if args.xff is not None and not (args.xff.is_dir() or args.xff.is_file() and args.xff.suffix.lower() == ".xff"):
        raise ValueError(f"--xff requires a folder or an XFF file: {args.xff}")
    if args.output.exists() and not args.output.is_dir():
        raise NotADirectoryError(f"Output must be a folder: {args.output}")
    game = args.data if args.data.is_dir() else args.data.parent
    if args.output == game or args.output.is_relative_to(game):
        raise ValueError("Output must be outside the original game folder")
    for name in ("sotc_nico.py", "sotc_menu.py", "sotc_nto.py"):
        if not (TOOLS / name).is_file():
            raise FileNotFoundError(f"Tool not found: {TOOLS / name}")
    archive = tool_module("sotc_nico").Archive(args.data)
    try:
        names = {path.name.casefold() for path in archive.paths}
        if args.output.is_dir():
            for path in args.output.iterdir():
                if path.name.casefold().rstrip(".") in tool_module("sotc_nico").PART_NAMES and path.name.casefold() not in names:
                    raise ValueError(f"Output contains an archive part from another build: {path}; choose another output folder")
        for path in archive.paths:
            destination = args.output / path.name
            if destination.exists() and destination.samefile(path):
                raise ValueError(f"Output would overwrite an original archive: {destination}")
    finally:
        archive.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", type=Path, required=True, help="original game folder or NICO.DAT; sibling archive parts are detected automatically")
    parser.add_argument("--text", type=Path, help="subtitle TXT/PNG folder, or one TXT/PNG")
    parser.add_argument("--menu", type=Path, help="menu TXT/PNG folder, or one TXT/PNG; TXT-generated PNGs take precedence")
    parser.add_argument("--xff", type=Path, help="edited definitions folder, type_106 folder or one XFF; original resource paths are matched automatically")
    parser.add_argument("--output", type=Path, default=ROOT / "nico_new", help="output folder for rebuilt archive parts (default: nico_new beside this script); matching archive files are overwritten")
    parser.add_argument("--force", action="store_true", help="allow text clipping when generating menu and subtitle PNGs")
    args = parser.parse_args()
    work = None
    try:
        validate(args)
        work = Path(tempfile.mkdtemp(prefix=WORK_PREFIX, dir=ROOT))
        print(f"Build directory: {work}", flush=True)
        result = build(args, work)
        publish(result, args.output)
        print(f"\nCreated: {args.output}", flush=True)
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
