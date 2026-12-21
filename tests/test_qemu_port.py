from contextlib import contextmanager
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from core import qemu_port as q
from core.cli_forge import adapter
from tools.make_boot_fixture import boot_image


class QemuPortTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name).resolve() / 'input, with spaces.img'
        self.path.write_bytes(b'original synthetic image')
        self.config = dict(path=str(self.path), como='disco', bus='ide', arch='x86_64',
                           uefi=False, marca='FORGE_PORT_OK', segundos=5, memoria=64,
                           dry_run=False, platform='mac', open_image=adapter())

    def run_port(self, **changes):
        with self.path.open('rb') as file, patch.object(q, 'executable', return_value='/app/qemu'):
            return q.run(file, **(self.config | changes))

    def test_disk_argv_and_private_copy(self):
        original = self.path.read_bytes()

        def observe(args, directory, seconds):
            self.assertEqual(seconds, 5)
            self.assertNotEqual(directory, str(self.path.parent))
            self.assertEqual((Path(directory) / 'media.raw').read_bytes(), original)
            self.assertEqual(args[args.index('-boot') + 1], 'c')
            self.assertEqual(args[args.index('-drive') + 1], 'file=media.raw,format=raw,if=ide,snapshot=on')
            self.assertEqual(args[args.index('-nic') + 1], 'none')
            return 'FORGE_PORT_OK\r\n', 0, False, False

        with patch.object(q, '_observe', side_effect=observe):
            data, rc = self.run_port()
        self.assertEqual((data['veredicto'], rc), ('arranque_verificado', 0))
        self.assertEqual(self.path.read_bytes(), original)

    def test_cd_dry_run_and_no_qemu(self):
        with patch.object(q, '_observe') as process, patch.object(q, '_copy') as copying:
            data, rc = self.run_port(como='cd', dry_run=True)
        process.assert_not_called()
        copying.assert_not_called()
        self.assertEqual((data['boot'], rc), ('d', 0))
        self.assertIn('file=media.iso,format=raw,if=ide,media=cdrom,readonly=on', data['argv'])

    def test_failure_over_marker_and_missing_evidence(self):
        for text, process_rc, timeout, incomplete, expected in (
            ('FORGE_PORT_OK\nKernel panic', 0, False, False, 1), ('', 0, True, False, 3),
            ('FORGE_PORT_OK', 0, False, True, 3), ('FORGE_PORT_OK', 1, False, False, 3),
            ('FORGE_PORT_OK', -9, True, False, 0),
        ):
            with self.subTest(text=text, expected=expected), patch.object(
                    q, '_observe', return_value=(text, process_rc, timeout, incomplete)):
                self.assertEqual(self.run_port()[1], expected)

    def test_unsupported_options(self):
        for options in ({'como': 'kernel'}, {'uefi': True}, {'arch': 'arm'}, {'bus': 'virtio'},
                        {'segundos': 0}, {'marca': '('}, {'marca': '.*'}):
            with self.subTest(**options), self.assertRaises(q.QemuError):
                self.run_port(**options)

    def test_win32_and_explicit_bin(self):
        with patch.object(q.struct, 'calcsize', return_value=4):
            with self.assertRaisesRegex(q.QemuError, 'qemu_arch'):
                q.executable('win')
        with patch.dict(q.os.environ, FORGE_QEMU_BIN='qemu-system-x86_64'):
            with self.assertRaisesRegex(q.QemuError, 'dependency_missing'):
                q.executable('mac')

    def test_no_launch_when_copy_cannot_be_verified(self):
        @contextmanager
        def wrong_copy(path):
            with self.path.open('rb') as file:
                yield file
                raise OSError('revalidation failed')

        @contextmanager
        def denied_copy(path):
            raise OSError('cannot open a stable copy')
            yield

        with patch.object(q, '_observe') as process, self.assertRaisesRegex(q.QemuError, 'private_copy_failed'):
            self.run_port(open_image=denied_copy)
        process.assert_not_called()
        with patch.object(q, '_observe', return_value=('', 0, False, False)), self.assertRaisesRegex(q.QemuError, 'private_copy_failed'):
            self.run_port(open_image=wrong_copy)

    def test_fixture_matches_generator(self):
        fixture = Path(__file__).parent / 'fixtures/boot-serial.img'
        self.assertEqual(fixture.read_bytes(), boot_image())
