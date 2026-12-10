"""Apply experimental 16:9 horizontal correction to SOTC EU PS3 01.01 GS 2D projection."""
import argparse
import math
from pathlib import Path
import struct
from sotc_self import Compressor, Elf, Self, source_elf, write_new

TOC = 0x735CA8
LOAD = 0x1FC2C4
CONSTANT = 0x739C54
SIGNATURE = bytes.fromhex('7fe007b4c122f2a87c6907b4c0e2f2acf8010080')


def patch(elf, factor):
    if elf.read(LOAD - 12, len(SIGNATURE)) != SIGNATURE:
        raise ValueError('Expected the original EU 01.01 2D projection instructions')
    if elf.read(0x1FC41C, 16) != bytes.fromhex('c1a10074c19e0068ece76824ed4e51fa'):
        raise ValueError('Unexpected horizontal projection calculation')
    if elf.read(CONSTANT, 4) != bytes(4):
        raise ValueError('Projection constant padding is already in use')
    # Four bytes between the initialized TLS word and the TLS zero-fill section.
    output = bytearray(elf.data)
    displacement = CONSTANT - TOC
    instruction = (48 << 26) | (7 << 21) | (2 << 16) | (displacement & 0xFFFF)
    struct.pack_into('>I', output, elf.offset(LOAD, 4), instruction)
    struct.pack_into('>f', output, elf.offset(CONSTANT, 4), 2 * factor)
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
        print('Experimental patch for 16:9. Game behavior has not been verified.')
    except (OSError, ValueError) as error:
        parser.exit(1, f'Error: {error}\n')


if __name__ == '__main__':
    main()
