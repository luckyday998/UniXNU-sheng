#!/usr/bin/env python3
"""Let client apps see XR10 pixel formats while WindowServer and Poster* keep 8-bit scanout.

CAMetalLayer rejects MTLPixelFormatBGR10_XR_sRGB (555) and BGRA10_XR_sRGB (553) unless the
device answers supportsExtendedXR10Formats. The bridge withholds XR10 from every process
because WindowServer would otherwise choose a 64bpp wide-gamut framebuffer this 8-bit
scanout chain cannot present (int-089: every swap refused). Weather's CLKUIMetalQuadView
still asks for BGR10_XR_sRGB / BGRA10_XR_sRGB in extended color spaces, so answer 1 for
ordinary client processes and keep 0 for the render server and Poster* processes.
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
        ' value=(!strcmp(proc,"WindowServer") || strstr(proc,"Poster")) ? 0 : 1;'
        ' }'
    )
    if after in text:
        print("xr10 formats: already patched", path)
        return
    if before not in text:
        sys.exit("xr10 formats: anchor not found in %s" % path)
    path.write_text(text.replace(before, after, 1))
    print("xr10 formats: WindowServer/Poster* withheld, clients report XR10 in", path)


if __name__ == "__main__":
    main()
