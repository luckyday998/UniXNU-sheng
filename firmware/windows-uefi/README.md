# Windows 11 ARM64 UEFI payload for UniXNU multiboot

This directory vendors the unmodified SharkyWoA UEFI 12 GB payload used by the
third, Windows-only branch of the bare-metal selector. It is diagnostic/install
input until Windows and its drivers are actually installed.

## Provenance

- Project: https://github.com/SharkyWoA/UEFI-sheng (AGPL-3.0-or-later).
- Release mirror: https://github.com/SharkyWoA/SharkyWoA-sheng release v2.1.4.2.
- Source in release zip: dist/UEFI-sheng-12gb.img
- Source image size SHA-256: f94e725ab9d9c00cf344ad0e31be7330eff14c107505e0444812f04ce98d7153
  (matches dist/SHA256SUMS.txt inside the release).
- UEFI-sheng-12gb.img is an Android boot image whose first gzip member
  (offset 4096, compressed size 818493) expands to the 3,146,064-byte
  BootShim+Sharky UEFI payload.
- Extracted file: uefi-payload-windows-12gb.bin
  size 3146064, SHA-256 DD0390176B0D05938ED409BF0091E513729D5519A8A35A0D7006EDFFA4969F9E
- License text: LICENSE (GNU AGPL v3).

The original vendored boot image is kept next to the extracted payload for
provenance. build ci verifies the extracted payload SHA-256 before staging it
for pack-multiboot.py --windows-uefi. The payload is not used for ordinary
macOS or Android boots.
