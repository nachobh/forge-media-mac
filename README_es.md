[English](README.md) · Español

# Forge Media for macOS 0.1.0

## Proyectos hermanos

- Forge Media: [Linux](https://github.com/nachobh/forge-media/blob/main/README_es.md), [win](https://github.com/nachobh/forge-media-win/blob/main/README_es.md).
- Generic Auditor: [Linux](https://github.com/nachobh/generic-auditor/blob/main/README_es.md), `nachobh/generic-auditor-win` (publicación pendiente), `nachobh/generic-auditor-mac` (publicación pendiente).

## Uso

Usa Bash moderno de Homebrew y Python 3.13 en Intel o Apple Silicon. Indica en `FORGE_QEMU_BIN` la ruta absoluta de un ejecutable QEMU x86-64 de confianza (en Apple Silicon emula x86 mediante TCG, no HVF). No utiliza `diskutil` ni `hdiutil`.

```bash
brew install bash python@3.13  # incluye qemu si quieres probar el arranque
export PATH="$(brew --prefix python@3.13)/bin:$PATH"
"$(brew --prefix bash)/bin/bash" ./forge_media.sh --lang es --tipo analizar --imagen ./sample.raw --json
export FORGE_QEMU_BIN="$(brew --prefix qemu)/bin/qemu-system-x86_64"
"$(brew --prefix bash)/bin/bash" ./forge_media.sh --tipo qemu --imagen tests/fixtures/boot-serial.img --como disco --bus ide --marca FORGE_PORT_OK --segundos 10 --json
```

`--lang es|en` tiene prioridad sobre `FORGE_LANG`; el idioma por defecto es español. Sin argumentos se muestra el menú de consola (lista de modos si no es interactiva). El registro distingue modos desconocidos, pendientes en el original y fuera de alcance. `--json` conserva las claves de esquema y los códigos de motivo; los diagnósticos van a stderr.

Solo se admiten ficheros regulares. `--imagen` es obligatoria en modos con destino. `--dispositivo` se bloquea incluso en simulación o como administrador. No monta, ni admite rutas de dispositivos, UNC, enlaces, puntos de reanálisis o elevación. Usa una imagen RAW local (o una imagen local de CD con QEMU); no hay conversión de contenedores. `--dry-run` valida únicamente el plan y los metadatos: no lee contenido ni ejecuta QEMU.

QEMU arranca sin ventana ni red, con una copia privada verificada o no arranca. El disco usa `-boot c` y RAW/IDE/snapshot; el CD usa `-boot d` y RAW/IDE/solo lectura. `--como auto` selecciona CD para `.iso` y disco en el resto. `--marca` es una expresión regular opcional para una señal serial distintiva. Un fallo de arranque explícito prevalece sobre la marca. Ver una ventana no aporta evidencia suficiente. Sin UEFI, invitado ARM ni arranque directo del kernel. Usa un ejecutable QEMU de confianza e imágenes que tengas permiso para arrancar; no es un aislamiento de seguridad contra invitados hostiles.

Códigos: `0` éxito (simulación: solo plan validado), `1` resultado negativo demostrado, `2` uso/bloqueo/no disponible, `3` evidencia insuficiente.

## Modos v1

| Modo | Estado | Detalle |
|---|---|---|
| `herramientas` | Disponible | Capacidades de la plataforma y disponibilidad de QEMU. |
| `analizar` | Disponible | MBR/EBR/GPT y CRC en RAW; sectores de 512/4096 bytes; `external.available=false`. |
| `superficie` | Disponible | Lee toda la imagen RAW; no certifica capacidad física. |
| `checksum` | Disponible | SHA-256 de toda la imagen o un prefijo; comparación opcional con un digest de confianza. |
| `clonar` | rc 2 | Sin backend de rescate y mapa validado. |
| `fat32` | Disponible | Listado y verificación de solo lectura; `--salida` está bloqueado. |
| `medir` | rc 2 | Sin prueba de capacidad física. |
| `recortar` | rc 2 | Sin informe de capacidad validado. |
| `disenar` | Disponible | Diseño declarativo; nunca aplica el texto `sfdisk` generado. |
| `formatear` | rc 2 | El port no formatea. |
| `imagen` | rc 2 | Sin extracción por rango. |
| `importar` | rc 2 | No se escriben imágenes. |
| `vbr` | rc 2 | Sin lector ni editor VBR independiente. |
| `instalar` | rc 2 | No se instalan cargadores. |
| `menus` | rc 2 | Sin escritura de menús de arranque. |
| `iso` | rc 2 | Sin instalación ISO; qemu admite CD. |
| `expandir` | rc 2 | No se redimensionan imágenes. |
| `agregar` | rc 2 | Sin flujo multiboot. |
| `qemu` | Disponible | BIOS x86 opcional mediante TCG; disco/CD local por IDE; ver abajo. |
| `matriz` | rc 2 | Sin matriz ni captura QMP. |
| `grabar` | rc 2 | No se accede a discos físicos. |
| `ext4` | rc 2 | Pendiente en el original. |
| `editar` | rc 2 | Pendiente en el original. |

## Validación

Suite portable y comprobaciones del lanzador ejecutadas en Linux. QEMU real 10.0.13 en Linux arrancó el RAW sintético: rc 0 con la marca serial correcta y rc 3 sin la marca buscada; no cambió el SHA-256 del origen. Es evidencia del adaptador POSIX, no certificación macOS. Un CD sintético El Torito también devolvió rc 0 en Linux, sin cambiar el hash del origen. Pendientes las celdas nativas macOS Intel y Apple Silicon.

```text
python3 -m compileall -q core tests tools vendor
python3 -m unittest discover -s tests
python3 core/cli_forge.py --comprobar
python3 vendor/i18n.py --comprobar
python3 tools/make_boot_fixture.py --check
python3 tools/sync_upstream.py --check --source /path/to/forge-media
```

## Licencia

Apache-2.0. Se conservan [LICENSE](LICENSE) y [NOTICE](NOTICE) del original. El código vendorizado está fijado en `upstream.lock` con parches revisados y `tools/sync_upstream.py --check`.
