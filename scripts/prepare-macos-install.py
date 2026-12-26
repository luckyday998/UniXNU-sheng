#!/usr/bin/env python3
"""Prepare a fresh macOS Data seed and signed root windows for sheng packaging."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tomllib

DEVICE = Path(__file__).resolve().parents[1]
ROOT = Path(os.environ.get('UNIXNU_ROOT') or
            (DEVICE / tomllib.loads((DEVICE / 'board.toml').read_text())['package']['unixnu'])).resolve()
sys.path.insert(0, str(ROOT / 'scripts'))
from unixnu.cli import parser as cli_parser, prepare
from unixnu.config import Context
from unixnu.ipsw import Ipsw
from unixnu.userdata import disk_blocks, image_size

def pin_moving_branch_sources():
    """The FreeBSD lock records a branch tip; refresh it when that branch has moved."""
    lock_path = DEVICE / 'drivers/Ath12kWifi/tools/source-lock.json'
    try:
        lock = json.loads(lock_path.read_text())
    except (OSError, ValueError):
        return
    source = lock.get('freebsd')
    if not isinstance(source, dict):
        return
    if not source.get('ref') or not source.get('commit') or not source.get('url'):
        return
    ref = source['ref']
    try:
        result = subprocess.run(['git', 'ls-remote', source['url'], 'refs/heads/' + ref],
                                capture_output=True, text=True, check=True, timeout=180)
    except (subprocess.SubprocessError, OSError):
        return
    fields = result.stdout.split()
    if not fields or len(fields[0]) != 40 or fields[0] == source['commit']:
        return
    previous = source['commit']
    source['commit'] = fields[0]
    lock_path.write_text(json.dumps(lock, indent=2) + chr(10))
    print('pinned FreeBSD ' + ref + ' from ' + previous + ' to ' + fields[0])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reuse-policies', action='store_true', help='use the selected profile\'s signed root headers and public key')
    args = parser.parse_args()
    subprocess.run([sys.executable, str(DEVICE / 'scripts/extract-files.py'),
                    '--device', str(DEVICE)], check=True)
    pin_moving_branch_sources()
    subprocess.run([sys.executable, str(Path(__file__).resolve().parents[1] /
                                      'drivers/Ath12kWifi/tools/fetch-sources.py')], check=True)
    ctx = Context(cli_parser().parse_args(['build', 'kernel', '-D', str(Path(__file__).resolve().parents[1]),
                                      '--os', 'macos-27']))
    prepare(ctx, ['kernel'])
    source = Ipsw(ctx)
    runtime = ctx.work / 'runtime'
    runtime.mkdir(parents=True, exist_ok=True)
    seed = Path(ctx.args.data_ramdisk).expanduser().resolve() if ctx.args.data_ramdisk else runtime / 'data.dbr'
    if ctx.args.data_ramdisk and not seed.is_file():
        raise SystemExit(f'Preserved Data seed not found: {seed}')
    if not seed.exists():
        env_gib = os.environ.get('UNIXNU_DATA_GIB', '').strip()
        data_gib = env_gib or str(ctx.board['payload']['runtime']['data_gib'])
        if not data_gib.isdigit() or int(data_gib) <= 0:
            raise SystemExit('UNIXNU_DATA_GIB must be a positive integer GiB')
        print('macOS Data seed size: ' + data_gib + ' GiB')
        password = os.environ.get('UNIXNU_LAB_PASSWORD', '')
        if not password or '\0' in password:
            raise SystemExit('Set UNIXNU_LAB_PASSWORD to create the macOS administrator account')
        subprocess.run(['sudo', sys.executable, str(ROOT / 'scripts/make-macos-data-seed.py'),
                        str(source.disk_image('OS')), str(seed), '--gib',
                        data_gib, '--skip-setup',
                        '--user-stdin', '--auto-login'],
                       input=json.dumps({'name': 'unixnu', 'password': password}).encode(), check=True)
        subprocess.run(['sudo', 'chown', str(os.getuid()), str(seed)], check=True)
    policies = ctx.work / 'policies'
    shipped_policies = ctx.device / 'scripts/policies' / ctx.work.parent.name
    if args.reuse_policies:
        def has_policy_files(base):
            return all((base / window['name'] / name).is_file()
                       for window in ctx.board['userdata']['windows']
                       for name in ('manifest.header.bin', 'trusted-key.bin', 'verification.json'))
        if not has_policy_files(policies) and not has_policy_files(shipped_policies):
            raise SystemExit('Import the selected boot image policies with scripts/import-root-policies.py before reusing them')
        print('Reusing the selected profile signed root policy inputs.')
        return
    policies.mkdir(parents=True, exist_ok=True)
    for window in ctx.board['userdata']['windows']:
        name = window['name']
        image = source.disk_image(window['component'])
        raw = runtime / f'{name}.raw'
        size = image_size(image)
        try:
            with raw.open('wb') as output:
                for block in disk_blocks(image, size):
                    output.write(block)
            volume = ctx.board['root'][name.lower() + '_volume_uuid']
            subprocess.run([sys.executable, str(ROOT / 'scripts/make-root-policies.py'),
                            '--tree', str(ctx.tree), '--output', str(policies),
                            '--window', f'{name}={raw}:{volume}'], check=True)
        finally:
            raw.unlink(missing_ok=True)


if __name__ == '__main__':
    main()