#!/usr/bin/env python3
"""Full host switch: stop the device controller and soft-reset it before handing the core to xHCI."""
import pathlib, sys

ROOT = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else 'device')
PATH = ROOT / 'drivers' / 'QcomDwc3' / 'QcomDwc3.cpp'

BEFORE = """void setCoreRole(int role) {
    if (gCoreRole == role) return;
    volatile uint32_t *gctl = gGlobals.va + 0x110 / 4;
    QcomDwc3Nub::route(nullptr);
    *gctl = *gctl | 1u << 11;
"""
AFTER = """void setCoreRole(int role) {
    if (gCoreRole == role) return;
    volatile uint32_t *gctl = gGlobals.va + 0x110 / 4;
    QcomDwc3Nub::route(nullptr);
    if (role == kRoleHost) {
        // A core leaving device mode still has its device controller running: stop it, wait for the halt and then
        // soft-reset the device side before the global soft reset. xHCI commands complete but every transfer on the
        // wire fails with a transaction error, so the data path is reset the way a stock host switch does.
        volatile uint32_t *dctl = gGlobals.va + 0x704 / 4;
        volatile uint32_t *dsts = gGlobals.va + 0x70c / 4;
        *dctl = *dctl & ~((1u << 31) | (0xfu << 5));
        barrier();
        for (unsigned i = 0; i < 100 && !(*dsts & (1u << 22)); ++i) IOSleep(1);
        *dctl = (*dctl & ~((1u << 31) | (0xfu << 5))) | (1u << 30);
        barrier();
        for (unsigned i = 0; i < 250 && (*dctl & (1u << 30)); ++i) IOSleep(1);
        IOSleep(50);
    }
    *gctl = *gctl | 1u << 11;
"""

def main():
    text = PATH.read_text(encoding='utf-8')
    if text.count(BEFORE) != 1:
        sys.exit('usb-switch: anchor found %d times' % text.count(BEFORE))
    text = text.replace(BEFORE, AFTER)
    PATH.write_text(text, encoding='utf-8', newline='')
    print('usb-switch: patched %s' % PATH)

if __name__ == '__main__':
    main()
