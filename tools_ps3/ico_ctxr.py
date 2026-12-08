"""Convert ICO and Shadow of the Colossus PS3 CTXR textures to/from DDS Float.

Commands: unpack, pack, unpack-dir, pack-dir, unpack-all.
The -dir commands process one folder; unpack-all preserves the entire folder tree.
DDS uses RGBA16_FLOAT (DX10), with every mipmap inside the same file.
Unpack --png exports only the base level for viewing, with alpha clamped to 1.
RGB = source byte / 255; A8 alpha = source byte / 128, including values above 1.
D8 RGB textures are opaque; DDS marks them with standard OPAQUE alpha mode.
Packing rounds back to bytes; no gamma conversion, premultiplication or clipping.
Pack also accepts RGBA32_FLOAT DDS and legacy float FourCC 113/116.

Supports A8R8G8B8 (0x85), swizzled D8R8G8B8 (0x9E), and linear D8R8G8B8 (0xBE).
Headers are rebuilt from pixels, dimensions and level count; no source template
or JSON. ICO (0x020000FF) and SOTC (0x02000101) headers are supported.
SOTC version, additional flags and pixel format are preserved in DDS reserved fields; the existing ICO TEXTURE_LOD marker remains supported.
Other CTXR layouts are rejected explicitly.
"""
from __future__ import annotations

import argparse
from functools import lru_cache
from io import BytesIO
from pathlib import Path
import struct
import sys

try:
    import numpy as np
except ImportError as exc:
    raise SystemExit("NumPy is required: python -m pip install numpy") from exc

VERSION = 0x020000FF
SOTC_VERSION = 0x02000101
HEADER_SIZE = 128
DX10 = int.from_bytes(b"DX10", "little")
# DDS dwReserved1: magic, marker version, CTXR flags; v2 adds CTXR version/format.
DDS_LOD_MAGIC = int.from_bytes(b"ICOL", "little")
DDS_LOD_VERSION = 1
DDS_CTXR_VERSION = 2


class Texture(list):
    """Pixel levels with the CTXR version, format and additional flags."""
    def __init__(self, levels=(), ctxr_format: int = 0x85, texture_lod: bool = False, ctxr_version: int = VERSION, additional_flags: int = 0):
        super().__init__(levels)
        self.ctxr_format = ctxr_format
        self.ctxr_version = ctxr_version
        self.additional_flags = additional_flags | int(texture_lod)

    @property
    def texture_lod(self) -> bool:
        return bool(self.additional_flags & 1)

    @texture_lod.setter
    def texture_lod(self, enabled: bool) -> None:
        self.additional_flags = (self.additional_flags & ~1) | int(enabled)


def validate_ctxr_flags(version: int, flags: int) -> None:
    if version not in (VERSION, SOTC_VERSION):
        raise ValueError(f"unsupported CTXR version 0x{version:08X}")
    # SOTC bit 7 is independent of TEXTURE_LOD (bit 0).
    known_flags = 0x81 if version == SOTC_VERSION else 1
    if flags < 0 or flags & ~known_flags:
        raise ValueError(f"unsupported CTXR additional flags 0x{flags:08X}")


def dimensions(width: int, height: int, count: int, *, linear: bool = False) -> list[tuple[int, int]]:
    if any(n < 1 or n > 32768 for n in (width, height)):
        raise ValueError("width and height must be between 1 and 32768")
    if not linear and any(n & (n - 1) for n in (width, height)):
        raise ValueError("swizzled texture dimensions must be powers of two")
    if not 1 <= count <= max(width, height).bit_length():
        raise ValueError(f"invalid level count {count} for {width}x{height}")
    return [(max(1, width >> i), max(1, height >> i)) for i in range(count)]


@lru_cache(maxsize=12)
def morton_indices(width: int, height: int) -> np.ndarray:
    """For each row-major pixel, give its index in rectangular Morton order."""
    common = min(width.bit_length(), height.bit_length()) - 1
    axes = []
    for length, parity in ((width, 0), (height, 1)):
        values = np.arange(length, dtype=np.uint32)
        bits = (values >> common) << (common * 2)
        for i in range(common):
            bits |= ((values >> i) & 1) << (i * 2 + parity)
        axes.append(bits)
    return (axes[1][:, None] | axes[0][None, :]).reshape(-1)


def color_bounds(images: list[np.ndarray]) -> np.ndarray:
    """RGBA extrema over the entire mip chain, including the smallest levels."""
    minima = [image.reshape(-1, 4).min(axis=0) for image in images]
    maxima = [image.reshape(-1, 4).max(axis=0) for image in images]
    return np.stack((np.min(minima, axis=0), np.max(maxima, axis=0)))


def ctxr_header(width: int, height: int, count: int, rgba: np.ndarray, ctxr_format: int = 0x85, texture_lod: bool = False, ctxr_version: int = VERSION, additional_flags: int = 0) -> bytes:
    additional_flags |= int(texture_lod)
    validate_ctxr_flags(ctxr_version, additional_flags)
    if ctxr_format not in (0x85, 0x9E, 0xBE):
        raise ValueError(f"unsupported CTXR format 0x{ctxr_format:02X}")
    linear = ctxr_format == 0xBE
    if linear and count != 1:
        raise ValueError("linear D8R8G8B8 currently supports one level only")
    levels = dimensions(width, height, count, linear=linear)
    payload_size = sum(w * h * 4 for w, h in levels)
    padded_size = (payload_size + 127) & ~127
    if padded_size > 0xFFFFFFFF:
        raise ValueError("texture exceeds CTXR size field")
    header = bytearray(HEADER_SIZE)
    struct.pack_into(">6I", header, 0, ctxr_version, padded_size, 1, 0, HEADER_SIZE, payload_size)
    # Caller supplies RGBA extrema over all mipmap levels.
    header[24:28] = rgba.min(axis=0).tobytes()
    header[28:32] = rgba.max(axis=0).tobytes()
    struct.pack_into(">I", header, 32, additional_flags)
    remap = 0xAAE4 if ctxr_format == 0x85 else 0xA9E4
    struct.pack_into(">4BI3H", header, 36, ctxr_format, count, 2, 0, remap, width, height, 1)
    if linear:
        struct.pack_into(">I", header, 52, width * 4)
    if ctxr_version == SOTC_VERSION:
        struct.pack_into(">H", header, 60, 0xFFFF)
    return bytes(header)


def decode_ctxr(data: bytes) -> list[np.ndarray]:
    if len(data) < HEADER_SIZE:
        raise ValueError("truncated CTXR header")
    version, padded_size, textures, texture_id, offset, size = struct.unpack_from(">6I", data)
    if textures != 1 or texture_id != 0 or offset != HEADER_SIZE:
        raise ValueError("unsupported CTXR texture table")
    additional_flags = struct.unpack_from(">I", data, 32)[0]
    validate_ctxr_flags(version, additional_flags)
    texture_lod = bool(additional_flags & 1)
    ctxr_format = data[36]
    if ctxr_format not in (0x85, 0x9E, 0xBE):
        raise ValueError(f"unsupported CTXR format 0x{ctxr_format:02X}; expected 0x85, 0x9E or 0xBE")
    linear = ctxr_format == 0xBE
    if linear and data[37] != 1:
        raise ValueError("linear D8R8G8B8 currently supports one level only")
    width, height = struct.unpack_from(">HH", data, 44)
    sizes = dimensions(width, height, data[37], linear=linear)
    expected_size = sum(w * h * 4 for w, h in sizes)
    if size != expected_size or padded_size != (size + 127) & ~127:
        raise ValueError("CTXR image size or alignment does not match its dimensions")
    if len(data) != HEADER_SIZE + padded_size:
        raise ValueError("CTXR file size does not match its header")
    if any(data[HEADER_SIZE + size:]):
        raise ValueError("nonzero CTXR trailing padding")
    images = Texture(ctxr_format=ctxr_format, texture_lod=texture_lod, ctxr_version=version, additional_flags=additional_flags)
    cursor = offset
    for w, h in sizes:
        argb = np.frombuffer(data, dtype=np.uint8, count=w * h * 4, offset=cursor).reshape(-1, 4)
        if ctxr_format != 0x85 and not np.all(argb[:, 0] == 255):
            raise ValueError("D8R8G8B8 padding byte must be 255 for lossless DDS conversion")
        ordered = argb if linear else argb[morton_indices(w, h)]
        rgba = ordered[:, [1, 2, 3, 0]]
        images.append(rgba.reshape(h, w, 4))
        cursor += w * h * 4
    expected = ctxr_header(width, height, len(images), color_bounds(images), ctxr_format, texture_lod, version, additional_flags)
    if data[:HEADER_SIZE] != expected:
        first = next(i for i, (a, b) in enumerate(zip(data, expected)) if a != b)
        raise ValueError(f"unsupported CTXR header value at 0x{first:02X}: "
                         f"0x{data[first]:02X}, expected 0x{expected[first]:02X}")
    return images


def encode_ctxr(images: list[np.ndarray]) -> bytes:
    height, width, _ = images[0].shape
    ctxr_format = getattr(images, "ctxr_format", 0x85)
    linear = ctxr_format == 0xBE
    levels = dimensions(width, height, len(images), linear=linear)
    header = ctxr_header(width, height, len(images), color_bounds(images), ctxr_format, getattr(images, "texture_lod", False), getattr(images, "ctxr_version", VERSION), getattr(images, "additional_flags", 0))
    chunks = [header]
    for image, (w, h) in zip(images, levels):
        if image.shape != (h, w, 4) or image.dtype != np.uint8:
            raise ValueError("invalid mipmap dimensions or pixel type")
        argb = image.reshape(-1, 4)[:, [3, 0, 1, 2]]
        if ctxr_format != 0x85 and not np.all(argb[:, 0] == 255):
            raise ValueError("D8R8G8B8 output must be opaque")
        if linear:
            chunks.append(argb.tobytes())
        else:
            swizzled = np.empty_like(argb)
            swizzled[morton_indices(w, h)] = argb
            chunks.append(swizzled.tobytes())
    size = sum(len(chunk) for chunk in chunks)
    chunks.append(bytes((-size) % 128))
    return b"".join(chunks)


def encode_dds(images: list[np.ndarray]) -> bytes:
    height, width, _ = images[0].shape
    fields = [0] * 31
    fields[:7] = [124, 0x100F, height, width, width * 8, 0, len(images)]
    if len(images) > 1:
        fields[1] |= 0x20000
    version = getattr(images, "ctxr_version", VERSION)
    additional_flags = getattr(images, "additional_flags", 0) | int(getattr(images, "texture_lod", False))
    validate_ctxr_flags(version, additional_flags)
    if version == SOTC_VERSION:
        fields[7:12] = [DDS_LOD_MAGIC, DDS_CTXR_VERSION, additional_flags, version, getattr(images, "ctxr_format", 0x85)]
    elif additional_flags & 1:
        fields[7:10] = [DDS_LOD_MAGIC, DDS_LOD_VERSION, 1]
    fields[18:21] = [32, 4, DX10]
    fields[26] = 0x1000 | (0x400008 if len(images) > 1 else 0)
    opaque = getattr(images, "ctxr_format", 0x85) in (0x9E, 0xBE)
    # DXGI RGBA16_FLOAT, Texture2D, no cube, one image, straight or opaque alpha.
    chunks = [b"DDS " + struct.pack("<31I", *fields) + struct.pack("<5I", 10, 3, 0, 1, 3 if opaque else 1)]
    scale = np.array([255, 255, 255, 255 if opaque else 128], dtype=np.float32)
    for image in images:
        chunks.append((image.astype(np.float32) / scale).astype("<f2").tobytes())
    return b"".join(chunks)


def decode_dds(data: bytes, *, ctxr_format: int | None = None) -> list[np.ndarray]:
    if len(data) < 128 or data[:4] != b"DDS ":
        raise ValueError("not a DDS file")
    fields = struct.unpack_from("<31I", data, 4)
    version = VERSION
    additional_flags = 0
    marked_format = None
    if fields[7] == DDS_LOD_MAGIC:
        if fields[8] == DDS_LOD_VERSION and fields[9] == 1:
            additional_flags = 1
        elif fields[8] == DDS_CTXR_VERSION:
            additional_flags, version, marked_format = fields[9:12]
            validate_ctxr_flags(version, additional_flags)
            if marked_format not in (0x85, 0x9E, 0xBE):
                raise ValueError(f"unsupported DDS CTXR pixel format 0x{marked_format:02X}")
        else:
            raise ValueError("unsupported DDS ICOL marker version or flags")
    texture_lod = bool(additional_flags & 1)
    if fields[0] != 124 or fields[18] != 32 or not fields[19] & 4:
        raise ValueError("DDS must use a floating-point FourCC format")
    if fields[5] not in (0, 1) or fields[27] != 0:
        raise ValueError("only single 2D DDS textures are supported, not volumes or cubemaps")
    cursor = 128
    alpha_mode = 0
    fourcc = fields[20]
    if fourcc == DX10:
        if len(data) < 148:
            raise ValueError("truncated DDS DX10 header")
        fmt, dimension, flags, array_size, alpha_mode = struct.unpack_from("<5I", data, 128)
        if dimension != 3 or flags != 0 or array_size != 1:
            raise ValueError("only one 2D DDS texture is supported")
        if alpha_mode not in (0, 1, 3):
            raise ValueError("DDS must use straight or opaque alpha; premultiplied/custom alpha is not supported")
        if fmt not in (10, 2):
            raise ValueError(f"DDS must be RGBA16_FLOAT or RGBA32_FLOAT; got DXGI format {fmt}")
        dtype = np.dtype("<f2" if fmt == 10 else "<f4")
        cursor = 148
    elif fourcc in (113, 116):
        dtype = np.dtype("<f2" if fourcc == 113 else "<f4")
    else:
        raise ValueError("DDS must be RGBA16_FLOAT or RGBA32_FLOAT (not BC/DXT or 8-bit RGBA)")
    height, width = fields[2:4]
    if ctxr_format is None:
        ctxr_format = marked_format
    if ctxr_format is None:
        ctxr_format = (0xBE if width & (width - 1) or height & (height - 1) else 0x9E) if alpha_mode == 3 else 0x85
    if ctxr_format not in (0x85, 0x9E, 0xBE):
        raise ValueError(f"unsupported output CTXR format 0x{ctxr_format:02X}")
    opaque = ctxr_format in (0x9E, 0xBE)
    levels = dimensions(width, height, fields[6] or 1, linear=True)
    if fields[1] & 8 and fields[4] != width * 4 * dtype.itemsize:
        raise ValueError("DDS with padded rows is not supported")
    expected_size = sum(w * h * 4 * dtype.itemsize for w, h in levels)
    if len(data) != cursor + expected_size:
        raise ValueError("DDS size does not match the declared mipmap chain")
    scale = np.array([255, 255, 255, 255 if opaque else 128], dtype=np.float32)
    images = Texture(ctxr_format=ctxr_format, texture_lod=texture_lod, ctxr_version=version, additional_flags=additional_flags)
    for level, (w, h) in enumerate(levels):
        values = np.frombuffer(data, dtype=dtype, count=w * h * 4, offset=cursor).reshape(h, w, 4)
        values = values.astype(np.float32)
        if not np.isfinite(values).all():
            raise ValueError(f"DDS level {level} contains NaN or infinity")
        if opaque and not np.all(values[:, :, 3] == 1):
            raise ValueError(f"DDS level {level}: opaque RGB textures require alpha 1")
        if (values < 0).any() or (values[:, :, :3] > 1).any() or (values[:, :, 3] > 255 / 128).any():
            raise ValueError(f"DDS level {level}: RGB must be 0..1 and alpha 0..1.9921875; values will not be clipped")
        images.append(np.rint(values * scale).astype(np.uint8))
        cursor += w * h * 4 * dtype.itemsize
    return images


def encode_png_preview(image: np.ndarray) -> bytes:
    from PIL import Image

    rgba = image.copy()
    alpha = image[:, :, 3].astype(np.uint16)
    rgba[:, :, 3] = np.minimum((alpha * 255 + 64) // 128, 255).astype(np.uint8)
    stream = BytesIO()
    Image.fromarray(rgba).save(stream, format="PNG")
    return stream.getvalue()


def convert(source: Path, output: Path, unpack: bool, overwrite: bool = False,
            png: bool = False, ctxr_format: int | None = None,
            texture_lod: bool = False) -> None:
    if png and not unpack:
        raise ValueError("PNG is a viewing format only; pack requires DDS Float")
    if source.resolve() == output.resolve():
        raise ValueError("source and output must be different files")
    if output.exists() and not overwrite:
        raise FileExistsError(f"output already exists: {output}; use --overwrite")
    data = source.read_bytes()
    images = decode_ctxr(data) if unpack else decode_dds(data, ctxr_format=ctxr_format)
    if not unpack and texture_lod:
        images.texture_lod = True
    if png:
        result = encode_png_preview(images[0])
    else:
        result = encode_dds(images) if unpack else encode_ctxr(images)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("wb" if overwrite else "xb") as target:
        target.write(result)
    height, width, _ = images[0].shape
    detail = "PNG preview, base level only" if png else f"{len(images)} level(s)"
    if images.texture_lod and not png:
        detail += ", TEXTURE_LOD=1"
    print(f"{'Unpacked' if unpack else 'Packed'} {source} -> {output} "
          f"({width}x{height}, {detail})", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("unpack", "pack", "unpack-dir", "pack-dir", "unpack-all"):
        command = commands.add_parser(name)
        command.add_argument("source", type=Path)
        command.add_argument("output", type=Path)
        command.add_argument("--overwrite", action="store_true", help="overwrite existing output files")
        if name.startswith("unpack"):
            command.add_argument("--png", action="store_true", help="export base-level PNG preview instead of DDS; alpha above 1 is clipped")
        else:
            command.add_argument("--texture-lod", action="store_true",
                                 help="enable TEXTURE_LOD even without a DDS marker; pack-dir applies it to every file")
            command.add_argument("--ctxr-format", choices=("85", "9e", "be"), type=str.lower,
                                 help="override output format: 85 ARGB swizzled, 9e opaque RGB swizzled, be opaque RGB linear")
    args = parser.parse_args()
    selected_format = getattr(args, "ctxr_format", None)
    selected_format = int(selected_format, 16) if selected_format is not None else None
    png = getattr(args, "png", False)
    texture_lod = getattr(args, "texture_lod", False)
    if png:
        try:
            from PIL import Image
        except ImportError:
            parser.error("PNG previews require Pillow: python -m pip install Pillow")
        print("PNG preview: base level only; A8 alpha 128 -> 255, values above 128 are clipped; D8 RGB stays opaque. Use DDS for lossless packing.", flush=True)
    unpack = args.command.startswith("unpack")
    try:
        if args.command in ("unpack", "pack"):
            convert(args.source, args.output, unpack, args.overwrite, png, selected_format, texture_lod)
            return 0
        if not args.source.is_dir():
            raise NotADirectoryError(args.source)
        if args.source.resolve() == args.output.resolve():
            raise ValueError("source and output folders must be different")
        suffix = ".ctxr" if unpack else ".dds"
        output_suffix = (".png" if png else ".dds") if unpack else ".ctxr"
        candidates = args.source.rglob("*") if args.command == "unpack-all" else args.source.iterdir()
        files = sorted(p for p in candidates if p.is_file() and p.suffix.lower() == suffix)
        if not files:
            raise ValueError(f"no {suffix} files in {args.source}")
        targets = [args.output / p.relative_to(args.source).with_suffix(output_suffix) for p in files]
        if len({str(p.relative_to(args.output)).casefold() for p in targets}) != len(targets):
            raise ValueError("duplicate output filenames")
        for target in targets:
            if target.exists() and not args.overwrite:
                raise FileExistsError(f"output already exists: {target}; use --overwrite")
        failures = 0
        for source, target in zip(files, targets):
            try:
                convert(source, target, unpack, args.overwrite, png, selected_format, texture_lod)
            except (OSError, ValueError) as exc:
                failures += 1
                print(f"ERROR: {source}: {exc}", file=sys.stderr, flush=True)
        print(f"Converted: {len(files) - failures}; failed: {failures}")
        return 1 if failures else 0
    except (OSError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
