#!/usr/bin/env python3
"""Give NBFunctionConstant the -required getter Apple's MTLFunctionConstant declares.

Weather (and every VFX/SceneKit client) reads MTLFunctionConstant.required; the bridge
object declared it with getter=isRequired, so -required hit doesNotRecognizeSelector and
aborted the app (Weather-*.ips: '-[NBFunctionConstant required]: unrecognized selector').
"""
import sys
from pathlib import Path


def main():
    root = Path(sys.argv[1] if len(sys.argv) > 1 else "UniXNU")
    path = root / "drivers/AdrenoMetal/NativeBridgeMetalFrontend.mm"
    text = path.read_text()
    before = "@property(nonatomic,getter=isRequired) BOOL required;"
    after = "@property(nonatomic) BOOL required;   // getter must be -required (MTLFunctionConstant), VFX calls it"
    if after in text:
        print("function constant: already patched", path)
        return
    if before not in text:
        sys.exit("function constant: anchor not found in %s" % path)
    path.write_text(text.replace(before, after, 1))
    print("function constant: -required exported from", path)


if __name__ == "__main__":
    main()
