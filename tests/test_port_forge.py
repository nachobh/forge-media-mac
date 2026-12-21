from pathlib import Path
import contextlib
import hashlib
import io
import json
import tempfile
import unittest
from unittest.mock import patch

from core import cli_forge as cli


class CliTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name).resolve() / 'café & test.img'
        raw = bytearray(2048)
        raw[450] = 0x0c
        raw[454:462] = b'\x01\0\0\0\x02\0\0\0'
        raw[510:512] = b'\x55\xaa'
        self.payload = bytes(raw)
        self.path.write_bytes(self.payload)

    def invoke(self, *args, as_json=True):
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            rc = cli.main([*args, *(['--json'] if as_json else [])])
        data = json.loads(stdout.getvalue()) if as_json and stdout.getvalue() else stdout.getvalue()
        return rc, data, stderr.getvalue()

    def test_barriers_before_opening(self):
        with patch.object(cli, 'adapter') as opener:
            for args, reason in (
                (['--tipo', 'analizar', '--dispositivo', '/dev/disk0'], 'device_blocked'),
                (['--tipo', 'checksum', '--dry-run', '--imagen', str(self.path), '--dispositivo=X'], 'device_blocked'),
                (['--tipo', 'analizar'], 'image_required'),
                (['--tipo', 'fat32', '--dry-run', '--imagen', str(self.path), '--salida', 'out'], 'output_blocked'),
            ):
                rc, data, _ = self.invoke(*args)
                self.assertEqual((rc, data['reason']), (2, reason))
            opener.assert_not_called()

    def test_registry_and_translation(self):
        expected = set('herramientas analizar superficie checksum clonar fat32 medir recortar disenar formatear imagen importar vbr instalar menus iso expandir agregar qemu matriz grabar ext4 editar'.split())
        rc, data, _ = self.invoke()
        self.assertEqual((rc, set(data['modes'])), (0, expected))
        for mode, status in data['modes'].items():
            if status != 'implemented':
                rc, result, english = self.invoke('--tipo', mode, '--lang', 'en')
                _, _, spanish = self.invoke('--tipo', mode, '--lang', 'es')
                self.assertEqual((rc, result['reason']), (2, status))
                self.assertNotEqual(english, spanish)
        self.assertEqual(self.invoke('--tipo', 'analiszar')[1]['reason'], 'mode_unknown')

    def test_raw_checks_and_geometry(self):
        base = ('--imagen', str(self.path))
        def mode(name, *args):
            return self.invoke(*base, '--tipo', name, *args)
        digest = hashlib.sha256(self.payload[:32]).hexdigest()
        self.assertEqual(mode('checksum', '--bytes', '32', '--esperar', digest)[0], 0)
        self.assertEqual(mode('checksum', '--bytes', '32', '--esperar', '0' * 64)[0], 1)
        self.assertEqual(mode('checksum', '--bytes', '2049')[0], 2)
        self.assertFalse(mode('superficie')[1]['proves_capacity'])
        rc, data, _ = mode('analizar')
        self.assertEqual(rc, 0)
        self.assertFalse(data['external']['available'])
        self.assertEqual(data['table'], 'dos')
        self.assertEqual(mode('disenar')[0], 0)
        self.assertEqual(mode('analizar', '--sector', '4096')[0], 1)
        self.assertEqual(mode('disenar', '--sector', '4096')[0], 2)
        self.assertEqual(self.path.read_bytes(), self.payload)

    def test_dry_read_plan(self):
        with patch.object(cli.extras_rescate, 'fat32') as read:
            rc, text, _ = self.invoke('--tipo', 'fat32', '--imagen', str(self.path), '--dry-run', as_json=False)
        self.assertEqual(rc, 0)
        self.assertIn('Solo lectura', text)
        self.assertNotIn('mcopy', text)
        read.assert_not_called()
