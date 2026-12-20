// SPDX-License-Identifier: BSD-2-Clause-Patent
// AO Phase 1: with dp=1, switch the dock path to USB-C DP alt-mode and probe DPCD/EDID through DPTX AUX.
// The regular USB host path is untouched when the boot argument is absent. No DP interrupts are enabled.
#include <IOKit/IOLib.h>
#include <IOKit/IODeviceMemory.h>
#include <kern/thread.h>
#include <pexpert/pexpert.h>
#include <stdint.h>

extern "C" int sheng_i2c_hub2_xfer(uint8_t, uint8_t, bool, uint8_t *) __attribute__((weak_import));
extern "C" int qcom_qmp_set_dp_mode(bool, bool, bool) __attribute__((weak_import));

namespace {
struct Window { IOMemoryMap *map; volatile uint32_t *va; };
volatile uint32_t gDpState[6]; // svid, mux, orientation, pin, hpd, vid
volatile int gDpThread, gDpAttempt;

bool mapWindow(Window &w, uint64_t pa, uint64_t bytes) {
    IODeviceMemory *d = IODeviceMemory::withRange(pa, bytes);
    w.map = d ? d->map(kIOMapAnywhere | kIOMapInhibitCache) : nullptr;
    if (d) d->release();
    w.va = w.map ? reinterpret_cast<volatile uint32_t *>(w.map->getVirtualAddress()) : nullptr;
    return w.va != nullptr;
}
void unmapWindow(Window &w) { if (w.map) { w.map->release(); w.map = nullptr; w.va = nullptr; } }
uint32_t regRead(const Window &w, uint32_t off) { return w.va[off / 4]; }
void regWrite(const Window &w, uint32_t off, uint32_t value) { w.va[off / 4] = value; __sync_synchronize(); }

constexpr uint32_t kAuxDone = 1u << 3, kAuxWrongAddr = 1u << 6, kAuxTimeout = 1u << 9, kAuxNackDefer = 1u << 12,
    kAuxWrongCnt = 1u << 15, kAuxI2cNack = 1u << 18, kAuxI2cDefer = 1u << 21, kAuxErr = 1u << 27;
constexpr uint32_t kAuxAll = kAuxDone | kAuxWrongAddr | kAuxTimeout | kAuxNackDefer | kAuxWrongCnt | kAuxI2cNack | kAuxI2cDefer | kAuxErr;

// One DPTX AUX transaction. The controller is polled and all DP interrupt masks stay zero (the internal display owns SPI 83).
int dpAuxXfer(const Window &a, const Window &q, bool native, bool isRead, uint32_t addr, uint8_t *buf, uint8_t size, bool noStop) {
    if (!size || size > 16) return -4;
    const uint32_t stale = regRead(a, 0x20) & kAuxAll;
    if (stale) regWrite(a, 0x20, stale << 1);
    uint8_t hdr[4] = {
        (uint8_t)(((addr >> 16) & 0x0fu) | (isRead ? 0x10u : 0u)),
        (uint8_t)((addr >> 8) & 0xffu), (uint8_t)(addr & 0xffu), (uint8_t)(size - 1u)
    };
    const unsigned tx = isRead ? 0u : (unsigned)size;
    for (unsigned i = 0; i < tx + 4u; ++i) {
        const uint32_t b = (i < 4u) ? hdr[i] : buf[i - 4u];
        uint32_t word = (b << 8) & 0x0000ff00u;
        if (i == 0) word |= 0x80000000u; // INDEX_WRITE = 0
        regWrite(a, 0x234, word);
    }
    regWrite(a, 0x238, 0);
    (void)regRead(q, 0x2ae0);
    regWrite(q, 0x2a58, 0x1f); regWrite(q, 0x2a58, 0x9f); regWrite(q, 0x2a58, 0);
    uint32_t tc = 0x200u; // GO
    if (!native) { tc |= 0x100u; if (noStop) tc |= 0x800u; }
    regWrite(a, 0x238, tc);
    uint32_t st = 0;
    for (unsigned i = 0; i < 2500; ++i) { st = regRead(a, 0x20) & kAuxAll; if (st) break; IODelay(20); }
    if (st) regWrite(a, 0x20, st << 1);
    regWrite(a, 0x238, regRead(a, 0x238) & ~0x200u);
    if (!st || (st & (kAuxTimeout | kAuxErr | kAuxWrongAddr | kAuxWrongCnt))) {
        const uint32_t ctrl = regRead(a, 0x230);
        regWrite(a, 0x230, ctrl | 2u); IODelay(1000); regWrite(a, 0x230, ctrl & ~2u);
        return -3;
    }
    if (st & (kAuxNackDefer | kAuxI2cDefer)) return -2;
    if (st & kAuxI2cNack) return -1;
    if (!(st & kAuxDone)) return -3;
    if (isRead) {
        regWrite(a, 0x234, 0x80000001u); (void)regRead(a, 0x234);
        for (unsigned i = 0; i < (unsigned)size; ++i) buf[i] = (uint8_t)(regRead(a, 0x234) >> 8);
    }
    return (int)size;
}

bool dpcdRead(const Window &a, const Window &q, uint32_t addr, uint8_t *buf, uint8_t size) {
    for (unsigned t = 0; t < 10; ++t) {
        const int rc = dpAuxXfer(a, q, true, true, addr, buf, size, false);
        if (rc == (int)size) return true;
        if (rc == -3 && t == 3) regWrite(q, 0x2a24, 0x23);
        if (rc == -3 && t == 6) regWrite(q, 0x2a24, 0x1d);
        IODelay(rc == -2 ? 1000 : 2000);
    }
    return false;
}
bool dpI2cWrite(const Window &a, const Window &q, uint8_t device, uint8_t val, bool noStop) {
    for (unsigned t = 0; t < 8; ++t) {
        uint8_t b = val;
        const int rc = dpAuxXfer(a, q, false, false, device, &b, 1, noStop);
        if (rc == 1) return true;
        IODelay(1500);
    }
    return false;
}
bool dpI2cRead(const Window &a, const Window &q, uint8_t device, uint8_t *dst, uint8_t len) {
    for (unsigned t = 0; t < 10; ++t) {
        const int rc = dpAuxXfer(a, q, false, true, device, dst, len, false);
        if (rc == (int)len) return true;
        IODelay(1500);
    }
    return false;
}
bool dpEdidRead(const Window &a, const Window &q, uint8_t edid[128]) {
    for (unsigned off = 0; off < 128; off += 16) {
        if (!dpI2cWrite(a, q, 0x50, (uint8_t)off, true)) return false;
        if (!dpI2cRead(a, q, 0x50, edid + off, 16)) return false;
    }
    uint8_t sum = 0;
    for (unsigned i = 0; i < 128; ++i) sum = (uint8_t)(sum + edid[i]);
    return sum == 0;
}

int fsaXfer(uint8_t addr, uint8_t reg, bool read, uint8_t *value) {
    for (unsigned i = 0; i < 100; ++i) {
        const int rc = sheng_i2c_hub2_xfer(addr, reg, read, value);
        if (rc != -16) return rc;
        IOSleep(2);
    }
    return -16;
}

int dpDiagnostic(uint32_t reverse) {
    Window cc = {}, ahb = {}, phy = {}, gcc = {};
    int result = -1; unsigned step = 0; int qmp = 0;
    bool dpcdOk = false, edidOk = false;
    uint8_t cap[16] = {}, sink = 0, edid[128] = {};
    if (!sheng_i2c_hub2_xfer || !qcom_qmp_set_dp_mode) { IOLog("[usb-dp] missing hook\n"); return -95; }
    do {
        uint8_t v = 0;
        const int fr = fsaXfer(0x42, 0x04, true, &v);
        uint8_t off = (fr == 0 ? v : 0xf8u) & (uint8_t)~0x60u;
        const bool w0 = fsaXfer(0x42, 0x04, false, &off) == 0; IODelay(40);
        uint8_t sel = reverse ? 0x78 : 0x18;
        const bool w1 = fsaXfer(0x42, 0x05, false, &sel) == 0; IODelay(15);
        uint8_t on = 0xf8;
        const bool w2 = fsaXfer(0x42, 0x04, false, &on) == 0; IODelay(20);
        IOLog("[usb-dp] fsa read=%d writes=%u%u%u\n", fr, w0 ? 1u : 0u, w1 ? 1u : 0u, w2 ? 1u : 0u);
        if (fr || !w0 || !w1 || !w2) { step = 2; result = -2; break; }
        qmp = qcom_qmp_set_dp_mode(true, false, reverse != 0);
        IOLog("[usb-dp] qmp result=%d\n", qmp);
        if (!(qmp & 1)) { step = 3; result = -3; break; }
        if (!mapWindow(cc, 0x0af00000, 0xa000) || !mapWindow(ahb, 0x0ae90000, 0x2000) ||
            !mapWindow(phy, 0x088e8000, 0x3000) || !mapWindow(gcc, 0x100000, 0x60000)) { step = 4; result = -4; break; }
        if (regRead(gcc, 0x39060) & (1u << 31)) { step = 5; result = -5; break; }
        if (!(regRead(cc, 0x9000) & (1u << 31))) { step = 6; result = -6; break; }
        regWrite(cc, 0x81c0, 0);
        regWrite(cc, 0x81bc, regRead(cc, 0x81bc) | 1u);
        bool ok = false; for (unsigned i = 0; i < 2000; ++i) { if (!(regRead(cc, 0x81bc) & 1u)) { ok = true; break; } IODelay(5); }
        if (!ok) { step = 7; result = -7; break; }
        regWrite(cc, 0x8058, regRead(cc, 0x8058) | 1u);
        ok = false; for (unsigned i = 0; i < 2000; ++i) { if (!(regRead(cc, 0x8058) & (1u << 31))) { ok = true; break; } IODelay(5); }
        if (!ok) { step = 8; result = -8; break; }
        IOLog("[usb-dp] dispcc aux clock ready\n");
        regWrite(ahb, 0x14, 5); IODelay(1000); regWrite(ahb, 0x14, 0);
        regWrite(phy, 0x2a18, 0x67); regWrite(phy, 0x20dc, 0x17);
        regWrite(phy, 0x2a20, 0x00); regWrite(phy, 0x2a24, 0x13); regWrite(phy, 0x2a28, 0xa4);
        regWrite(phy, 0x2a2c, 0x00); regWrite(phy, 0x2a30, 0x0a); regWrite(phy, 0x2a34, 0x26);
        regWrite(phy, 0x2a38, 0x0a); regWrite(phy, 0x2a3c, 0x03); regWrite(phy, 0x2a40, 0xb7); regWrite(phy, 0x2a44, 0x03);
        regWrite(phy, 0x2a54, 0x1f);
        regWrite(ahb, 0x20, 0); regWrite(ahb, 0x24, 0);
        regWrite(ahb, 0x20c, 0); regWrite(ahb, 0x218, 0x00010013); regWrite(ahb, 0x21c, 0x03e800fa);
        regWrite(ahb, 0x220, 0x01f407d0); regWrite(ahb, 0x200, 1); regWrite(ahb, 0x23c, 0xffff); regWrite(ahb, 0x240, 0xffff);
        uint32_t ctrl = regRead(ahb, 0x230); regWrite(ahb, 0x230, ctrl | 2u); IODelay(1000); regWrite(ahb, 0x230, ctrl & ~2u);
        regWrite(ahb, 0x230, regRead(ahb, 0x230) | 1u); IODelay(2000);
        dpcdOk = dpcdRead(ahb, phy, 0, cap, 16);
        if (!dpcdOk) { step = 9; result = -9; break; }
        (void)dpcdRead(ahb, phy, 0x200, &sink, 1);
        IOLog("[usb-dp] dpcd rev=%x.%x max=%x lanes=%u sink=%u\n", (unsigned)(cap[0] >> 4), (unsigned)(cap[0] & 15), (unsigned)cap[1], (unsigned)(cap[2] & 0x1f), (unsigned)sink);
        edidOk = dpEdidRead(ahb, phy, edid);
        if (!edidOk) { step = 10; result = -10; break; }
        const uint32_t hdr = ((uint32_t)edid[0] << 24) | ((uint32_t)edid[1] << 16) | ((uint32_t)edid[2] << 8) | (uint32_t)edid[3];
        const uint32_t product = (uint32_t)edid[10] | ((uint32_t)edid[11] << 8);
        IOLog("[usb-dp] edid header=%08x product=%04x\n", hdr, product);
        result = 0;
    } while (0);
    unmapWindow(cc); unmapWindow(ahb); unmapWindow(phy); unmapWindow(gcc);
    IOLog("[usb-dp] done result=%d step=%u qmp=%d dpcd=%u edid=%u\n", result, step, qmp, dpcdOk ? 1u : 0u, edidOk ? 1u : 0u);
    return result;
}

void dpWorker(void *, wait_result_t) {
    for (;;) {
        const uint32_t svid = __atomic_load_n(&gDpState[0], __ATOMIC_ACQUIRE);
        const uint32_t mux = __atomic_load_n(&gDpState[1], __ATOMIC_ACQUIRE);
        const uint32_t orient = __atomic_load_n(&gDpState[2], __ATOMIC_ACQUIRE);
        const uint32_t pin = __atomic_load_n(&gDpState[3], __ATOMIC_ACQUIRE);
        const uint32_t hpd = __atomic_load_n(&gDpState[4], __ATOMIC_ACQUIRE);
        if (!hpd) { __atomic_store_n(&gDpAttempt, 0, __ATOMIC_RELEASE); IOSleep(200); continue; }
        if (svid != 0xff01u || !mux) { IOSleep(200); continue; }
        if (__atomic_exchange_n(&gDpAttempt, 1, __ATOMIC_SEQ_CST)) { IOSleep(200); continue; }
        const bool reverse = orient == 1u;
        IOLog("[usb-dp] attach svid=%04x mux=%u pin=%u orient=%u hpd=%u\n", svid, mux, pin, orient, hpd);
        (void)dpDiagnostic(reverse ? 1u : 0u);
        __atomic_store_n(&gDpAttempt, 2, __ATOMIC_RELEASE);
    }
}
} // namespace

extern "C" void sheng_dp_altmode(uint32_t svid, uint32_t mux, uint32_t orient, uint32_t pin, uint32_t hpd, uint32_t vid) {
    __atomic_store_n(&gDpState[0], svid, __ATOMIC_RELEASE);
    __atomic_store_n(&gDpState[1], mux, __ATOMIC_RELEASE);
    __atomic_store_n(&gDpState[2], orient, __ATOMIC_RELEASE);
    __atomic_store_n(&gDpState[3], pin, __ATOMIC_RELEASE);
    __atomic_store_n(&gDpState[4], hpd, __ATOMIC_RELEASE);
    __atomic_store_n(&gDpState[5], vid, __ATOMIC_RELEASE);
}

extern "C" void sheng_dp_start(void) {
    uint32_t enabled = 0;
    if (!PE_parse_boot_argn("dp", &enabled, sizeof enabled) || !enabled) return;
    if (__atomic_exchange_n(&gDpThread, 1, __ATOMIC_SEQ_CST)) return;
    thread_t thread = nullptr;
    IOLog("[usb-dp] worker start\n");
    if (kernel_thread_start(dpWorker, nullptr, &thread) == KERN_SUCCESS) thread_deallocate(thread);
}
