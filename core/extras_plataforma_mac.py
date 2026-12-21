"""Read-only local RAW access for Darwin and the Linux test host."""
from contextlib import ExitStack, contextmanager
import errno
import os
import re
import stat
import sys


if sys.platform == 'darwin':
    import ctypes as C

    class _StatFS64(C.Structure):
        # Public Darwin statfs ABI (XNU bsd/sys/mount.h, inode64 layout).
        _fields_ = [('bsize', C.c_uint32), ('iosize', C.c_int32),
                    ('counts', C.c_uint64 * 5), ('fsid', C.c_int32 * 2),
                    ('owner', C.c_uint32), ('kind', C.c_uint32),
                    ('flags', C.c_uint32), ('subtype', C.c_uint32),
                    ('names', C.c_char * (16 + 1024 * 2)), ('extended', C.c_uint32 * 8)]

    libc = C.CDLL(None, use_errno=True)
    # Intel exports the inode64 variant separately; arm64 only has inode64.
    _fstatfs = getattr(libc, 'fstatfs$INODE64', libc.fstatfs)
    _fstatfs.argtypes = [C.c_int, C.POINTER(_StatFS64)]
    _fstatfs.restype = C.c_int


def ensure_local(fd):
    if sys.platform == 'darwin':
        fs = _StatFS64()
        if _fstatfs(fd, C.byref(fs)) or not fs.flags & 0x1000:  # MNT_LOCAL
            raise _blocked()


def _blocked():
    return OSError(errno.EINVAL, 'unsafe or changed image path')


def _parts(path):
    path = os.fspath(path)
    if (not path or '\0' in path or '\\' in path or path.startswith('//')
            or re.match(r'^[A-Za-z]:', path)):
        raise _blocked()
    if not os.path.isabs(path):
        path = os.path.join(os.getcwd(), path)
    raw = path[1:].split('/')
    if raw[-1] in ('', '.') or '..' in raw:
        raise _blocked()
    parts = [piece for piece in raw if piece not in ('', '.')]
    folded = [piece.casefold() for piece in parts]
    if (folded[0] in ('dev', 'proc', 'sys') or folded[:2] == ['private', 'dev']):
        raise _blocked()
    return parts


def _key(st):
    return st.st_dev, st.st_ino


def _stamp(st):
    if not stat.S_ISREG(st.st_mode):
        raise _blocked()
    return _key(st), st.st_mode, st.st_size, st.st_mtime_ns, st.st_ctime_ns


def _directories(parts, stack):
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    fd = os.open('/', flags)
    stack.callback(os.close, fd)
    keys = [_key(os.fstat(fd))]
    for component in parts:
        fd = os.open(component, flags, dir_fd=fd)
        stack.callback(os.close, fd)
        keys.append(_key(os.fstat(fd)))
    return fd, keys


@contextmanager
def open_image(path):
    parts = _parts(path)
    dirs, leaf = parts[:-1], parts[-1]
    with ExitStack() as stack:
        parent, keys = _directories(dirs, stack)
        ensure_local(parent)
        stamp = _stamp(os.stat(leaf, dir_fd=parent, follow_symlinks=False))
        flags = os.O_NOFOLLOW | os.O_CLOEXEC
        if hasattr(os, 'O_PATH') and os.path.isdir('/proc/self/fd'):
            probe = os.open(leaf, os.O_PATH | flags, dir_fd=parent)
            stack.callback(os.close, probe)
            if _stamp(os.fstat(probe)) != stamp:
                raise _blocked()
            fd = os.open(f'/proc/self/fd/{probe}', os.O_RDONLY | os.O_CLOEXEC)
        else:
            fd = os.open(leaf, os.O_RDONLY | os.O_NONBLOCK | flags, dir_fd=parent)
        with os.fdopen(fd, 'rb') as stream:
            ensure_local(fd)

            def check():
                with ExitStack() as fresh:
                    current, current_keys = _directories(dirs, fresh)
                    if (current_keys != keys or _stamp(os.fstat(fd)) != stamp
                            or _stamp(os.stat(leaf, dir_fd=current, follow_symlinks=False)) != stamp):
                        raise _blocked()
            check()
            try:
                yield stream
            finally:
                check()
