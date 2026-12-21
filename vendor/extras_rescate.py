"""Read-only FAT32 verification from a caller-owned binary stream."""
import hashlib
import struct
from .extras_comun import CHUNK, fallo, validar_geometria
from .extras_inspeccion import leer, LecturaIncompleta


class FAT32:
    """Strict FAT-copy, allocation-chain, short-name and LFN verifier."""
    def __init__(self, f, size, offset=0):
        self.f, self.offset = f, offset
        b = leer(f, offset, 512)
        self.bps = struct.unpack_from('<H', b, 11)[0]
        self.spc = b[13]
        self.reserved = struct.unpack_from('<H', b, 14)[0]
        self.nfats = b[16]
        self.total = struct.unpack_from('<I', b, 32)[0]
        self.fatsz = struct.unpack_from('<I', b, 36)[0]
        self.root = struct.unpack_from('<I', b, 44)[0]
        backup = struct.unpack_from('<H', b, 50)[0]
        self.hidden = struct.unpack_from('<I', b, 28)[0]
        if (b[510:] != b'\x55\xaa' or self.bps not in (512, 4096) or
                self.spc not in (1, 2, 4, 8, 16, 32, 64, 128) or
                self.nfats != 2 or self.reserved < 2 or self.fatsz == 0 or
                struct.unpack_from('<H', b, 17)[0] or struct.unpack_from('<H', b, 22)[0] or
                struct.unpack_from('<H', b, 40)[0] & 0x80 or
                self.total * self.bps + offset > size):
            raise ValueError('fat32_bpb')
        if backup not in (0, 0xffff):
            if backup >= self.reserved or leer(f, offset + backup * self.bps, 512) != b:
                raise ValueError('fat32_boot_backup')
        fsinfo = struct.unpack_from('<H', b, 48)[0]
        if fsinfo not in (0, 0xffff):
            if fsinfo >= self.reserved:
                raise ValueError('fat32_fsinfo_bounds')
            info = leer(f, offset + fsinfo * self.bps, 512)
            if info[:4] != b'RRaA' or info[484:488] != b'rrAa' or info[508:] != b'\0\0\x55\xaa':
                raise ValueError('fat32_fsinfo')
            if backup not in (0, 0xffff) and fsinfo + backup < self.reserved:
                if leer(f, offset + (fsinfo + backup) * self.bps, 512) != info:
                    raise ValueError('fat32_fsinfo_backup')
        self.data_sector = self.reserved + self.nfats * self.fatsz
        self.clusters = (self.total - self.data_sector) // self.spc
        self.cluster_bytes = self.bps * self.spc
        if self.clusters < 1 or self.clusters + 2 > self.fatsz * self.bps // 4:
            raise ValueError('fat32_geometry')
        # Bounded comparison; retain only the needed allocation entries.
        first = offset + self.reserved * self.bps
        length = self.fatsz * self.bps
        for pos in range(0, length, CHUNK):
            n = min(CHUNK, length - pos)
            if leer(f, first + pos, n) != leer(f, first + length + pos, n):
                raise ValueError('fat32_divergent')
        self.fat_offset = first
        self.used = set()
        self.directories = 0
        self.files = []

    def chain(self, start):
        cluster = start
        while True:
            if not 2 <= cluster < min(self.clusters + 2, 0x0ffffff0) or cluster in self.used:
                raise ValueError('fat32_chain_or_crosslink')
            if len(self.used) >= 1_000_000:
                raise ValueError('fat32_chain_limit')
            self.used.add(cluster)
            yield cluster
            cluster = struct.unpack('<I', leer(self.f, self.fat_offset + 4 * cluster, 4))[0] & 0x0fffffff
            if cluster >= 0x0ffffff8:
                break

    def cluster(self, c):
        return leer(self.f, self.offset + (self.data_sector + (c - 2) * self.spc) * self.bps,
                    self.cluster_bytes)

    def file_hash(self, start, length):
        h = hashlib.sha256()
        remaining = length
        if length == 0 and start == 0:
            return h.hexdigest()
        for c in self.chain(start):
            b = self.cluster(c)
            if remaining <= 0:
                raise ValueError('fat32_excess_chain')
            h.update(b[:remaining])
            remaining -= min(remaining, len(b))
        if remaining:
            raise ValueError('fat32_short_chain')
        return h.hexdigest()

    def directory(self, start, prefix='', depth=0, parent=0):
        if depth > 64:
            raise ValueError('fat32_directory_depth')
        self.directories += 1
        if self.directories > 10000:
            raise ValueError('fat32_directory_limit')
        ended = False
        names = set()
        pending = []
        for c in self.chain(start):
            b = self.cluster(c)
            for i in range(0, len(b), 32):
                e = b[i:i + 32]
                if ended or e[0] == 0:
                    if pending:
                        raise ValueError('fat32_orphan_lfn')
                    ended = True
                    continue
                if e[0] == 0xe5:
                    pending = []
                    continue
                if e[11] == 15:
                    pending.append(e)
                    if len(pending) > 20:
                        raise ValueError('fat32_lfn_limit')
                    continue
                if e[11] & 8:
                    if pending:
                        raise ValueError('fat32_orphan_lfn')
                    continue
                name = e[:8].decode('ascii').rstrip()
                ext = e[8:11].decode('ascii').rstrip()
                if e[12] & 8:
                    name = name.lower()
                if e[12] & 16:
                    ext = ext.lower()
                name += ('.' + ext) if ext else ''
                if pending:
                    count = len(pending)
                    checksum = 0
                    for byte in e[:11]:
                        checksum = (((checksum & 1) << 7) + (checksum >> 1) + byte) & 255
                    parts = []
                    for n, record in enumerate(pending):
                        expected = count - n + (0x40 if n == 0 else 0)
                        if (record[0] != expected or record[13] != checksum or
                                record[12] != 0 or record[26:28] != b'\0\0'):
                            raise ValueError('fat32_lfn_sequence')
                        parts.insert(0, record[1:11] + record[14:26] + record[28:32])
                    raw = b''.join(parts)
                    units = list(struct.unpack('<%dH' % (len(raw) // 2), raw))
                    if 0 in units:
                        end = units.index(0)
                        if any(u != 0xffff for u in units[end + 1:]):
                            raise ValueError('fat32_lfn_padding')
                        units = units[:end]
                    name = struct.pack('<%dH' % len(units), *units).decode('utf-16le')
                    pending = []
                cluster = (struct.unpack_from('<H', e, 20)[0] << 16) | struct.unpack_from('<H', e, 26)[0]
                if name in ('.', '..'):
                    expected = start if name == '.' else parent
                    if not prefix or not e[11] & 16 or cluster != expected:
                        raise ValueError('fat32_directory_link')
                    continue
                if (not name or name.endswith(('.', ' ')) or
                        any(ord(ch) < 32 or ch in '/\\:*?"<>|[]' for ch in name) or
                        name.casefold() in names):
                    raise ValueError('fat32_unsafe_name')
                names.add(name.casefold())
                path = prefix + name
                length = struct.unpack_from('<I', e, 28)[0]
                if e[11] & 16:
                    self.directory(cluster, path + '/', depth + 1, start if prefix else 0)
                else:
                    if len(self.files) >= 10000:
                        raise ValueError('fat32_file_limit')
                    digest = self.file_hash(cluster, length)
                    self.files.append({'path': path, 'bytes': length, 'sha256': digest})
        if pending:
            raise ValueError('fat32_orphan_lfn')
        return self.files


def validar_fat32(size, sector=512, offset=0):
    validar_geometria(size, sector)
    if type(offset) is not int or offset < 0 or offset % sector or offset + 512 > size:
        fallo('fat_offset')


def fat32(f, size, sector=512, offset=0):
    """Verify filesystem metadata and reachable files; no extraction."""
    validar_fat32(size, sector, offset)
    data = {'schema': 1, 'mode': 'fat32', 'verified': False}
    try:
        fs = FAT32(f, size, offset)
        files = fs.directory(fs.root)
    except (OSError, LecturaIncompleta):
        return dict(data, reason='image_read_incomplete'), 3
    except UnicodeError:
        return dict(data, reason='fat32_name_encoding'), 1
    except ValueError as exc:
        reason = str(exc)
        return dict(data, reason=reason), (3 if reason.endswith(('_limit', '_depth')) else 1)
    return dict(data, verified=True, files=files, hidden_sectors=fs.hidden, output=None), 0
