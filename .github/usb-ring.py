#!/usr/bin/env python3
"""usb-ring: publish the xHCI event ring contents and runtime registers for ioreg (diagnostic build only).
Run after usb-diag.py. Usage: usb-ring.py <device checkout root>"""
import sys

ROOT = sys.argv[1] if len(sys.argv) > 1 else 'device'
PATH = ROOT + '/drivers/QcomDwc3/QcomDwc3.cpp'

RING_DECL = r'''// usb=5: what the xHCI event ring holds. A control transfer the device never answered leaves no trace in the logs, so the
// TRBs the controller wrote are the only record of which stage (setup, data, status) the failure happened in.
static uint32_t gRingInfo[6];
static uint32_t gTrb[8][2];
static const char *const kTrbTypeKeys[8] = {"usb-trb0", "usb-trb1", "usb-trb2", "usb-trb3", "usb-trb4", "usb-trb5", "usb-trb6", "usb-trb7"};
static const char *const kTrbDataKeys[8] = {"usb-trb0d", "usb-trb1d", "usb-trb2d", "usb-trb3d", "usb-trb4d", "usb-trb5d", "usb-trb6d", "usb-trb7d"};
static const char *const kRingKeys[6] = {"usb-ring-erstsz", "usb-ring-base", "usb-ring-erdp", "usb-ring-crcr", "usb-ring-dcbaap", "usb-ring-config"};
'''
PUBLISH = r'''    usbSet("usb-last-device", (unsigned long long)native_usb_stats[53], 32);
    for (unsigned i = 0; i < 6; ++i) usbSet(kRingKeys[i], (unsigned long long)gRingInfo[i], 32);
    for (unsigned i = 0; i < 8; ++i) {
        usbSet(kTrbTypeKeys[i], (unsigned long long)gTrb[i][0], 32);
        usbSet(kTrbDataKeys[i], (unsigned long long)gTrb[i][1], 32);
    }'''
RING_FN = r'''// The event ring the system's xHCI driver left behind: the runtime register set holds the segment table address and size,
// the first segment table entry holds the ring itself, and the ring holds the last TRBs written before the dequeue pointer.
static Region gXhciRt, gEvSeg, gEvRing;
static uint64_t gEvSegPa = 0, gEvRingPa = 0;
static void hostRing() {
    if (!gXhciRegs.va) return;
    if (!gXhciRt.va && !mapRegion(gXhciRt, kCore, 0x4000)) return;
    const volatile uint32_t *cap = gXhciRt.va;
    if (!cap[0]) return;
    const volatile uint32_t *op = cap + (cap[0] & 0xffu) / 4;
    const uint32_t rtsoff = cap[0x18 / 4] & ~0x1fu;
    if (rtsoff < 0x20 || rtsoff > 0x3e00) return;
    gRingInfo[3] = op[0x18 / 4]; gRingInfo[4] = op[0x30 / 4]; gRingInfo[5] = op[0x38 / 4];
    const volatile uint32_t *rt = reinterpret_cast<const volatile uint32_t *>(reinterpret_cast<const volatile uint8_t *>(cap) + rtsoff);
    gRingInfo[0] = rt[0x28 / 4];
    if (!(gRingInfo[0] & 0xffffu)) return;
    const uint64_t segPa = ((uint64_t)rt[0x34 / 4] << 32) | (rt[0x30 / 4] & ~0x3fu);
    const uint64_t erdp = ((uint64_t)rt[0x3c / 4] << 32) | (rt[0x38 / 4] & ~0xfu);
    gRingInfo[2] = (uint32_t)erdp;
    if (!segPa) return;
    if (segPa != gEvSegPa) {
        if (gEvSeg.map) {gEvSeg.map->release(); gEvSeg.map = nullptr; gEvSeg.va = nullptr;}
        if (!mapRegion(gEvSeg, segPa, 0x1000)) {gEvSegPa = 0; return;}
        gEvSegPa = segPa;
    }
    const volatile uint32_t *seg = gEvSeg.va;
    if (!seg) return;
    const uint64_t ringPa = ((uint64_t)seg[1] << 32) | (seg[0] & ~0x3fu);
    const uint32_t entries = seg[2];
    gRingInfo[1] = (uint32_t)ringPa;
    if (!ringPa || entries < 8 || entries > 4096) return;
    if (ringPa != gEvRingPa) {
        if (gEvRing.map) {gEvRing.map->release(); gEvRing.map = nullptr; gEvRing.va = nullptr;}
        if (!mapRegion(gEvRing, ringPa, (uint64_t)entries * 16)) {gEvRingPa = 0; return;}
        gEvRingPa = ringPa;
    }
    if (!gEvRing.va) return;
    const uint64_t index = ((erdp > ringPa ? erdp - ringPa : 0) / 16) & (entries - 1);
    for (unsigned i = 0; i < 8; ++i) {
        const uint64_t j = (index + entries - 1 - i) & (entries - 1);
        const volatile uint32_t *trb = reinterpret_cast<const volatile uint32_t *>(reinterpret_cast<const volatile uint8_t *>(gEvRing.va) + j * 16);
        gTrb[i][0] = trb[3]; gTrb[i][1] = trb[2];
    }
}'''

EDITS = [
    ('// usb=4: what the role machine and the port manager see, published on the provider so the system side can read it with ioreg.\nstatic void publishUsbStats() {',
     RING_DECL + '// usb=4: what the role machine and the port manager see, published on the provider so the system side can read it with ioreg.\nstatic void publishUsbStats() {'),
    ('    usbSet("usb-last-device", (unsigned long long)native_usb_stats[53], 32);\n}',
     PUBLISH + '\n}'),
    ('\nvoid hostStats() {', '\n' + RING_FN + '\nvoid hostStats() {'),
    ('    native_usb_stats[51] = gXhciRegs.va[1];\n', '    native_usb_stats[51] = gXhciRegs.va[1];\n    hostRing();\n'),
]

with open(PATH, 'r', encoding='utf-8') as handle:
    text = handle.read()
for old, new in EDITS:
    if text.count(old) != 1:
        sys.exit('usb-ring: anchor count %d for %r' % (text.count(old), old[:60]))
    text = text.replace(old, new, 1)
with open(PATH, 'w', encoding='utf-8') as handle:
    handle.write(text)
print('usb-ring: patched', PATH)