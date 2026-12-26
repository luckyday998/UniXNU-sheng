#!/usr/bin/env python3
"""Set the on-device unixnu partition bounds and matching macOS Data size for a dual-boot build.

The multiboot build checks the generated root image against [userdata].  In dual-boot
mode the image is written to the tail `unixnu` partition, not the original full-size
userdata.  This edits only the build-tree board.toml; the on-device GPT is changed
separately (and only after a verified backup).
"""
import argparse
from pathlib import Path
import tomllib

MACOS_OVERRIDE = 'os_overrides.macos-27.3-26C5035r.payload.runtime'
HEADER = '["os_overrides"."macos-27.3-26C5035r"."payload"."runtime"]'

def replace_in_section(lines, header, wanted):
    try:
        start = next(i for i, line in enumerate(lines) if line.strip() == header)
    except StopIteration:
        raise SystemExit(f'missing TOML section {header}')
    end = len(lines)
    for i in range(start + 1, len(lines)):
        s = lines[i].lstrip()
        if s.startswith('[') and not s.startswith('[['):
            end = i
            break
    for key, value in wanted.items():
        needle = f'"{key}" ='
        hits = [i for i in range(start + 1, end) if lines[i].lstrip().startswith(needle)]
        if len(hits) != 1:
            raise SystemExit(f'expected exactly one {key} in {header}, got {len(hits)}')
        old = lines[hits[0]]
        lines[hits[0]] = f'"{key}" = {value}' + ('\n' if old.endswith('\n') else '')
    return lines

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--board', default='board.toml', type=Path)
    ap.add_argument('--first-lba', required=True, type=int)
    ap.add_argument('--last-lba', required=True, type=int)
    ap.add_argument('--data-gib', required=True, type=int)
    a = ap.parse_args()
    if a.first_lba <= 0 or a.last_lba <= a.first_lba or a.last_lba > 2**32 - 1:
        raise SystemExit('invalid unixnu LBA bounds')
    if a.data_gib <= 0 or a.data_gib >= (a.last_lba - a.first_lba + 1) // (1024 * 1024 // 4):
        raise SystemExit('data-gib must be positive and smaller than unixnu')
    raw = a.board.read_text(encoding='utf-8')
    lines = raw.splitlines(keepends=True)
    lines = replace_in_section(lines, '["userdata"]', {'first_lba': a.first_lba, 'last_lba': a.last_lba})
    lines = replace_in_section(lines, HEADER, {'data_gib': a.data_gib})
    updated = ''.join(lines)
    board = tomllib.loads(updated)
    u = board['userdata']
    assert (u['first_lba'], u['last_lba']) == (a.first_lba, a.last_lba)
    assert board['os_overrides']['macos-27.3-26C5035r']['payload']['runtime']['data_gib'] == a.data_gib
    a.board.write_text(updated, encoding='utf-8', newline='\n')
    gib = (a.last_lba - a.first_lba + 1) * int(u.get('lba_bytes', 4096)) / 2**30
    print(f'dual-boot geometry: unixnu {a.first_lba}..{a.last_lba} ({gib:.3f} GiB), macos data_gib={a.data_gib}')

if __name__ == '__main__':
    main()