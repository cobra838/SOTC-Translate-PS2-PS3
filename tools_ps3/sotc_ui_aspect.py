"""Apply experimental 16:9 horizontal correction to SOTC EU PS3 01.01 SpriteMenu rendering."""
import argparse
import math
from pathlib import Path
import struct
from sotc_self import Compressor, Elf, Self, source_elf, write_new

TOC = 0x735CA8
DRAW = 0x22928C
CAVE = 0x6CDA28
CAVE_SIZE = 0x58
CONSTANT = 0x739C54
CALLS = (0x2CF93C, 0x2CFFD4, 0x2D02CC, 0x2D0848)


def branch(address, target, link=False):
    displacement = target - address
    if displacement % 4 or not -0x2000000 <= displacement < 0x2000000:
        raise ValueError('Branch target is out of range')
    return (18 << 26) | (displacement & 0x3FFFFFC) | int(link)


def dform(opcode, target, base, offset):
    return (opcode << 26) | (target << 21) | (base << 16) | (offset & 0xFFFF)


def fmuls(target, left, right):
    return (59 << 26) | (target << 21) | (left << 16) | (right << 6) | (25 << 1)


def patch(elf, factor):
    if elf.read(0x1FC2C4, 4) != bytes.fromhex('c0e2f2ac'):
        raise ValueError('Use the original 01.01 SELF. The old global projection patch must not be present.')
    if elf.read(DRAW, 12) != bytes.fromhex('f821fdf17c0802a6dac101c0'):
        raise ValueError('Expected the original EU 01.01 sprite renderer')
    for address in CALLS:
        if struct.unpack('>I', elf.read(address, 4))[0] != branch(address, DRAW, True):
            raise ValueError(f'Unexpected SpriteMenu call at 0x{address:X}')
    if elf.read(CAVE, CAVE_SIZE) != bytes(CAVE_SIZE) or elf.read(CONSTANT, 4) != bytes(4):
        raise ValueError('Patch padding is already in use')
    # Only SpriteMenu calls enter this leaf wrapper. Keep full-width quads unchanged.
    words = [
        dform(48, 0, 3, 0x38),
        dform(48, 7, 3, 0x40),
        fmuls(0, 0, 7),
        fmuls(0, 0, 3),
        (63 << 26) | (264 << 1),
        dform(32, 11, 2, -0x7D10),
        dform(32, 0, 11, 8),
        dform(62, 0, 1, -16),
        dform(50, 8, 1, -16),
        (63 << 26) | (8 << 21) | (8 << 11) | (846 << 1),
        (63 << 26) | (7 << 23) | (8 << 11),
        0,
        dform(48, 7, 2, CONSTANT - TOC),
        fmuls(1, 1, 7),
        fmuls(3, 3, 7),
        branch(CAVE + 15 * 4, DRAW),
    ]
    words[11] = (16 << 26) | (4 << 21) | (28 << 16) | ((15 - 11) * 4)
    code = struct.pack('>' + 'I' * len(words), *words)
    if len(code) > CAVE_SIZE:
        raise ValueError('Sprite wrapper exceeds section alignment padding')
    output = bytearray(elf.data)
    output[elf.offset(CAVE, len(code)):elf.offset(CAVE, len(code)) + len(code)] = code
    struct.pack_into('>f', output, elf.offset(CONSTANT, 4), factor)
    for address in CALLS:
        struct.pack_into('>I', output, elf.offset(address, 4), branch(address, CAVE, True))
    return bytes(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path, help='Original EU 01.01 ELF or Shadow.self')
    parser.add_argument('output', type=Path, help='New .elf or .self file')
    parser.add_argument('--factor', type=float, default=9 / 14, help='X correction for 16:9. Default 9/14 matches square atlas pixels. 0.75 matches 4:3 output.')
    parser.add_argument('--loader', type=Path, help='Update EBOOT.BIN if not beside the SELF')
    parser.add_argument('--keep-elf', type=Path, help='Also save the patched ELF')
    args = parser.parse_args()
    if not math.isfinite(args.factor) or not 0 < args.factor <= 1:
        parser.error('--factor must be greater than zero and at most one')
    if args.output.suffix.lower() not in ('.elf', '.self'):
        parser.error('output must end in .elf or .self')
    destinations = [args.output] + ([args.keep_elf] if args.keep_elf else [])
    if len({p.resolve() for p in destinations}) != len(destinations):
        parser.error('output paths must differ')
    for path in destinations:
        if path.exists():
            parser.error(f'output already exists: {path}')
    try:
        original, container = source_elf(args.source, loader=args.loader)
        edited = patch(Elf(original), args.factor)
        if args.output.suffix.lower() == '.self':
            if container is None:
                raise ValueError('SELF output requires the original SELF as source')
            result = container.rebuild(edited, Compressor(), sign_revision=0x0A)
            if Self(result, container.klicensee).elf() != edited:
                raise ValueError('Rebuilt SELF does not contain the patched ELF')
        else:
            result = edited
        write_new(args.output, result)
        if args.keep_elf:
            write_new(args.keep_elf, edited)
        print(f'Created {args.output}. Horizontal factor: {args.factor:.9g}')
        print('Experimental v1: SpriteMenu calls only. Global GS projection and full-width quads remain unchanged. Game behavior has not been verified.')
    except (OSError, ValueError) as error:
        parser.exit(1, f'Error: {error}\n')


if __name__ == '__main__':
    main()
