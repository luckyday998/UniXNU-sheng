#!/usr/bin/env python3
"""usb-s (build S): host-only fixes without the ISR ring walk.
- set GCTL bit0 (DSBLCLKGTNG) on DWC_usb31 2.00a in host mode
- publish usb-gsnpsid / usb-gver
- decode xHCI events correctly and keep recent transfer events in thread context
- inspect slot 1 endpoint 0 context / transfer ring from hostStats (thread context only)
Usage: usb-s.py <device checkout root>"""
import sys

ROOT = sys.argv[1] if len(sys.argv) > 1 else 'device'
PATH = ROOT + '/drivers/QcomDwc3/QcomDwc3.cpp'
text = open(PATH, encoding='utf-8').read()

GLOBALS_ANCHOR = 'static const char *const kEvPKeys[8] = {"usb-evp0", "usb-evp1", "usb-evp2", "usb-evp3", "usb-evp4", "usb-evp5", "usb-evp6", "usb-evp7"};'
GLOBALS_ADD = GLOBALS_ANCHOR + '''
// build S: transfer completions. Event TRB: dword2 = completion code [31:24] and transfer length [23:0];
// dword3 = slot [31:24], endpoint [21:16], type [15:10].
static uint32_t gXfer[8], gXferLen[8], gXferPtr[8], gXferTotal, gCmdTotal;
static uint32_t gXhciInfo[12], gTrA[4], gTrD[4];
static const char *const kXferKeys[8] = {"usb-xf0", "usb-xf1", "usb-xf2", "usb-xf3", "usb-xf4", "usb-xf5", "usb-xf6", "usb-xf7"};
static const char *const kXferLenKeys[8] = {"usb-xl0", "usb-xl1", "usb-xl2", "usb-xl3", "usb-xl4", "usb-xl5", "usb-xl6", "usb-xl7"};
static const char *const kXferPtrKeys[8] = {"usb-xp0", "usb-xp1", "usb-xp2", "usb-xp3", "usb-xp4", "usb-xp5", "usb-xp6", "usb-xp7"};
static const char *const kXhciInfoKeys[12] = {"usb-xh-dcba", "usb-xh-dcbahi", "usb-xh-dooff", "usb-xh-rtoff", "usb-xh-slotlo", "usb-xh-slothi", "usb-xh-slot0", "usb-xh-slot1", "usb-xh-ep0", "usb-xh-ep0hi", "usb-xh-dq", "usb-xh-dqhi"};
static const char *const kTrAKeys[4] = {"usb-xh-tr0a", "usb-xh-tr1a", "usb-xh-tr2a", "usb-xh-tr3a"};
static const char *const kTrDKeys[4] = {"usb-xh-tr0d", "usb-xh-tr1d", "usb-xh-tr2d", "usb-xh-tr3d"};'''

PUBLISH_ANCHOR = '''        usbSet(kEvKeys[i], (unsigned long long)gEvLast[i], 32);
        usbSet(kEvPKeys[i], (unsigned long long)gEvLastP[i], 32);
    }
    usbSet("usb-irq-reg"'''
PUBLISH_NEW = '''        usbSet(kEvKeys[i], (unsigned long long)gEvLast[i], 32);
        usbSet(kEvPKeys[i], (unsigned long long)gEvLastP[i], 32);
    }
    usbSet("usb-gsnpsid", (unsigned long long)native_usb_stats[1], 32);
    usbSet("usb-gver", (unsigned long long)(gGlobals.va ? gGlobals.va[0x1a0 / 4] : 0), 32);
    usbSet("usb-xf-total", (unsigned long long)gXferTotal, 32);
    usbSet("usb-cmd-total", (unsigned long long)gCmdTotal, 32);
    for (unsigned i = 0; i < 8; ++i) {
        usbSet(kXferKeys[i], (unsigned long long)gXfer[i], 32);
        usbSet(kXferLenKeys[i], (unsigned long long)gXferLen[i], 32);
        usbSet(kXferPtrKeys[i], (unsigned long long)gXferPtr[i], 32);
    }
    for (unsigned i = 0; i < 12; ++i) usbSet(kXhciInfoKeys[i], (unsigned long long)gXhciInfo[i], 32);
    for (unsigned i = 0; i < 4; ++i) {
        usbSet(kTrAKeys[i], (unsigned long long)gTrA[i], 32);
        usbSet(kTrDKeys[i], (unsigned long long)gTrD[i], 32);
    }
    usbSet("usb-irq-reg"'''

RING_OLD = '''        const uint32_t d3 = trb[3], d2 = trb[2];
        const uint32_t type = (d3 >> 10) & 0x3fu, code = (d3 >> 24) & 0xffu, slot = d3 & 0xffu;
        if (type == 32 || type == 33 || type == 34) {
            ++gEvTotal;
            if (code < 16) ++gEvCode[code];
            for (unsigned i = 7; i > 0; --i) {gEvLast[i] = gEvLast[i - 1]; gEvLastP[i] = gEvLastP[i - 1];}
            gEvLast[0] = (type << 24) | (code << 16) | slot; gEvLastP[0] = d2;
        }'''
RING_NEW = '''        const uint32_t d0 = trb[0], d3 = trb[3], d2 = trb[2];
        const uint32_t type = (d3 >> 10) & 0x3fu, code = d2 >> 24, slot = d3 >> 24, ep = (d3 >> 16) & 0x3fu;
        if (type == 32 || type == 33 || type == 34) {
            ++gEvTotal;
            if (code < 16) ++gEvCode[code];
            for (unsigned i = 7; i > 0; --i) {gEvLast[i] = gEvLast[i - 1]; gEvLastP[i] = gEvLastP[i - 1];}
            gEvLast[0] = (type << 24) | (code << 16) | (slot << 8) | ep; gEvLastP[0] = d2;
        }
        if (type == 32) {
            ++gXferTotal;
            for (unsigned i = 7; i > 0; --i) {gXfer[i] = gXfer[i - 1]; gXferLen[i] = gXferLen[i - 1]; gXferPtr[i] = gXferPtr[i - 1];}
            gXfer[0] = (slot << 24) | (ep << 16) | code; gXferLen[0] = d2 & 0xffffffu; gXferPtr[0] = d0;
        }
        if (type == 33) ++gCmdTotal;'''

INSPECT = '''
// build S: what the system driver put in slot 1: the slot and endpoint 0 contexts the controller reads, and the first
// four TRBs of the endpoint 0 transfer ring at its dequeue pointer. Thread context only.
static Region gDcba, gDevCtx, gTrRing;
static uint64_t gDcbaPa, gDevCtxPa, gTrPa;
static bool mapRam(Region &r, uint64_t pa, uint64_t bytes) {
    IODeviceMemory *d = IODeviceMemory::withRange(pa, bytes);
    r.map = d ? d->map(kIOMapAnywhere) : nullptr;
    OSSafeReleaseNULL(d);
    r.va = r.map ? reinterpret_cast<volatile uint32_t *>(r.map->getVirtualAddress()) : nullptr;
    return r.va != nullptr;
}
static void inspectXhci() {
    if (!gXhciRegs.va) return;
    const volatile uint32_t *cap = gXhciRegs.va;
    if (!cap[0]) return;
    const volatile uint32_t *op = reinterpret_cast<const volatile uint32_t *>(reinterpret_cast<const volatile uint8_t *>(cap) + (cap[0] & 0xffu));
    const uint64_t dcbaap = ((uint64_t)op[0x34 / 4] << 32) | (op[0x30 / 4] & ~0x3fu);
    gXhciInfo[0] = (uint32_t)dcbaap; gXhciInfo[1] = (uint32_t)(dcbaap >> 32);
    gXhciInfo[2] = (cap[0x14 / 4] >> 16) & 0xffffu; gXhciInfo[3] = cap[0x18 / 4] & ~0x1fu;
    if (!dcbaap) return;
    const uint64_t dp = dcbaap & ~0xfffull;
    if (dp != gDcbaPa) {
        if (gDcba.map) {gDcba.map->release(); gDcba.map = nullptr; gDcba.va = nullptr;}
        if (!mapRam(gDcba, dp, 0x1000)) {gDcbaPa = 0; return;}
        gDcbaPa = dp;
    }
    const uint64_t slot = reinterpret_cast<const volatile uint64_t *>(gDcba.va)[1];
    gXhciInfo[4] = (uint32_t)slot; gXhciInfo[5] = (uint32_t)(slot >> 32);
    if (!slot) return;
    const uint64_t sp = slot & ~0xfffull;
    const uint32_t so = (uint32_t)(slot & 0xfffu);
    if (sp != gDevCtxPa) {
        if (gDevCtx.map) {gDevCtx.map->release(); gDevCtx.map = nullptr; gDevCtx.va = nullptr;}
        if (!mapRam(gDevCtx, sp, 0x1000)) {gDevCtxPa = 0; return;}
        gDevCtxPa = sp;
    }
    if (!gDevCtx.va || so > 0x1000 - 0x40) return;
    const volatile uint32_t *ctx = reinterpret_cast<const volatile uint32_t *>(reinterpret_cast<const volatile uint8_t *>(gDevCtx.va) + so);
    gXhciInfo[6] = ctx[0]; gXhciInfo[7] = ctx[1];
    gXhciInfo[8] = ctx[8]; gXhciInfo[9] = ctx[9];
    const uint32_t dqlo = ctx[10], dqhi = ctx[11];
    gXhciInfo[10] = dqlo; gXhciInfo[11] = dqhi;
    const uint64_t dq = ((uint64_t)dqhi << 32) | (dqlo & ~0xfu);
    if (!dq) return;
    const uint64_t tp = dq & ~0xfffull;
    const uint32_t to = (uint32_t)(dq & 0xfffu);
    if (tp != gTrPa) {
        if (gTrRing.map) {gTrRing.map->release(); gTrRing.map = nullptr; gTrRing.va = nullptr;}
        if (!mapRam(gTrRing, tp, 0x1000)) {gTrPa = 0; return;}
        gTrPa = tp;
    }
    if (!gTrRing.va || to > 0x1000 - 64) return;
    const volatile uint32_t *ring = reinterpret_cast<const volatile uint32_t *>(reinterpret_cast<const volatile uint8_t *>(gTrRing.va) + to);
    for (unsigned i = 0; i < 4; ++i) {gTrA[i] = ring[i * 4]; gTrD[i] = ring[i * 4 + 3];}
}
void hostStats() {'''

EDITS = [
    (GLOBALS_ANCHOR, GLOBALS_ADD),
    (PUBLISH_ANCHOR, PUBLISH_NEW),
    (RING_OLD, RING_NEW),
    ('void hostStats() {', INSPECT),
    ('    OSSafeReleaseNULL(devices); OSSafeReleaseNULL(match);\n}', '    OSSafeReleaseNULL(devices); OSSafeReleaseNULL(match);\n    inspectXhci();\n}'),
    ('if (ip == 0x3331u && ver == 0x3230302au) *gctl = *gctl & ~(1u << 0);',
     'if (ip == 0x3331u && ver == 0x3230302au) *gctl = *gctl | (1u << 0); // build S: DSBLCLKGTNG off (OnePlus hostSwitch, Linux dwc3_core_setup_global_control)'),
]

count = 0
for old, new in EDITS:
    n = text.count(old)
    if n != 1:
        print('anchor count', n, repr(old[:70]))
        sys.exit(1)
    text = text.replace(old, new)
    count += 1
open(PATH, 'w', encoding='utf-8', newline='').write(text)
print('applied', count, 'edits to', PATH)
