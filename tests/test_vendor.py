"""Portable Forge vendor tests: synthetic images only, no platform adapter."""
import errno
from hashlib import sha256
import io
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

from vendor import fixtures_m1, i18n
from vendor.extras_inspeccion import analizar, barrer, checksum, validar_checksum
from vendor.extras_rescate import fat32, validar_fat32
from vendor.extras_seguridad import Bloqueo, confirmar_frase
from vendor.extras_tablas import disenar
from vendor.extras_veredicto import veredicto


class ReadTests(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.image = Path(temp) / 'imagen de prueba ñ.raw'

    def read_only(self, operation, *args, **kwargs):
        with self.image.open('rb') as f:
            f.seek(9)  # API operations use absolute image offsets.
            with (patch('builtins.open', side_effect=AssertionError('path reopen')),
                  patch('io.open', side_effect=AssertionError('path reopen')),
                  patch('os.open', side_effect=AssertionError('path reopen')),
                  patch('subprocess.Popen', side_effect=AssertionError('tool execution'))):
                result = operation(f, *args, **kwargs)
            self.assertFalse(f.closed)
        return result

    def test_mbr_and_ebr_no_external_observers(self):
        for extended in (False, True):
            with self.subTest(extended=extended):
                fixtures_m1.dos(self.image, extended=extended)
                data, rc = self.read_only(analizar, fixtures_m1.SIZE, 512)
                self.assertEqual((rc, data['schema'], data['table']), (0, 1, 'dos'))
                self.assertEqual(data['external']['available'], False)
                self.assertEqual(data['provenance'], ['stdlib'])
                self.assertTrue(all(not data['external'][name]['available']
                                    for name in ('lsblk', 'blkid', 'sfdisk', 'fdisk')))
                if extended:
                    self.assertEqual(data['partitions'][1]['ebr'], 2048)
                    self.assertEqual(data['partitions'][1]['start'], 2111)
                    design, rc = self.read_only(disenar, fixtures_m1.SIZE, 512)
                    self.assertEqual(rc, 0)
                    self.assertIn('5 : start=2111', design['script'])

    def test_gpt_both_geometries_and_crc_failure(self):
        for sector in (512, 4096):
            with self.subTest(sector=sector):
                fixtures_m1.gpt(self.image, sector)
                for operation in (analizar, disenar):
                    data, rc = self.read_only(operation, fixtures_m1.SIZE, sector)
                    self.assertEqual((rc, data['table']), (0, 'gpt'))
                    self.assertTrue(data['gpt_primary']['valid'])
                    self.assertTrue(data['gpt_secondary']['valid'])
                with self.image.open('r+b') as f:
                    f.seek(fixtures_m1.SIZE - sector + 16)
                    first_crc_byte = f.read(1)
                    f.seek(-1, 1)
                    f.write(bytes([first_crc_byte[0] ^ 1]))
                for operation in (analizar, disenar):
                    data, rc = self.read_only(operation, fixtures_m1.SIZE, sector)
                    self.assertEqual(rc, 1)
                    self.assertFalse(data['gpt_secondary']['valid'])

    def test_small_disk_and_incomplete_read(self):
        blank = io.BytesIO(bytes(512))
        self.assertEqual(analizar(blank, 512, 512)[1], 0)
        self.assertEqual(analizar(io.BytesIO(), 512, 512)[1], 3)
        self.assertEqual(disenar(io.BytesIO(), 4096, 512)[1], 3)
        with self.assertRaisesRegex(Bloqueo, 'image_too_small'):
            analizar(blank, 511, 512)

    def test_checksum_prefix_uses_zero_offset_and_exact_digest_syntax(self):
        self.image.write_bytes(b'prefix-tail')
        expected = sha256(b'prefix').hexdigest().upper()
        data, rc = self.read_only(checksum, 11, length=6, expected=expected)
        self.assertEqual((rc, data['bytes'], data['sha256'], data['matches']),
                         (0, 6, expected.lower(), True))
        self.assertEqual(self.read_only(checksum, 11, expected=expected)[1], 1)
        self.assertIsNone(self.read_only(checksum, 11)[0]['matches'])
        self.assertEqual(self.read_only(checksum, 12)[1], 3)
        with self.assertRaisesRegex(Bloqueo, 'invalid_sha256'):
            validar_checksum(11, expected=expected + '\n')
        for n in (0, 12, True):
            with self.assertRaisesRegex(Bloqueo, 'invalid_bytes'):
                validar_checksum(11, length=n)

    def test_surface_short_read_and_eio(self):
        self.image.write_bytes(b'1234567890')
        data, rc = self.read_only(barrer, 10, chunk=4)
        self.assertEqual((rc, data['read_bytes'], data['proves_capacity']), (0, 10, False))
        data, rc = self.read_only(barrer, 11, chunk=4)
        self.assertEqual((rc, data['read_bytes'], data['errors'][0]['kind']), (3, 8, 'short'))
        f = io.BytesIO(b'1234')
        with patch.object(f, 'read', side_effect=OSError(errno.EIO, 'test')):
            data, rc = barrer(f, 4)
        self.assertEqual((rc, data['verdict'], data['errors'][0]['kind']), (1, 'negative', 'eio'))

    def test_fat32_verified_listing_and_divergence(self):
        payload = fixtures_m1.fat(self.image)
        data, rc = self.read_only(fat32, fixtures_m1.SIZE)
        self.assertEqual((rc, data['verified'], data['hidden_sectors'], data['output']),
                         (0, True, 8192, None))
        self.assertEqual(data['files'], [{'path': 'DWIN_SET/CONFIG.CFG',
                          'bytes': len(payload), 'sha256': sha256(payload).hexdigest()}])
        fixtures_m1.fat(self.image, divergent=True)
        data, rc = self.read_only(fat32, fixtures_m1.SIZE)
        self.assertEqual((rc, data['reason']), (1, 'fat32_divergent'))

    def test_fat32_offset_and_truncation(self):
        fixtures_m1.fat(self.image)
        with self.image.open('rb') as f:
            stream = io.BytesIO(bytes(4096) + f.read(200000))
        stream.truncate(4096 + 512)
        data, rc = fat32(stream, 4096 + fixtures_m1.SIZE, sector=4096, offset=4096)
        self.assertEqual((rc, data['reason']), (3, 'image_read_incomplete'))
        with self.assertRaisesRegex(Bloqueo, 'fat_offset'):
            validar_fat32(fixtures_m1.SIZE, sector=4096, offset=512)

    def test_fat32_rejects_directory_start_at_end_of_chain(self):
        fixtures_m1.fat(self.image)
        with self.image.open('r+b') as f:
            for sector in (0, 6):
                f.seek(sector * 512 + 44)
                f.write(struct.pack('<I', 0x0FFFFFFF))
        data, rc = self.read_only(fat32, fixtures_m1.SIZE)
        self.assertEqual((rc, data['reason']), (1, 'fat32_chain_or_crosslink'))


class PureTests(unittest.TestCase):
    def test_exact_confirmation_and_serial_failure_precedence(self):
        self.assertTrue(confirmar_frase('TEST', 'ñ.raw', 512, ' TEST ñ.raw 512\n'))
        self.assertFalse(confirmar_frase('TEST', 'ñ.raw', 512, 'test ñ.raw 512'))
        self.assertEqual(veredicto('FORGE_OK\nKernel panic', marca='FORGE_OK')[1], 1)
        self.assertEqual(veredicto('\x1b[31mFORGE_OK', marca='FORGE_OK')[1], 0)
        self.assertEqual(veredicto('quiet', marca='FORGE_OK')[1], 3)

    def test_catalogs_format_and_per_call_language(self):
        self.assertEqual(set(i18n.leer('es')), set(i18n.leer('en')))
        self.assertEqual(i18n.t('m1.blocked', 'fallback', lang='en', reason='test'),
                         'Operation blocked: test')
        self.assertEqual(i18n.t('m1.blocked', 'fallback', lang='es', reason='test'),
                         'Operación bloqueada: test')


if __name__ == '__main__':
    unittest.main()
