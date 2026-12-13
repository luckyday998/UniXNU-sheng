#!/usr/bin/env python3
"""Remove the boot-time colour markers painted by the XNU entry probes.

The probes paint a blue square at the kernel entry and a magenta square just
before the MMU is enabled.  They were useful while bringing the port up, but on
a working device they only add stray rectangles to the boot screen.  The probe
caves are kept (they still branch through), only the drawing is dropped.
"""
import base64
import sys
from pathlib import Path

OLD = base64.b64decode("ICAgIDE6ICIudGV4dFxuLmdsb2JhbCBfc3RhcnRcbl9zdGFydDpcbiIgKyBQQUlOVC5mb3JtYXQoYXJncz0neDAnLCB4b2ZmPTEzNiwgeW9mZj0xMzYsIGxvPScweDAwRkYnLCBoaT0nMHhGRjAwJykgKyAiICBiIHRhcmdldFxuIiwKICAgIDI6ICIudGV4dFxuLmdsb2JhbCBfc3RhcnRcbl9zdGFydDpcbiIgKyBQQUlOVC5mb3JtYXQoYXJncz0neDIwJywgeG9mZj0xMzYsIHlvZmY9MjcyLCBsbz0nMHgwMEZGJywgaGk9JzB4RkZGRicpCiAgICAgICArICIgIG1zciBTQ1RMUl9FTDEsIHgwXG4gIGIgdGFyZ2V0XG4iLAo=").decode()
NEW = base64.b64decode("ICAgIDE6ICIudGV4dFxuLmdsb2JhbCBfc3RhcnRcbl9zdGFydDpcbiAgYiB0YXJnZXRcbiIsCiAgICAyOiAiLnRleHRcbi5nbG9iYWwgX3N0YXJ0XG5fc3RhcnQ6XG4gIG1zciBTQ1RMUl9FTDEsIHgwXG4gIGIgdGFyZ2V0XG4iLAo=").decode()

path = Path(sys.argv[1]) / 'scripts' / 'patch-xnu-entry-probe.py'
text = path.read_text()
if NEW in text:
    print('strip-probes: already applied')
    raise SystemExit(0)
if OLD not in text:
    sys.exit('strip-probes: probe source block not found in %s' % path)
path.write_text(text.replace(OLD, NEW, 1))
print('strip-probes: entry probe painting removed')
