#!/usr/bin/env python3
"""UniXNU safety patch for Sharky WoA payload generator.

The shared ESP (partition 30) holds UniXNU menu/config and its payloads.
Upstream generate_payload.py embeds DISKPART FORMAT commands for ESP in two places.
Remove both so PE generation can never format it; all other steps stay intact.
"""
import sys
from pathlib import Path

p = Path(sys.argv[1])
s = p.read_text(encoding="utf-8")
primary = ('    esp_format_cmd = (\n'
           '        "  echo format fs=fat32 quick label=WINESP\\n"\n'
           '        if mode == "dual"\n'
           '        else "  echo format fs=fat quick label=WINESP\\n"\n'
           '    )')
assert s.count(primary) == 2, ("primary ESP format block count", s.count(primary))
s = s.replace(primary, '    # UniXNU SAFE PATCH: never format the shared UniXNU ESP.\n    esp_format_cmd = ""')
fallback = '      echo format fs=fat quick label=WINESP\n'
assert s.count(fallback) == 2, ("fallback ESP format line count", s.count(fallback))
s = s.replace(fallback, '')
assert "echo format fs=fat" not in s.lower()
assert "echo format fs=fat32" not in s.lower()
p.write_text(s, encoding="utf-8")
print("SAFE_ESP_PATCH_OK: removed primary and fallback ESP format commands; ESP remains untouched")