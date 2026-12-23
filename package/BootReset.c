// SPDX-License-Identifier: MIT
// Board power transitions and opt-in reset diagnostics. Normal macOS shutdown
// uses the platform callback; BootLog arguments control diagnostic reset paths.
#include <kern/thread.h>
#include <machine/machine_routines.h>
#include <string.h>
#include <IOKit/IOLib.h>
#include <IOKit/IOPlatformExpert.h>
#include <kern/sched.h>
#include <pexpert/pexpert.h>
#include "BootResetCore.h"
#if defined(XNU_TARGET_OS_OSX) && XNU_TARGET_OS_OSX
#include "BootPower.h"
#endif

// Physical windows from the sheng devicetree (spmi@c400000 reg, reg-names core/chnls/obsrvr/cnfg).
enum {SpmiCore = 0xc400000, SpmiCoreSize = 0x3000, SpmiObsrvr = 0xc440000, SpmiChnls = 0xc500000, SpmiCnfg = 0xc42d000, SpmiCnfgSize = 0x4000};
static uint64_t boot_reset_page_size(void) {return (uint64_t)PAGE_SIZE;}
static uint64_t boot_reset_page_round(uint64_t size) {
  const uint64_t mask = boot_reset_page_size() - 1u;
  return (size + mask) & ~mask;
}
enum {PsciVersion = 0x84000000u, PsciFeatures = 0x8400000au, PsciSystemReset = 0x84000009u, PsciSystemReset2_32 = 0x84000012u,
      PsciSystemReset2_64 = 0xc4000012u};

// SMCCC call with two arguments; x0 and x2 come back (the Gunyah watchdog's status reports the time since the last ping in x2).
static uint64_t smc2(uint64_t fid, uint64_t a1, uint64_t a2, uint64_t *r2) {
  register uint64_t x0 __asm__("x0") = fid, x1 __asm__("x1") = a1, x2 __asm__("x2") = a2, x3 __asm__("x3") = 0;
  __asm__ volatile("smc #0" : "+r"(x0), "+r"(x1), "+r"(x2), "+r"(x3) :: "memory", "x4", "x5", "x6", "x7", "x8", "x9", "x10", "x11", "x12", "x13",
                   "x14", "x15", "x16", "x17");
  if (r2) *r2 = x2;
  return x0;
}

static uint64_t psci(uint64_t fid, uint64_t a1) {
  register uint64_t x0 __asm__("x0") = fid, x1 __asm__("x1") = a1, x2 __asm__("x2") = 0, x3 __asm__("x3") = 0;
  __asm__ volatile("smc #0" : "+r"(x0), "+r"(x1), "+r"(x2), "+r"(x3) :: "memory", "x4", "x5", "x6", "x7", "x8", "x9", "x10", "x11", "x12", "x13",
                   "x14", "x15", "x16", "x17");
  return x0;
}

#if defined(XNU_TARGET_OS_OSX) && XNU_TARGET_OS_OSX
static int pon_set_type(uint8_t type, char *text, unsigned cap);
static int pon_read_type(uint8_t *type);
static void pon_prepare(void);
static int platform_off_available, platform_reset_available;
static void boot_reset_clear_bootloader(void);
static int platform_power_invoke(uint32_t fid) {
  const int64_t status = (int64_t)psci(fid, 0);
  // A completed PSCI transition never returns to this kernel.
  IOLog("[power] PSCI %x returned %lld\n", fid, (long long)status);
  return -1;
}
static int platform_halt_restart(unsigned type) {
  char text[160];
  IOLog("[power] platform request %u off=%d reset=%d\n", type,
        platform_off_available, platform_reset_available);
  if (type == kPERestartCPU || type == kPEHaltCPU) {
    boot_reset_clear_bootloader();
  }
  if (type == kPEHaltCPU || type == kPEUPSDelayHaltCPU) {
    // Gunyah's SYSTEM_OFF and SYSTEM_RESET both drop PS_HOLD; the PMIC decides from the PS_HOLD reset type.
    // The bootloader leaves a reset type, so Android first writes SHUTDOWN and then drops PS_HOLD. Do the same.
    const int pon = pon_set_type(BR_PON_TYPE_SHUTDOWN, text, sizeof text);
    IOLog("[power] shutdown: %s\n", text);
    if (pon == 0) {
      (void)platform_power_invoke(BootPowerOff);
      // SYSTEM_OFF returned: SYSTEM_RESET also drops PS_HOLD, now with type SHUTDOWN, so the PMIC powers off.
      (void)platform_power_invoke(BootPowerReset);
      return -1;
    }
  } else if (type == kPERestartCPU) {
    uint8_t current = 0;
    if (pon_read_type(&current) == 0 && (current == BR_PON_TYPE_SHUTDOWN || current == BR_PON_TYPE_DVDD_SHUTDOWN)) {
      IOLog("[power] restart: PS_HOLD type %u is a shutdown, setting hard reset\n", current);
      (void)pon_set_type(BR_PON_TYPE_HARD_RESET, text, sizeof text);
      IOLog("[power] restart: %s\n", text);
    }
  }
  return boot_power_dispatch(type, platform_off_available, platform_reset_available,
                             platform_power_invoke);
}
void boot_reset_install_platform(void) {
  platform_off_available = (int32_t)psci(PsciFeatures, BootPowerOff) >= 0;
  platform_reset_available = (int32_t)psci(PsciFeatures, BootPowerReset) >= 0;
  pon_prepare();
  int (*expected)(unsigned) = NULL;
  const int installed = __atomic_compare_exchange_n(&PE_halt_restart, &expected,
      platform_halt_restart, 0, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE);
  IOLog("[power] platform handler %s off=%d reset=%d\n",
        installed ? "installed" : "retained", platform_off_available, platform_reset_available);
}
#endif

// ml_io_map hands out permanent mappings (io_submap, KMA_PERMANENT) that ml_io_unmap cannot free: its kmem_free on kernel_map panics with the
// map lock held (int-105 hung launchd that way). Mappings that are unmapped again must be unmappable ones (flags 7 = VM_WIMG_IO).
extern vm_offset_t ml_io_map_unmappable(vm_offset_t phys_addr, vm_size_t size, uint32_t flags);
static volatile uint32_t *map(uint64_t phys, uint64_t size) {return (volatile uint32_t *)ml_io_map_unmappable((vm_offset_t)phys, (vm_size_t)size, 7);}

struct reset_maps {
  struct br_arbiter a;
  struct br_found f;
  volatile uint32_t *core_map, *cnfg_map, *obs, *chn;
  uint64_t core_size, cnfg_size, obs_size, chn_size;
  int find;   // br_find's result, -1 before it ran
};
static void unmap_all(struct reset_maps *m) {
  if (m->core_map) ml_io_unmap((vm_offset_t)m->core_map, (vm_size_t)m->core_size);
  if (m->cnfg_map) ml_io_unmap((vm_offset_t)m->cnfg_map, (vm_size_t)m->cnfg_size);
  if (m->obs) ml_io_unmap((vm_offset_t)m->obs, (vm_size_t)m->obs_size);
  if (m->chn) ml_io_unmap((vm_offset_t)m->chn, (vm_size_t)m->chn_size);
  memset(m, 0, sizeof *m);
}
// Maps the arbiter, finds a peripheral's APID and maps its observer (and, when asked, read/write) channels. 0 = ready.
static int open_maps_ppid(struct reset_maps *m, int want_write, uint32_t ppid) {
  const uint64_t mask = boot_reset_page_size() - 1u;
  const uint64_t cnfg_off = (uint64_t)SpmiCnfg & mask;
  const uint64_t cnfg_base = (uint64_t)SpmiCnfg & ~mask;
  memset(m, 0, sizeof *m);
  m->find = -1;
  m->a.ee = 0;   // qcom,ee = <0>
  m->core_size = boot_reset_page_round(SpmiCoreSize);
  m->cnfg_size = boot_reset_page_round(cnfg_off + SpmiCnfgSize);
  m->core_map = map(SpmiCore, m->core_size);
  m->cnfg_map = map(cnfg_base, m->cnfg_size);
  if (!m->core_map || !m->cnfg_map) return 1;
  m->a.core = m->core_map;
  m->a.cnfg = (volatile uint32_t *)((volatile uint8_t *)m->cnfg_map + cnfg_off);
  m->find = br_find_ppid(&m->a, &m->f, ppid);
  if (m->find) return 2;
  m->obs_size = boot_reset_page_round((uint64_t)BR_OBS_APID_STRIDE * ((uint64_t)m->f.apid + 1));
  m->obs = map(SpmiObsrvr, m->obs_size);
  if (!m->obs) return 3;
  if (want_write) {
    m->chn_size = boot_reset_page_round((uint64_t)BR_CHNL_APID_STRIDE * ((uint64_t)m->f.apid + 1));
    m->chn = map(SpmiChnls, m->chn_size);
    if (!m->chn) return 4;
  }
  return 0;
}

static int open_maps(struct reset_maps *m, int want_write) {return open_maps_ppid(m, want_write, BR_SDAM_PPID);}

#if defined(XNU_TARGET_OS_OSX) && XNU_TARGET_OS_OSX
// PMK8550 PON_PBS, kept mapped from early boot: the shutdown path must not map memory or allocate.
struct pon_keep {
  struct reset_maps m;
  int ready;
};
static struct pon_keep pon;
static void pon_prepare(void) {
  struct reset_maps m;
  uint8_t type = 0, subtype = 0, ctl = 0, ctl2 = 0;
  int rc = open_maps_ppid(&m, 1, BR_PON_PPID);
  if (rc) {
    IOLog("[power] PON unavailable: open=%d find=%d\n", rc, m.find);
    unmap_all(&m);
    return;
  }
  if (m.f.owner != m.a.ee) {
    IOLog("[power] PON unavailable: apid %d is owned by EE %d\n", m.f.apid, m.f.owner);
    unmap_all(&m);
    return;
  }
  rc = br_read8(m.obs, &m.a, m.f.apid, BR_PON_TYPE, &type);
  if (!rc) rc = br_read8(m.obs, &m.a, m.f.apid, BR_PON_SUBTYPE, &subtype);
  if (rc || type != BR_PON_TYPE_PON || (subtype != BR_PON_SUBTYPE_GEN3_PBS && subtype != BR_PON_SUBTYPE_GEN3_HLOS)) {
    IOLog("[power] PON unavailable: read=%d type %02x subtype %02x (need PON GEN3)\n", rc, type, subtype);
    unmap_all(&m);
    return;
  }
  const int r1 = br_read8(m.obs, &m.a, m.f.apid, BR_PON_PS_HOLD_RST_CTL, &ctl);
  const int r2 = br_read8(m.obs, &m.a, m.f.apid, BR_PON_PS_HOLD_RST_CTL2, &ctl2);
  pon.m = m;
  pon.ready = 1;
  IOLog("[power] PON ready: apid %d subtype %02x ctl %02x (type %u) ctl2 %02x (enabled=%d) read=%d/%d\n",
        m.f.apid, subtype, ctl, (unsigned)(ctl & BR_PON_TYPE_MASK), ctl2, (ctl2 & BR_PON_RESET_EN) != 0, r1, r2);
}
static int pon_read_type(uint8_t *type) {
  if (!pon.ready) return -1;
  uint8_t v = 0;
  const int rc = br_read8(pon.m.obs, &pon.m.a, pon.m.f.apid, BR_PON_PS_HOLD_RST_CTL, &v);
  if (rc) return -2;
  *type = v & BR_PON_TYPE_MASK;
  return 0;
}
static int pon_set_type(uint8_t type, char *text, unsigned cap) {
  if (!pon.ready) {snprintf(text, cap, "PON not available"); return 1;}
  uint8_t ctl_before = 0, ctl_after = 0, dis_before = 0, dis_after = 0, en_before = 0, en_after = 0;
  // qpnp_pon_reset_config: disable, 500 us, write the type, enable again even when the type write failed.
  const int disable = br_update8(pon.m.obs, pon.m.chn, &pon.m.a, pon.m.f.apid,
                                 BR_PON_PS_HOLD_RST_CTL2, BR_PON_RESET_EN, 0, &dis_before, &dis_after);
  delay(500);
  const int change = disable ? -1 : br_update8(pon.m.obs, pon.m.chn, &pon.m.a, pon.m.f.apid,
                                               BR_PON_PS_HOLD_RST_CTL, BR_PON_TYPE_MASK, type, &ctl_before, &ctl_after);
  const int enable = br_update8(pon.m.obs, pon.m.chn, &pon.m.a, pon.m.f.apid,
                                BR_PON_PS_HOLD_RST_CTL2, BR_PON_RESET_EN, BR_PON_RESET_EN, &en_before, &en_after);
  snprintf(text, cap, "pshold type=%u disable=%d change=%d enable=%d ctl %02x->%02x ctl2 %02x->%02x->%02x",
           type, disable, change, enable, ctl_before, ctl_after, dis_before, dis_after, en_after);
  return (disable || change || enable) ? 1 : 0;
}
#endif

// The arbiter and the SDAM cell, read only. Fills text; returns 0 when the cell can be written (version known, APID found, owned by this EE).
int boot_reset_probe(char *text, unsigned cap) {
  const uint64_t ver = psci(PsciVersion, 0);
  const int64_t f_reset = (int64_t)psci(PsciFeatures, PsciSystemReset), f2_32 = (int64_t)psci(PsciFeatures, PsciSystemReset2_32),
                f2_64 = (int64_t)psci(PsciFeatures, PsciSystemReset2_64);
  struct reset_maps m;
  uint8_t cell = 0xff;
  int open_rc = open_maps(&m, 0), read_rc = -1;
  if (!open_rc) read_rc = br_read8(m.obs, &m.a, m.f.apid, BR_REBOOT_CELL, &cell);
  const int writable = !open_rc && !read_rc && m.f.owner == m.a.ee;
  snprintf(text, cap, "psci v%x reset=%lld reset2_32=%lld reset2_64=%lld | spmi v%08x apids=%u open=%d find=%d apid=%d owner=%d sdam48=%02x read=%d ok=%d",
           (unsigned)ver, (long long)f_reset, (long long)f2_32, (long long)f2_64, m.a.core ? m.f.version : 0, m.a.core ? m.f.apids : 0, open_rc,
           m.find, m.find ? -1 : m.f.apid, m.find ? -1 : m.f.owner, cell, read_rc, writable);
  unmap_all(&m);
  return writable ? 0 : 1;
}

// Persistent single-page SPMI write channel for lock-free reboot-reason clear on clean restart/shutdown.
static volatile uint32_t *saved_sdam_chn;
static uint8_t saved_normal_cell;

static void boot_reset_clear_bootloader(void) {
  if (!saved_sdam_chn) return;
  saved_sdam_chn[BR_WDATA0 / 4] = saved_normal_cell;
  saved_sdam_chn[BR_CMD / 4] = br_cmd(BR_OP_EXT_WRITEL, BR_REBOOT_CELL, 0);
  (void)br_wait(saved_sdam_chn);
}

// Writes "bootloader" into the reboot-reason cell and verifies it, without restarting. Done once early in an unattended run, it sends every
// later restart to fastboot: the timed one below, a watchdog bite, or a long press of the power key.
int boot_reset_mark_bootloader(char *text, unsigned cap) {
  struct reset_maps m;
  uint8_t before = 0xff, after = 0xff;
  int rc = open_maps(&m, 1);
  if (rc) {snprintf(text, cap, "mark refused: open=%d find=%d", rc, m.find); unmap_all(&m); return rc;}
  if (m.f.owner != m.a.ee) {snprintf(text, cap, "mark refused: apid %d is owned by EE %d", m.f.apid, m.f.owner); unmap_all(&m); return 5;}
  rc = br_set_bootloader(m.obs, m.chn, &m.a, m.f.apid, &before, &after);
  if (!rc && !saved_sdam_chn) {
    saved_normal_cell = (uint8_t)(before & ~BR_REBOOT_MASK);
    saved_sdam_chn = (volatile uint32_t *)ml_io_map(
        (vm_offset_t)(SpmiChnls + (uint64_t)BR_CHNL_APID_STRIDE * (uint64_t)m.f.apid), 0x1000);
  }
  snprintf(text, cap, "mark: cell %02x -> %02x rc=%d", before, after, rc);
  unmap_all(&m);
  return rc ? 10 + rc : 0;
}

// Writes "normal" (0) into the reboot-reason cell and verifies it. Firmware and the bootloader leave the cell at whatever the last reset
// requested; a stale "bootloader" value (2) sends the next power-on into fastboot instead of the boot menu, so early boot clears it.
int boot_reset_mark_normal(char *text, unsigned cap) {
  struct reset_maps m;
  uint8_t before = 0xff, after = 0xff;
  int rc = open_maps(&m, 1);
  if (rc) {snprintf(text, cap, "normal refused: open=%d find=%d", rc, m.find); unmap_all(&m); return rc;}
  if (m.f.owner != m.a.ee) {snprintf(text, cap, "normal refused: apid %d is owned by EE %d", m.f.apid, m.f.owner); unmap_all(&m); return 5;}
  rc = br_set_reason(m.obs, m.chn, &m.a, m.f.apid, BR_REBOOT_NORMAL, &before, &after);
  snprintf(text, cap, "normal: cell %02x -> %02x rc=%d", before, after, rc);
  unmap_all(&m);
  return rc ? 10 + rc : 0;
}

// Gunyah accepts watchdog timeouts up to 32000 ms. Firmware hands over an armed 30000 ms timer;
// this kernel pings it every 10 s until the unattended deadline. A zero deadline keeps it running.
_Static_assert(BR_WDT_TIMEOUT_MS <= 32000, "Gunyah watchdog timeout exceeds the hypervisor limit");
volatile int32_t boot_reset_wdt_stats[4];   // [0] status call result, [1] set-time result, [2] enable result, [3] pings sent
static uint32_t wdt_deadline;
static unsigned wdt_stopped;
static unsigned wdt_pinging;   // 1 while wdt_thread pings
void boot_reset_watchdog_stop(void) {
  __atomic_store_n(&wdt_stopped, 1, __ATOMIC_RELEASE);
}
static uint64_t watchdog_ticks(void) {
  uint64_t value;
  __asm__ volatile("isb\n\tmrs %0, cntpct_el0" : "=r"(value));
  return value;
}
static void wdt_thread(void *arg, wait_result_t wr) {
  (void)arg; (void)wr;
  thread_set_thread_name(current_thread(), "boot_watchdog");
  uint64_t f = 0; __asm__ volatile("mrs %0, cntfrq_el0" : "=r"(f)); if (!f) f = 19200000;
  const uint64_t start = watchdog_ticks();
  __atomic_store_n(&wdt_pinging, 1, __ATOMIC_RELEASE);
  while (!__atomic_load_n(&wdt_stopped, __ATOMIC_ACQUIRE) &&
         (!wdt_deadline || (watchdog_ticks() - start) / f < wdt_deadline)) {
    smc2(BR_WDT_PING, 0, 0, NULL);
    boot_reset_wdt_stats[3] = boot_reset_wdt_stats[3] + 1;
    IOSleep(10000);
  }
  __atomic_store_n(&wdt_pinging, 0, __ATOMIC_RELEASE);
}
// Platform sleep (ShengSleep.cpp, through ArmCpu's board tick every 10 s): the ping wdt_thread cannot send while the system sleeps, sent
// from the boot core with interrupts masked. Nothing unless that thread is pinging (the watchdog taken over, not stopped, its deadline
// not passed).
void boot_reset_watchdog_ping(void) {
  if (!__atomic_load_n(&wdt_pinging, __ATOMIC_ACQUIRE) || __atomic_load_n(&wdt_stopped, __ATOMIC_ACQUIRE)) return;
  smc2(BR_WDT_PING, 0, 0, NULL);
  boot_reset_wdt_stats[3] = boot_reset_wdt_stats[3] + 1;
}
// Platform sleep's deep wait (ArmCpu platform-sleep-psci): the boot core may lose power, and after a power-down every timer wake is a full
// system wake, so the 10 s ping cannot continue. The hypervisor watchdog is turned off for the sleep and back on, pinged, after it.
// Returns 0 when nothing needs pinging until the resume (also when this kernel does not ping the watchdog), else the refusal.
volatile int32_t boot_reset_wdt_sleep[3];   // [0] turned off for a sleep, [1] turned back on, [2] last control result
static unsigned wdt_sleep_off;
int boot_reset_watchdog_sleep_suspend(void) {
  if (!__atomic_load_n(&wdt_pinging, __ATOMIC_ACQUIRE) || __atomic_load_n(&wdt_stopped, __ATOMIC_ACQUIRE)) return 0;
  const int32_t rc = (int32_t)smc2(BR_WDT_CONTROL, BR_WDT_DISABLE, 0, NULL);
  boot_reset_wdt_sleep[2] = rc;
  if (rc != 0) return rc;
  wdt_sleep_off = 1;
  boot_reset_wdt_sleep[0] = boot_reset_wdt_sleep[0] + 1;
  return 0;
}
void boot_reset_watchdog_sleep_resume(void) {
  if (!wdt_sleep_off) return;
  wdt_sleep_off = 0;
  boot_reset_wdt_sleep[2] = (int32_t)smc2(BR_WDT_CONTROL, BR_WDT_ENABLE, 0, NULL);
  smc2(BR_WDT_PING, 0, 0, NULL);
  boot_reset_wdt_sleep[1] = boot_reset_wdt_sleep[1] + 1;
}
int boot_reset_watchdog(uint32_t deadline, char *text, unsigned cap) {
  uint64_t since = 0;
  const int64_t status = (int64_t)smc2(BR_WDT_STATUS, 0, 0, &since);
  boot_reset_wdt_stats[0] = (int32_t)status;
  if (status != 0) {snprintf(text, cap, "watchdog: status %lld, not armed", (long long)status); return 1;}
  uint32_t inherited = 0;
  PE_parse_boot_argn("uefi-watchdog", &inherited, sizeof inherited);
  if (inherited) {
    boot_reset_wdt_stats[1] = (int32_t)smc2(BR_WDT_PING, 0, 0, NULL);
  } else {
    smc2(BR_WDT_CONTROL, BR_WDT_DISABLE, 0, NULL);
    boot_reset_wdt_stats[1] = (int32_t)smc2(BR_WDT_SET_TIME, BR_WDT_TIMEOUT_MS, BR_WDT_TIMEOUT_MS, NULL);
  }
  if (boot_reset_wdt_stats[1]) {snprintf(text, cap, "watchdog: prepare %d", boot_reset_wdt_stats[1]); return 2;}
  boot_reset_wdt_stats[2] = inherited ? 0 : (int32_t)smc2(BR_WDT_CONTROL, BR_WDT_ENABLE, 0, NULL);
  if (boot_reset_wdt_stats[2]) {snprintf(text, cap, "watchdog: enable %d", boot_reset_wdt_stats[2]); return 4;}
  wdt_deadline = deadline;
  thread_t thread;
  if (kernel_thread_start_priority(wdt_thread, NULL, MAXPRI_KERNEL, &thread) != KERN_SUCCESS) {snprintf(text, cap, "watchdog: no thread"); return 3;}
  thread_deallocate(thread);
  snprintf(text, cap, "watchdog: armed=1 inherited=%u timeout=%u ms deadline=%us last-ping=%llu ms", inherited,
           BR_WDT_TIMEOUT_MS, deadline, (unsigned long long)since);
  return 0;
}

// Writes "bootloader" into the reboot-reason cell, verifies it, then PSCI SYSTEM_RESET. Returns only when something refused (text says what);
// the cell is left as it was in every refusal before the write.
int boot_reset_bootloader(char *text, unsigned cap) {
  struct reset_maps m;
  uint8_t before = 0xff, after = 0xff;
  int rc = open_maps(&m, 1);
  if (rc) {
    snprintf(text, cap, "reset refused: open=%d find=%d", rc, m.find);
    unmap_all(&m);
    return rc;
  }
  if (m.f.owner != m.a.ee) {
    snprintf(text, cap, "reset refused: apid %d is owned by EE %d", m.f.apid, m.f.owner);
    unmap_all(&m);
    return 5;
  }
  rc = br_set_bootloader(m.obs, m.chn, &m.a, m.f.apid, &before, &after);
  snprintf(text, cap, "reset: cell %02x -> %02x rc=%d", before, after, rc);
  unmap_all(&m);
  if (rc) return 10 + rc;
  psci(PsciSystemReset, 0);
  return 99;   // SYSTEM_RESET returned
}
