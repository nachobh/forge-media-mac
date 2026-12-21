import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from core.extras_plataforma_mac import open_image


class MacAdapterTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.image = self.root / 'á & x.img'
        self.image.write_bytes(b'abc')

    def test_file_read_only(self):
        with open_image(self.image) as f:
            self.assertEqual(f.read(), b'abc')
            self.assertFalse(f.writable())

    def test_physical_paths_never_opened(self):
        with patch('core.extras_plataforma_mac.os.open') as rejected:
            for path in ('/dev/disk0', '/dev/rdisk0', '/private/dev/rdisk0', '//server/share.img', r'\\.\PhysicalDrive0'):
                with self.subTest(path=path), self.assertRaises(OSError), open_image(path):
                    self.fail('unexpected open')
            rejected.assert_not_called()

    def test_links(self):
        link = self.root / 'link'
        link.symlink_to(self.image)
        parent = self.root / 'parent'
        parent.symlink_to(self.root, target_is_directory=True)
        for path in (link, parent / self.image.name):
            with self.subTest(path=path), self.assertRaises(OSError), open_image(path):
                self.fail('unexpected open')

    def test_swap(self):
        with self.assertRaises(OSError), open_image(self.image) as file:
            self.image.rename(self.root / 'before')
            self.image.write_bytes(b'xyz')
            self.assertEqual(file.read(), b'abc')

    def test_changed_in_place(self):
        with self.assertRaises(OSError), open_image(self.image):
            self.image.write_bytes(b'abcd')

    def test_fifo_never_read(self):
        fifo = self.root / 'pipe'
        os.mkfifo(fifo)
        with self.assertRaises(OSError), open_image(fifo):
            self.fail('unexpected open')
