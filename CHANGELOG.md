# Changelog

All notable changes are recorded here. This project follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [0.1.0]

### Added

- Read-only RAW inspection (MBR/EBR/GPT), full surface read, SHA-256, FAT32 listing and verification, and declarative partition design.
- Optional BIOS x86 QEMU over IDE: a checked private copy, disk snapshot or read-only CD, and serial evidence with failure precedence.
- Closed mode registry, English and Spanish UI, platform-specific launchers, and regression tests using synthetic images.

### Security

- Block physical-device arguments, device paths, links and unverified inputs; never elevate or mount an image.
