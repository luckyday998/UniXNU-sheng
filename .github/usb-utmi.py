#!/usr/bin/env python3
"""usb-xfer: decode xHCI events by the spec, capture transfer completions, inspect the slot 1 endpoint 0 context and
transfer ring, and let the SPI line alone drive the handler (no thread poke). Run after usb-switch.py.
Usage: usb-xfer.py <device checkout root>"""
import sys

ROOT = sys.argv[1] if len(sys.argv) > 1 else 'device'
PATH = ROOT + '/drivers/QcomDwc3/QcomDwc3.cpp'

GLOBALS_ANCHOR = '''static const char *const kEvPKeys[8] = {"usb-evp0", "usb-evp1", "usb-evp2", "usb-evp3", "usb-evp4", "usb-evp5", "usb-evp6", "usb-evp7"};'''
GLOBALS_ADD = GLOBALS_ANCHOR + '''
// build M: transfer completions and the endpoint 0 context. Event TRB: dword2 = completion code [31:24] and transfer
// length [23:0]; dword3 = slot [31:24], endpoint [21:16], type [15:10].
static uint32_t gXfer[8], gXferLen[8], gXferPtr[8], gXferTotal, gCmdTotal;
static uint32_t gXhciInfo[12], gTrA[4], gTrD[4];
static const char *const kXferKeys[8] = {"usb-xf0", "usb-xf1", "usb-xf2", "usb-xf3", "usb-xf4", "usb-xf5", "usb-xf6", "usb-xf7"};
static const char *const kXferLenKeys[8] = {"usb-xl0", "usb-xl1", "usb-xl2", "usb-xl3", "usb-xl4", "usb-xl5", "usb-xl6", "usb-xl7"};
static const char *const kXferPtrKeys[8] = {"usb-xp0", "usb-xp1", "usb-xp2", "usb-xp3", "usb-xp4", "usb-xp5", "usb-xp6", "usb-xp7"};
static const char *const kXhciInfoKeys[12] = {"usb-xh-dcba", "usb-xh-dcbahi", "usb-xh-dooff", "usb-xh-rtoff", "usb-xh-slotlo", "usb-xh-slothi", "usb-xh-slot0", "usb-xh-slot1", "usb-xh-ep0", "usb-xh-ep0hi", "usb-xh-dq", "usb-xh-dqhi"};
static const char *const kTrAKeys[4] = {"usb-xh-tr0a", "usb-xh-tr1a", "usb-xh-tr2a", "usb-xh-tr3a"};
static const char *const kTrDKeys[4] = {"usb-xh-tr0d", "usb-xh-tr1d", "usb-xh-tr2d", "usb-xh-tr3d"};'''

PUBLISH_ANCHOR = '''    for (unsigned i = 0; i < 8; ++i) {
        usbSet(kTailKeys[i], (unsigned long long)gEvTail[i], 32);
        usbSet(kTailPKeys[i], (unsigned long long)gEvTailP[i], 32);
    }
}'''
PUBLISH_ADD = '''    for (unsigned i = 0; i < 8; ++i) {
        usbSet(kTailKeys[i], (unsigned long long)gEvTail[i], 32);
        usbSet(kTailPKeys[i], (unsigned long long)gEvTailP[i], 32);
    }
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
}'''

RING_OLD = '''    for (unsigned guard = 0; gEvCursor != index && guard < 1024; ++guard) {
        const volatile uint32_t *trb = reinterpret_cast<const volatile uint32_t *>(reinterpret_cast<const volatile uint8_t *>(gEvRing.va) + gEvCursor * 16);
        const uint32_t d3 = trb[3], d2 = trb[2];
        const uint32_t type = (d3 >> 10) & 0x3fu, code = (d3 >> 24) & 0xffu, slot = d3 & 0xffu;
        if (type == 32 || type == 33 || type == 34) {
            ++gEvTotal;
            if (code < 16) ++gEvCode[code];
            for (unsigned i = 7; i > 0; --i) {gEvLast[i] = gEvLast[i - 1]; gEvLastP[i] = gEvLastP[i - 1];}
            gEvLast[0] = (type << 24) | (code << 16) | slot; gEvLastP[0] = d2;
        }
        gEvCursor = (gEvCursor + 1) & (entries - 1);
    }
}'''
RING_NEW = '''    for (unsigned guard = 0; gEvCursor != index && guard < 1024; ++guard) {
        const volatile uint32_t *trb = reinterpret_cast<const volatile uint32_t *>(reinterpret_cast<const volatile uint8_t *>(gEvRing.va) + gEvCursor * 16);
        const uint32_t d0 = trb[0], d3 = trb[3], d2 = trb[2];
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
        if (type == 33) ++gCmdTotal;
        gEvCursor = (gEvCursor + 1) & (entries - 1);
    }
}
// The role thread and the SPI handler both walk the ring: only one at a time. A loser skips the tick instead of spinning at IRQ level.
static volatile int gRingBusy;
static void hostRing() {
    if (__atomic_exchange_n((int *)&gRingBusy, 1, __ATOMIC_SEQ_CST)) return;
    hostRingBody();
    __atomic_store_n((int *)&gRingBusy, 0, __ATOMIC_SEQ_CST);
}'''

INSPECT = '''
// What the system driver put in slot 1: the slot and endpoint 0 contexts the controller reads, and the first four TRBs of
// the endpoint 0 transfer ring at its dequeue pointer. If the setup TRB is there and no transfer event is posted, the ring
// is armed and the doorbell or endpoint state fails; if the ring is empty, the request never reached it.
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
'''

EDITS = [
    ('''static void captureTail();''', '''static void captureTail();
static void hostRing();'''),
    ('''        ++gIrqPrimary;
        captureTail();''', '''        ++gIrqPrimary;
        hostRing();
        captureTail();'''),
    (GLOBALS_ANCHOR, GLOBALS_ADD),
    (PUBLISH_ANCHOR, PUBLISH_ADD),
    ('''static void hostRing() {
    if (!gXhciRegs.va) return;''', '''static void hostRingBody() {
    if (!gXhciRegs.va) return;'''),
    (RING_OLD, RING_NEW),
    ('''\nvoid hostStats() {''', INSPECT + '''\nvoid hostStats() {'''),
    ('''    native_usb_stats[51] = gXhciRegs.va[1];
    hostRing();''', '''    native_usb_stats[51] = gXhciRegs.va[1];
    hostRing();
    inspectXhci();'''),
    ('''        vbusOverride(false);
        *dctl = (*dctl & ~((1u << 31) | (0xfu << 5))) | (1u << 30);''',
     '''        vbusOverride(false);
        // build Q test: OnePlus hostSwitch selects the UTMI clock as the PIPE clock before the reset.
        selectUtmiClock();
        *dctl = (*dctl & ~((1u << 31) | (0xfu << 5))) | (1u << 30);'''),
    ('''    usbSet("usb-devices", (unsigned long long)native_usb_stats[52], 32);''',
     '''    usbSet("usb-retimer", (unsigned long long)native_usb_stats[32], 32);
    usbSet("usb-qmp", (unsigned long long)native_usb_stats[33], 32);
    usbSet("usb-reverse", (unsigned long long)native_usb_stats[34], 32);
    usbSet("usb-repeater", (unsigned long long)native_usb_stats[8], 32);
    usbSet("usb-smmu", (unsigned long long)native_usb_stats[7], 32);
    usbSet("usb-superspeed", (unsigned long long)gSuperSpeed, 32);
    usbSet("usb-devices", (unsigned long long)native_usb_stats[52], 32);'''),
    ('''    usbSet("usb-superspeed", (unsigned long long)gSuperSpeed, 32);''',
     '''    usbSet("usb-superspeed", (unsigned long long)gSuperSpeed, 32);
    usbSet("usb-gsnpsid", (unsigned long long)native_usb_stats[1], 32);
    usbSet("usb-gver", (unsigned long long)(gGlobals.va ? gGlobals.va[0x1a0 / 4] : 0), 32);'''),
    ('''        if (ip == 0x3331u && ver == 0x3230302au) *gctl = *gctl & ~(1u << 0);''',
     '''        if (ip == 0x3331u && ver == 0x3230302au) *gctl = *gctl | (1u << 0); // build R: OnePlus hostSwitch sets DSBLCLKGTNG'''),
]

with open(PATH, 'r', encoding='utf-8', newline='') as handle:
    text = handle.read()
for old, new in EDITS:
    if text.count(old) != 1:
        sys.exit('usb-xfer: anchor count %d for %r' % (text.count(old), old[:70]))
    text = text.replace(old, new, 1)
with open(PATH, 'w', encoding='utf-8', newline='') as handle:
    handle.write(text)
print('usb-xfer: patched', PATH)