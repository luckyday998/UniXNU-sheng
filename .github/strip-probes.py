#!/usr/bin/env python3
"""Remove the boot-time colour markers painted by the XNU entry probes.

The probes paint a blue square at the kernel entry and a magenta square just
before the MMU is enabled.  They were useful while bringing the port up, but on
a working device they only add stray rectangles to the boot screen.  The probe
caves are kept (they still branch through), only the drawing is dropped.
"""
import re
import sys
from pathlib import Path

if len(sys.argv) < 2:
    sys.exit('usage: strip-probes.py <repo-root>')

path = Path(sys.argv[1]) / 'scripts' / 'patch-xnu-entry-probe.py'
text = path.read_text()
patched, count = re.subn(r"\s*\+ PAINT\.format\([^)]*\)", "", text)
if patched == text:
    if 'PAINT.format' not in text:
        print('strip-probes: already applied')
        raise SystemExit(0)
    sys.exit('strip-probes: PAINT.format calls not matched in %s' % path)
path.write_text(patched)
print('strip-probes: removed %d entry-probe PAINT calls' % count)
