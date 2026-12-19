"""usb-t (build T): corrected xHCI diagnostics plus OnePlus-style UTMI-as-PIPE selection before the host reset.
- read HCCPARAMS1/CSZ, EP0 context at the right offset, full EP0 context and TRB ring, CRCR/CONFIG/USBCMD/USBSTS
- read the DWC3 host core registers and the SMMU context bank (SCTLR/TCR/TTBR/FSR/FAR/TLB state)
- publish the QSCRATCH general config
- select the UTMI clock as PIPE clock in the host switch when QSCRATCH 0x8 does not already have bits 0|3
Usage: usb-t.py <device checkout root>"""
import sys, os, shutil
ROOT = sys.argv[1] if len(sys.argv) > 1 else 'device'
PATH = ROOT + '/drivers/QcomDwc3/QcomDwc3.cpp'

GLOBALS_ANCHOR = 'static const char *const kEvPKeys[8] = {"usb-evp0", "usb-evp1", "usb-evp2", "usb-evp3", "usb-evp4", "usb-evp5", "usb-evp6", "usb-evp7"};'
GLOBALS_ADD = GLOBALS_ANCHOR + '''
// build T: xHCI diagnostics. Event TRB: dword2 = completion code [31:24] and transfer length [23:0];
// dword3 = slot [31:24], endpoint [21:16], type [15:10].
static uint32_t gXfer[8], gXferLen[8], gXferPtr[8], gXferTotal, gCmdTotal;
static uint32_t gXhciInfo[12], gXhciExtra[8], gSmmuInfo[13], gTr[4][4];
static const char *const kXferKeys[8] = {"usb-xf0", "usb-xf1", "usb-xf2", "usb-xf3", "usb-xf4", "usb-xf5", "usb-xf6", "usb-xf7"};
static const char *const kXferLenKeys[8] = {"usb-xl0", "usb-xl1", "usb-xl2", "usb-xl3", "usb-xl4", "usb-xl5", "usb-xl6", "usb-xl7"};
static const char *const kXferPtrKeys[8] = {"usb-xp0", "usb-xp1", "usb-xp2", "usb-xp3", "usb-xp4", "usb-xp5", "usb-xp6", "usb-xp7"};
static const char *const kXhciInfoKeys[12] = {"usb-xh-cap0", "usb-xh-hcs1", "usb-xh-hcc1", "usb-xh-dboff", "usb-xh-dcba", "usb-xh-dcbahi", "usb-xh-slot0", "usb-xh-slot1", "usb-xh-slot3", "usb-xh-ep0a", "usb-xh-ep0b", "usb-xh-ep0e"};
static const char *const kXhciExtraKeys[8] = {"usb-xh-usbcmd", "usb-xh-usbsts", "usb-xh-crcr", "usb-xh-crcrhi", "usb-xh-cfg", "usb-xh-ep0dq", "usb-xh-ep0e", "usb-xh-ep0dqhi"};
static const char *const kSmmuInfoKeys[13] = {"usb-sm-sctlr", "usb-sm-tcr", "usb-sm-tcr2", "usb-sm-ttbr0l", "usb-sm-ttbr0h", "usb-sm-fsr", "usb-sm-far", "usb-sm-fsynr0", "usb-sm-smr", "usb-sm-s2cr", "usb-sm-cbar", "usb-sm-cba2r", "usb-sm-mair0"};
static const char *const kTrKeys[16] = {"usb-xh-tr0a", "usb-xh-tr0b", "usb-xh-tr0c", "usb-xh-tr0d", "usb-xh-tr1a", "usb-xh-tr1b", "usb-xh-tr1c", "usb-xh-tr1d", "usb-xh-tr2a", "usb-xh-tr2b", "usb-xh-tr2c", "usb-xh-tr2d", "usb-xh-tr3a", "usb-xh-tr3b", "usb-xh-tr3c", "usb-xh-tr3d"};'''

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
    for (unsigned i = 0; i < 8; ++i) usbSet(kXhciExtraKeys[i], (unsigned long long)gXhciExtra[i], 32);
    for (unsigned i = 0; i < 13; ++i) usbSet(kSmmuInfoKeys[i], (unsigned long long)gSmmuInfo[i], 32);
    for (unsigned i = 0; i < 16; ++i) usbSet(kTrKeys[i], (unsigned long long)gTr[i / 4][i % 4], 32);
    usbSet("usb-qsgen", (unsigned long long)(gScratch.va ? gScratch.va[0x8 / 4] : 0), 32);
    usbSet("usb-gltssm", (unsigned long long)(gGlobals.va ? gGlobals.va[0x164 / 4] : 0), 32);
    usbSet("usb-gtxfifo", (unsigned long long)(gGlobals.va ? gGlobals.va[0xc30 / 4] : 0), 32);
    usbSet("usb-grxfifo", (unsigned long long)(gGlobals.va ? gGlobals.va[0xc38 / 4] : 0), 32);
    usbSet("usb-gevntcount", (unsigned long long)(gGlobals.va ? gGlobals.va[0x40c / 4] : 0), 32);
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
// build T: what the system driver put in slot 1, at the context sizes the controller advertises. Thread context only.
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
    gXhciInfo[0] = cap[0]; gXhciInfo[1] = cap[1]; gXhciInfo[2] = cap[4]; gXhciInfo[3] = cap[5];
    gXhciExtra[0] = op[0]; gXhciExtra[1] = op[1];
    gXhciExtra[2] = op[0x18 / 4]; gXhciExtra[3] = op[0x1c / 4]; gXhciExtra[4] = op[0x38 / 4];
    const uint64_t dcbaap = ((uint64_t)op[0x34 / 4] << 32) | (op[0x30 / 4] & ~0x3fu);
    gXhciInfo[4] = (uint32_t)dcbaap; gXhciInfo[5] = (uint32_t)(dcbaap >> 32);
    if (!dcbaap) return;
    const uint32_t csz = (gXhciInfo[2] >> 2) & 1u;                 // HCCPARAMS1.CSZ: context size 64 without it
    const uint32_t ep0off = 32 + csz * 32;                         // slot context, then endpoint 0 context
    const uint64_t dp = dcbaap & ~0xfffull;
    if (dp != gDcbaPa) {
        if (gDcba.map) {gDcba.map->release(); gDcba.map = nullptr; gDcba.va = nullptr;}
        if (!mapRam(gDcba, dp, 0x1000)) {gDcbaPa = 0; return;}
        gDcbaPa = dp;
    }
    const uint64_t slot = reinterpret_cast<const volatile uint64_t *>(gDcba.va)[1];
    gXhciInfo[6] = (uint32_t)slot; gXhciInfo[7] = (uint32_t)(slot >> 32);
    if (!slot) return;
    const uint64_t sp = slot & ~0xfffull;
    const uint32_t so = (uint32_t)(slot & 0xfffu);
    if (sp != gDevCtxPa) {
        if (gDevCtx.map) {gDevCtx.map->release(); gDevCtx.map = nullptr; gDevCtx.va = nullptr;}
        if (!mapRam(gDevCtx, sp, 0x1000)) {gDevCtxPa = 0; return;}
        gDevCtxPa = sp;
    }
    if (!gDevCtx.va || so > 0x1000 - 0x100) return;
    const volatile uint32_t *ctx = reinterpret_cast<const volatile uint32_t *>(reinterpret_cast<const volatile uint8_t *>(gDevCtx.va) + so);
    gXhciInfo[8] = ctx[0]; gXhciInfo[9] = ctx[1]; gXhciInfo[10] = ctx[3];
    const volatile uint32_t *ep = ctx + ep0off / 4;
    gXhciInfo[11] = ep[0];
    gXhciExtra[5] = ep[1]; gXhciExtra[6] = ep[2];
    const uint32_t dqlo = ep[2], dqhi = ep[3];
    gXhciExtra[7] = ep[4];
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
    for (unsigned i = 0; i < 4; ++i) for (unsigned w = 0; w < 4; ++w) gTr[i][w] = ring[i * 4 + w];
}'''

SMMU_INSPECT = '''
static void inspectSmmu() {
    for (unsigned i = 0; i < 13; ++i) gSmmuInfo[i] = 0;
    if (!gSmmu.va || !gSmmuPages) return;
    const unsigned slot = native_usb_stats[7] & 0xffffu, bank = native_usb_stats[7] >> 16;
    if (slot > 127 || bank >= gSmmuPages) return;
    const volatile uint32_t *cb = gSmmu.va + (gSmmuPages + bank) * 1024;
    gSmmuInfo[0] = cb[0 / 4]; gSmmuInfo[1] = cb[0x30 / 4]; gSmmuInfo[2] = cb[0x10 / 4];
    gSmmuInfo[3] = cb[0x20 / 4]; gSmmuInfo[4] = cb[0x24 / 4]; gSmmuInfo[5] = cb[0x58 / 4];
    gSmmuInfo[6] = cb[0x60 / 4]; gSmmuInfo[7] = cb[0x68 / 4]; gSmmuInfo[8] = gSmmu.va[(0x800 + 4 * slot) / 4];
    gSmmuInfo[9] = gSmmu.va[(0xc00 + 4 * slot) / 4]; gSmmuInfo[10] = gSmmu.va[(0x1000 + 4 * bank) / 4];
    gSmmuInfo[11] = gSmmu.va[(0x1800 + 4 * bank) / 4]; gSmmuInfo[12] = cb[0x38 / 4];
}
void hostStats() {'''

EDITS = [
    (GLOBALS_ANCHOR, GLOBALS_ADD),
    (PUBLISH_ANCHOR, PUBLISH_NEW),
    (RING_OLD, RING_NEW),
    ('void hostStats() {', INSPECT + SMMU_INSPECT),
    ('    OSSafeReleaseNULL(devices); OSSafeReleaseNULL(match);\n}', '    OSSafeReleaseNULL(devices); OSSafeReleaseNULL(match);\n    inspectXhci();\n    inspectSmmu();\n}'),
    ('''        vbusOverride(false);
        *dctl = (*dctl & ~((1u << 31) | (0xfu << 5))) | (1u << 30);''',
     '''        vbusOverride(false);
        // build T: OnePlus hostSwitch selects the UTMI as the PIPE clock unless QSCRATCH 0x8 already has bits 0|3.
        if (gScratch.va && (gScratch.va[0x8 / 4] & 9u) != 9u) selectUtmiClock();
        *dctl = (*dctl & ~((1u << 31) | (0xfu << 5))) | (1u << 30);'''),
]

text = open(PATH, encoding='utf-8').read()
for old, new in EDITS:
    n = text.count(old)
    if n != 1:
        print('anchor count', n, repr(old[:70]))
        sys.exit(1)
    text = text.replace(old, new)
open(PATH, 'w', encoding='utf-8', newline='').write(text)
print('applied', len(EDITS), 'edits to', PATH)


# === build U layer ===
"""usb-u (build U): identify whether the xHC ever consumes endpoint 0's ring.
- correct diagnostics keys: full slot context (4 dwords), full EP0 context (state, type/maxpacket, dq lo/hi, avg TRB len, max ESIT)
- read runtime registers (MFINDEX, IMAN/IMOD, ERSTSZ, ERSTBA, ERDP) and the doorbell registers (DB0..DB3)
- when the TRB at EP0's dequeue pointer has its cycle bit equal to the endpoint's DCS (i.e. a TD is queued and unprocessed),
  ring doorbell 1 ourselves (DB[1] = DCI 1) and count it; watch whether dq / events move.
Usage: usb-u.py <device checkout root>"""
import sys, os, shutil
ROOT = sys.argv[1] if len(sys.argv) > 1 else 'device'
PATH = ROOT + '/drivers/QcomDwc3/QcomDwc3.cpp'

OLD_GLOBALS = '''static uint32_t gXhciInfo[12], gXhciExtra[8], gSmmuInfo[13], gTr[4][4];
static const char *const kXferKeys[8] = {"usb-xf0", "usb-xf1", "usb-xf2", "usb-xf3", "usb-xf4", "usb-xf5", "usb-xf6", "usb-xf7"};
static const char *const kXferLenKeys[8] = {"usb-xl0", "usb-xl1", "usb-xl2", "usb-xl3", "usb-xl4", "usb-xl5", "usb-xl6", "usb-xl7"};
static const char *const kXferPtrKeys[8] = {"usb-xp0", "usb-xp1", "usb-xp2", "usb-xp3", "usb-xp4", "usb-xp5", "usb-xp6", "usb-xp7"};
static const char *const kXhciInfoKeys[12] = {"usb-xh-cap0", "usb-xh-hcs1", "usb-xh-hcc1", "usb-xh-dboff", "usb-xh-dcba", "usb-xh-dcbahi", "usb-xh-slot0", "usb-xh-slot1", "usb-xh-slot3", "usb-xh-ep0a", "usb-xh-ep0b", "usb-xh-ep0e"};
static const char *const kXhciExtraKeys[8] = {"usb-xh-usbcmd", "usb-xh-usbsts", "usb-xh-crcr", "usb-xh-crcrhi", "usb-xh-cfg", "usb-xh-ep0dq", "usb-xh-ep0e", "usb-xh-ep0dqhi"};
static const char *const kSmmuInfoKeys[13] = {"usb-sm-sctlr", "usb-sm-tcr", "usb-sm-tcr2", "usb-sm-ttbr0l", "usb-sm-ttbr0h", "usb-sm-fsr", "usb-sm-far", "usb-sm-fsynr0", "usb-sm-smr", "usb-sm-s2cr", "usb-sm-cbar", "usb-sm-cba2r", "usb-sm-mair0"};
static const char *const kTrKeys[16] = {"usb-xh-tr0a", "usb-xh-tr0b", "usb-xh-tr0c", "usb-xh-tr0d", "usb-xh-tr1a", "usb-xh-tr1b", "usb-xh-tr1c", "usb-xh-tr1d", "usb-xh-tr2a", "usb-xh-tr2b", "usb-xh-tr2c", "usb-xh-tr2d", "usb-xh-tr3a", "usb-xh-tr3b", "usb-xh-tr3c", "usb-xh-tr3d"};'''

NEW_GLOBALS = '''static uint32_t gXhciInfo[19], gXhciExtra[8], gSmmuInfo[13], gTr[4][4], gRtInfo[8], gDbInfo[4];
static uint64_t gDbKickDq, gEp0LastDq;
static uint32_t gDbForced, gEp0Pending, gEp0Stuck, gEp0Changes, gEp0Type, gEp0Cyc;
static const char *const kXferKeys[8] = {"usb-xf0", "usb-xf1", "usb-xf2", "usb-xf3", "usb-xf4", "usb-xf5", "usb-xf6", "usb-xf7"};
static const char *const kXferLenKeys[8] = {"usb-xl0", "usb-xl1", "usb-xl2", "usb-xl3", "usb-xl4", "usb-xl5", "usb-xl6", "usb-xl7"};
static const char *const kXferPtrKeys[8] = {"usb-xp0", "usb-xp1", "usb-xp2", "usb-xp3", "usb-xp4", "usb-xp5", "usb-xp6", "usb-xp7"};
static const char *const kXhciInfoKeys[19] = {"usb-xh-cap0", "usb-xh-hcs1", "usb-xh-hcc1", "usb-xh-dboff", "usb-xh-dcba", "usb-xh-dcbahi", "usb-xh-dcba0", "usb-xh-slot0", "usb-xh-slot1", "usb-xh-sctx0", "usb-xh-sctx1", "usb-xh-sctx2", "usb-xh-sctx3", "usb-xh-ep0state", "usb-xh-ep0info2", "usb-xh-ep0dqlo", "usb-xh-ep0dqhi", "usb-xh-ep0avg", "usb-xh-ep0max"};
static const char *const kXhciExtraKeys[8] = {"usb-xh-usbcmd", "usb-xh-usbsts", "usb-xh-crcr", "usb-xh-crcrhi", "usb-xh-cfg", "usb-xh-trbtype", "usb-xh-trbcyc", "usb-xh-dqchange"};
static const char *const kRtKeys[8] = {"usb-rt-mfindex", "usb-rt-iman", "usb-rt-imod", "usb-rt-erstsz", "usb-rt-erdplo", "usb-rt-erdphi", "usb-rt-erstbalo", "usb-rt-erstbahi"};
static const char *const kDbKeys[4] = {"usb-db0", "usb-db1", "usb-db2", "usb-db3"};
static const char *const kSmmuInfoKeys[13] = {"usb-sm-sctlr", "usb-sm-tcr", "usb-sm-tcr2", "usb-sm-ttbr0l", "usb-sm-ttbr0h", "usb-sm-fsr", "usb-sm-far", "usb-sm-fsynr0", "usb-sm-smr", "usb-sm-s2cr", "usb-sm-cbar", "usb-sm-cba2r", "usb-sm-mair0"};
static const char *const kTrKeys[16] = {"usb-xh-tr0a", "usb-xh-tr0b", "usb-xh-tr0c", "usb-xh-tr0d", "usb-xh-tr1a", "usb-xh-tr1b", "usb-xh-tr1c", "usb-xh-tr1d", "usb-xh-tr2a", "usb-xh-tr2b", "usb-xh-tr2c", "usb-xh-tr2d", "usb-xh-tr3a", "usb-xh-tr3b", "usb-xh-tr3c", "usb-xh-tr3d"};'''

OLD_PUB = '''    for (unsigned i = 0; i < 12; ++i) usbSet(kXhciInfoKeys[i], (unsigned long long)gXhciInfo[i], 32);
    for (unsigned i = 0; i < 8; ++i) usbSet(kXhciExtraKeys[i], (unsigned long long)gXhciExtra[i], 32);'''
NEW_PUB = '''    for (unsigned i = 0; i < 19; ++i) usbSet(kXhciInfoKeys[i], (unsigned long long)gXhciInfo[i], 32);
    for (unsigned i = 0; i < 8; ++i) usbSet(kXhciExtraKeys[i], (unsigned long long)gXhciExtra[i], 32);
    for (unsigned i = 0; i < 8; ++i) usbSet(kRtKeys[i], (unsigned long long)gRtInfo[i], 32);
    for (unsigned i = 0; i < 4; ++i) usbSet(kDbKeys[i], (unsigned long long)gDbInfo[i], 32);
    usbSet("usb-db-forced", (unsigned long long)gDbForced, 32);
    usbSet("usb-ep0-pending", (unsigned long long)gEp0Pending, 32);
    usbSet("usb-ep0-stuck", (unsigned long long)gEp0Stuck, 32);
    usbSet("usb-ep0-changes", (unsigned long long)gEp0Changes, 32);'''

# replace whole inspectXhci function
text_probe = open(PATH, encoding='utf-8').read()
start_marker = 'static void inspectXhci() {'
end_marker = '\nstatic void inspectSmmu() {'
a = text_probe.find(start_marker)
b = text_probe.find(end_marker, a)
assert a >= 0 and b > a, 'inspectXhci markers missing'

NEW_INSPECT = r'''static void inspectXhci() {
    gEp0Pending = 0;
    for (unsigned i = 0; i < 19; ++i) gXhciInfo[i] = 0;
    for (unsigned i = 0; i < 8; ++i) gRtInfo[i] = 0;
    for (unsigned i = 0; i < 4; ++i) gDbInfo[i] = 0;
    if (!gXhciRegs.va) return;
    const volatile uint32_t *cap = gXhciRegs.va;
    if (!cap[0]) return;
    const volatile uint32_t *op = reinterpret_cast<const volatile uint32_t *>(reinterpret_cast<const volatile uint8_t *>(cap) + (cap[0] & 0xffu));
    gXhciInfo[0] = cap[0]; gXhciInfo[1] = cap[1]; gXhciInfo[2] = cap[4]; gXhciInfo[3] = cap[5];
    gXhciExtra[0] = op[0]; gXhciExtra[1] = op[1];
    gXhciExtra[2] = op[0x18 / 4]; gXhciExtra[3] = op[0x1c / 4]; gXhciExtra[4] = op[0x38 / 4];
    const uint64_t dcbaap = ((uint64_t)op[0x34 / 4] << 32) | (op[0x30 / 4] & ~0x3fu);
    gXhciInfo[4] = (uint32_t)dcbaap; gXhciInfo[5] = (uint32_t)(dcbaap >> 32);
    if (!dcbaap) return;
    const uint32_t csz = (gXhciInfo[2] >> 2) & 1u;                 // HCCPARAMS1.CSZ: context size 64 without it
    const uint32_t ep0off = 32 + csz * 32;                         // slot context, then endpoint 0 context
    if (!gXhciRt.va && !mapRegion(gXhciRt, kCore, 0x4000)) return;
    const uint32_t clen = gXhciRt.va[0] & 0xffu;
    const uint32_t rtsoff = gXhciRt.va[0x18 / 4] & ~0x1fu;
    const uint32_t dboff = gXhciRt.va[0x14 / 4] & ~0x1fu;
    if (rtsoff >= 0x20 && rtsoff <= 0x3f00 && clen + 0x400 <= 0x4000) {
        const volatile uint32_t *rt = reinterpret_cast<const volatile uint32_t *>(reinterpret_cast<const volatile uint8_t *>(gXhciRt.va) + rtsoff);
        gRtInfo[0] = rt[0 / 4]; gRtInfo[1] = rt[0x20 / 4]; gRtInfo[2] = rt[0x24 / 4]; gRtInfo[3] = rt[0x28 / 4];
        gRtInfo[4] = rt[0x38 / 4]; gRtInfo[5] = rt[0x3c / 4]; gRtInfo[6] = rt[0x30 / 4]; gRtInfo[7] = rt[0x34 / 4];
    }
    if (dboff >= 0x20 && dboff <= 0x3fe0) {
        gDbInfo[0] = gXhciRt.va[(dboff + 0) / 4]; gDbInfo[1] = gXhciRt.va[(dboff + 4) / 4];
        gDbInfo[2] = gXhciRt.va[(dboff + 8) / 4]; gDbInfo[3] = gXhciRt.va[(dboff + 12) / 4];
    }
    const uint64_t dp = dcbaap & ~0xfffull;
    if (dp != gDcbaPa) {
        if (gDcba.map) {gDcba.map->release(); gDcba.map = nullptr; gDcba.va = nullptr;}
        if (!mapRam(gDcba, dp, 0x1000)) {gDcbaPa = 0; return;}
        gDcbaPa = dp;
    }
    gXhciInfo[6] = gDcba.va[0];
    const uint64_t slot = reinterpret_cast<const volatile uint64_t *>(gDcba.va)[1];
    gXhciInfo[7] = (uint32_t)slot; gXhciInfo[8] = (uint32_t)(slot >> 32);
    if (!slot) return;
    const uint64_t sp = slot & ~0xfffull;
    const uint32_t so = (uint32_t)(slot & 0xfffu);
    if (sp != gDevCtxPa) {
        if (gDevCtx.map) {gDevCtx.map->release(); gDevCtx.map = nullptr; gDevCtx.va = nullptr;}
        if (!mapRam(gDevCtx, sp, 0x1000)) {gDevCtxPa = 0; return;}
        gDevCtxPa = sp;
    }
    if (!gDevCtx.va || so > 0x1000 - 0x100) return;
    const volatile uint32_t *ctx = reinterpret_cast<const volatile uint32_t *>(reinterpret_cast<const volatile uint8_t *>(gDevCtx.va) + so);
    gXhciInfo[9] = ctx[0]; gXhciInfo[10] = ctx[1]; gXhciInfo[11] = ctx[2]; gXhciInfo[12] = ctx[3];
    const volatile uint32_t *ep = ctx + ep0off / 4;
    gXhciInfo[13] = ep[0]; gXhciInfo[14] = ep[1]; gXhciInfo[15] = ep[2]; gXhciInfo[16] = ep[3];
    gXhciInfo[17] = ep[4]; gXhciInfo[18] = ep[5];
    const uint32_t dqlo = ep[2], dqhi = ep[3];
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
    for (unsigned i = 0; i < 4; ++i) for (unsigned w = 0; w < 4; ++w) gTr[i][w] = ring[i * 4 + w];
    gEp0Type = (gTr[0][3] >> 10) & 0x3fu;
    gEp0Cyc = gTr[0][3] & 1u;
    gXhciExtra[5] = gEp0Type; gXhciExtra[6] = gEp0Cyc;
    if (dq != gEp0LastDq) { gEp0LastDq = dq; ++gEp0Changes; gEp0Stuck = 0; }
    gXhciExtra[7] = gEp0Changes;
    if (gEp0Type != 6 && gEp0Cyc == (dqlo & 1u)) {
        gEp0Pending = 1;
        ++gEp0Stuck;
        if (dq != gDbKickDq || (gEp0Stuck % 3u) == 0u) {
            if (gXhciRt.va && dboff >= 0x20 && dboff <= 0x3fe0) {
                volatile uint32_t *db = reinterpret_cast<volatile uint32_t *>(reinterpret_cast<volatile uint8_t *>(gXhciRt.va) + dboff);
                db[1] = 1u;
                barrier();
                ++gDbForced;
                gDbKickDq = dq;
            }
        }
    } else {
        gEp0Stuck = 0;
        gDbKickDq = 0;
    }
}
'''
text_probe = text_probe[:a] + NEW_INSPECT + text_probe[b:]
open(PATH, 'w', encoding='utf-8', newline='').write(text_probe)
text = text_probe
for old, new in ((OLD_GLOBALS, NEW_GLOBALS), (OLD_PUB, NEW_PUB)):
    n = text.count(old)
    if n != 1:
        print('anchor count', n, repr(old[:70])); sys.exit(1)
    text = text.replace(old, new)
open(PATH, 'w', encoding='utf-8', newline='').write(text)
print('build U edits applied to', PATH)


# === build V layer ===
# Single-threaded xHCI handler delivery, DWC3 doorbell flush, corrected DWC31 soft-reset threshold and host errata.
import sys as _sys
text = open(PATH, encoding='utf-8').read()

OLD_PRIMARY = '''    volatile int inFlight = 0;
    static void primary(void *) {
        QcomDwc3Nub *self = gActiveNub;
        native_usb_stats[11] = native_usb_stats[11] + 1;
        ++gIrqPrimary;
        captureTail();
        if (self && self->action) self->action(self->target, self->refcon, self, 0);
    }
    void unmask() {if (gActiveNub == this) armcpu_spi_mask(kIrq, !enabled);}
public:
    // The registered handler drains the event ring itself, so a poke costs nothing when the ring is empty. This replaces a
    // delivery the SPI owed us and never made.
    static void poke() {
        QcomDwc3Nub *self = gActiveNub;
        if (!self || !self->action || !self->enabled) return;
        if (__atomic_exchange_n((int *)&self->inFlight, 1, __ATOMIC_SEQ_CST)) {++gIrqBusy; return;}
        self->action(self->target, self->refcon, self, 0);
        ++gIrqDelivered;
        __atomic_store_n((int *)&self->inFlight, 0, __ATOMIC_SEQ_CST);
    }'''

NEW_PRIMARY = '''    volatile int inFlight = 0;
    volatile int pending = 0;
    static void primary(void *) {
        QcomDwc3Nub *self = gActiveNub;
        native_usb_stats[11] = native_usb_stats[11] + 1;
        ++gIrqPrimary;
        captureTail();
        // build V: Apple's handler is never entered from interrupt context. The line is held masked until the role
        // thread delivers the event, so the handler runs on one thread at a time (build T called it from both the
        // GIC handler and the 10 ms poke at once).
        if (self) {
            __atomic_store_n(&self->pending, 1, __ATOMIC_SEQ_CST);
            armcpu_spi_mask(kIrq, true);
        }
    }
    void unmask() {if (gActiveNub == this) armcpu_spi_mask(kIrq, !enabled);}
public:
    static void poke() {
        QcomDwc3Nub *self = gActiveNub;
        if (!self || !self->action || !self->enabled) return;
        if (__atomic_exchange_n((int *)&self->inFlight, 1, __ATOMIC_SEQ_CST)) {++gIrqBusy; return;}
        do {
            __atomic_store_n(&self->pending, 0, __ATOMIC_SEQ_CST);
            self->action(self->target, self->refcon, self, 0);
            ++gIrqDelivered;
        } while (__atomic_exchange_n(&self->pending, 0, __ATOMIC_SEQ_CST));
        __atomic_store_n((int *)&self->inFlight, 0, __ATOMIC_SEQ_CST);
        if (gActiveNub == self) armcpu_spi_mask(kIrq, !self->enabled);
    }'''

OLD_UNREG = '''        enabled = false;
        unmask();
        action = nullptr; target = nullptr; refcon = nullptr;
        return kIOReturnSuccess;'''

NEW_UNREG = '''        enabled = false;
        unmask();
        for (unsigned i = 0; i < 1000 && __atomic_load_n(&inFlight, __ATOMIC_SEQ_CST); ++i) IOSleep(1);
        action = nullptr; target = nullptr; refcon = nullptr;
        return kIOReturnSuccess;'''

OLD_DB = '''        at[0] = (uint32_t)value;
        barrier();
    }
};
OSDefineMetaClassAndStructors(QcomDwc3Xhci, AppleUSBXHCI)'''

NEW_DB = OLD_DB  # build V2: explicit ringDoorbell override dropped (not a virtual in the generated ABI header)

OLD_SRST = '    if (role != kRoleHost || ip == 0x5533u || (ip == 0x3331u && ver < 0x31393061u)) {'
NEW_SRST = '    if (role != kRoleHost || ip == 0x5533u || (ip == 0x3331u && ver < 0x3139302au)) {'

OLD_ERRATA = '''        gGlobals.va[0x12c / 4] = gGlobals.va[0x12c / 4] | (1u << 14);
        gGlobals.va[0x11c / 4] = gGlobals.va[0x11c / 4] | (1u << 10);
        if (ip == 0x3331u && ver == 0x3230302au) *gctl = *gctl & ~(1u << 0);
        barrier();'''

NEW_ERRATA = '''        gGlobals.va[0x12c / 4] = gGlobals.va[0x12c / 4] | (1u << 14);
        gGlobals.va[0x11c / 4] = gGlobals.va[0x11c / 4] | (1u << 10);
        // build V: DWC31 host errata (Cliffs dwc3_otg_start_host EL_23 / STAR 9001346572): USB2 inter-packet gap
        // add-on = 1 and USB2 retry disable, for DWC_usb31 revisions from 1.70a.
        if (ip == 0x3331u && ver >= 0x3137302au && ver != 0xffffffffu) {
            gGlobals.va[0x11c / 4] = (gGlobals.va[0x11c / 4] & ~(7u << 21)) | (1u << 21);
            gGlobals.va[0x60c / 4] = gGlobals.va[0x60c / 4] | (1u << 16);
        }
        if (ip == 0x3331u && ver == 0x3230302au) *gctl = *gctl & ~(1u << 0);
        barrier();'''

OLD_KICK = '''                db[1] = 1u;
                barrier();
                ++gDbForced;'''

NEW_KICK = '''                db[1] = 1u;
                barrier();
                (void)db[1];
                ++gDbForced;'''

OLD_PUBG = '    usbSet("usb-gevntcount", (unsigned long long)(gGlobals.va ? gGlobals.va[0x40c / 4] : 0), 32);'
NEW_PUBG = OLD_PUBG + '''
    usbSet("usb-guctl3", (unsigned long long)(gGlobals.va ? gGlobals.va[0x60c / 4] : 0), 32);
    usbSet("usb-gsbuscfg0", (unsigned long long)(gGlobals.va ? gGlobals.va[0x100 / 4] : 0), 32);
    usbSet("usb-gsbuscfg1", (unsigned long long)(gGlobals.va ? gGlobals.va[0x104 / 4] : 0), 32);
    usbSet("usb-gtxthrcfg", (unsigned long long)(gGlobals.va ? gGlobals.va[0x108 / 4] : 0), 32);
    usbSet("usb-grxthrcfg", (unsigned long long)(gGlobals.va ? gGlobals.va[0x10c / 4] : 0), 32);'''

for old, new in ((OLD_PRIMARY, NEW_PRIMARY), (OLD_UNREG, NEW_UNREG), (OLD_DB, NEW_DB), (OLD_SRST, NEW_SRST),
                 (OLD_ERRATA, NEW_ERRATA), (OLD_KICK, NEW_KICK), (OLD_PUBG, NEW_PUBG)):
    n = text.count(old)
    if n != 1:
        print('build V anchor count', n, repr(old[:70])); _sys.exit(1)
    text = text.replace(old, new)
open(PATH, 'w', encoding='utf-8', newline='').write(text)
print('build V2 edits applied to', PATH)

# === build W layer ===
# Stock Xiaomi Usb30InitHost host register values (Project-SunUEFI PianoUsbHost) plus EP0 data-buffer readback.
import sys as _wsys
text = open(PATH, encoding='utf-8').read()

W_OLD_ERRATA = '''        if (ip == 0x3331u && ver == 0x3230302au) *gctl = *gctl & ~(1u << 0);
        barrier();'''
W_NEW_ERRATA = '''        // build W: stock Xiaomi Usb30InitHost host values - GUCTL1 bits21-22 = 3, GSBUSCFG1|=0x1e00,
        // GRXTHRCFG|=0x04630000, GCTL.DSBLCLKGTNG. These are the values the stock UEFI leaves in the core for host mode.
        gGlobals.va[0x11c / 4] = gGlobals.va[0x11c / 4] | (1u << 22);
        gGlobals.va[0x104 / 4] = gGlobals.va[0x104 / 4] | 0x1e00u;
        gGlobals.va[0x10c / 4] = gGlobals.va[0x10c / 4] | 0x04630000u;
        *gctl = *gctl | (1u << 0);
        barrier();'''
W_OLD_GD = 'static Region gDcba, gDevCtx, gTrRing;'
W_NEW_GD = 'static Region gDcba, gDevCtx, gTrRing, gEp0Buf;'
W_OLD_GB = 'static uint64_t gDbKickDq, gEp0LastDq;'
W_NEW_GB = '''static uint64_t gDbKickDq, gEp0LastDq, gEp0BufPa;
static uint32_t gEp0Data[4];
static const char *const kEp0DataKeys[4] = {"usb-ep0d0", "usb-ep0d1", "usb-ep0d2", "usb-ep0d3"};'''
W_OLD_PB = '    usbSet("usb-ep0-changes", (unsigned long long)gEp0Changes, 32);'
W_NEW_PB = '''    usbSet("usb-ep0-changes", (unsigned long long)gEp0Changes, 32);
    for (unsigned i = 0; i < 4; ++i) usbSet(kEp0DataKeys[i], (unsigned long long)gEp0Data[i], 32);'''
W_OLD_TR = '''    for (unsigned i = 0; i < 4; ++i) for (unsigned w = 0; w < 4; ++w) gTr[i][w] = ring[i * 4 + w];'''
W_NEW_TR = W_OLD_TR + '''
    // build W: if the queued TD's data TRB points anywhere, read its 16 bytes back so we can see whether the controller
    // wrote the descriptor into the caller's buffer.
    for (unsigned i = 0; i < 4; ++i) gEp0Data[i] = 0;
    if (((ring[7] >> 10) & 0x3fu) == 3u) {
        const uint64_t bp = ((uint64_t)ring[5] << 32) | ring[4];
        const uint64_t bpage = bp & ~0xfffull;
        if (bpage && bpage != gEp0BufPa) {
            if (gEp0Buf.map) {gEp0Buf.map->release(); gEp0Buf.map = nullptr; gEp0Buf.va = nullptr;}
            if (!mapRam(gEp0Buf, bpage, 0x1000)) {gEp0BufPa = 0;} else gEp0BufPa = bpage;
        }
        if (gEp0Buf.va) {
            const uint32_t bo = (uint32_t)(bp & 0xfffu);
            if (bo <= 0x1000 - 16)
                for (unsigned i = 0; i < 4; ++i) gEp0Data[i] = gEp0Buf.va[(bo / 4) + i];
        }
    }'''

for _wo, _wn in ((W_OLD_ERRATA, W_NEW_ERRATA), (W_OLD_GD, W_NEW_GD), (W_OLD_GB, W_NEW_GB), (W_OLD_PB, W_NEW_PB), (W_OLD_TR, W_NEW_TR)):
    n = text.count(_wo)
    if n != 1:
        print('build W anchor count', n, repr(_wo[:60])); _wsys.exit(1)
    text = text.replace(_wo, _wn)
open(PATH, 'w', encoding='utf-8', newline='').write(text)
print('build W edits applied to', PATH)

# ---- build Y (2026-12-17): restore build K setCoreRole and vbusOverride placement ----
"""build Y: restore build K setCoreRole + vbusOverride placement in enterRole over build X source."""
import sys
ROOT = sys.argv[1] if len(sys.argv) > 1 else "device"
PATH = ROOT + "/drivers/QcomDwc3/QcomDwc3.cpp"
text = open(PATH, encoding="utf-8", newline="").read()
start = text.find("// __dwc3_set_mode")
end = text.find("// qmp_combo_typec_switch_set")
if start < 0 or end < 0 or end <= start:
    print("build Y restore: anchors not found", start, end); sys.exit(1)
KBLOCK = r"""// __dwc3_set_mode: a core soft reset between the roles, then the port capability.
void setCoreRole(int role) {
    if (gCoreRole == role) return;
    volatile uint32_t *gctl = gGlobals.va + 0x110 / 4;
    QcomDwc3Nub::route(nullptr);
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
        // build AG: restore the DWC_usb31 host errata and Xiaomi's stock host-initialisation values which
        // build Y accidentally replaced with the older K block. The errata need IP_GAP_ADD_ON=1 in GUCTL1
        // for DWC_usb31 1.70a and later; the stock Xiaomi host init uses the field value 3 (bits 21-22).
        if ((gGlobals.va[0x120 / 4] >> 16) == 0x3331u && gGlobals.va[0x1a0 / 4] >= 0x3137302au && gGlobals.va[0x1a0 / 4] != 0xffffffffu) {
            gGlobals.va[0x11c / 4] = (gGlobals.va[0x11c / 4] & ~(7u << 21)) | (1u << 21);
            gGlobals.va[0x60c / 4] = gGlobals.va[0x60c / 4] | (1u << 16);
        }
        // Stock Xiaomi Usb30InitHost host values: GSBUSCFG1 |= 0x1e00, GRXTHRCFG |= 0x04630000,
        // GCTL.DSBLCLKGTNG=1. These are from the stock Xiaomi host initialisation, not yet tested on sheng.
        gGlobals.va[0x104 / 4] = gGlobals.va[0x104 / 4] | 0x1e00u;
        gGlobals.va[0x10c / 4] = gGlobals.va[0x10c / 4] | 0x04630000u;
        *gctl = *gctl | (1u << 0);
        // build AK: keep the AI sparse control-transfer and host L1 settings, but restore the board-quirk
        // state of the PHY suspend/sleep controls. With these bits active the root port fell to U3 before
        // EP0 completed. An attached-device power hold now keeps the port active independently of them.
        gGlobals.va[0x12c / 4] = gGlobals.va[0x12c / 4] | (1u << 17);
        gGlobals.va[0x11c / 4] = gGlobals.va[0x11c / 4] | (1u << 8);
        gGlobals.va[0x200 / 4] = gGlobals.va[0x200 / 4] & ~((1u << 6) | (1u << 8));
        gGlobals.va[0x2c0 / 4] = gGlobals.va[0x2c0 / 4] & ~(1u << 17);
        barrier();
    } else {
        // Keep the verified device-mode PHY setup unchanged.
        gGlobals.va[0x200 / 4] = gGlobals.va[0x200 / 4] & ~(1u << 6 | 1u << 8);
        gGlobals.va[0x2c0 / 4] = gGlobals.va[0x2c0 / 4] & ~(1u << 17);
        barrier();
    }
    gCoreRole = role;
    gDeviceStackAllowed = role == kRoleDevice;
    repeater(false, role == kRoleHost);
}
"""
text = text[:start] + KBLOCK + text[end:]
needle = "    if (role == kRoleHost) {\n        enterHost();"
if text.count(needle) != 1:
    print("build Y restore: enterRole anchor count", text.count(needle)); sys.exit(1)
text = text.replace(needle, "    if (role == kRoleHost) {\n        vbusOverride(false);\n        enterHost();")
open(PATH, "w", encoding="utf-8", newline="").write(text)
print("build Y restore applied to", PATH)



# === build Z layer ===
# build Z: every diagnostic mapping of memory owned by Apple's USB stack is released at the end of each inspect.
# Build W's EP0 data readback kept a kernel CPU mapping of the caller's request buffer (and the older
# diagnostic maps of the DCBAA/device-context/transfer-ring could also outlive a failed enumeration).
# When IOUSBHostDevice is terminated after the descriptor timeout, those pages are freed while still mapped
# and pmap_recycle_page calls pmap_assert_free (pmap.c). Map only while copying the diagnostic fields, then
# release. The next inspect remaps fresh pages.
import sys as _zsys
_zstart = 'static void inspectXhci() {'
if text.count(_zstart) != 1:
    print('build Z inspectXhci anchor count', text.count(_zstart)); _zsys.exit(1)
text = text.replace(_zstart, 'static void inspectXhciOnce() {', 1)
Z_END = 'static void inspectSmmu() {'
if text.count(Z_END) != 1:
    print('build Z inspectSmmu anchor count', text.count(Z_END)); _zsys.exit(1)
Z_WRAP = '''// build Z: temporary diagnostic mappings only; never leave a kernel mapping of Apple-owned USB buffers behind.
static void inspectXhci() {
    inspectXhciOnce();
    if (gDcba.map) {gDcba.map->release(); gDcba.map = nullptr; gDcba.va = nullptr;}
    if (gDevCtx.map) {gDevCtx.map->release(); gDevCtx.map = nullptr; gDevCtx.va = nullptr;}
    if (gTrRing.map) {gTrRing.map->release(); gTrRing.map = nullptr; gTrRing.va = nullptr;}
    if (gEp0Buf.map) {gEp0Buf.map->release(); gEp0Buf.map = nullptr; gEp0Buf.va = nullptr;}
    gDcbaPa = 0; gDevCtxPa = 0; gTrPa = 0; gEp0BufPa = 0;
}

'''
text = text.replace(Z_END, Z_WRAP + Z_END, 1)
open(PATH, 'w', encoding='utf-8', newline='').write(text)
print('build Z temporary diagnostic mappings applied to', PATH)


# === build AL layer ===
import sys as _alsys
_al_pairs = [
    ("class QcomDwc3Xhci : public AppleUSBXHCI {", "static Region gXhciRt;\nstatic uint32_t gDbCalls, gDbFlushes;\nclass QcomDwc3Xhci : public AppleUSBXHCI {"),
    ("static Region gXhciRt, gEvSeg, gEvRing;", "static Region gEvSeg, gEvRing;"),
    ("        at[0] = (uint32_t)value;\n        barrier();\n    }\n};\nOSDefineMetaClassAndStructors(QcomDwc3Xhci, AppleUSBXHCI)", "        at[0] = (uint32_t)value;\n        barrier();\n    }\n    // build AL: keep the posted doorbell write ordered and read it back, as Uke's host trace does.\n    IOReturn ringDoorbell(uint32_t slot, uint32_t target) override {\n        __asm__ volatile(\"dmb oshst\" ::: \"memory\");\n        const IOReturn result = AppleUSBXHCI::ringDoorbell(slot, target);\n        ++gDbCalls;\n        if (result == kIOReturnSuccess) {\n            if (!gXhciRt.va && !mapRegion(gXhciRt, kCore, 0x4000)) return result;\n            const volatile uint32_t *rt = gXhciRt.va;\n            if (rt) {\n                const uint32_t base = rt[0x14 / 4] & ~3u;\n                const uint32_t slots = rt[1] & 0xffu;\n                if (slot <= slots && base >= 0x20 && base <= 0x7ffcu - slot * 4u) {\n                    (void)rt[base / 4 + slot];\n                    ++gDbFlushes;\n                }\n            }\n        }\n        return result;\n    }\n};\nOSDefineMetaClassAndStructors(QcomDwc3Xhci, AppleUSBXHCI)"),
    ("    usbSet(\"usb-db-forced\", (unsigned long long)gDbForced, 32);", "    usbSet(\"usb-db-forced\", (unsigned long long)gDbForced, 32);\n    usbSet(\"usb-db-calls\", (unsigned long long)gDbCalls, 32);\n    usbSet(\"usb-db-flushes\", (unsigned long long)gDbFlushes, 32);"),
    ("    if (gEp0Type != 6 && gEp0Cyc == (dqlo & 1u)) {\n        gEp0Pending = 1;\n        ++gEp0Stuck;\n        if (dq != gDbKickDq || (gEp0Stuck % 3u) == 0u) {\n            if (gXhciRt.va && dboff >= 0x20 && dboff <= 0x3fe0) {\n                volatile uint32_t *db = reinterpret_cast<volatile uint32_t *>(reinterpret_cast<volatile uint8_t *>(gXhciRt.va) + dboff);\n                db[1] = 1u;\n                barrier();\n                (void)db[1];\n                ++gDbForced;\n                gDbKickDq = dq;\n            }\n        }\n    } else {\n        gEp0Stuck = 0;\n        gDbKickDq = 0;\n    }", "    if (gEp0Type != 6 && gEp0Cyc == (dqlo & 1u)) {\n        gEp0Pending = 1;\n        ++gEp0Stuck;\n        // build AL: do not ring EP0 from the diagnostics; only the stack's own doorbell is allowed.\n    } else {\n        gEp0Stuck = 0;\n        gDbKickDq = 0;\n    }"),
]
for _alo, _aln in _al_pairs:
    _alc = text.count(_alo)
    if _alc != 1:
        print("build AL anchor count", _alc, repr(_alo[:80])); _alsys.exit(1)
    text = text.replace(_alo, _aln)
open(PATH, "w", encoding="utf-8", newline="").write(text)
print("build AL doorbell flush and no diagnostic kick applied to", PATH)


# === build AM layer ===
# Apple transfer completions target interrupter 1; the core SPI only reports interrupter 0.
# Provide four interrupt sources and deliver each enabled handler from the serialized role-thread poll.
import sys as _amsys
_amstart = "class QcomDwc3Nub : public IOService {"
_amend = "OSDefineMetaClassAndStructors(QcomDwc3Nub, IOService)"
if text.count(_amstart) != 1 or text.count(_amend) != 1:
    print('build AM class anchors', text.count(_amstart), text.count(_amend)); _amsys.exit(1)
_a = text.index(_amstart); _b = text.index(_amend, _a) + len(_amend)
_amclass = r'''static constexpr int kSources = 4;
class QcomDwc3Nub : public IOService {
    OSDeclareDefaultStructors(QcomDwc3Nub)
    IOInterruptAction action[kSources] = {};
    OSObject *target[kSources] = {};
    void *refcon[kSources] = {};
    bool enabled[kSources] = {};
    bool everEnabled[kSources] = {};
    volatile int inFlight = 0;
    volatile int pending = 0;
    static void primary(void *) {
        QcomDwc3Nub *self = gActiveNub;
        native_usb_stats[11] = native_usb_stats[11] + 1;
        ++gIrqPrimary;
        captureTail();
        if (self) {
            __atomic_store_n(&self->pending, 1, __ATOMIC_SEQ_CST);
            armcpu_spi_mask(kIrq, true);
        }
    }
    void unmask() {
        if (gActiveNub != this) return;
        bool any = false, held = false;
        for (int i = 0; i < kSources; ++i) {
            if (!action[i]) continue;
            any = any || enabled[i];
            held = held || (everEnabled[i] && !enabled[i]);
        }
        armcpu_spi_mask(kIrq, !(any && !held));
    }
public:
    // build AM: Apple allocates transfer TRBs to interrupter target 1, commands and port changes to 0.
    // The DWC3 core wires interrupter 0 to its SPI. Expose all interrupters as separate IOService sources and
    // deliver each enabled handler from the same serialized role-thread poll, even when only interrupter 0 raised an IRQ.
    static void poke() {
        QcomDwc3Nub *self = gActiveNub;
        if (!self) return;
        if (__atomic_exchange_n((int *)&self->inFlight, 1, __ATOMIC_SEQ_CST)) {++gIrqBusy; return;}
        do {
            __atomic_store_n(&self->pending, 0, __ATOMIC_SEQ_CST);
            for (int i = 0; i < kSources; ++i) {
                IOInterruptAction handler = self->action[i];
                OSObject *owner = self->target[i];
                void *context = self->refcon[i];
                if (handler && self->enabled[i]) {
                    handler(owner, context, self, i);
                    ++gIrqDelivered;
                }
            }
        } while (__atomic_exchange_n(&self->pending, 0, __ATOMIC_SEQ_CST));
        __atomic_store_n((int *)&self->inFlight, 0, __ATOMIC_SEQ_CST);
        if (gActiveNub == self) self->unmask();
    }
    static void route(QcomDwc3Nub *nub) {
        armcpu_spi_mask(kIrq, true);
        gActiveNub = nub;
        __asm__ volatile("dmb ish" ::: "memory");
        if (nub) nub->unmask();
    }
    IOReturn getInterruptType(int source, int *type) override {
        if (source < 0 || source >= kSources || !type) return kIOReturnNoInterrupt;
        *type = kIOInterruptTypeLevel;
        return kIOReturnSuccess;
    }
    IOReturn registerInterrupt(int source, OSObject *owner, IOInterruptAction handler, void *context) override {
        if (source < 0 || source >= kSources || !handler) return kIOReturnNoInterrupt;
        ++gIrqRegisters;
        if (action[source]) ++gIrqReplaced;
        target[source] = owner; refcon[source] = context; enabled[source] = false; everEnabled[source] = false;
        __asm__ volatile("dmb ish" ::: "memory");
        action[source] = handler;
        gActiveNub = this;
        __asm__ volatile("dmb ish" ::: "memory");
        if (!gLineAttached) {
            if (armcpu_spi_attach(kIrq, false, primary, nullptr, nullptr, nullptr) != kIOReturnSuccess) {action[source] = nullptr; ++gIrqRefusals; return kIOReturnNoResources;}
            gLineAttached = true;
        }
        unmask();
        return kIOReturnSuccess;
    }
    IOReturn unregisterInterrupt(int source) override {
        if (source < 0 || source >= kSources) return kIOReturnNoInterrupt;
        ++gIrqUnregisters;
        enabled[source] = false; everEnabled[source] = false;
        unmask();
        for (unsigned i = 0; i < 1000 && __atomic_load_n(&inFlight, __ATOMIC_SEQ_CST); ++i) IOSleep(1);
        action[source] = nullptr; target[source] = nullptr; refcon[source] = nullptr;
        unmask();
        return kIOReturnSuccess;
    }
    IOReturn enableInterrupt(int source) override {
        if (source < 0 || source >= kSources) return kIOReturnNoInterrupt;
        ++gIrqEnables;
        enabled[source] = true; everEnabled[source] = true;
        unmask();
        return kIOReturnSuccess;
    }
    IOReturn disableInterrupt(int source) override {
        if (source < 0 || source >= kSources) return kIOReturnNoInterrupt;
        ++gIrqDisables;
        enabled[source] = false;
        unmask();
        return kIOReturnSuccess;
    }
};
OSDefineMetaClassAndStructors(QcomDwc3Nub, IOService)'''
text = text[:_a] + _amclass + text[_b:]
open(PATH, 'w', encoding='utf-8', newline='').write(text)
print('build AM multi-interrupter delivery applied to', PATH)
