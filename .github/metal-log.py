#!/usr/bin/env python3
"""Log Metal library loads safely (no ObjC object formatting).

The previous version passed error?*error to os_log with %@. Some callers pass an
uninitialized NSError**; formatting it crashed WindowServer via PAC. Never
format ObjC objects here and skip WindowServer entirely.
"""
import sys
from pathlib import Path


def main():
    root = Path(sys.argv[1] if len(sys.argv) > 1 else "UniXNU")
    path = root / "drivers/AdrenoMetal/NativeBridgeMetalFrontend.mm"
    text = path.read_text()
    if "NativeAdrenoMetal data library:" in text:
        print("metal-log-safe: already patched", path)
        return
    a = "dispatch_data_t mapped=dispatch_data_create_map(data,&bytes,&size);"
    b = " NSData *bytes=path?[NSData dataWithContentsOfFile:path options:NSDataReadingMappedIfSafe error:error]:nil;"
    c = " NSData *metallib=compileMetalSource(source,compileArguments(options),&warnings,&failure);"
    if a not in text or b not in text or c not in text:
        sys.exit("metal-log-safe: anchors missing in %s" % path)
    guard = 'if((getprogname()==0)||strcmp(getprogname(),"WindowServer")!=0) '
    text = text.replace(a, a + '\n ' + guard + 'os_log(OS_LOG_DEFAULT,"NativeAdrenoMetal data library: size=%zu caller=%p",size,__builtin_return_address(0));', 1)
    text = text.replace(b, b + '\n ' + guard + 'os_log(OS_LOG_DEFAULT,"NativeAdrenoMetal file library: %{public}s len=%lu caller=%p",path?path.fileSystemRepresentation:"(nil)",(unsigned long)bytes.length,__builtin_return_address(0));', 1)
    text = text.replace(c, c + '\n ' + guard + 'os_log(OS_LOG_DEFAULT,"NativeAdrenoMetal source library: src=%lu out=%ld fail=%ld caller=%p",(unsigned long)source.length,(long)(metallib?metallib.length:-1),(long)(failure?failure.length:-1),__builtin_return_address(0));', 1)
    path.write_text(text)
    print("metal-log-safe: safe library load diagnostics added in", path)


if __name__ == "__main__":
    main()
