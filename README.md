English · [Español](README_es.md)

# Forge Media for macOS 0.1.0

## Sibling projects

- Forge Media: [Linux](https://github.com/nachobh/forge-media/blob/main/README.md), [win](https://github.com/nachobh/forge-media-win/blob/main/README.md).
- Generic Auditor: [Linux](https://github.com/nachobh/generic-auditor/blob/main/README.md), `nachobh/generic-auditor-win` (publication pending), `nachobh/generic-auditor-mac` (publication pending).

## Usage

Use modern Homebrew Bash and Python 3.13 on Intel or Apple Silicon. Set `FORGE_QEMU_BIN` to the absolute path of a trusted QEMU x86-64 executable (on Apple Silicon it emulates x86 via TCG, not HVF). Neither `diskutil` nor `hdiutil` is used.

```bash
brew install bash python@3.13  # include qemu if you want to test boot
export PATH="$(brew --prefix python@3.13)/bin:$PATH"
"$(brew --prefix bash)/bin/bash" ./forge_media.sh --lang en --tipo analizar --imagen ./sample.raw --json
export FORGE_QEMU_BIN="$(brew --prefix qemu)/bin/qemu-system-x86_64"
"$(brew --prefix bash)/bin/bash" ./forge_media.sh --tipo qemu --imagen tests/fixtures/boot-serial.img --como disco --bus ide --marca FORGE_PORT_OK --segundos 10 --json
```

`--lang es|en` overrides `FORGE_LANG`; Spanish is the default. Run without arguments for the console menu (mode list if non-interactive). The registry distinguishes unknown modes, upstream-pending modes, and modes outside this port. `--json` keeps schema keys and reason codes stable; diagnostics go to stderr.

Only regular files are accepted. `--imagen` is required for target modes. `--dispositivo` is blocked even in dry runs or as administrator. No mounts, device paths, UNC paths, links, reparse points, or elevation. Supply a local RAW image (or a local CD image to QEMU); there is no container-format conversion. `--dry-run` validates only the plan and image metadata, never reads image content or runs QEMU.

QEMU starts headless and offline, with a verified private copy or no launch. The disk boots with `-boot c` and RAW/IDE/snapshot; the CD boots with `-boot d` and RAW/IDE/read-only. `--como auto` selects CD for `.iso`, disk otherwise. `--marca` is an optional operator-supplied regex for a distinctive serial line. An explicit boot failure wins over a marker. Window output alone is not evidence. No UEFI, ARM guest or direct kernel boot. Only use a trusted QEMU executable and images you are authorized to run; this is not a security sandbox for hostile guest images.

Exit codes: `0` success (dry run: validated plan only), `1` demonstrated negative, `2` usage/blocked/unavailable, `3` insufficient evidence.

## v1 modes

| Mode | Status | Detail |
|---|---|---|
| `herramientas` | Available | Platform capabilities and QEMU availability. |
| `analizar` | Available | RAW MBR/EBR/GPT and CRC; 512/4096-byte sectors; `external.available=false`. |
| `superficie` | Available | Reads the entire RAW image; does not prove device capacity. |
| `checksum` | Available | SHA-256 of the entire image or a prefix; optional trusted digest comparison. |
| `clonar` | rc 2 | No validated rescue backend and map. |
| `fat32` | Available | Read-only listing and validation; `--salida` is blocked. |
| `medir` | rc 2 | No physical capacity test. |
| `recortar` | rc 2 | No validated capacity report. |
| `disenar` | Available | Declarative partition design; never applies the generated `sfdisk` text. |
| `formatear` | rc 2 | The port does not format images. |
| `imagen` | rc 2 | No range extraction. |
| `importar` | rc 2 | Image writes are not supported. |
| `vbr` | rc 2 | No standalone VBR reader or editor. |
| `instalar` | rc 2 | Bootloader installation is not supported. |
| `menus` | rc 2 | No boot menu writer. |
| `iso` | rc 2 | No ISO installation; qemu accepts CDs. |
| `expandir` | rc 2 | Image resizing is not supported. |
| `agregar` | rc 2 | No multiboot pipeline. |
| `qemu` | Available | Optional BIOS x86 via TCG; local disk/CD over IDE; see below. |
| `matriz` | rc 2 | No matrix or QMP capture. |
| `grabar` | rc 2 | No physical disk access. |
| `ext4` | rc 2 | Pending upstream. |
| `editar` | rc 2 | Pending upstream. |

## Validation

Portable suite and launcher checks ran on Linux. Real QEMU 10.0.13 on Linux booted the synthetic RAW: rc 0 with the correct serial marker and rc 3 with a missing marker; the source SHA-256 stayed unchanged. This is evidence for the POSIX adapter, not macOS certification. A synthetic El Torito CD also returned rc 0 on Linux with its input hash unchanged. Native Intel and Apple Silicon macOS cells are pending.

```text
python3 -m compileall -q core tests tools vendor
python3 -m unittest discover -s tests
python3 core/cli_forge.py --comprobar
python3 vendor/i18n.py --comprobar
python3 tools/make_boot_fixture.py --check
python3 tools/sync_upstream.py --check --source /path/to/forge-media
```

## License

Apache-2.0. [LICENSE](LICENSE) and [NOTICE](NOTICE) are retained from upstream. `upstream.lock` pins the vendored code with reviewed patches and `tools/sync_upstream.py --check`.
