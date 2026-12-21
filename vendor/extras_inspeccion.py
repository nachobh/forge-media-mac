#!/usr/bin/env python3
"""Read-only inspection engines. No implicit host discovery."""
import errno
import hashlib
import re
import struct
import time
import zlib
from .extras_comun import CHUNK, fallo, validar_geometria


class LecturaIncompleta(ValueError):
    """The validated stream did not supply the declared bytes."""


def leer(f, offset, length):
    f.seek(offset)
    data = f.read(length)
    if len(data) != length:
        raise LecturaIncompleta('short_read:%d:%d' % (offset, length))
    return data


def sha(f, length):
    h = hashlib.sha256()
    done = 0
    while done < length:
        b = f.read(min(CHUNK, length - done))
        if not b:
            raise LecturaIncompleta('short_read:%d' % done)
        done += len(b)
        h.update(b)
    return h.hexdigest()


def gpt(f, lba, size, sector):
    result = {'lba': lba, 'present': False, 'valid': False, 'partitions': []}
    h = leer(f, lba * sector, sector)
    if h[:8] != b'EFI PART':
        return result
    result['present'] = True
    length, crc = struct.unpack_from('<II', h, 12)
    if not 92 <= length <= sector:
        return result
    raw = bytearray(h[:length])
    raw[16:20] = b'\0' * 4
    current, backup, first, last = struct.unpack_from('<QQQQ', h, 24)
    entry_lba, count, entry_size, entries_crc = struct.unpack_from('<QIII', h, 72)
    result.update({'backup_lba': backup, 'first_usable': first, 'last_usable': last,
                   'disk_guid': h[56:72].hex(), 'entries_crc': entries_crc})
    if (current != lba or backup >= size // sector or first > last or
            last >= size // sector or entry_size < 128 or entry_size % 8 or
            count > 16384 or count * entry_size > 16 * CHUNK or
            entry_lba * sector + count * entry_size > size):
        return result
    entries = leer(f, entry_lba * sector, count * entry_size)
    result['valid'] = ((zlib.crc32(raw) & 0xffffffff) == crc and
                       (zlib.crc32(entries) & 0xffffffff) == entries_crc)
    for n in range(count):
        entry = entries[n * entry_size:(n + 1) * entry_size]
        if entry[:16] == b'\0' * 16:
            continue
        start, end = struct.unpack_from('<QQ', entry, 32)
        if start < first or end > last or end < start:
            result['valid'] = False
        result['partitions'].append({'index': n + 1, 'start': start,
                                      'sectors': end - start + 1,
                                      'type': entry[:16].hex()})
    return result


def tablas(f, size, sector):
    mbr = leer(f, 0, 512)
    partitions = []
    errors = []
    extended = []
    if mbr[510:512] == b'\x55\xaa':
        for n in range(4):
            entry = mbr[446 + 16 * n:462 + 16 * n]
            kind = entry[4]
            start, length = struct.unpack_from('<II', entry, 8)
            if kind:
                partitions.append({'index': n + 1, 'type': '%02x' % kind,
                                   'start': start, 'sectors': length})
                if kind in (5, 15, 133):
                    extended.append((start, length))
    for base, extent in extended:
        cursor = base
        seen = set()
        for _ in range(128):
            if cursor in seen or not base <= cursor < base + extent or (cursor + 1) * sector > size:
                errors.append('ebr_cycle_or_bounds')
                break
            seen.add(cursor)
            ebr = leer(f, cursor * sector, 512)
            if ebr[510:] != b'\x55\xaa':
                errors.append('ebr_signature')
                break
            e = ebr[446:462]
            start, length = struct.unpack_from('<II', e, 8)
            if e[4]:
                partitions.append({'index': len(partitions) + 1, 'type': '%02x' % e[4],
                                   'start': cursor + start, 'sectors': length, 'ebr': cursor})
            link = ebr[462:478]
            if not link[4]:
                break
            cursor = base + struct.unpack_from('<I', link, 8)[0]
        else:
            errors.append('ebr_limit')
    protective = any(p['type'] == 'ee' for p in partitions)
    table = 'dos' if partitions else 'none'
    primary = secondary = None
    if protective or (size >= sector + 8 and leer(f, sector, 8) == b'EFI PART'):
        table = 'hybrid' if any(p['type'] != 'ee' for p in partitions) else 'gpt'
        if size < 2 * sector:
            errors.append('gpt_crc_or_geometry')
            return {'table': table, 'partitions': partitions, 'gpt_primary': None,
                    'gpt_secondary': None, 'errors': errors}
        primary = gpt(f, 1, size, sector)
        secondary = gpt(f, size // sector - 1, size, sector)
        if not primary['valid'] or not secondary['valid']:
            errors.append('gpt_crc_or_geometry')
        elif (primary['backup_lba'] != secondary['lba'] or secondary['backup_lba'] != 1 or
              any(primary[k] != secondary[k] for k in ('disk_guid', 'entries_crc', 'partitions', 'first_usable', 'last_usable'))):
            errors.append('gpt_disagreement')
        if table == 'hybrid':
            for p in partitions:
                if p['type'] != 'ee' and not any(p['start'] == g['start'] and p['sectors'] == g['sectors']
                                               for g in primary['partitions']):
                    errors.append('hybrid_divergence')
    for p in partitions:
        if not p['sectors'] or (p['start'] + p['sectors']) * sector > size:
            errors.append('partition_bounds')
    return {'table': table, 'partitions': partitions, 'gpt_primary': primary,
            'gpt_secondary': secondary, 'errors': errors}


def validar_analizar(size, sector):
    validar_geometria(size, sector)
    if size < 512:
        fallo('image_too_small')


def analizar(f, size, sector):
    """Inspect an authorized binary stream; return (schema-1 data, rc)."""
    validar_analizar(size, sector)
    try:
        data = tablas(f, size, sector)
        rc = 1 if data['errors'] else 0
    except (OSError, LecturaIncompleta):
        data = {'table': None, 'partitions': [], 'gpt_primary': None,
                'gpt_secondary': None, 'errors': []}
        rc = 3
    data.update({'schema': 1, 'mode': 'analizar', 'size_bytes': size,
                 'logical_sector': sector, 'sectors': size // sector,
                 'provenance': ['stdlib'], 'signatures': [],
                 'external': {'available': False, **{name: {'available': False}
                     for name in ('sfdisk', 'blkid', 'fdisk', 'lsblk')}},
                 'discrepancies': ['image_read_incomplete'] if rc == 3 else []})
    return data, rc


def barrer(f, size, chunk=CHUNK):
    """Read the declared bytes once, stopping on first error (never capacity)."""
    validar_geometria(size, 512)
    if type(chunk) is not int or not 0 < chunk <= CHUNK:
        fallo('invalid_chunk')
    errors = []
    offset = 0
    max_latency = 0.0
    while offset < size:
        n = min(chunk, size - offset)
        start = time.monotonic()
        try:
            f.seek(offset)
            data = f.read(n)
            if len(data) != n:
                errors.append({'offset': offset, 'length': n, 'read': len(data), 'kind': 'short'})
                break
        except OSError as e:
            errors.append({'offset': offset, 'length': n, 'kind': 'eio' if e.errno == errno.EIO else 'io', 'errno': e.errno})
            break  # Do not keep stressing a failing original.
        max_latency = max(max_latency, time.monotonic() - start)
        offset += n
    verdict = 'healthy' if not errors else ('negative' if errors[0]['kind'] == 'eio' else 'inconclusive')
    return {'schema': 1, 'mode': 'superficie', 'verdict': verdict, 'read_bytes': offset,
            'size_bytes': size, 'errors': errors, 'max_latency_seconds': max_latency,
            'proves_capacity': False}, (0 if not errors else (1 if verdict == 'negative' else 3))


def validar_checksum(size, length=None, expected=None):
    validar_geometria(size, 512)
    if length is not None and (type(length) is not int or not 0 < length <= size):
        fallo('invalid_bytes')
    if expected is not None and (not isinstance(expected, str) or
                                 not re.fullmatch(r'[0-9a-fA-F]{64}', expected)):
        fallo('invalid_sha256')


def checksum(f, size, length=None, expected=None):
    """SHA-256 of the entire stream or its first length bytes, from offset 0."""
    validar_checksum(size, length, expected)
    count = size if length is None else length
    data = {'schema': 1, 'mode': 'checksum', 'bytes': count, 'sha256': None, 'matches': None}
    try:
        f.seek(0)
        data['sha256'] = sha(f, count)
    except (OSError, LecturaIncompleta):
        data['reason'] = 'image_read_incomplete'
        return data, 3
    if expected is not None:
        data['matches'] = data['sha256'] == expected.lower()
    return data, (1 if data['matches'] is False else 0)
