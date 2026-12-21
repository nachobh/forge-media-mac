"""Forge Media portable read-only CLI."""
import argparse
import importlib
import json
import os
from pathlib import Path
import sys

# Script entry with -I or the Windows embeddable Python ._pth.
ROOT = Path(__file__).resolve().parents[1]
if __package__ in ('', None):
    sys.path.insert(0, str(ROOT))

from core import qemu_port
from vendor import extras_inspeccion as inspect
from vendor import extras_rescate, extras_tablas
from vendor.extras_seguridad import Bloqueo

VERSION = '0.1.0'
PLATFORM = 'win' if (ROOT / 'forge_media.cmd').is_file() else 'mac'
MODES = json.loads((ROOT / 'core/modos.json').read_text(encoding='utf-8'))
MESSAGES = {
    'description': ('Forge Media: inspección RAW de solo lectura.', 'Forge Media: read-only RAW inspection.'),
    'invalid_arguments': ('Argumentos no válidos; consulta --help.', 'Invalid arguments; see --help.'),
    'mode_unknown': ('Modo desconocido.', 'Unknown mode.'),
    'device_blocked': ('--dispositivo está bloqueado, también en simulación.', '--dispositivo is blocked, including dry runs.'),
    'image_required': ('Se requiere --imagen.', '--imagen is required.'),
    'image_blocked': ('Imagen inaccesible, no segura o modificada.', 'Image inaccessible, unsafe, or changed.'),
    'output_blocked': ('FAT32 solo lee; --salida está bloqueada.', 'FAT32 only reads; --salida is blocked.'),
    'dependency_missing': ('Configura FORGE_QEMU_BIN con la ruta absoluta del ejecutable.', 'Set FORGE_QEMU_BIN to the absolute executable path.'),
    'private_copy_failed': ('No se pudo garantizar una copia privada estable.', 'Could not guarantee a stable private copy.'),
    'qemu_process': ('No se pudo ejecutar o limpiar el proceso QEMU.', 'Could not execute or clean up the QEMU process.'),
    'qemu_arch': ('Solo QEMU BIOS x86 con IDE; no disponible en win32.', 'Only BIOS x86 QEMU over IDE; unavailable on win32.'),
    'qemu_options': ('Memoria (16–4096 MiB), plazo (1–600 s) o expresión de marca no válidos.', 'Invalid memory (16–4096 MiB), deadline (1–600 s), or marker expression.'),
    'invalid_geometry': ('Geometría de imagen no válida.', 'Invalid image geometry.'),
    'image_too_small': ('Imagen demasiado pequeña.', 'Image too small.'),
    'invalid_image_size': ('El tamaño debe ser múltiplo del sector.', 'Size must be a multiple of the sector size.'),
    'invalid_physical_sector': ('El sector físico no puede ser menor que el lógico.', 'Physical sector cannot be smaller than logical sector.'),
    'invalid_bytes': ('Prefijo --bytes fuera del fichero.', '--bytes prefix is outside the file.'),
    'invalid_sha256': ('--esperar requiere 64 dígitos hexadecimales.', '--esperar requires 64 hexadecimal digits.'),
    'fat_offset': ('Desplazamiento FAT32 no válido.', 'Invalid FAT32 offset.'),
    'dry_run': ('Plan validado; sin lectura de contenido ni ejecución externa.', 'Plan validated; no content read or external execution.'),
    'dry_fat': ('Solo lectura: listar y verificar FAT32 sin montar ni extraer.', 'Read only: list and verify FAT32 without mounting or extracting.'),
    'implemented': ('Disponible', 'Available'),
    'unavailable': ('No disponible', 'Unavailable'),
    'select': ('Modo (Intro para salir): ', 'Mode (Enter to exit): '),
    'path': ('Ruta de la imagen: ', 'Image path: '),
}
OPTIONS = {
    'analizar': {'sector'}, 'superficie': {'sector'}, 'checksum': {'sector', 'bytes', 'esperar'},
    'disenar': {'sector', 'sector_fisico'}, 'fat32': {'sector', 'offset', 'salida'},
    'qemu': {'como', 'bus', 'arch', 'uefi', 'marca', 'segundos', 'memoria', 'linux', 'initrd', 'cmdline'},
    'herramientas': set(),
}


class Usage(Exception):
    pass


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Usage('invalid_arguments')


def _base(lang):
    p = Parser(prog=f'forge_media.{"cmd" if PLATFORM == "win" else "sh"}', allow_abbrev=False,
               add_help=False, description=msg('description', lang))
    p.add_argument('--lang', choices=('es', 'en'))
    p.add_argument('--json', action='store_true')
    p.add_argument('--dry-run', action='store_true')
    p.add_argument('--tipo', metavar='MODO')
    p.add_argument('--imagen')
    p.add_argument('--dispositivo')
    p.add_argument('--version', action='store_true')
    p.add_argument('--comprobar', action='store_true')
    p.add_argument('--help', '-h', action='store_true')
    return p


def parser(lang):
    p = _base(lang)
    opts = p.add_argument_group('--tipo')
    fields = dict(sector=dict(type=int, choices=(512, 4096)), bytes=dict(type=int), esperar={},
                  sector_fisico=dict(type=int, choices=(512, 4096)), offset=dict(type=int), salida={},
                  como=dict(choices=('auto', 'cd', 'disco', 'kernel')), bus={}, arch={},
                  uefi=dict(action='store_true'), marca={}, segundos=dict(type=int), memoria=dict(type=int),
                  linux={}, initrd={}, cmdline={})
    for key, kwargs in fields.items():
        opts.add_argument('--' + key.replace('_', '-'), default=argparse.SUPPRESS, **kwargs)
    return p


def msg(code, lang):
    return MESSAGES[code][lang == 'en']


def emit(data):
    print(json.dumps(data, ensure_ascii=True, sort_keys=True))


def adapter():
    return importlib.import_module(f'core.extras_plataforma_{PLATFORM}').open_image


def registry_code(mode):
    if mode not in MODES:
        return 2
    return 0 if MODES[mode]['state'] == 'implemented' else 1


def tools():
    try:
        qemu_port.executable(PLATFORM)
    except qemu_port.QemuError as exc:
        qemu = {'available': False, 'reason': exc.code}
    else:
        qemu = {'available': True}
    return {'platform': PLATFORM, 'raw_read_only': True, 'physical_devices': False,
            'external': {'available': False}, 'qemu': qemu}


def dispatch(args, lang):
    mode = args.tipo
    fields = vars(args)
    if mode == 'fat32' and 'salida' in fields:
        raise Usage('output_blocked')
    if any((set(fields) & set.union(*OPTIONS.values())) - OPTIONS[mode]):
        raise Usage('invalid_arguments')
    if mode == 'herramientas':
        if args.imagen is not None:
            raise Usage('invalid_arguments')
        data = {} if args.dry_run else tools()
        return data, 0
    if not args.imagen:
        raise Usage('image_required')
    sector = fields.get('sector', 512)
    opener = adapter()
    with opener(args.imagen) as file:
        size = os.fstat(file.fileno()).st_size
        if mode == 'qemu':
            if any(key in fields for key in ('linux', 'initrd', 'cmdline')):
                raise Usage('qemu_arch')
            return qemu_port.run(file, path=args.imagen, como=fields.get('como', 'auto'),
                                 bus=fields.get('bus', 'ide'), arch=fields.get('arch', 'x86_64'),
                                 uefi=fields.get('uefi', False), marca=fields.get('marca'),
                                 segundos=fields.get('segundos', 120), memoria=fields.get('memoria', 512),
                                 dry_run=args.dry_run, platform=PLATFORM, open_image=opener)
        if mode in ('analizar', 'disenar'):
            inspect.validar_analizar(size, sector)
        if mode == 'disenar':
            if size < 3 * sector:
                raise Usage('image_too_small')
            physical = fields.get('sector_fisico')
            if physical is not None and physical < sector:
                raise Usage('invalid_physical_sector')
            if size % sector:
                raise Usage('invalid_image_size')
        if mode in ('superficie', 'checksum'):
            length, expected = fields.get('bytes'), fields.get('esperar')
            inspect.validar_checksum(size, length, expected)
        if mode == 'fat32':
            offset = fields.get('offset', 0)
            extras_rescate.validar_fat32(size, sector, offset)
        if args.dry_run:
            return {'size_bytes': size}, 0
        if mode == 'analizar':
            return inspect.analizar(file, size, sector)
        if mode == 'disenar':
            data, rc = extras_tablas.disenar(file, size, sector)
            data['physical_sector'] = physical
            return data, rc
        if mode == 'superficie':
            return inspect.barrer(file, size)
        if mode == 'checksum':
            return inspect.checksum(file, size, length, expected)
        return extras_rescate.fat32(file, size, sector, offset)


def error(code, lang, as_json, mode):
    if code in ('mode_pending', 'mode_out_of_scope'):
        detail = MODES[mode]['reason'][lang == 'en']
    else:
        detail = msg(code if code in MESSAGES else 'invalid_arguments', lang)
    print(f'{mode}: {detail}' if mode else detail, file=sys.stderr)
    if as_json:
        emit({'schema': 1, 'mode': mode, 'reason': code, 'rc': 2})
    return 2


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    lang = 'en' if os.getenv('FORGE_LANG') == 'en' else 'es'
    for index, value in enumerate(argv):
        if value in ('--lang', '--lang=en', '--lang=es'):
            candidate = value.split('=', 1)[1] if '=' in value else (argv[index + 1:index + 2] or [''])[0]
            if candidate in ('es', 'en'):
                lang = candidate
    as_json = '--json' in argv
    mode = None
    try:
        early, _ = _base(lang).parse_known_args(argv)
        mode = early.tipo
        if early.dispositivo is not None:
            raise Usage('device_blocked')
        if mode is not None:
            code = registry_code(mode)
            if code:
                raise Usage('mode_unknown' if code == 2 else MODES[mode]['state'])
        args = parser(lang).parse_args(argv)
        if args.help:
            parser(lang).print_help()
            print('  ' + ', '.join(MODES))
            return 0
        if args.version:
            print(f'forge-media-{PLATFORM} {VERSION}')
            return 0
        if args.comprobar:
            assert all(len(value) == 2 and all(value) for value in MESSAGES.values())
            assert set(OPTIONS) == {key for key in MODES if registry_code(key) == 0}
            assert all(len(MODES[key]['reason']) == 2 and all(MODES[key]['reason']) for key in MODES if registry_code(key))
            print('es/en: OK')
            return 0
        if mode is None:
            if args.imagen is not None or any(key in vars(args) for key in set.union(*OPTIONS.values())):
                raise Usage('invalid_arguments')
            if as_json:
                emit({'schema': 1, 'modes': {key: value['state'] for key, value in MODES.items()}})
            else:
                for key in MODES:
                    state = 'implemented' if registry_code(key) == 0 else 'unavailable'
                    print(f'{key}: {msg(state, lang)}')
                if sys.stdin.isatty() and sys.stdout.isatty():
                    mode = input(msg('select', lang)).strip()
                    if mode:
                        tokens = ['--tipo', mode, '--lang', lang] + (['--dry-run'] if args.dry_run else [])
                        if registry_code(mode) == 0 and mode != 'herramientas':
                            tokens.append('--imagen=' + input(msg('path', lang)))
                        return main(tokens)
            return 0
        data, rc = dispatch(args, lang)
    except Usage as exc:
        return error(str(exc), lang, as_json, mode)
    except Bloqueo as exc:
        return error(str(exc), lang, as_json, mode)
    except qemu_port.QemuError as exc:
        return error(exc.code, lang, as_json, mode)
    except OSError:
        return error('image_blocked', lang, as_json, mode)
    except (EOFError, KeyboardInterrupt):
        return 2
    if args.dry_run:
        data.update(dry_run=True, plan='read_only' if mode != 'qemu' else 'isolated_qemu')
    if as_json:
        emit({'schema': 1, 'mode': mode, **data, 'rc': rc})
    elif args.dry_run:
        print(msg('dry_run', lang))
        if mode == 'fat32':
            print(msg('dry_fat', lang))
        if mode == 'qemu':
            emit(data['argv'])
    elif mode == 'disenar':
        print(data['script'], end='')
        if data['errors']:
            print(json.dumps(data['details'], ensure_ascii=True), file=sys.stderr)
    else:
        print(json.dumps(data, ensure_ascii=True, indent=2))
    return rc


if __name__ == '__main__':
    raise SystemExit(main())
