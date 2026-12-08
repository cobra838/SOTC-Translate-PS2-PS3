"""Extract, patch and rebuild SOTC PS3 SELF, ELF and native tables.

Retail APP revision 0A constants follow RPCS3 Crypto/key_vault.cpp.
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


def add(left, right):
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


def multiply(number, point=G):
    result = None
    while number:
        if number & 1:
            result = add(result, point)
        point = add(point, point)
        number >>= 1
    return result


def check_signature(digest, signature):
    r = int.from_bytes(signature[:21], 'big')
    s = int.from_bytes(signature[21:42], 'big')
    if not 0 < r < N or not 0 < s < N:
        return False
    inverse = pow(s, -1, N)
    point = add(multiply(int.from_bytes(digest, 'big') * inverse % N), multiply(r * inverse % N, PUBLIC))
    return point is not None and point[0] % N == r


def sign(digest):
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
            r = multiply(nonce)[0] % N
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
    def __init__(self, data):
        self.data = bytes(data)
        if len(data) < 112 or data[:4] != b'SCE\0':
            raise ValueError('Expected a SELF file')
        magic, version, revision, kind, metadata, self.header_size, self.elf_size = struct.unpack_from('>4sIHHIQQ', data)
        self.extended = struct.unpack_from('>10Q', data, 32)
        _, self.app_offset, self.elf_offset, self.phdr_offset, self.shdr_offset, self.segment_offset, _, _, _, _ = self.extended
        if version != 2 or revision != 0xA or kind != 1:
            raise ValueError('Supported SELF: retail APP revision 0A')
        if struct.unpack_from('>I', data, self.app_offset + 12)[0] != 4:
            raise ValueError('Expected an APP SELF')
        self.info_offset = metadata + 32
        self.metadata_offset = self.info_offset + 64
        if not self.metadata_offset + 32 <= self.header_size <= len(data):
            raise ValueError('Invalid SELF metadata bounds')
        self.info = AES(APP_KEY, 'CBC').crypt(data[self.info_offset:self.metadata_offset], APP_IV, True)
        if self.info[16:32] != bytes(16) or self.info[48:64] != bytes(16):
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
        if not check_signature(self.header_digest(), signature):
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

    def rebuild(self, elf, compressor, recompress=False):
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
        digest = self.header_digest(result, metadata)
        if digest != self.header_digest():
            at = self.signature_offset - self.metadata_offset
            metadata[at:at + 42] = sign(digest)
        result[self.info_offset:self.metadata_offset] = AES(APP_KEY, 'CBC').crypt(self.info, APP_IV)
        result[self.metadata_offset:self.header_size] = ctr(bytes(metadata), self.info[:16], self.info[32:48])
        return bytes(result)


def write_new(path, data):
    if path.exists():
        raise FileExistsError(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('xb') as stream:
        stream.write(data)


def source_elf(path):
    data = path.read_bytes()
    container = Self(data) if data[:4] == b'SCE\0' else None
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
    command = commands.add_parser('verify', help='decrypt, decompress, recompress, encrypt and compare the complete SELF')
    command.add_argument('source', type=Path)
    command.add_argument('--zlib', type=Path)
    command.add_argument('--output', type=Path)
    command = commands.add_parser('info', help='show SELF sections or ELF table types')
    command.add_argument('source', type=Path)
    args = parser.parse_args()
    try:
        if args.command == 'verify':
            container = Self(args.source.read_bytes())
            compressor = Compressor(args.zlib)
            data = container.rebuild(container.elf(), compressor, recompress=True)
            if data != container.data:
                offset = next((i for i, (a, b) in enumerate(zip(data, container.data)) if a != b), min(len(data), len(container.data)))
                raise ValueError(f'SELF round trip differs at 0x{offset:X}. zlib: {compressor.version}')
            if Self(data).elf() != container.elf():
                raise ValueError('Rebuilt SELF decrypts to different ELF bytes')
            if args.output:
                write_new(args.output, data)
            print(f'Byte-identical SELF after decompression, zlib {compressor.version} recompression and AES encryption.')
            print(f'SHA256: {hashlib.sha256(data).hexdigest()}')
            return
        elf, container = source_elf(args.source)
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
                data = container.rebuild(edited, Compressor(args.zlib))
                if Self(data).elf() != edited:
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
                print(f'SELF APP revision 0A, {len(container.sections)} sections, ELF size {len(elf)}')
                print('Header ECDSA signature verified.')
            from collections import Counter
            for kind, count in sorted(Counter(row['type'] for row, _ in entries(Elf(elf))).items()):
                print(f'{kind}: {count}')
    except (OSError, ValueError, KeyError, struct.error, zlib.error) as error:
        parser.exit(1, f'Error: {error}\n')


if __name__ == '__main__':
    main()
