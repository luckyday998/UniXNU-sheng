#!/usr/bin/env python3
"""Let client apps use XR10 pixel formats without making WindowServer pick a 64-bit scanout.

CAMetalLayer rejects MTLPixelFormatBGR10_XR_sRGB (555) / BGRA10_XR_sRGB (553) unless the
device reports supportsExtendedXR10Formats. The bridge forced that answer to 0 because
WindowServer would otherwise choose a 64bpp wide-gamut framebuffer this 8-bit scanout
chain cannot present (int-089: every swap refused). Apps like Weather still ask for XR10
(CLKUIMetalQuadView uses BGR10_XR_sRGB for extended color spaces), so keep the answer off
for the render server and Poster* processes, and report the device's real answer to the rest.
"""
import sys
from pathlib import Path


def main():
    root = Path(sys.argv[1] if len(sys.argv) > 1 else "UniXNU")
    path = root / "drivers/AdrenoMetal/NativeBridgeMetalFrontend.mm"
    text = path.read_text()
    before = 'if(!strcmp(name,"supportsExtendedXR10Formats") && (!strstr(getprogname(),"Poster") || !strcmp(getprogname(),"PosterBoard")))value=0;'
    after = (
        'if(!strcmp(name,"supportsExtendedXR10Formats")) {'
        ' const char *proc=getprogname();'
        ' if(!strcmp(proc,"WindowServer") || strstr(proc,"Poster")) value=0;'
        ' }'
    )
    if after in text:
        print("xr10 formats: already patched", path)
        return
    if before not in text:
        sys.exit("xr10 formats: anchor not found in %s" % path)
    path.write_text(text.replace(before, after, 1))
    print("xr10 formats: WindowServer/Poster* withheld, clients keep device answer in", path)


if __name__ == "__main__":
    main()
