#!/usr/bin/env bash
set -euo pipefail
if (( BASH_VERSINFO[0] < 4 )); then
  printf '%s\n' 'Se requiere Bash moderno / Modern Bash is required (brew install bash).' >&2
  exit 2
fi
root=$(CDPATH='' cd -P -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
if ! command -v python3.13 >/dev/null 2>&1; then
  printf '%s\n' 'Se requiere Python 3.13 / Python 3.13 is required.' >&2
  exit 2
fi
exec python3.13 -I -X utf8 "$root/core/cli_forge.py" "$@"
