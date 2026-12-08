"""Extract, patch and rebuild SOTC PS3 SELF, ELF and native tables.

Retail APP and NPDRM keysets follow RPCS3 Crypto/key_vault.cpp.
SELF structures follow RPCS3 Crypto/unself.cpp and naehrwert/scetool.
"""
from __future__ import annotations

import argparse
import ctypes
from dataclasses import dataclass
import fnmatch
import hashlib
import hmac
from pathlib import Path, PurePosixPath
import re
import shutil
import struct
import sys
import zlib



@dataclass
class Segment:
    address: int
    offset: int
    file_size: int
    memory_size: int
    flags: int


class Elf:
    def __init__(self, path):
        self.path = None if isinstance(path, (bytes, bytearray)) else Path(path)
        self.data = bytes(path) if self.path is None else self.path.read_bytes()
        if self.data[:6] != b'\x7fELF\x02\x02' or len(self.data) < 64:
            raise ValueError('Expected a decrypted ELF64 big-endian file')
        if struct.unpack_from('>H', self.data, 18)[0] != 21:
            raise ValueError('Expected PowerPC64')
        phoff = struct.unpack_from('>Q', self.data, 32)[0]
        stride, count = struct.unpack_from('>HH', self.data, 54)
        if stride < 56 or phoff + count * stride > len(self.data):
            raise ValueError('Invalid ELF program headers')
        self.segments = []
        for i in range(count):
            kind, flags, offset, address, _, size, memory, _ = struct.unpack_from('>II6Q', self.data, phoff + i * stride)
            if kind == 1:
                if size > memory or offset + size > len(self.data):
                    raise ValueError('Invalid ELF load segment')
                self.segments.append(Segment(address, offset, size, memory, flags))

    def locate(self, address, size):
        if size < 0:
            raise ValueError('Negative data size')
        for segment in self.segments:
            if segment.address <= address and address + size <= segment.address + segment.memory_size:
                relative = address - segment.address
                offset = segment.offset + relative if relative + size <= segment.file_size else None
                return segment, relative, offset
        raise ValueError(f'Unmapped ELF address 0x{address:X}, size 0x{size:X}')

    def offset(self, address, size):
        _, _, offset = self.locate(address, size)
        if offset is None:
            raise ValueError(f'Address 0x{address:X} is zero-filled memory')
        return offset

    def read(self, address, size):
        if not size:
            return b''
        segment, relative, _ = self.locate(address, size)
        stored = max(0, min(size, segment.file_size - relative))
        at = segment.offset + relative
        return self.data[at:at + stored] + bytes(size - stored)

    def string(self, address):
        try:
            segment, relative, at = self.locate(address, 1)
        except ValueError:
            return None
        if at is None:
            return None
        limit = min(at + 512, segment.offset + segment.file_size)
        end = self.data.find(b'\0', at, limit)
        if end < 0:
            return None
        try:
            return self.data[at:end].decode('ascii')
        except UnicodeDecodeError:
            return None

    def function(self, address):
        if not address:
            return True
        try:
            code, toc = struct.unpack('>2I', self.read(address, 8))
            segment, _, _ = self.locate(code, 4)
            self.locate(toc, 1)
            return bool(segment.flags & 1)
        except ValueError:
            return False

    def definitions(self):
        result = []
        seen = set()
        for segment in self.segments:
            if not segment.flags & 2:
                continue
            for at in range(segment.offset, segment.offset + segment.file_size - 47, 4):
                head = struct.unpack_from('>12I', self.data, at)
                stride, count, array = head[3], head[10], head[11]
                if not 0 < stride <= 65536 or not 0 < count <= 50000:
                    continue
                name = self.string(head[0])
                if name is None or re.fullmatch(r'[a-z][a-z0-9_]{2,60}', name) is None:
                    continue
                if not self.function(head[1]) or not self.function(head[2]):
                    continue
                address = segment.address + at - segment.offset
                try:
                    pointers = struct.unpack(f'>{count}I', self.read(array, count * 4))
                    tables = []
                    for pointer in pointers:
                        header = self.read(pointer, 40)
                        values = struct.unpack('>10I', header)
                        table_name = self.string(values[0])
                        if values[2] != address or not table_name:
                            raise ValueError('Registry type or name mismatch')
                        size = values[3] * stride
                        if size:
                            self.locate(values[4], size)
                        tables.append(dict(name=table_name, header_address=pointer, header=header, count=values[3], address=values[4]))
                except (ValueError, struct.error):
                    continue
                if address not in seen:
                    seen.add(address)
                    result.append(dict(name=name, address=address, stride=stride, tables=tables))
        if not result:
            raise ValueError('No native definition registries found')
        return result


def safe_name(name):
    result = ''.join(f'%{ord(c):02X}' if c in '<>:"/\\|?*%' or ord(c) < 32 else c for c in name)
    while result.endswith((' ', '.')):
        result = result[:-1] + f'%{ord(result[-1]):02X}'
    if result.split('.')[0].upper() in {'CON', 'PRN', 'AUX', 'NUL'} | {f'{p}{i}' for p in ('COM', 'LPT') for i in range(1, 10)}:
        result = '%' + f'{ord(result[0]):02X}' + result[1:]
    return result


def entries(elf):
    used = set()
    for definition in elf.definitions():
        for table in definition['tables']:
            size = definition['stride'] * table['count']
            payload = elf.read(table['address'], size)
            offset = None
            if size:
                try:
                    offset = elf.offset(table['address'], size)
                except ValueError:
                    pass
            filename = f"{definition['name']}/{safe_name(table['name'])}.bin"
            if filename.casefold() in used:
                filename = f"{definition['name']}/_variants/{table['header_address']:08X}/{safe_name(table['name'])}.bin"
            if filename.casefold() in used:
                raise ValueError('Duplicate table address')
            used.add(filename.casefold())
            row = {}
            row['type'] = definition['name']
            row['name'] = table['name']
            row['hash'] = f"0x{struct.unpack_from('>I', table['header'], 4)[0]:08X}"
            row['record_count'] = str(table['count'])
            row['record_size'] = str(definition['stride'])
            row['descriptor_address'] = f"0x{definition['address']:X}"
            row['header_address'] = f"0x{table['header_address']:X}"
            row['header_file_offset'] = f"0x{elf.offset(table['header_address'], 40):X}"
            row['records_address'] = f"0x{table['address']:X}"
            row['records_file_offset'] = '' if offset is None else f'0x{offset:X}'
            row['storage'] = 'empty' if not size else 'file' if offset is not None else 'zero_fill'
            row['file'] = filename
            row['sha256'] = hashlib.sha256(payload).hexdigest()
            row['header_hex'] = table['header'].hex()
            yield row, payload


def member(folder, name):
    parts = PurePosixPath(name).parts
    if not parts or PurePosixPath(name).is_absolute() or any(p in ('.', '..') or ':' in p or '\\' in p for p in parts):
        raise ValueError(f'Unsafe table path: {name}')
    return folder.joinpath(*parts)


def translation_rows(elf, rows):
    kinds = {'spritemenu_parts', 'spritemenu_layer', 'spritemenu_anim', 'sprite_caption_table', 'tex_context'}
    allowed = kinds | {'texlist_def'}
    headers = {int(row['header_address'], 16): (row, payload) for row, payload in rows}
    selected = {row['file'] for row, _ in rows if row['type'] in kinds}
    active = [(row, payload) for row, payload in rows if row['file'] in selected]
    while active:
        following = []
        for row, payload in active:
            for offset in range(0, len(payload) - 3, 4):
                pointer = struct.unpack_from('>I', payload, offset)[0]
                target = headers.get(pointer)
                if target is None:
                    try:
                        reference, reference_hash, _ = struct.unpack('>3I', elf.read(pointer, 12))
                    except (ValueError, struct.error):
                        continue
                    target = headers.get(reference)
                    if target and int(target[0]['hash'], 16) != reference_hash:
                        target = None
                if target and target[0]['type'] in allowed and target[0]['file'] not in selected:
                    selected.add(target[0]['file'])
                    following.append(target)
        active = following
    return [(row, payload) for row, payload in rows if row['file'] in selected]


def export_tables(elf, output, types=None, names=None, translation=False):
    rows = list(entries(elf))
    if translation:
        rows = translation_rows(elf, rows)
    if types:
        rows = [(row, payload) for row, payload in rows if row['type'] in types]
    if names:
        rows = [(row, payload) for row, payload in rows if any(fnmatch.fnmatchcase(row['name'], pattern) for pattern in names)]
    if not rows:
        raise ValueError('No matching tables')
    for row, payload in rows:
        path = member(output, row['file'])
        if path.exists() and (not path.is_file() or path.read_bytes() != payload):
            raise FileExistsError(f'Table already exists with different bytes: {path}')
    for row, payload in rows:
        path = member(output, row['file'])
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open('xb') as stream:
                stream.write(payload)
    print(f'Exported {len(rows)} tables in {len(set(row["type"] for row, _ in rows))} types to {output}')


def patch_tables(folder, elf):
    expected = {row['file']: (row, payload) for row, payload in entries(elf)}
    result = bytearray(elf.data)
    edits = []
    changed = 0
    files = sorted(folder.rglob('*.bin'))
    if not files:
        raise ValueError('No .bin tables found')
    for path in files:
        name = path.relative_to(folder).as_posix()
        if name not in expected:
            raise ValueError(f'Table not found in source ELF: {name}')
        row, original = expected[name]
        data = path.read_bytes()
        if len(data) != len(original):
            raise ValueError(f'Table size changed: {name}')
        if data == original:
            continue
        if row['storage'] != 'file':
            raise ValueError(f'Cannot patch zero-filled memory: {name}')
        offset = int(row['records_file_offset'], 16)
        end = offset + len(data)
        for previous_offset, previous_end, previous_data, previous_name in edits:
            low, high = max(offset, previous_offset), min(end, previous_end)
            if low < high and data[low - offset:high - offset] != previous_data[low - previous_offset:high - previous_offset]:
                raise ValueError(f'Conflicting edits in shared records: {previous_name} and {name}')
        edits.append((offset, end, data, name))
        result[offset:end] = data
        changed += 1
    return bytes(result), changed


APP_KEY = bytes.fromhex('29805302E7C92F204009161CA93F776A072141A8C46A108E571C46D473A176A3')
APP_IV = bytes.fromhex('5D1FAB844107676ABCDFC25EAEBCB633')
PRIVATE = int('10818ED8A666051C6198662C3D6DDE2CA4901DDC', 16)
PUBLIC = (int('09301B6436C85B53CB1585300A3F1AF9FB14DB7C', 16), int('30088C4642AD66D5C148B8995BB1A698A8C71827', 16))
P = int('8D17B8D67622BB7A1252FA547FC4A5D52C12F629', 16)
A = P - 3
B = int('2F9FF47EF805B85C1D5DC8EF705DE3D6FA57E243', 16)
N = int('8D17B8D67622BB7A1252DE473A3837ABE3B74D09', 16)
G = (int('4837684935BA501AA9380F2944222F732BBEE2A4', 16), int('69FD69893D0814FB5B44381CD38AACC383BA9AB8', 16))


@dataclass(frozen=True)
class Curve:
    p: int
    a: int
    b: int
    order: int
    generator: tuple
    public: tuple
    private: int | None


@dataclass(frozen=True)
class SelfKey:
    key: bytes
    iv: bytes
    curve: Curve


APP_CURVE = Curve(P, A, B, N, G, PUBLIC, PRIVATE)
_KEYSETS = {}
_KEYSETS[4, 0x00] = SelfKey(bytes.fromhex('95F50019E7A68E341FA72EFDF4D60ED376E25CF46BB48DFDD1F080259DC93F04'), bytes.fromhex('4A0955D946DB70D691A640BB7FAECC4C'), Curve(0x8109e620d20643d536b81c56efb7223d5eb831f9, 0x8109e620d20643d536b81c56efb7223d5eb831f6, 0x1ca8353f8e6050f000cb93b227de5c5b04e1a5d0, 0x8109e620d20643d536b7102d637f38e6b62ce959, (0x74b84679a65723659e2a22323143f99708a8e45, 0x43449b234303f70ea9758e40921f44f53d7b7052), (0x6f8df8ebd0a1d1db08b30dd3a951e3f1f27e3403, 0xb42c729c55555232d61b834b8bdffb07e54b343), 617960339121369449308457939214247047291101702900))
_KEYSETS[4, 0x01] = SelfKey(bytes.fromhex('79481839C406A632BDB4AC093D73D99AE1587F24CE7E69192C1CD0010274A8AB'), bytes.fromhex('6F0F25E1C8C4B7AE70DF968B04521DDA'), Curve(0xb0e7caffc8deee8a55a376db4843ddab2a1f7ae5, 0xb0e7caffc8deee8a55a376db4843ddab2a1f7ae2, 0xb03bbcc821a5ce9ec2dc1908044c4a4217339ef1, 0xb0e7caffc8deee8a55a3050d809adfe38fa01dab, (0xaa916d7129bd306a61fb5fd1cdb096d60c14f3b6, 0x44b66d45d77cc1b48a17871b894cc0ccecd3bb0a), (0x94d1b7378baff5dfed269240a7a364ed68446741, 0x622e50bc6079b6e606a2f8e0a4c56e5cff836526), 353422332348071813048109575742992115588064952588))
_KEYSETS[4, 0x02] = SelfKey(bytes.fromhex('4F89BE98DDD43CAD343F5BA6B1A133B0A971566F770484AAC20B5DD1DC9FA06A'), bytes.fromhex('90C127A9B43BA9D8E89FE6529E25206F'), Curve(0x9706881cc50805ad724a8994687d5055115a2c19, 0x9706881cc50805ad724a8994687d5055115a2c16, 0x4cf451dd39fa97e45893ae355756ed3e0157c924, 0x9706881cc50805ad724a908256c02ef921ec63eb, (0x1a793bf71211d3ad00fb50046e2f28ddc266e450, 0x91a7e167f5ec21333f7f19a3fc6c6d0e45a5d461), (0x8ca6905f46148d7d8d84d2afceae61b41e6750fc, 0x22ea435dfa61fce6f4f860ee4f54d9196ca5290e), None))
_KEYSETS[4, 0x03] = SelfKey(bytes.fromhex('C1E6A351FCED6A0636BFCB6801A0942DB7C28BDFC5E0A053A3F52F52FCE9754E'), bytes.fromhex('E0908163F457576440466ACAA443AE7C'), Curve(0xc09ed4e52751a4eb5a4e4c061a288ee067418bdb, 0xc09ed4e52751a4eb5a4e4c061a288ee067418bd8, 0xa2e69a792d9d28609abfe6f0b0a41d3806e3f59e, 0xc09ed4e52751a4eb5a4e40ac9005cdb0f7a7a46b, (0x3eb4c4be3523397dac1f4e90e0948f412ef650b4, 0x20292096b1a5f504e8a1db14de8908ec1940a25d), (0x50022d5d37c97905f898e78e7aa14a0b5caad5ce, 0x8190ae5629a10d6f0cf4173597b37a95a7545c92), None))
_KEYSETS[4, 0x04] = SelfKey(bytes.fromhex('838F5860CF97CDAD75B399CA44F4C214CDF951AC795298D71DF3C3B7E93AAEDA'), bytes.fromhex('7FDBB2E924D182BB0D69844ADC4ECA5B'), Curve(0xd58b82bbdf15b91220bd2f0cc5019341a4c7cf73, 0xd58b82bbdf15b91220bd2f0cc5019341a4c7cf70, 0x51571736ec9d4f5aa4d501f9a735d3afa9700332, 0xd58b82bbdf15b91220bc54d674523436a4eba627, (0xc193dee685cc39af9c86bd83d13ad0000edb27af, 0x2c9496d274f00662ab55bc96a1f9751132a1bc9b), (0x1f140e8ef887dab52f079a06e6915a6460b75cd2, 0x56834a43fa7af90c23067af412edafe2c1778d69), 667442051272826669122502241841218272381458450528))
_KEYSETS[4, 0x05] = SelfKey(bytes.fromhex('C109AB56593DE5BE8BA190578E7D8109346E86A11088B42C727E2B793FD64BDC'), bytes.fromhex('15D3F191295C94B09B71EBDE088A187A'), Curve(0xba8fa27d561bb243beff76afbe68bac07944ac79, 0xba8fa27d561bb243beff76afbe68bac07944ac76, 0x4c3e0a49fc22f710f5c7e709278cc7a48099d428, 0xba8fa27d561bb243bf005e325ac071e316340885, (0x24bebc208bd09262bb3f90b95067463c14a6a0e4, 0x49072220c6dbe15e8cfa9f0bfc3f59e3c1b00d97), (0xb6bb0a84c649a90d97eba55b555366f52381bb38, 0xa84c8bb71da5a5a0949043c6db249029a43156f7), None))
_KEYSETS[4, 0x06] = SelfKey(bytes.fromhex('6DFD7AFB470D2B2C955AB22264B1FF3C67F180983B26C01615DE9F2ECCBE7F41'), bytes.fromhex('24BD1C19D2A8286B8ACE39E4A37801C2'), Curve(0xecd18e051a652b7459123ccd1ff2b53bda0f34f5, 0xecd18e051a652b7459123ccd1ff2b53bda0f34f2, 0x2bb68346cffcd36c1fdb80acd686d307f1f46fa0, 0xecd18e051a652b74591092464d64784bdb6492b1, (0x7ba10ffb4cb5ad90dba8c8ae982781302750a0bd, 0xd6b473b9c13f376abec125ba445a8e936579e5ba), (0x71f46ac33ff89df589a100a7fb64ceac244c9a0c, 0xbbc1fdce80fb4bf8a0d2e66293309cb8ee8cfa95), None))
_KEYSETS[4, 0x07] = SelfKey(bytes.fromhex('945B99C0E69CAF0558C588B95FF41B232660ECB017741F3218C12F9DFDEEDE55'), bytes.fromhex('1D5EFBE7C5D34AD60F9FBC46A5977FCE'), Curve(0xba8fa27d561bb243beff76afbe68bac07944ac79, 0xba8fa27d561bb243beff76afbe68bac07944ac76, 0x4c3e0a49fc22f710f5c7e709278cc7a48099d428, 0xba8fa27d561bb243bf005e325ac071e316340885, (0x24bebc208bd09262bb3f90b95067463c14a6a0e4, 0x49072220c6dbe15e8cfa9f0bfc3f59e3c1b00d97), (0xab284ca549b2de9aa5c903b75652f78d192f8f4a, 0x8f3cd99209415c0a84c5c9fd6bf3095c1c18ffcd), 256739317492529612653460362929138619199682495038))
_KEYSETS[4, 0x08] = SelfKey(bytes.fromhex('2C9E8969EC44DFB6A8771DC7F7FDFBCCAF329EC3EC070900CABB23742A9A6E13'), bytes.fromhex('5A4CEFD5A9C3C093D0B9352376D19405'), Curve(0xe156487e8a624f41bbf3106139d369b584e9226b, 0xe156487e8a624f41bbf3106139d369b584e92268, 0x6796135c311a4cbdeab32ecb42e51f9e53c104d2, 0xe156487e8a624f41bbf387c9edeef76e9d4247c5, (0xdcb35abd2168af4ce363d0948ca949e254b3bb92, 0xadfba468866168aaa6b4e194672b1561b3c256a6), (0x6e82f6b54a0e9debe4a8b3043ee3b24cd9bbb62b, 0x4416b0482582e419a2552e29ab4bea0a4d7fa2d5), None))
_KEYSETS[4, 0x09] = SelfKey(bytes.fromhex('F69E4A2934F114D89F386CE766388366CDD210F1D8913E3B973257F1201D632B'), bytes.fromhex('F4D535069301EE888CC2A852DB654461'), Curve(0xcca47bd5f91a08890e1d5cc8deb96c7d0727cf91, 0xcca47bd5f91a08890e1d5cc8deb96c7d0727cf8e, 0x40b3314e2a5216d9423badf5e701aa934918440f, 0xcca47bd5f91a08890e1d4845e223261c31b9955d, (0x7667a0392992f239ef6df39c99d241dafa088363, 0x9937ff1b40bfc08b3cf3f7de6b048f6668f04f60), (0x1d7b974d10e61c2ed087a0981535904677ec07e9, 0x6260f89565ff7ebda4ee035c2aa9bcbdd5893f99), None))
_KEYSETS[4, 0x0A] = SelfKey(bytes.fromhex('29805302E7C92F204009161CA93F776A072141A8C46A108E571C46D473A176A3'), bytes.fromhex('5D1FAB844107676ABCDFC25EAEBCB633'), Curve(0x8d17b8d67622bb7a1252fa547fc4a5d52c12f629, 0x8d17b8d67622bb7a1252fa547fc4a5d52c12f626, 0x2f9ff47ef805b85c1d5dc8ef705de3d6fa57e243, 0x8d17b8d67622bb7a1252de473a3837abe3b74d09, (0x4837684935ba501aa9380f2944222f732bbee2a4, 0x69fd69893d0814fb5b44381cd38aacc383ba9ab8), (0x9301b6436c85b53cb1585300a3f1af9fb14db7c, 0x30088c4642ad66d5c148b8995bb1a698a8c71827), 94233092130567012891227779537195872790315539932))
_KEYSETS[4, 0x0B] = SelfKey(bytes.fromhex('A4C97402CC8A71BC7748661FE9CE7DF44DCE95D0D58938A59F47B9E9DBA7BFC3'), bytes.fromhex('E4792F2B9DB30CB8D1596077A13FB3B5'), Curve(0x867bd3063b200d3eed5d9beabf37dc3ba69ce863, 0x867bd3063b200d3eed5d9beabf37dc3ba69ce860, 0x5966591da1a5d2f205783565d800daeeb38356b8, 0x867bd3063b200d3eed5c8686c84880af936c821f, (0x81a6d9b0ea9c65b179e1f5818aa73568f1467fac, 0x4da771734131eb7c7d66565227399291b6b071f2), (0x2733c889d289550fe00eaa5a47a34cef0c1af187, 0x610eb07ba35d2c09bb73c80b244eb4147700d1bf), None))
_KEYSETS[4, 0x0C] = SelfKey(bytes.fromhex('9814EFFF67B7074D1B263BF85BDC8576CE9DEC914123971B169472A1BC2387FA'), bytes.fromhex('D43B1FA8BE15714B3078C23908BB2BCA'), Curve(0xd421bd6996d71e0ac7ce54f6b87991d72d9ea3f7, 0xd421bd6996d71e0ac7ce54f6b87991d72d9ea3f4, 0x752b6ed8c2b272a6744329fb1f51eb44661a6baa, 0xd421bd6996d71e0ac7ce2c2a52c17a645cb50625, (0x641f4bd3f51d4b05127098abc810b6ddd9fa23f9, 0xc01c15aeaee9710d5c4ee63ee35032afc2d9d997), (0x7d1986c6bee6ce1e0c5893bd2df203881f40d505, 0x6761cc3f1f2e9d9a378617a2de40ba5f09844ceb), None))
_KEYSETS[4, 0x0D] = SelfKey(bytes.fromhex('03B4C421E0C0DE708C0F0B71C24E3EE04306AE7383D8C5621394CCB99FF7A194'), bytes.fromhex('5ADB9EAFE897B54CB1060D6885BE22CF'), Curve(0xc74451275505d6141be06e05760399cb774ec2ab, 0xc74451275505d6141be06e05760399cb774ec2a8, 0x66190796a594ad12a40a6eebac4b8718075705f0, 0xc74451275505d6141bdf8af8b0a52eade4351ec7, (0x21e3daaa4bf231be597fbc98139c38584b8a3ca2, 0x84d9d3a18b4dc12e75e70d4834e491c2f170b6da), (0x71502adb5783583ab88b2d5f23f419af01c8b1e7, 0x2fca1e694ad49fe3266f1f9c61efc6f29b351142), None))
_KEYSETS[4, 0x0E] = SelfKey(bytes.fromhex('39A870173C226EB8A3EEE9CA6FB675E82039B2D0CCB22653BFCE4DB013BAEA03'), bytes.fromhex('90266C98CBAA06C1BF145FF760EA1B45'), Curve(0x9be59bc21226f8a144313b235e89a9c89a69cabb, 0x9be59bc21226f8a144313b235e89a9c89a69cab8, 0x2e6275e95f8c90f789c9cf1a9d35afed35647c83, 0x9be59bc21226f8a144304638d96be3234965be65, (0x46853050e0342e747cda37bc437d53a90290a8ab, 0x3996e93f7a0ee6232f18eabf34cf5805d94fdb6c), (0x84de5692809848e5acbe25be548f6981e3db1473, 0x5a5dde1a0fd1f475866532b862b1ab6a004b7255), None))
_KEYSETS[4, 0x0F] = SelfKey(bytes.fromhex('FD52DFA7C6EEF5679628D12E267AA863B9365E6DB95470949CFD235B3FCA0F3B'), bytes.fromhex('64F50296CF8CF49CD7C643572887DA0B'), Curve(0xefad72283a73747fcf13bf5fb2c3833e6f5e3a01, 0xefad72283a73747fcf13bf5fb2c3833e6f5e39fe, 0x2b0eb1fdb5e268b2747fb460baea533bf1ed9aff, 0xefad72283a73747fcf13c7a7bed9a631c292f93d, (0x632a948b39f454950b094d13ec62d4b0f74123a0, 0x2137f6d3dd51485f86975b9dd7a12601043a884c), (0x696d6ccbd7cf585ef5e00d547503c185d742158, 0x1bad196e081723cd0a97fa40b2c0cd2492b0b5a1), None))
_KEYSETS[4, 0x10] = SelfKey(bytes.fromhex('A5E51AD8F32FFBDE808972ACEE46397F2D3FE6BC823C8218EF875EE3A9B0584F'), bytes.fromhex('7A203D5112F799979DF0E1B8B5B52AA4'), Curve(0x8d17b8d67622bb7a1252fa547fc4a5d52c12f629, 0x8d17b8d67622bb7a1252fa547fc4a5d52c12f626, 0x2f9ff47ef805b85c1d5dc8ef705de3d6fa57e243, 0x8d17b8d67622bb7a1252de473a3837abe3b74d09, (0x4837684935ba501aa9380f2944222f732bbee2a4, 0x69fd69893d0814fb5b44381cd38aacc383ba9ab8), (0x50597b7f680dd89f6594d9bdc0cbee03666ab536, 0x47d0487f7f452fe2dd02694631ea755548c9e934), None))
_KEYSETS[4, 0x11] = SelfKey(bytes.fromhex('0F8EAB8884A51D092D7250597388E3B8B75444AC138B9D36E5C7C5B8C3DF18FD'), bytes.fromhex('97AF39C383E7EF1C98FA447C597EA8FE'), Curve(0x867bd3063b200d3eed5d9beabf37dc3ba69ce863, 0x867bd3063b200d3eed5d9beabf37dc3ba69ce860, 0x5966591da1a5d2f205783565d800daeeb38356b8, 0x867bd3063b200d3eed5c8686c84880af936c821f, (0x81a6d9b0ea9c65b179e1f5818aa73568f1467fac, 0x4da771734131eb7c7d66565227399291b6b071f2), (0x2fda7a56aaea65921c0284ff1942c6de13737009, 0x3d106034b59191951a5201b422d462f8726f852d), None))
_KEYSETS[4, 0x13] = SelfKey(bytes.fromhex('DBF62D76FC81C8AC92372A9D631DDC9219F152C59C4B20BFF8F96B64AB065E94'), bytes.fromhex('CB5DD4BE8CF115FFB25801BC6086E729'), Curve(0xc74451275505d6141be06e05760399cb774ec2ab, 0xc74451275505d6141be06e05760399cb774ec2a8, 0x66190796a594ad12a40a6eebac4b8718075705f0, 0xc74451275505d6141bdf8af8b0a52eade4351ec7, (0x21e3daaa4bf231be597fbc98139c38584b8a3ca2, 0x84d9d3a18b4dc12e75e70d4834e491c2f170b6da), (0xb26fe6d3e3a1e766fae79a8e6a7f48998e7fc1e4, 0xb0ad8745ff54c018c2a6cc7a0dd7525fafea4917), None))
_KEYSETS[4, 0x14] = SelfKey(bytes.fromhex('491B0D72BB21ED115950379F4564CE784A4BFAABB00E8CB71294B192B7B9F88E'), bytes.fromhex('F98843588FED8B0E62D7DDCB6F0CECF4'), Curve(0x9be59bc21226f8a144313b235e89a9c89a69cabb, 0x9be59bc21226f8a144313b235e89a9c89a69cab8, 0x2e6275e95f8c90f789c9cf1a9d35afed35647c83, 0x9be59bc21226f8a144304638d96be3234965be65, (0x46853050e0342e747cda37bc437d53a90290a8ab, 0x3996e93f7a0ee6232f18eabf34cf5805d94fdb6c), (0x4275e8838ef95bd013b223c3df674540932f21b, 0x534c7ed2944b9104d938feb03b824ddb866ab26e), None))
_KEYSETS[4, 0x16] = SelfKey(bytes.fromhex('A106692224F1E91E1C4EBAD4A25FBFF66B4B13E88D878E8CD072F23CD1C5BF7C'), bytes.fromhex('62773C70BD749269C0AFD1F12E73909E'), Curve(0xd5b06dddaeda15764eca6483cf3af2aea095f19f, 0xd5b06dddaeda15764eca6483cf3af2aea095f19c, 0x9e3e7eab2b9d277a8ede2f0cf2030f3f979e3d62, 0xd5b06dddaeda15764ec995a663ee8c6a01efd9fd, (0xc33b03b89f557c528282a4e3b21aa8c782af5a92, 0x89084bb49898a90bfc8487353f2a1bb54a315b40), (0x566635d3e1dcec47243aad1628ae6b2ceb33463f, 0xc155e4635846ce33899c5e353ddfa47fef5694af), None))
_KEYSETS[4, 0x17] = SelfKey(bytes.fromhex('4E104DCE09BA878C75DA98D0B1636F0E5F058328D81419E2A3D22AB0256FDF46'), bytes.fromhex('954A86C4629E116532304A740862EF85'), Curve(0xecd55016343e58edabdf270aad568d261a2c042b, 0xecd55016343e58edabdf270aad568d261a2c0428, 0x40d7bd50707da6654c7eec31363c13a37e6559a8, 0xecd55016343e58edabdf0f9dd223d35bfa83e4d7, (0x470ff31db83114bcde94d8b8229895137ef34dde, 0x74f4755ffa1dddbe29383af5424618357737a17f), (0x3b7b04c71cae2b1199d57453c038bb1b541a05ad, 0x1b94167b0ab47a9b24caecb9000cb21407009666), None))
_KEYSETS[4, 0x18] = SelfKey(bytes.fromhex('1F876AB252DDBCB70E74DC4A20CD8ED51E330E62490E652F862877E8D8D0F997'), bytes.fromhex('BF8D6B1887FA88E6D85C2EDB2FBEC147'), Curve(0xb0e7caffc8deee8a55a376db4843ddab2a1f7ae5, 0xb0e7caffc8deee8a55a376db4843ddab2a1f7ae2, 0xb03bbcc821a5ce9ec2dc1908044c4a4217339ef1, 0xb0e7caffc8deee8a55a3050d809adfe38fa01dab, (0xaa916d7129bd306a61fb5fd1cdb096d60c14f3b6, 0x44b66d45d77cc1b48a17871b894cc0ccecd3bb0a), (0x64a04126d77bf6b4d686f6e8f87dd150a5b014ba, 0x922d2b694fff4453e11239a6e0b58f1703c51494), None))
_KEYSETS[4, 0x19] = SelfKey(bytes.fromhex('3236B9937174DF1DC12EC2DD8A318A0EA4D3ECDEA5DFB4AC1B8278447000C297'), bytes.fromhex('6153DEE781B8ADDC6A439498B816DC46'), Curve(0xfd5afe9366878eacc68adba6d5926a2e48855cf7, 0xfd5afe9366878eacc68adba6d5926a2e48855cf4, 0xb544941e32c6ede6f0cbd805ae5a8807034d9f98, 0xfd5afe9366878eacc68ab4105a76b9006893007b, (0xb6c2d5938133e70a91363b0f5b3b3c9bb7ba6f8a, 0x807c344bd426ceb37ac168c6cd0dd2bca29cc431), (0x148dca961e2738baf84b2d1b6e2da2abd6a95f2c, 0x9571e54c6922f9ed9674f062b7f1be5bd6fa5268), None))
_KEYSETS[4, 0x1A] = SelfKey(bytes.fromhex('5EFD1E9961462794E3B9EF2A4D0C1F46F642AAE053B5025504130590E66F19C9'), bytes.fromhex('1AC8FA3B3C90F8FDE639515F91B58327'), Curve(0xdfd7e09d5092e7a5d24fd2fec423f7012430ae9d, 0xdfd7e09d5092e7a5d24fd2fec423f7012430ae9a, 0x1914dc5f39d6da3b1fa841fdc891674fa439bd4, 0xdfd7e09d5092e7a5d25167ecfcfde992ebf8ecad, (0x70ee7b94f7d52ed6b1a1d3201e2d85d3b82a9810, 0xb23823cd6dc3df20979373e5662f7083f6aa56f), (0xbe4b1b513536960618bfef12a713f6673881b02f, 0x9dc616191e823fc8337ccf99adaa6172019c0c23), None))
_KEYSETS[4, 0x1B] = SelfKey(bytes.fromhex('66637570D1DEC098467DB207BAEA786861964D0964D4DBAF89E76F46955D181B'), bytes.fromhex('9F7B5713A5ED59F6B35CD8F8A165D4B8'), Curve(0xc74451275505d6141be06e05760399cb774ec2ab, 0xc74451275505d6141be06e05760399cb774ec2a8, 0x66190796a594ad12a40a6eebac4b8718075705f0, 0xc74451275505d6141bdf8af8b0a52eade4351ec7, (0x21e3daaa4bf231be597fbc98139c38584b8a3ca2, 0x84d9d3a18b4dc12e75e70d4834e491c2f170b6da), (0x4ab6fb1f6f0c3d9219923c1ac683137ab05df667, 0x833cc6a5e8f590e4e28fe2eb180c7d5861117cfb), None))
_KEYSETS[4, 0x1C] = SelfKey(bytes.fromhex('CFF025375BA0079226BE01F4A31F346D79F62CFB643CA910E16CF60BD9092752'), bytes.fromhex('FD40664E2EBBA01BF359B0DCDF543DA4'), Curve(0xc485446902efb9ea648d05b843d02257aa63711d, 0xc485446902efb9ea648d05b843d02257aa63711a, 0x6b7ad460c6274f7f41a8e98dd9c86e0f99bcf0c5, 0xc485446902efb9ea648cfffeda22cad159b2407f, (0x7d9f9845ce4da3cc52703066651969d7f4fa8c10, 0x35992c44b9d8481f12cb75e3c6b893e4f92d21de), (0x36c1ace6dd5ccc0006fdf3424750fac515fc5cfa, 0x2c93ec53c6ec2bc421708d154e91f2e7ea54a893), None))
_KEYSETS[4, 0x1D] = SelfKey(bytes.fromhex('D202174EB65A62048F3674B59EF6FE72E1872962F3E1CD658DE8D7AF71DA1F3E'), bytes.fromhex('ACB9945914EBB7B9A31ECE320AE09F2D'), Curve(0x9ffba3dbdda0c0ec6c25cf6ecc990f1084071c15, 0x9ffba3dbdda0c0ec6c25cf6ecc990f1084071c12, 0x247bf14c05859ee9196888d8a2a336f7214fb190, 0x9ffba3dbdda0c0ec6c271bf8c2d0c58e3415fc95, (0x7adb558af62749c998ab84e75166e834a0a7d0e3, 0x4cfaa242ae0a22953075787533e4b229c395992d), (0x430322887503cf52928faaa410fd623c7321281c, 0x8825d95f5b47ef078efcfc44454c3ab4f00bb879), None))
_KEYSETS[8, 0x01] = SelfKey(bytes.fromhex('F9EDD0301F770FABBA8863D9897F0FEA6551B09431F61312654E28F43533EA6B'), bytes.fromhex('A551CCB4A42C37A734A2B4F9657D5540'), Curve(0xb0e7caffc8deee8a55a376db4843ddab2a1f7ae5, 0xb0e7caffc8deee8a55a376db4843ddab2a1f7ae2, 0xb03bbcc821a5ce9ec2dc1908044c4a4217339ef1, 0xb0e7caffc8deee8a55a3050d809adfe38fa01dab, (0xaa916d7129bd306a61fb5fd1cdb096d60c14f3b6, 0x44b66d45d77cc1b48a17871b894cc0ccecd3bb0a), (0xb05f9da5f9121ee4031467e74c505c29a8e29d10, 0x22379edff0500b9ae480b5dab4578a4c61c5d6bf), 23074690572739124038320666103840961814415411864))
_KEYSETS[8, 0x02] = SelfKey(bytes.fromhex('8E737230C80E66AD0162EDDD32F1F774EE5E4E187449F19079437A508FCF9C86'), bytes.fromhex('7AAECC60AD12AED90C348D8C11D2BED5'), Curve(0xad26d91a05347555f20bac8e7230de8a18282023, 0xad26d91a05347555f20bac8e7230de8a18282020, 0x9253a917b1dae90b250b3975cb812443867c182e, 0xad26d91a05347555f20c7f3cb6bc1c14112d5f61, (0x3cc7ae34eccb08bed1f69782c223d25cba6139de, 0x1008361aa2bc5250b608e67694ceb3a7db9391ff), (0x5bf09cb6fd78050c78de69cc316ff27c9f1ed66, 0xa45bfce0a1e5a6749b19bd546bbb4602cf373440), None))
_KEYSETS[8, 0x03] = SelfKey(bytes.fromhex('1B715B0C3E8DC4C1A5772EBA9C5D34F7CCFE5B82025D453F3167566497239664'), bytes.fromhex('E31E206FBB8AEA27FAB0D9A2FFB6B62F'), Curve(0xecd55016343e58edabdf270aad568d261a2c042b, 0xecd55016343e58edabdf270aad568d261a2c0428, 0x40d7bd50707da6654c7eec31363c13a37e6559a8, 0xecd55016343e58edabdf0f9dd223d35bfa83e4d7, (0x470ff31db83114bcde94d8b8229895137ef34dde, 0x74f4755ffa1dddbe29383af5424618357737a17f), (0x3f51e59fc74d6618d34431fa67987fa11abbfacc, 0x7111811473cd9988fe91c43fc74605e7b8cb732d), None))
_KEYSETS[8, 0x04] = SelfKey(bytes.fromhex('BB4DBF66B744A33934172D9F8379A7A5EA74CB0F559BB95D0E7AECE91702B706'), bytes.fromhex('ADF7B207A15AC601110E61DDFC210AF6'), Curve(0xe156487e8a624f41bbf3106139d369b584e9226b, 0xe156487e8a624f41bbf3106139d369b584e92268, 0x6796135c311a4cbdeab32ecb42e51f9e53c104d2, 0xe156487e8a624f41bbf387c9edeef76e9d4247c5, (0xdcb35abd2168af4ce363d0948ca949e254b3bb92, 0xadfba468866168aaa6b4e194672b1561b3c256a6), (0x9c327471baff1f877ae4fe29f4501af5ad6a2c45, 0x9f8622697f583efca2ca30abb5cd45d1131cab30), 1039628846928839834775362457600400171144372062294))
_KEYSETS[8, 0x06] = SelfKey(bytes.fromhex('8B4C52849765D2B5FA3D5628AFB17644D52B9FFEE235B4C0DB72A62867EAA020'), bytes.fromhex('05719DF1B1D0306C03910ADDCE4AF887'), Curve(0xaae4c8895d75faaf9a7eb37bd421987fa18412a9, 0xaae4c8895d75faaf9a7eb37bd421987fa18412a6, 0xade784d1eca8ffde4f126cd666d2eb73d90cdb4, 0xaae4c8895d75faaf9a8048e77467fb858363497b, (0x946d8838a144378d845e60e6f4bcdcbbcd0b1b00, 0x8fd453de59f30e95edd71ed523cf07f3e2044291), (0x2a5d6c6908ca98fc4740d834c6400e6d6ad74cf0, 0xa712cf1e7dae806e98605cc308f6a03658f2970e), None))
_KEYSETS[8, 0x07] = SelfKey(bytes.fromhex('3946DFAA141718C7BE339A0D6C26301C76B568AEBC5CD52652F2E2E0297437C3'), bytes.fromhex('E4897BE553AE025CDCBF2B15D1C9234E'), Curve(0xdfd7e09d5092e7a5d24fd2fec423f7012430ae9d, 0xdfd7e09d5092e7a5d24fd2fec423f7012430ae9a, 0x1914dc5f39d6da3b1fa841fdc891674fa439bd4, 0xdfd7e09d5092e7a5d25167ecfcfde992ebf8ecad, (0x70ee7b94f7d52ed6b1a1d3201e2d85d3b82a9810, 0xb23823cd6dc3df20979373e5662f7083f6aa56f), (0xa13afe8b63f897da2d3dc3987b39389dc10bad99, 0xdfb703838c4a0bc4e8bb44659c726cfd0ce60d0e), 907560275931128083635651653217291646011210090230))
_KEYSETS[8, 0x09] = SelfKey(bytes.fromhex('0786F4B0CA5937F515BDCE188F569B2EF3109A4DA0780A7AA07BD89C3350810A'), bytes.fromhex('04AD3C2F122A3B35E804850CAD142C6D'), Curve(0xc874fee6b785fd2c1e12ef0a7de0f751f8cc662d, 0xc874fee6b785fd2c1e12ef0a7de0f751f8cc662a, 0x98f3821b09960be69e8b52d0a0d4992ee5df6774, 0xc874fee6b785fd2c1e12ae588f4d92f9e32024fb, (0xabda24c65dd14a5f72710856aac85ee6ca0b6604, 0x71706d8beb63fac11d1a32d57d8ef2fc1c15b418), (0xa1fe61035dbbea5a94d120d03c000d3b2f084b9f, 0x4afa99a2d4a588df92b8f36327ce9e47889a45d0), None))
_KEYSETS[8, 0x0A] = SelfKey(bytes.fromhex('03C21AD78FBB6A3D425E9AAB1298F9FD70E29FD4E6E3A3C151205DA50C413DE4'), bytes.fromhex('0A99D4D4F8301A88052D714AD2FB565E'), Curve(0x9be59bc21226f8a144313b235e89a9c89a69cabb, 0x9be59bc21226f8a144313b235e89a9c89a69cab8, 0x2e6275e95f8c90f789c9cf1a9d35afed35647c83, 0x9be59bc21226f8a144304638d96be3234965be65, (0x46853050e0342e747cda37bc437d53a90290a8ab, 0x3996e93f7a0ee6232f18eabf34cf5805d94fdb6c), (0x3995c390c9f7fbbab124a1c14e70f9741a5e6bdf, 0x17a605d88239652c8ea7d5fc9f24b30546c1e44b), 883615646542140775390945344960469306892435865503))
_KEYSETS[8, 0x0C] = SelfKey(bytes.fromhex('357EBBEA265FAEC271182D571C6CD2F62CFA04D325588F213DB6B2E0ED166D92'), bytes.fromhex('D26E6DD2B74CD78E866E742E5571B84F'), Curve(0xefad72283a73747fcf13bf5fb2c3833e6f5e3a01, 0xefad72283a73747fcf13bf5fb2c3833e6f5e39fe, 0x2b0eb1fdb5e268b2747fb460baea533bf1ed9aff, 0xefad72283a73747fcf13c7a7bed9a631c292f93d, (0x632a948b39f454950b094d13ec62d4b0f74123a0, 0x2137f6d3dd51485f86975b9dd7a12601043a884c), (0xdcf5391618604ab42c8cff3dc304df45341eba, 0x4551293e9e2b68ffe2df527ffa3be8329e015e57), None))
_KEYSETS[8, 0x0D] = SelfKey(bytes.fromhex('337A51416105B56E40D7CAF1B954CDAF4E7645F28379904F35F27E81CA7B6957'), bytes.fromhex('8405C88E042280DBD794EC7E22B74002'), Curve(0xadba7924cf8bade48d83ef5d112c9a2137543955, 0xadba7924cf8bade48d83ef5d112c9a2137543952, 0x93d2a9b7f229675ea32a4482cba0759aefb0ca79, 0xadba7924cf8bade48d8439419bef55b6a22e00f1, (0x3b0f2ca56c165b92a35d23fb46b2e2c49e3e465e, 0x2d62aedc4aafb4c5c71d1b44cfd8d9877493d4ba), (0x9bff1cc7118d2393de50d5cf44909860683411a5, 0x32767bfdac78622db9e5456753fe422cbafa1da1), None))
_KEYSETS[8, 0x0F] = SelfKey(bytes.fromhex('135C098CBE6A3E037EBE9F2BB9B30218DDE8D68217346F9AD33203352FBB3291'), bytes.fromhex('4070C898C2EAAD1634A288AA547A35A8'), Curve(0xdd7d0dba625f6d2549150f59b421740bb697192b, 0xdd7d0dba625f6d2549150f59b421740bb6971928, 0xd0f8b9ffa4ca4ef44f389e37065f2e060f86a1d9, 0xdd7d0dba625f6d25491664fef2177518f9dc4a27, (0x85fdd24805af9bfa9445f97f4fc27c12cae0c5e0, 0x609014400b84aac354d7595a81a9575ef52c588c), (0xbbd7cccb556c2ef0f908dc7810fafc37f2e56b3d, 0xaa5f7faf53a4944aa9b841f76ab091e16b231433), None))
_KEYSETS[8, 0x10] = SelfKey(bytes.fromhex('4B3CD10F6A6AA7D99F9B3A660C35ADE08EF01C2C336B9E46D1BB5678B4261A61'), bytes.fromhex('C0F2AB86E6E0457552DB50D7219371C5'), Curve(0x9be59bc21226f8a144313b235e89a9c89a69cabb, 0x9be59bc21226f8a144313b235e89a9c89a69cab8, 0x2e6275e95f8c90f789c9cf1a9d35afed35647c83, 0x9be59bc21226f8a144304638d96be3234965be65, (0x46853050e0342e747cda37bc437d53a90290a8ab, 0x3996e93f7a0ee6232f18eabf34cf5805d94fdb6c), (0x64a5c60bc2ad18b8a237e4aa690647e12bf7a081, 0x523fad4f29be89acac72f7ab43c74ec9affda213), None))
_KEYSETS[8, 0x13] = SelfKey(bytes.fromhex('265C93CF48562EC5D18773BEB7689B8AD10C5EB6D21421455DEBC4FB128CBF46'), bytes.fromhex('8DEA5FF959682A9B98B688CEA1EF4A1D'), Curve(0xadba7924cf8bade48d83ef5d112c9a2137543955, 0xadba7924cf8bade48d83ef5d112c9a2137543952, 0x93d2a9b7f229675ea32a4482cba0759aefb0ca79, 0xadba7924cf8bade48d8439419bef55b6a22e00f1, (0x3b0f2ca56c165b92a35d23fb46b2e2c49e3e465e, 0x2d62aedc4aafb4c5c71d1b44cfd8d9877493d4ba), (0x9d8db5a880608dc69717991afc3ad5c0215a5ee4, 0x13328c2abc8f35589e04432373db2e2339eef7c8), None))
_KEYSETS[8, 0x16] = SelfKey(bytes.fromhex('7910340483E419E55F0D33E4EA5410EEEC3AF47814667ECA2AA9D75602B14D4B'), bytes.fromhex('4AD981431B98DFD39B6388EDAD742A8E'), Curve(0x8d17b8d67622bb7a1252fa547fc4a5d52c12f629, 0x8d17b8d67622bb7a1252fa547fc4a5d52c12f626, 0x2f9ff47ef805b85c1d5dc8ef705de3d6fa57e243, 0x8d17b8d67622bb7a1252de473a3837abe3b74d09, (0x4837684935ba501aa9380f2944222f732bbee2a4, 0x69fd69893d0814fb5b44381cd38aacc383ba9ab8), (0x62dfe488e410b1b6b2f559e4cb932bcb78845ab6, 0x23cc59fdf65168400fd76fa82ed1dc60e091d1d1), None))
_KEYSETS[8, 0x19] = SelfKey(bytes.fromhex('FBDA75963FE690CFF35B7AA7B408CF631744EDEF5F7931A04D58FD6A921FFDB3'), bytes.fromhex('F72C1D80FFDA2E3BF085F4133E6D2805'), Curve(0x95f015daaaca05e8b3da7c03b9d1eb3ef0ef532f, 0x95f015daaaca05e8b3da7c03b9d1eb3ef0ef532c, 0x7e4b681536a3e41fc3558c30c793fcf581c56f52, 0x95f015daaaca05e8b3da1691c5b3ffcdbf20877b, (0x40d682e248eefd0df6a1eecf2509348ea6e31da8, 0x1c25ef48b6249775f8cad8dd608ade8b0afbf505), (0x637ead34e7b85c723c627e68abdd0419914ebed4, 0x8311731dd87fdda2daf71f856a70e14da17b42), None))
_KEYSETS[8, 0x1C] = SelfKey(bytes.fromhex('8103EA9DB790578219C4CEDF0592B43064A7D98B601B6C7BC45108C4047AA80F'), bytes.fromhex('246F4B8328BE6A2D394EDE20479247C5'), Curve(0xd5b06dddaeda15764eca6483cf3af2aea095f19f, 0xd5b06dddaeda15764eca6483cf3af2aea095f19c, 0x9e3e7eab2b9d277a8ede2f0cf2030f3f979e3d62, 0xd5b06dddaeda15764ec995a663ee8c6a01efd9fd, (0xc33b03b89f557c528282a4e3b21aa8c782af5a92, 0x89084bb49898a90bfc8487353f2a1bb54a315b40), (0x503172c9551308a87621ecee90362d14889bfed2, 0xcf32b0b3e32a4f9fe527a41464b735e1adbc6762), None))

NP_KLIC_FREE = bytes.fromhex('72F990788F9CFF745725F08E4C128387')
NP_KLIC_KEY = bytes.fromhex('F2FBCA7A75B04EDC1390638CCDFDD1EE')


def keyset(kind, revision):
    try:
        return _KEYSETS[kind, revision]
    except KeyError as error:
        raise ValueError(f'No key material for SELF type {kind}, revision {revision:02X}') from error


def parse_klicensee(value):
    try:
        result = bytes.fromhex(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError('klicensee must be 32 hexadecimal characters') from error
    if len(result) != 16:
        raise argparse.ArgumentTypeError('klicensee must be 32 hexadecimal characters')
    return result


class AES:
    def __init__(self, key, mode):
        self.handle = ctypes.c_void_p()
        self.algorithm = ctypes.c_void_p()
        self.backend = None
        if sys.platform != 'win32':
            try:
                from Crypto.Cipher import AES as backend
            except ImportError as error:
                raise ValueError('Install pycryptodome on non-Windows systems') from error
            self.backend = backend
            self.key = key
            self.mode = mode
            return
        self.dll = ctypes.WinDLL('bcrypt.dll')
        self.check(self.dll.BCryptOpenAlgorithmProvider(ctypes.byref(self.algorithm), 'AES', None, 0))
        chaining = ctypes.create_unicode_buffer('ChainingMode' + mode)
        self.check(self.dll.BCryptSetProperty(self.algorithm, 'ChainingMode', chaining, ctypes.sizeof(chaining), 0))
        secret = ctypes.create_string_buffer(key)
        self.check(self.dll.BCryptGenerateSymmetricKey(self.algorithm, ctypes.byref(self.handle), None, 0, secret, len(key), 0))

    @staticmethod
    def check(status):
        if status:
            raise OSError(f'BCrypt failed: 0x{status & 0xFFFFFFFF:08X}')

    def crypt(self, data, iv=None, decrypt=False):
        if not data:
            return b''
        if len(data) % 16:
            raise ValueError('AES block input is not aligned')
        if self.backend:
            algorithm = self.backend.MODE_ECB if self.mode == 'ECB' else self.backend.MODE_CBC
            cipher = self.backend.new(self.key, algorithm, **({'iv': iv} if iv else {}))
            return cipher.decrypt(data) if decrypt else cipher.encrypt(data)
        source = ctypes.create_string_buffer(data)
        target = ctypes.create_string_buffer(len(data))
        vector = ctypes.create_string_buffer(iv) if iv else None
        count = ctypes.c_ulong()
        function = self.dll.BCryptDecrypt if decrypt else self.dll.BCryptEncrypt
        self.check(function(self.handle, source, len(data), None, vector, len(iv) if iv else 0, target, len(data), ctypes.byref(count), 0))
        return target.raw[:count.value]

    def __del__(self):
        if self.handle:
            self.dll.BCryptDestroyKey(self.handle)
        if self.algorithm:
            self.dll.BCryptCloseAlgorithmProvider(self.algorithm, 0)


def ctr(data, key, iv):
    cipher = AES(key, 'ECB')
    result = bytearray()
    initial = int.from_bytes(iv, 'big')
    for offset in range(0, len(data), 1024 * 1024):
        chunk = data[offset:offset + 1024 * 1024]
        first = initial + offset // 16
        counters = b''.join(((first + i) % (1 << 128)).to_bytes(16, 'big') for i in range((len(chunk) + 15) // 16))
        stream = cipher.crypt(counters)
        result.extend(x ^ y for x, y in zip(chunk, stream))
    return bytes(result)


def add(left, right, curve=APP_CURVE):
    P, A = curve.p, curve.a
    if left is None:
        return right
    if right is None:
        return left
    x, y = left
    u, v = right
    if x == u:
        if (y + v) % P == 0:
            return None
        slope = (3 * x * x + A) * pow(2 * y, -1, P) % P
    else:
        slope = (v - y) * pow(u - x, -1, P) % P
    q = (slope * slope - x - u) % P
    return q, (slope * (x - q) - y) % P


def multiply(number, point=None, curve=APP_CURVE):
    if point is None:
        point = curve.generator
    result = None
    while number:
        if number & 1:
            result = add(result, point, curve)
        point = add(point, point, curve)
        number >>= 1
    return result


def check_signature(digest, signature, curve=APP_CURVE):
    N = curve.order
    r = int.from_bytes(signature[:21], 'big')
    s = int.from_bytes(signature[21:42], 'big')
    if not 0 < r < N or not 0 < s < N:
        return False
    inverse = pow(s, -1, N)
    point = add(multiply(int.from_bytes(digest, 'big') * inverse % N, curve=curve), multiply(r * inverse % N, curve.public, curve), curve)
    return point is not None and point[0] % N == r


def sign(digest, curve=APP_CURVE):
    N, PRIVATE = curve.order, curve.private
    if PRIVATE is None:
        raise ValueError('No private signing key for this revision. Set --sign-revision 0A to re-sign a modified SELF.')
    # RFC 6979 nonce generation with SHA-256 for the 160-bit curve.
    size = (N.bit_length() + 7) // 8
    hashed = (int.from_bytes(digest, 'big') % N).to_bytes(size, 'big')
    seed = PRIVATE.to_bytes(size, 'big') + hashed
    key = bytes(32)
    value = b'\x01' * 32
    key = hmac.digest(key, value + b'\x00' + seed, 'sha256')
    value = hmac.digest(key, value, 'sha256')
    key = hmac.digest(key, value + b'\x01' + seed, 'sha256')
    value = hmac.digest(key, value, 'sha256')
    while True:
        value = hmac.digest(key, value, 'sha256')
        nonce = int.from_bytes(value, 'big') >> (len(value) * 8 - N.bit_length())
        if 0 < nonce < N:
            r = multiply(nonce, curve=curve)[0] % N
            s = (int.from_bytes(digest, 'big') + r * PRIVATE) * pow(nonce, -1, N) % N
            if r and s:
                return r.to_bytes(21, 'big') + s.to_bytes(21, 'big')
        key = hmac.digest(key, value + b'\x00', 'sha256')
        value = hmac.digest(key, value, 'sha256')


class Compressor:
    def __init__(self, path=None):
        self.library = None
        if path is None and 'zlib-ng' in zlib.ZLIB_RUNTIME_VERSION and sys.platform == 'win32':
            compiler = shutil.which('gcc')
            if compiler:
                candidate = Path(compiler).parent / 'zlib1.dll'
                if candidate.is_file():
                    path = candidate
        if path is not None:
            self.library = ctypes.CDLL(str(Path(path).resolve()))
            self.library.compressBound.argtypes = [ctypes.c_ulong]
            self.library.compressBound.restype = ctypes.c_ulong
            self.library.compress2.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong), ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int]
            self.library.zlibVersion.restype = ctypes.c_char_p
            self.version = self.library.zlibVersion().decode('ascii')
        else:
            self.version = zlib.ZLIB_RUNTIME_VERSION

    def compress(self, data):
        if self.library is None:
            return zlib.compress(data, 6)
        target = ctypes.create_string_buffer(self.library.compressBound(len(data)))
        size = ctypes.c_ulong(len(target))
        status = self.library.compress2(target, ctypes.byref(size), data, len(data), 6)
        if status:
            raise ValueError(f'zlib compress2 failed: {status}')
        return target.raw[:size.value]


class Self:
    def __init__(self, data, klicensee=None):
        self.data = bytes(data)
        if len(data) < 112 or data[:4] != b'SCE\0':
            raise ValueError('Expected a SELF file')
        magic, version, revision, kind, metadata, self.header_size, self.elf_size = struct.unpack_from('>4sIHHIQQ', data)
        self.extended = struct.unpack_from('>10Q', data, 32)
        _, self.app_offset, self.elf_offset, self.phdr_offset, self.shdr_offset, self.segment_offset, _, _, _, _ = self.extended
        if version != 2 or kind != 1:
            raise ValueError('Expected a version 2 SELF')
        self.revision = revision
        self.program_type = struct.unpack_from('>I', data, self.app_offset + 12)[0]
        self.keyset = keyset(self.program_type, revision)
        self.klicensee = NP_KLIC_FREE if klicensee is None else klicensee
        self.npdrm_key = None
        self.content_id = ''
        if self.program_type == 8:
            at, size = self.extended[7:9]
            end = at + size
            while at < end:
                tag, length, _ = struct.unpack_from('>IIQ', data, at)
                if length < 16 or at + length > end:
                    raise ValueError('Invalid SELF control information')
                if tag == 3:
                    license_type = struct.unpack_from('>I', data, at + 24)[0]
                    self.content_id = data[at + 32:at + 80].split(b'\0', 1)[0].decode('ascii')
                    if license_type != 3 and klicensee is None:
                        raise ValueError('This NPDRM license requires --klicensee')
                    self.npdrm_key = AES(NP_KLIC_KEY, 'ECB').crypt(self.klicensee, decrypt=True)
                at += length
            if self.npdrm_key is None:
                raise ValueError('Missing NPDRM control information')
        self.info_offset = metadata + 32
        self.metadata_offset = self.info_offset + 64
        if not self.metadata_offset + 32 <= self.header_size <= len(data):
            raise ValueError('Invalid SELF metadata bounds')
        info = data[self.info_offset:self.metadata_offset]
        if self.npdrm_key is not None:
            info = AES(self.npdrm_key, 'CBC').crypt(info, bytes(16), True)
        self.info = AES(self.keyset.key, 'CBC').crypt(info, self.keyset.iv, True)
        if self.info[16:32] != bytes(16) or self.info[48:64] != bytes(16):
            if self.program_type == 8:
                raise ValueError(f'NPDRM metadata decryption failed for {self.content_id}. Check --klicensee.')
            raise ValueError('SELF metadata decryption failed')
        self.metadata = ctr(data[self.metadata_offset:self.header_size], self.info[:16], self.info[32:48])
        self.signature_offset, _, count, key_count, _, _, _ = struct.unpack_from('>Q6I', self.metadata)
        self.sections = [struct.unpack_from('>QQ8I', self.metadata, 32 + i * 48) for i in range(count)]
        self.keys_offset = 32 + count * 48
        self.keys = self.metadata[self.keys_offset:self.keys_offset + key_count * 16]
        self.elf_header = data[self.elf_offset:self.elf_offset + 64]
        if self.elf_header[:6] != b'\x7fELF\x02\x02':
            raise ValueError('Expected an ELF64 big-endian payload')
        self.elf_phoff, self.elf_shoff = struct.unpack_from('>QQ', self.elf_header, 32)
        self.phsize, self.phcount, self.shsize, self.shcount = struct.unpack_from('>4H', self.elf_header, 54)
        self.phdrs = data[self.phdr_offset:self.phdr_offset + self.phsize * self.phcount]
        self.shdrs = data[self.shdr_offset:self.shdr_offset + self.shsize * self.shcount]
        self.packed = []
        self.raw = []
        for section in self.sections:
            offset, size, _, _, _, _, encrypted, ki, vi, compressed = section
            if offset + size > len(data):
                raise ValueError('SELF section outside file')
            payload = data[offset:offset + size]
            if encrypted == 3:
                if max(ki, vi) * 16 + 16 > len(self.keys):
                    raise ValueError('Invalid SELF section key index')
                payload = ctr(payload, self.keys[ki * 16:ki * 16 + 16], self.keys[vi * 16:vi * 16 + 16])
            elif encrypted != 1:
                raise ValueError(f'Unsupported section encryption: {encrypted}')
            self.packed.append(payload)
            self.raw.append(zlib.decompress(payload) if compressed == 2 else payload)
        signature_at = self.signature_offset - self.metadata_offset
        signature = self.metadata[signature_at:signature_at + 42]
        if not check_signature(self.header_digest(), signature, self.keyset.curve):
            raise ValueError('SELF header signature does not verify')

    def header_digest(self, data=None, metadata=None):
        header = bytearray((self.data if data is None else data)[:self.header_size])
        header[self.info_offset:self.metadata_offset] = self.info
        header[self.metadata_offset:self.header_size] = self.metadata if metadata is None else metadata
        return hashlib.sha1(header[:self.signature_offset]).digest()

    def payload_range(self, section):
        kind, index = section[2:4]
        if kind == 2:
            if index >= self.phcount:
                raise ValueError('Invalid SELF program index')
            at = index * self.phsize
            return struct.unpack_from('>Q', self.phdrs, at + 8)[0], struct.unpack_from('>Q', self.phdrs, at + 32)[0]
        if kind == 3:
            if index >= self.shcount:
                raise ValueError('Invalid SELF section index')
            return struct.unpack_from('>QQ', self.shdrs, index * self.shsize + 24)
        if kind == 1:
            return self.elf_shoff, self.shsize * self.shcount
        raise ValueError(f'Unsupported SELF metadata section type: {kind}')

    def elf(self):
        output = bytearray(self.elf_size)
        output[:64] = self.elf_header
        output[self.elf_phoff:self.elf_phoff + len(self.phdrs)] = self.phdrs
        for section, raw in zip(self.sections, self.raw):
            offset, size = self.payload_range(section)
            if len(raw) != size or offset + size > len(output):
                raise ValueError('SELF payload size does not match ELF')
            output[offset:offset + size] = raw
        return bytes(output)

    def rebuild(self, elf, compressor, recompress=False, sign_revision=None):
        if len(elf) != self.elf_size or elf[:64] != self.elf_header:
            raise ValueError('ELF size and header must match the source SELF')
        if elf[self.elf_phoff:self.elf_phoff + len(self.phdrs)] != self.phdrs:
            raise ValueError('ELF program headers must match the source SELF')
        payloads = []
        changed = []
        for i, section in enumerate(self.sections):
            offset, size = self.payload_range(section)
            raw = elf[offset:offset + size]
            edited = raw != self.raw[i]
            changed.append(edited)
            packed = self.packed[i]
            if edited or recompress:
                packed = compressor.compress(raw) if section[9] == 2 else raw
            payloads.append(packed)
        sections = [list(section) for section in self.sections]
        result = bytearray()
        cursor = 0
        relocation = {}
        order = sorted((i for i, section in enumerate(sections) if section[1]), key=lambda i: sections[i][0])
        for i in order:
            section = sections[i]
            old_offset, old_size = section[:2]
            if old_offset < cursor:
                raise ValueError('Overlapping SELF sections')
            result.extend(self.data[cursor:old_offset])
            if len(result) != old_offset:
                result.extend(bytes((-len(result)) % 16))
            relocation[old_offset] = len(result)
            section[0] = len(result)
            section[1] = len(payloads[i])
            packed = payloads[i]
            if section[6] == 3:
                ki, vi = section[7:9]
                packed = ctr(packed, self.keys[ki * 16:ki * 16 + 16], self.keys[vi * 16:vi * 16 + 16])
            result.extend(packed)
            relocation[old_offset + old_size] = len(result)
            cursor = old_offset + old_size
        result.extend(self.data[cursor:])
        for i, section in enumerate(sections):
            if not self.sections[i][1]:
                section[0] = relocation.get(section[0], section[0])
        metadata = bytearray(self.metadata)
        for i, section in enumerate(sections):
            struct.pack_into('>QQ8I', metadata, 32 + i * 48, *section)
            if changed[i] or payloads[i] != self.packed[i]:
                if section[4] != 2:
                    raise ValueError('Unsupported SELF section hash mode')
                at = self.keys_offset + section[5] * 16
                key = bytes(metadata[at + 32:at + 96])
                metadata[at:at + 32] = hmac.digest(key, payloads[i], 'sha1') + bytes(12)
            if section[2] == 2:
                at = self.segment_offset + section[3] * 32
                struct.pack_into('>QQ', result, at, section[0], section[1])
        struct.pack_into('>Q', result, 32 + 4 * 8, relocation.get(self.shdr_offset, self.shdr_offset))
        if any(changed):
            at = self.extended[7]
            end = at + self.extended[8]
            while at < end:
                kind, size, _ = struct.unpack_from('>IIQ', result, at)
                if size < 16 or at + size > end:
                    raise ValueError('Invalid SELF control information')
                if kind == 2 and size == 64:
                    result[at + 36:at + 56] = hashlib.sha1(elf).digest()
                at += size
        output_key = self.keyset if sign_revision is None else keyset(self.program_type, sign_revision)
        if sign_revision is not None:
            struct.pack_into('>H', result, 8, sign_revision)
        digest = self.header_digest(result, metadata)
        if digest != self.header_digest():
            at = self.signature_offset - self.metadata_offset
            metadata[at:at + 42] = sign(digest, output_key.curve)
        info = AES(output_key.key, 'CBC').crypt(self.info, output_key.iv)
        if self.npdrm_key is not None:
            info = AES(self.npdrm_key, 'CBC').crypt(info, bytes(16))
        result[self.info_offset:self.metadata_offset] = info
        result[self.metadata_offset:self.header_size] = ctr(bytes(metadata), self.info[:16], self.info[32:48])
        return bytes(result)


def write_new(path, data):
    if path.exists():
        raise FileExistsError(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('xb') as stream:
        stream.write(data)


def find_klicensee(data, loader_elf):
    revision = struct.unpack_from('>H', data, 8)[0]
    app_offset = struct.unpack_from('>Q', data, 40)[0]
    program_type = struct.unpack_from('>I', data, app_offset + 12)[0]
    root = keyset(program_type, revision)
    at = struct.unpack_from('>I', data, 12)[0] + 32
    encrypted = data[at:at + 64]
    elf = Elf(loader_elf).data
    shoff = struct.unpack_from('>Q', elf, 40)[0]
    stride, count = struct.unpack_from('>HH', elf, 58)
    candidates = set()
    for i in range(count):
        _, kind, flags, _, offset, size = struct.unpack_from('>II4Q', elf, shoff + i * stride)
        if flags & 2 and not flags & 4 and kind != 8 and offset + size <= len(elf):
            candidates.update(elf[pos:pos + 16] for pos in range(offset, offset + size - 15))
    values = list(candidates)
    derived = AES(NP_KLIC_KEY, 'ECB').crypt(b''.join(values), decrypt=True)
    cipher = AES(root.key, 'CBC')
    for i, candidate in enumerate(values):
        key = derived[i * 16:i * 16 + 16]
        inner = AES(key, 'CBC').crypt(encrypted, bytes(16), True)
        info = cipher.crypt(inner, root.iv, True)
        if info[16:32] == info[48:64] == bytes(16):
            # Validate the candidate against the complete signed metadata.
            Self(data, candidate)
            return candidate
    raise ValueError('NPDRM klicensee was not found in the loader. Set --klicensee explicitly.')


def load_self(path, klicensee=None, loader=None):
    data = path.read_bytes()
    try:
        return Self(data, klicensee)
    except ValueError as error:
        if klicensee is not None or not str(error).startswith('NPDRM metadata decryption failed'):
            raise
        candidate = Path(loader) if loader else path.parent / 'EBOOT.BIN'
        if not candidate.is_file() or candidate.resolve() == path.resolve():
            raise ValueError(f'{error} Provide the loader with --loader EBOOT.BIN.') from error
        loader_elf = Self(candidate.read_bytes()).elf()
        found = find_klicensee(data, loader_elf)
        print(f'NPDRM klicensee found in {candidate.name}', flush=True)
        return Self(data, found)


def source_elf(path, klicensee=None, loader=None):
    data = path.read_bytes()
    container = load_self(path, klicensee, loader) if data[:4] == b'SCE\0' else None
    return (container.elf() if container else data), container


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    command = commands.add_parser('unpack', help='write ELF or native table files from SELF/ELF')
    command.add_argument('source', type=Path)
    command.add_argument('output', type=Path)
    command.add_argument('--type', action='append', dest='types')
    command.add_argument('--name', action='append', dest='names')
    command.add_argument('--translation', action='store_true')
    command.add_argument('--keep-elf', type=Path)
    command = commands.add_parser('pack', help='apply table files or an ELF to a source SELF/ELF')
    command.add_argument('input', type=Path)
    command.add_argument('source', type=Path)
    command.add_argument('output', type=Path)
    command.add_argument('--zlib', type=Path)
    command.add_argument('--keep-elf', type=Path)
    command.add_argument('--sign-revision', type=lambda value: int(value, 16), help='hex key revision for re-signing a modified SELF')
    command = commands.add_parser('verify', help='decrypt, decompress, recompress, encrypt and compare the complete SELF')
    command.add_argument('source', type=Path)
    command.add_argument('--zlib', type=Path)
    command.add_argument('--output', type=Path)
    command = commands.add_parser('info', help='show SELF sections or ELF table types')
    command.add_argument('source', type=Path)
    for command in commands.choices.values():
        command.add_argument('--klicensee', type=parse_klicensee, help='NPDRM content key as 32 hex characters')
        command.add_argument('--loader', type=Path, help='NPDRM loader, defaults to EBOOT.BIN beside the source')
    args = parser.parse_args()
    try:
        if args.command == 'verify':
            container = load_self(args.source, args.klicensee, args.loader)
            compressor = Compressor(args.zlib)
            data = container.rebuild(container.elf(), compressor, recompress=True)
            if data != container.data:
                offset = next((i for i, (a, b) in enumerate(zip(data, container.data)) if a != b), min(len(data), len(container.data)))
                raise ValueError(f'SELF round trip differs at 0x{offset:X}. zlib: {compressor.version}')
            if Self(data, container.klicensee).elf() != container.elf():
                raise ValueError('Rebuilt SELF decrypts to different ELF bytes')
            if args.output:
                write_new(args.output, data)
            print(f'Byte-identical SELF after decompression, zlib {compressor.version} recompression and AES encryption.')
            print(f'SHA256: {hashlib.sha256(data).hexdigest()}')
            return
        elf, container = source_elf(args.source, args.klicensee, args.loader)
        if args.command == 'unpack':
            if args.output.suffix.lower() == '.elf':
                write_new(args.output, elf)
            else:
                export_tables(Elf(elf), args.output, args.types, args.names, args.translation)
            if args.keep_elf:
                write_new(args.keep_elf, elf)
        elif args.command == 'pack':
            if args.input.is_dir():
                edited, count = patch_tables(args.input, Elf(elf))
                print(f'Changed tables: {count}')
            else:
                edited = args.input.read_bytes()
            if args.output.suffix.lower() == '.self':
                if container is None:
                    raise ValueError('SELF output requires the original SELF as source')
                data = container.rebuild(edited, Compressor(args.zlib), sign_revision=args.sign_revision)
                if Self(data, container.klicensee).elf() != edited:
                    raise ValueError('Rebuilt SELF does not match the edited ELF')
            elif args.output.suffix.lower() == '.elf':
                data = edited
            else:
                raise ValueError('Output must end in .elf or .self')
            if args.keep_elf:
                write_new(args.keep_elf, edited)
            write_new(args.output, data)
            print(f'Created {args.output}')
        else:
            if container:
                print(f'SELF type {container.program_type}, key revision {container.revision:02X}, {len(container.sections)} sections, ELF size {len(elf)}')
                print('Header ECDSA signature verified.')
            from collections import Counter
            for kind, count in sorted(Counter(row['type'] for row, _ in entries(Elf(elf))).items()):
                print(f'{kind}: {count}')
    except (OSError, ValueError, KeyError, struct.error, zlib.error) as error:
        parser.exit(1, f'Error: {error}\n')


if __name__ == '__main__':
    main()
