#!/usr/bin/env python3
"""Advertise MTLGPUFamilyApple5 on the Adreno Metal device.

Apple's OpenGL-on-Metal layer (AppleMetalOpenGLRenderer) only recognises Apple GPU
families: GLDDeviceRec::initWithDisplayMask asks supportsFamily(Apple7) then
supportsFamily(Apple5) and aborts with "Unknown GPU!!" when both answer NO, which takes
down every WKWebView/OpenGL client (Safari, NeteaseMusic, ...) on this port.
"""
import sys
from pathlib import Path


def main():
    root = Path(sys.argv[1] if len(sys.argv) > 1 else "UniXNU")
    path = root / "drivers/AdrenoMetal/bridge/NativeMetalCapabilities.rs"
    text = path.read_text()
    before = "[1001, 1002, 1003, 3001, 3002].contains(&arg)"
    after = "[1001, 1002, 1003, 1005, 3001, 3002].contains(&arg)"
    if after in text:
        print("gpu family: already patched")
        return
    if before not in text:
        sys.exit("gpu family: anchor not found in %s" % path)
    text = text.replace(before, after, 1)
    test_before = "for unsupported in [1004, 1005, 1009, 5001]"
    test_after = "for unsupported in [1004, 1009, 5001]"
    if test_before in text:
        text = text.replace(test_before, test_after, 1)
    path.write_text(text)
    print("gpu family: Apple5 advertised")


if __name__ == "__main__":
    main()
