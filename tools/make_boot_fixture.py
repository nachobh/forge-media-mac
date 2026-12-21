#!/usr/bin/env python3
"""Generate a 1.44 MiB BIOS RAW that emits a marker on COM1 and halts."""
import argparse
from pathlib import Path
import struct

DEFAULT = Path(__file__).resolve().parents[1] / 'tests/fixtures/boot-serial.img'


def boot_image(marker=b'FORGE_PORT_OK\r\n'):
    # 16-bit real mode, BIOS loads the first sector at 0000:7c00.
    start = bytes.fromhex('fa 31 c0 8e d8 fc')  # cli; xor ax,ax; mov ds,ax; cld
    uart = bytes.fromhex('ba fb 03 b0 80 ee ba f8 03 b0 01 ee 42 30 c0 ee ba fb 03 b0 03 ee')
    # Load address of message; transmit each byte when COM1 can accept it.
    loop = bytes.fromhex('ac 84 c0 74 12 88 c4 ba fd 03 ec a8 20 74 fb ba f8 03 88 e0 ee eb e9 f4 eb fd')
    prefix = start + uart + b'\xbe'
    code = prefix + struct.pack('<H', 0x7c00 + len(prefix) + 2 + len(loop)) + loop + marker + b'\0'
    if len(code) > 510:
        raise ValueError('marker too long')
    return (code.ljust(510, b'\0') + b'\x55\xaa').ljust(1440 * 1024, b'\0')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=DEFAULT)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    if args.check:
        if args.output.read_bytes() != boot_image():
            parser.error('boot fixture differs from generator')
    else:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_bytes(boot_image())
    print(args.output)


if __name__ == '__main__':
    main()
