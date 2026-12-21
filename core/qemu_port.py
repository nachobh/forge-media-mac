"""Headless BIOS x86 QEMU, isolated from the original image."""
from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import re
import signal
import stat
import struct
import subprocess
import sys
import tempfile
import threading

from vendor.extras_veredicto import veredicto

LIMIT = 1024 * 1024


class QemuError(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def executable(platform):
    if platform == 'win' and struct.calcsize('P') != 8:
        raise QemuError('qemu_arch')
    path = os.getenv('FORGE_QEMU_BIN', '')
    if (not path or not os.path.isabs(path) or not Path(path).is_file()
            or not os.access(path, os.X_OK)
            or (os.name == 'nt' and (path.startswith(('\\', '/'))
                                     or Path(path).suffix.lower() != '.exe'))):
        raise QemuError('dependency_missing')
    return path


def _trusted_tmp():
    if os.name == 'nt':
        # From CPython 3.13, mkdtemp's mode 0700 installs an owner/admin ACL.
        if sys.version_info < (3, 13):
            raise QemuError('private_copy_failed')
        home = os.getenv('LOCALAPPDATA')
        if not home or not os.path.isabs(home) or home.startswith(('\\', '/')):
            raise QemuError('private_copy_failed')
        return home
    root = Path(tempfile.gettempdir()).resolve(strict=True)
    for part in (*reversed(root.parents), root):
        st = part.stat()
        if (st.st_uid not in (0, os.geteuid()) or not stat.S_ISDIR(st.st_mode)
                or (st.st_mode & 0o022 and not st.st_mode & stat.S_ISVTX)):
            raise QemuError('private_copy_failed')
        # Descendants cannot be reached by other unprivileged users once an
        # owner-only directory protects the rest of the resolved chain.
        if sys.platform == 'linux' and st.st_uid == os.geteuid() and not st.st_mode & 0o077:
            break
    return root


def _stamp(stream):
    st = os.fstat(stream.fileno())
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


def _read_image(stream, length, dest=None):
    stream.seek(0)
    digest = hashlib.sha256()
    while length:
        data = stream.read(min(length, LIMIT))
        if not data:
            raise QemuError('private_copy_failed')
        digest.update(data)
        if dest is not None:
            dest.write(data)
        length -= len(data)
    return digest.digest()


@contextmanager
def _copy(source, open_image, directory, name):
    try:
        path = Path(directory) / name
        before = _stamp(source)
        with path.open('xb') as dest:
            digest = _read_image(source, before[2], dest)
        if _stamp(source) != before or _read_image(source, before[2]) != digest or _stamp(source) != before:
            raise QemuError('private_copy_failed')
        if os.name != 'nt':
            path.chmod(0o400)
    except OSError as exc:
        raise QemuError('private_copy_failed') from exc
    # Retain the checked copy while QEMU opens it by name. Windows adapter
    # holds no-delete/no-write handles on the entire path; POSIX has a 0700
    # directory under the checked temporary root.
    try:
        with open_image(path) as checked:
            if _stamp(checked)[2] != before[2] or _read_image(checked, before[2]) != digest:
                raise QemuError('private_copy_failed')
            yield
    except OSError as exc:
        raise QemuError('private_copy_failed') from exc


def _args(binary, como, memoria, name):
    drive = 'snapshot=on' if como == 'disco' else 'media=cdrom,readonly=on'
    return [binary, '-machine', 'pc,accel=tcg', '-m', str(memoria), '-nic', 'none',
            '-nodefaults', '-display', 'none', '-monitor', 'none', '-serial', 'stdio',
            '-no-reboot', '-boot', 'c' if como == 'disco' else 'd',
            '-drive', f'file={name},format=raw,if=ide,{drive}']


def _observe(args, directory, seconds):
    env = {key: os.environ[key] for key in ('SystemRoot', 'WINDIR') if key in os.environ}
    env.update(TEMP=directory, TMP=directory, TMPDIR=directory)
    flags = {'start_new_session': True} if os.name != 'nt' else {
        'creationflags': subprocess.CREATE_NO_WINDOW}
    capture = bytearray()
    overflow = threading.Event()
    reader_error = threading.Event()
    try:
        with subprocess.Popen(args, cwd=directory, env=env, shell=False, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **flags) as proc:
            def drain():
                try:
                    for block in iter(lambda: proc.stdout.read1(8192), b''):
                        if len(capture) + len(block) > LIMIT:
                            overflow.set()
                        capture.extend(block[:LIMIT - len(capture)])
                except OSError:
                    reader_error.set()

            reader = threading.Thread(target=drain, daemon=True)
            reader.start()
            timed_out = False
            try:
                proc.wait(timeout=seconds)
            except subprocess.TimeoutExpired:
                timed_out = True
            finally:
                if os.name != 'nt':
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                elif proc.poll() is None:
                    proc.kill()
                proc.wait()
                reader.join(timeout=3)
                if reader.is_alive():
                    raise QemuError('qemu_process')
            return bytes(capture).decode('utf-8', 'replace'), proc.returncode, timed_out, (
                overflow.is_set() or reader_error.is_set())
    except OSError as exc:
        raise QemuError('qemu_process') from exc


def run(image, *, path, como, bus, arch, uefi, marca, segundos, memoria, dry_run, platform, open_image):
    if arch not in ('x86_64', 'amd64') or uefi or como == 'kernel' or bus != 'ide':
        raise QemuError('qemu_arch')
    if not 1 <= segundos <= 600 or not 16 <= memoria <= 4096:
        raise QemuError('qemu_options')
    if marca is not None:
        try:
            if not marca or re.compile(marca, re.I).search('') is not None:
                raise ValueError
        except (ValueError, re.error, OverflowError, RecursionError) as exc:
            raise QemuError('qemu_options') from exc
    binary = executable(platform)
    if como == 'auto':
        como = 'cd' if path.lower().endswith('.iso') else 'disco'
    name = 'media.iso' if como == 'cd' else 'media.raw'
    args = _args(binary, como, memoria, name)
    result = {'como': como, 'bus': bus, 'arch': 'x86_64', 'firmware': 'bios',
              'boot': 'd' if como == 'cd' else 'c', 'private_copy': not dry_run,
              'argv': args}
    if dry_run:
        return result, 0
    try:
        with tempfile.TemporaryDirectory(prefix='forge-qemu-', dir=_trusted_tmp()) as directory:
            with _copy(image, open_image, directory, name):
                text, process_rc, timed_out, truncated = _observe(args, directory, segundos)
    except OSError as exc:
        raise QemuError('private_copy_failed') from exc
    verdict, rc = veredicto(text, marca=marca)
    if rc == 0 and (truncated or (process_rc and not timed_out)):
        verdict, rc = 'sin_evidencia_en_plazo', 3
    result.update(veredicto=verdict, qemu_rc=process_rc, timeout=timed_out, serial_incomplete=truncated)
    return result, rc
