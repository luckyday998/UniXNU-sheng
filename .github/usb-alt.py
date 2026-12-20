"""usb-alt (build AN): enable DisplayPort alt-mode notifications on the PMIC GLINK USBC_PAN owner."""
import sys
ROOT = sys.argv[1] if len(sys.argv) > 1 else 'device'
PATH = ROOT + '/package/ShengBattery.cpp'
s = open(PATH, encoding='utf-8').read().replace('\r\n', '\n')
def sub(old, new):
    global s
    if s.count(old) != 1:
        raise SystemExit('anchor count %d: %r' % (s.count(old), old[:100]))
    s = s.replace(old, new, 1)

old = 'const ShengChargeCrypto kChargeCrypto = {chargeRandom, chargeHmac};\n}'
new = r'''const ShengChargeCrypto kChargeCrypto = {chargeRandom, chargeHmac};
// build AN: one-time PAN_EN over the PMIC GLINK USBC_PAN owner (32780), then parse and acknowledge alt-mode notifications.
// These counters use no QcomDwc3 state and add no traffic beyond the standard enable and per-notification ack.
struct AltDiag {
    uint32_t panTries, panResult, notify, acks, ackResult, lastLength, lastOpcode, bad;
    uint32_t w[4], port, orientation, mux, vid, svid, pin, hpd, hpdIrq, hpdHigh, lastType, shorts;
};
static AltDiag gAlt;
static bool gAltPan = false;
static uint32_t altLe16(const uint8_t *p) { return p[0] | (uint32_t)p[1] << 8; }
static uint32_t altLe32(const uint8_t *p) { return p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24; }
static void altPut32(uint8_t *p, uint32_t v) { p[0] = v; p[1] = v >> 8; p[2] = v >> 16; p[3] = v >> 24; }
static void altmodeReset() { gAlt = AltDiag(); gAltPan = false; }
static void altmodeEnable(ShengAdspChannel *ch) {
    if (!ch || gAltPan) return;
    gAltPan = true;
    uint8_t m[24]; bzero(m, sizeof m);
    altPut32(m, 32780); altPut32(m + 4, 1); altPut32(m + 8, 0x15); altPut32(m + 12, 0x10);
    ++gAlt.panTries;
    gAlt.panResult = (uint32_t)sheng_adsp_send(ch, m, sizeof m);
    IOLog("[usb-alt] PAN_EN tries=%u result=%d\n", gAlt.panTries, (int)gAlt.panResult);
}
static void altmodeReceive(ShengAdspChannel *ch, const uint8_t *data, uint32_t length) {
    if (!ch || length < 12) { ++gAlt.shorts; return; }
    gAlt.lastLength = length; gAlt.lastType = altLe32(data + 4); gAlt.lastOpcode = altLe32(data + 8);
    ++gAlt.notify;
    if (length < 28) { ++gAlt.bad; return; }
    for (unsigned i = 0; i < 4; ++i) gAlt.w[i] = altLe32(data + 12 + i * 4);
    const uint8_t *p = data + 12;
    gAlt.port = p[0]; gAlt.orientation = p[1]; gAlt.mux = p[2];
    gAlt.vid = altLe16(p + 4); gAlt.svid = altLe16(p + 6);
    gAlt.pin = p[8] & 0x3f; gAlt.hpd = (p[8] >> 6) & 1; gAlt.hpdIrq = (p[8] >> 7) & 1;
    if (gAlt.hpd) ++gAlt.hpdHigh;
    if ((gAlt.lastOpcode & 0xff) == 0x16) {
        uint8_t m[24]; bzero(m, sizeof m);
        altPut32(m, 32780); altPut32(m + 4, 1); altPut32(m + 8, 0x15); altPut32(m + 12, 0x11); m[16] = p[0];
        ++gAlt.acks; gAlt.ackResult = (uint32_t)sheng_adsp_send(ch, m, sizeof m);
        IOLog("[usb-alt] notify opcode=%08x port=%u orient=%u mux=%u vid=%04x svid=%04x pin=%u hpd=%u irq=%u ack=%d\n",
              gAlt.lastOpcode, gAlt.port, gAlt.orientation, gAlt.mux, gAlt.vid, gAlt.svid, gAlt.pin, gAlt.hpd, gAlt.hpdIrq, (int)gAlt.ackResult);
    }
}
}'''
sub(old, new)

old = '                sheng_battmgr_init(&self->bm);\n                sheng_charge_auth_init(&self->auth, self->chargeAuthEnabled ? &kChargeCrypto : nullptr);\n                self->cableKnown = self->usbDisconnected = false;\n                self->bm.sdp_limit_ua = self->sdpLimit;\n                self->wasUp = false;'
new = old.replace('self->wasUp = false;', 'self->wasUp = false;\n                altmodeReset();')
sub(old, new)
old = '                if (qcom_ucsi_start && self->ucsiDelayMs) {self->ucsiPending = true; self->ucsiTimer->setTimeoutMS(self->ucsiDelayMs);}\n                else if (qcom_ucsi_start) self->ucsiSend(qcom_ucsi_start(self->ucsiOut));'
sub(old, old + '\n                altmodeEnable(self->channel);')
old = '            if (qcom_ucsi_receive && length >= 4 && (data[0] | data[1] << 8 | data[2] << 16 | (uint32_t)data[3] << 24) == 32779u) {'
insert = '            if (length >= 4 && (data[0] | data[1] << 8 | data[2] << 16 | (uint32_t)data[3] << 24) == 32780u) {\n                altmodeReceive(self->channel, data, length);\n                continue;\n            }\n'
sub(old, insert + old)

old = '        number("USBOTGResult", bm.otg_result);'
new = old + r'''
        const uint32_t altValues[24] = {gAlt.panTries, gAlt.panResult, gAlt.notify, gAlt.acks, gAlt.ackResult, gAlt.lastLength, gAlt.lastOpcode, gAlt.bad,
            gAlt.w[0], gAlt.w[1], gAlt.w[2], gAlt.w[3], gAlt.port, gAlt.orientation, gAlt.mux, gAlt.vid, gAlt.svid, gAlt.pin,
            gAlt.hpd, gAlt.hpdIrq, gAlt.hpdHigh, gAlt.lastType, gAlt.shorts, 0};
        static const char *const altKeys[24] = {"usb-alt-0", "usb-alt-1", "usb-alt-2", "usb-alt-3", "usb-alt-4", "usb-alt-5",
            "usb-alt-6", "usb-alt-7", "usb-alt-8", "usb-alt-9", "usb-alt-10", "usb-alt-11", "usb-alt-12", "usb-alt-13",
            "usb-alt-14", "usb-alt-15", "usb-alt-16", "usb-alt-17", "usb-alt-18", "usb-alt-19", "usb-alt-20", "usb-alt-21",
            "usb-alt-22", "usb-alt-23"};
        for (unsigned i = 0; i < 24; ++i) number(altKeys[i], altValues[i]);'''
sub(old, new)
open(PATH, 'w', encoding='utf-8', newline='').write(s)
print('build AN alt-mode diagnostics applied to', PATH)
