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


def rep(text, before, after, name):
    if text.count(before) != 1:
        sys.exit('usb-switch2: %s anchor found %d times' % (name, text.count(before)))
    return text.replace(before, after)

BEFORE2 = '''void setCoreRole(int role) {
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
    barrier();
    IOSleep(100);
    *gctl = *gctl & ~(1u << 11);
    barrier();
    *gctl = (*gctl & ~(3u << 12)) | (role == kRoleHost ? 1u : 2u) << 12;
    barrier();
    if (role == kRoleHost) {
        // What a stock host initialisation writes on this core and we never did: the core's own event interrupt masked so only
        // the xHCI line drives the driver, the non-terminating retry on an IN transaction error, the high-speed resume op mode,
        // and no RAM clock gating on a DWC_usb31 2.00a (a CSR read during the gating times out, STAR 4846132).
        gGlobals.va[0x408 / 4] = gGlobals.va[0x408 / 4] | (1u << 31);
        gGlobals.va[0x12c / 4] = gGlobals.va[0x12c / 4] | (1u << 14);
        gGlobals.va[0x11c / 4] = gGlobals.va[0x11c / 4] | (1u << 10);
        if ((gGlobals.va[0x120 / 4] >> 16) == 0x3331u && gGlobals.va[0x1a0 / 4] >= 0x3230302au) *gctl = *gctl & ~(1u << 0);
        barrier();
    }
    // snps,dis_u2_susphy_quirk, snps,dis_enblslpm_quirk, as in the device reset.
    gGlobals.va[0x200 / 4] = gGlobals.va[0x200 / 4] & ~(1u << 6 | 1u << 8);
    gGlobals.va[0x2c0 / 4] = gGlobals.va[0x2c0 / 4] & ~(1u << 17);
    barrier();
    gCoreRole = role;
    gDeviceStackAllowed = role == kRoleDevice;
    repeater(false, role == kRoleHost);
}'''
AFTER2 = '''void setCoreRole(int role) {
    if (gCoreRole == role) return;
    volatile uint32_t *gctl = gGlobals.va + 0x110 / 4;
    QcomDwc3Nub::route(nullptr);
    if (role == kRoleHost) {
        // dwc3_qcom host switch in this order: mask the core event interrupt, stop the device controller, clear the
        // QSCRATCH VBUS/session overrides before the reset, then reset the device side. The xHCI command ring works
        // without this, but every transfer on the wire ends in a transaction error.
        gGlobals.va[0x408 / 4] = gGlobals.va[0x408 / 4] | (1u << 31);
        volatile uint32_t *dctl = gGlobals.va + 0x704 / 4;
        volatile uint32_t *dsts = gGlobals.va + 0x70c / 4;
        *dctl = *dctl & ~((1u << 31) | (0xfu << 5));
        barrier();
        for (unsigned i = 0; i < 100 && !(*dsts & (1u << 22)); ++i) IOSleep(1);
        vbusOverride(false);
        *dctl = (*dctl & ~((1u << 31) | (0xfu << 5))) | (1u << 30);
        barrier();
        for (unsigned i = 0; i < 250 && (*dctl & (1u << 30)); ++i) IOSleep(1);
        IOSleep(50);
    }
    const uint32_t ip = gGlobals.va[0x120 / 4] >> 16, ver = gGlobals.va[0x1a0 / 4];
    // dwc3_soft_reset is skipped on DWC_usb31 >= 1.90a: only older cores are soft-reset across a role change.
    if (role != kRoleHost || ip == 0x5533u || (ip == 0x3331u && ver < 0x31393061u)) {
        *gctl = *gctl | 1u << 11;
        barrier();
        IOSleep(100);
        *gctl = *gctl & ~(1u << 11);
        barrier();
    }
    *gctl = (*gctl & ~(3u << 12)) | (role == kRoleHost ? 1u : 2u) << 12;
    barrier();
    if (role == kRoleHost) {
        // What a stock host initialisation writes on this core: the non-terminating retry on an IN transaction error,
        // the high-speed resume op mode, and no RAM clock gating on a DWC_usb31 2.00a (a CSR read during the gating
        // times out, STAR 4846132).
        gGlobals.va[0x12c / 4] = gGlobals.va[0x12c / 4] | (1u << 14);
        gGlobals.va[0x11c / 4] = gGlobals.va[0x11c / 4] | (1u << 10);
        if (ip == 0x3331u && ver == 0x3230302au) *gctl = *gctl & ~(1u << 0);
        barrier();
    }
    // snps,dis_u2_susphy_quirk, snps,dis_enblslpm_quirk, as in the device reset.
    gGlobals.va[0x200 / 4] = gGlobals.va[0x200 / 4] & ~(1u << 6 | 1u << 8);
    gGlobals.va[0x2c0 / 4] = gGlobals.va[0x2c0 / 4] & ~(1u << 17);
    barrier();
    if (role == kRoleHost) {
        for (unsigned i = 0; i < 100 && (gGlobals.va[0x118 / 4] & 0xfu) != 1u; ++i) IOSleep(1);
    }
    gCoreRole = role;
    gDeviceStackAllowed = role == kRoleDevice;
    repeater(false, role == kRoleHost);
}'''
PROP_BEFORE = '''        nub->setName("usb-host0");
        nub->setProperty("bus-number", zero);'''
PROP_AFTER = '''        nub->setName("usb-host0");
        nub->setProperty("bus-number", zero);
        // snps,usb2-lpm-disable: AppleUSBXHCI's hardware LPM lets USB 2.0 devices drop off the bus.
        nub->setProperty("UsbHostControllerUSB2LPMPolicy", (uint64_t)0, 32);'''
ENTER_BEFORE = '''    if (role == kRoleHost) {
        vbusOverride(false);
        enterHost();'''
ENTER_AFTER = '''    if (role == kRoleHost) {
        enterHost();'''

def main():
    text = PATH.read_text(encoding='utf-8')
    if text.count(BEFORE) != 1:
        sys.exit('usb-switch: anchor found %d times' % text.count(BEFORE))
    text = text.replace(BEFORE, AFTER)
    text = rep(text, BEFORE2, AFTER2, 'setCoreRole')
    text = rep(text, PROP_BEFORE, PROP_AFTER, 'lpm')
    text = rep(text, ENTER_BEFORE, ENTER_AFTER, 'enterRole')
    PATH.write_text(text, encoding='utf-8', newline='')
    print('usb-switch: patched %s' % PATH)

if __name__ == '__main__':
    main()
