"""Shared portable constants and argument validation (no device I/O)."""
from .extras_seguridad import Bloqueo

CHUNK = 1024 * 1024


def fallo(reason):
    raise Bloqueo(reason)


def validar_geometria(size, sector):
    if type(size) is not int or size < 0 or type(sector) is not int or sector not in (512, 4096):
        fallo('invalid_geometry')
