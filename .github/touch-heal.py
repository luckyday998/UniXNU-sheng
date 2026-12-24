import hashlib, shutil, sys
from pathlib import Path
root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path('device')
dst = root / 'drivers' / 'ShengNovatekTouch'
src = Path(__file__).resolve().parent / 'touch'
for name in ('NvtTouchCore.c', 'NvtTouchCore.h'):
    target = dst / name
    if not target.exists():
        raise SystemExit('missing target ' + str(target))
    backup = target.with_name(name + '.orig')
    if not backup.exists():
        shutil.copy2(target, backup)
    shutil.copyfile(src / name, target)
    print('touch-heal', name, hashlib.sha256(target.read_bytes()).hexdigest())