#!/usr/bin/env python3
from pathlib import Path

src = Path('/mnt/f/UniXNU/work-bh547/01-rebuild-bl-min.sh').read_text()
assert 'BL_VERIFY_TEST="${BL_VERIFY_TEST:-1}"' in src
dst = src.replace('BL_VERIFY_TEST="${BL_VERIFY_TEST:-1}"', 'BL_VERIFY_TEST="${BL_VERIFY_TEST:-0}"', 1)
dst = dst.replace(
    'A830_THERMAL_LOOP=1 bash "$M/01-rebuild.sh"',
    'UFS_CAND=/root/work/xuanyuan-24A446/tmp/bh547-ufs-wifi/libXuanyuanStorage.a A830_THERMAL_LOOP=1 bash "$M/01-rebuild-with-cand.sh"',
    1,
)
dst = dst.replace('echo "BL-MIN REBUILD COMPLETE"', 'echo "WIFI-S2A REBUILD COMPLETE"', 1)

anchor = 'print(f"Patched bl-min cleanly (verify_test={verify_test})")\nPY'
assert dst.count(anchor) == 1

wifi_patch_code = r"""# 6. Inject boot-arg-gated (xwf=1/2/3) Stage 1 + Stage 2A Wi-Fi MHI probe into A830Probe.cpp
phy_seq_rows = Path("/mnt/f/UniXNU/work-bh547/peach-fw/xuanyuan_phy_seq.inc").read_text()
assert len(phy_seq_rows.strip().splitlines()) == 128

probe_text = probe_path.read_text()
inc_anchor = '#include "XuanyuanGpuInputs.h"\n'
assert probe_text.count(inc_anchor) == 1
if '#include "Sm8750Rpmh.h"' not in probe_text:
    probe_text = probe_text.replace(inc_anchor, inc_anchor + '#include "Sm8750Rpmh.h"\n', 1)

diag_anchor = 'extern "C" bool xuanyuan_desktop_fixture_swipe(void);\n'
assert probe_text.count(diag_anchor) == 1

wifi_code = r'''
extern "C" int sm8750_smmu_configuration_take(uint32_t) __attribute__((weak_import));
extern "C" int sm8750_smmu_configuration_give(uint32_t) __attribute__((weak_import));
extern "C" volatile int native_gpu_addon_stage __attribute__((weak_import));
extern "C" volatile uint32_t native_ufs_extra_stream __attribute__((weak_import));
extern "C" uint8_t *native_ufs_extra_va __attribute__((weak_import));
extern "C" volatile uint32_t native_ufs_extra_uncached __attribute__((weak_import));
extern "C" volatile uint32_t native_ufs_extra_iova __attribute__((weak_import));
extern "C" volatile uint32_t native_ufs_extra_bytes __attribute__((weak_import));
extern "C" volatile uint64_t native_ufs_extra_phys __attribute__((weak_import));
extern "C" volatile uint32_t native_ufs_extra_atos[8] __attribute__((weak_import));
extern "C" int native_ufs_extra_fault(uint32_t *) __attribute__((weak_import));
extern "C" int xuanyuan_wifi_vfs_read(const char *path, uint8_t **data_out, uint32_t *size_out) __attribute__((weak_import));

namespace {

class WifiMmio {
public:
    WifiMmio(uint64_t phys, uint64_t size) : size_(size) {
        desc_ = IOMemoryDescriptor::withPhysicalAddress(phys, size, kIODirectionInOut);
        if (desc_)
            map_ = desc_->map(kIOMapInhibitCache);
    }
    ~WifiMmio() {
        if (map_) map_->release();
        if (desc_) desc_->release();
    }
    bool ok() const { return map_ != nullptr; }
    uint32_t rd(uint32_t off) const {
        if (!map_ || (off & 3u) || uint64_t(off) + 4u > size_) return 0xffffffffu;
        return *reinterpret_cast<const volatile uint32_t *>(map_->getVirtualAddress() + off);
    }
    void wr(uint32_t off, uint32_t val) const {
        if (!map_ || (off & 3u) || uint64_t(off) + 4u > size_) return;
        *reinterpret_cast<volatile uint32_t *>(map_->getVirtualAddress() + off) = val;
        __builtin_arm_dsb(0xf);
    }
    static uint32_t ioRead(void *ctx, uint32_t off) {
        return static_cast<WifiMmio *>(ctx)->rd(off);
    }
    static void ioWrite(void *ctx, uint32_t off, uint32_t val) {
        static_cast<WifiMmio *>(ctx)->wr(off, val);
    }
    static void ioDelay(void *, unsigned us) { IODelay(us); }

private:
    uint64_t size_ = 0;
    IOMemoryDescriptor *desc_ = nullptr;
    IOMemoryMap *map_ = nullptr;
};

static bool wifiWaitClear(const WifiMmio &m, uint32_t reg, uint32_t mask, unsigned tries, unsigned usStep) {
    for (unsigned i = 0; i < tries; ++i) {
        if ((m.rd(reg) & mask) == 0u) return true;
        IODelay(usStep);
    }
    return (m.rd(reg) & mask) == 0u;
}

static void wifiTlmmPin(const WifiMmio &tlmm, unsigned pin, uint32_t cfgVal, int outVal) {
    const uint32_t cfgOff = 0x1000u * pin;
    const uint32_t ioOff = cfgOff + 4u;
    const uint32_t cur = tlmm.rd(cfgOff);
    if (cur & (1u << 11)) {
        tlmm.wr(cfgOff, cur & ~(1u << 12));
    }
    if (outVal >= 0) tlmm.wr(ioOff, outVal ? 2u : 0u);
    tlmm.wr(cfgOff, cfgVal);
    if (outVal >= 0) tlmm.wr(ioOff, outVal ? 2u : 0u);
}

static int wifiSpmiWait(const WifiMmio &ch, uint32_t offBase) {
    for (unsigned n = 0; n < 100000u; ++n) {
        const uint32_t st = ch.rd(offBase + 8u);
        if (st & 1u) return (st & 0xeu) ? int(st & 0xeu) : 0;
    }
    return -1;
}

static int wifiSpmiRead8(const WifiMmio &obs, int apid, uint8_t reg, uint8_t *val) {
    const uint32_t base = 0x20u * uint32_t(apid);
    obs.wr(base, (1u << 27) | (uint32_t(reg) << 4));
    const int rc = wifiSpmiWait(obs, base);
    if (rc == 0) *val = uint8_t(obs.rd(base + 0x18u) & 0xffu);
    return rc;
}

static int wifiSpmiWrite8(const WifiMmio &chPage, uint8_t reg, uint8_t val) {
    chPage.wr(0x10u, val);
    chPage.wr(0x00u, uint32_t(reg) << 4);
    return wifiSpmiWait(chPage, 0u);
}

// Write-combining DMA safe helpers (strictly 32-bit aligned accesses, never DC ZVA or merged 64-bit stores)
static inline void wifiWcW32(uint8_t *base, uint32_t off, uint32_t val) {
    __asm__ volatile("str %w0, [%1]" : : "r"(val), "r"(base + off) : "memory");
}

static inline uint32_t wifiWcR32(const uint8_t *base, uint32_t off) {
    uint32_t val = 0;
    __asm__ volatile("ldr %w0, [%1]" : "=r"(val) : "r"(base + off) : "memory");
    return val;
}

static inline void wifiWcW64(uint8_t *base, uint32_t off, uint64_t val) {
    wifiWcW32(base, off, uint32_t(val));
    wifiWcW32(base, off + 4u, uint32_t(val >> 32));
}

static inline uint64_t wifiWcR64(const uint8_t *base, uint32_t off) {
    const uint64_t lo = wifiWcR32(base, off);
    const uint64_t hi = wifiWcR32(base, off + 4u);
    return lo | (hi << 32);
}

static void wifiDmaZero32(uint8_t *dst, uint32_t bytes) {
    uint32_t i = 0;
    for (; i + 4u <= bytes; i += 4u) wifiWcW32(dst, i, 0u);
    for (; i < bytes; ++i) dst[i] = 0u;
}

static void wifiDmaCopy32(uint8_t *dst, const uint8_t *src, uint32_t bytes) {
    uint32_t i = 0;
    for (; i + 4u <= bytes; i += 4u) {
        uint32_t w = 0;
        memcpy(&w, src + i, 4u);
        wifiWcW32(dst, i, w);
    }
    for (; i < bytes; ++i) dst[i] = src[i];
}

// Inline MhiBoot state machine (matching UniXNU-sheng MhiBoot)
enum {
    kMhiReglen = 0x00u, kMhiBhioff = 0x28u, kMhiBhieoff = 0x2cu, kMhiCtrl = 0x38u, kMhiStatus = 0x48u,
    kMhiCtrlReset = 1u << 1, kMhiStatusReady = 1u << 0, kMhiStatusSysErr = 1u << 2, kMhiStateShift = 8u,
    kBhiImgAddrLo = 0x08u, kBhiImgAddrHi = 0x0cu, kBhiImgSize = 0x10u, kBhiImgTxDb = 0x18u,
    kBhiIntVec = 0x20u, kBhiExecEnv = 0x28u, kBhiStatus = 0x2cu, kBhiErrCode = 0x30u,
    kBhieTxVecAddrLo = 0x2cu, kBhieTxVecAddrHi = 0x30u, kBhieTxVecSize = 0x34u, kBhieTxVecDb = 0x3cu, kBhieTxVecStatus = 0x44u,
    kMhiSeqMask = 0x3fffffffu, kMhiXferSuccess = 2u, kMhiXferError = 3u,
};
enum { kMhiStateReset = 0, kMhiStateReady = 1, kMhiStateM0 = 2, kMhiStateSysErr = 0xff };
enum { kMhiEePbl = 0, kMhiEeSbl = 1, kMhiEeAmss = 2, kMhiEeRddm = 3, kMhiEeWfw = 4, kMhiEeEdl = 6 };
enum {
    kMhiIdle, kMhiResetting, kMhiSblLoading, kMhiWaitReady, kMhiNeedContexts,
    kMhiWaitSbl, kMhiImageLoading, kMhiWaitMission, kMhiDone, kMhiFailed
};
enum {
    kMhiErrNone, kMhiErrLayout, kMhiErrNotPbl, kMhiErrBhi, kMhiErrBhie,
    kMhiErrSysErr, kMhiErrTimeout, kMhiErrState, kMhiErrRddm
};

struct MhiBootState {
    const WifiMmio *mhi;
    uint32_t space;
    uint32_t bhi, bhie, reglen;
    uint32_t phase, error, failed_phase, ee, state;
    uint32_t seq, errcode, last_status;
    uint64_t sbl_addr, table_addr;
    uint32_t sbl_size, table_size, msi_vector;
};

static uint32_t mhiFail(MhiBootState &m, uint32_t err) {
    m.failed_phase = m.phase;
    m.error = err;
    m.phase = kMhiFailed;
    return m.phase;
}

static uint32_t mhiEe(MhiBootState &m) { return m.ee = m.mhi->rd(m.bhi + kBhiExecEnv); }

static uint32_t mhiStartSbl(MhiBootState &m) {
    m.mhi->wr(m.bhi + kBhiIntVec, m.msi_vector);
    m.mhi->wr(m.bhi + kBhiImgAddrHi, uint32_t(m.sbl_addr >> 32));
    m.mhi->wr(m.bhi + kBhiImgAddrLo, uint32_t(m.sbl_addr));
    m.mhi->wr(m.bhi + kBhiImgSize, m.sbl_size);
    m.mhi->wr(m.bhi + kBhiImgTxDb, m.seq);
    m.phase = kMhiSblLoading;
    return m.phase;
}

static uint32_t mhiStartImage(MhiBootState &m) {
    m.seq = (m.seq + 1u) & kMhiSeqMask;
    if (!m.seq) m.seq = 1u;
    m.mhi->wr(m.bhie + kBhieTxVecAddrHi, uint32_t(m.table_addr >> 32));
    m.mhi->wr(m.bhie + kBhieTxVecAddrLo, uint32_t(m.table_addr));
    m.mhi->wr(m.bhie + kBhieTxVecSize, m.table_size);
    m.mhi->wr(m.bhie + kBhieTxVecDb, m.seq);
    m.phase = kMhiImageLoading;
    return m.phase;
}

static int mhiBootOpen(MhiBootState &m, const WifiMmio &mhi, uint32_t space) {
    memset(&m, 0, sizeof(m));
    m.mhi = &mhi;
    m.space = space;
    m.reglen = space ? space : mhi.rd(kMhiReglen);
    m.bhi = mhi.rd(kMhiBhioff);
    m.bhie = mhi.rd(kMhiBhieoff);
    const bool good = m.reglen >= 0x100u && m.reglen <= 0x100000u &&
        m.bhi >= 0x100u && m.bhi + kBhiErrCode + 4u <= m.reglen &&
        m.bhie >= 0x100u && m.bhie + kBhieTxVecStatus + 4u <= m.reglen &&
        !(m.bhi & 3u) && !(m.bhie & 3u);
    if (!good) { m.phase = kMhiFailed; m.error = kMhiErrLayout; return -1; }
    m.phase = kMhiIdle;
    return 0;
}

static uint32_t mhiBootBegin(MhiBootState &m, uint32_t msiVec, uint64_t sblAddr, uint32_t sblSize,
    uint64_t tblAddr, uint32_t tblSize, uint32_t seq) {
    if (m.phase != kMhiIdle) return mhiFail(m, kMhiErrState);
    m.msi_vector = msiVec;
    m.sbl_addr = sblAddr; m.sbl_size = sblSize;
    m.table_addr = tblAddr; m.table_size = tblSize;
    m.seq = seq & kMhiSeqMask;
    if (!m.seq) m.seq = 1u;
    const uint32_t ee = mhiEe(m);
    if (ee != kMhiEePbl && ee != kMhiEeEdl) return mhiFail(m, kMhiErrNotPbl);
    const uint32_t st = m.mhi->rd(kMhiStatus);
    m.state = (st >> kMhiStateShift) & 0xffu;
    m.mhi->wr(m.bhi + kBhiIntVec, msiVec);
    if ((st & kMhiStatusSysErr) || m.state == kMhiStateSysErr) {
        m.mhi->wr(kMhiCtrl, kMhiCtrlReset);
        m.phase = kMhiResetting;
        return m.phase;
    }
    return mhiStartSbl(m);
}

static uint32_t mhiBootStep(MhiBootState &m) {
    if (m.phase == kMhiIdle || m.phase == kMhiDone || m.phase == kMhiFailed || m.phase == kMhiNeedContexts)
        return m.phase;
    const uint32_t st = m.mhi->rd(kMhiStatus);
    if (st == 0xffffffffu) return m.phase;
    m.state = (st >> kMhiStateShift) & 0xffu;
    if (m.phase == kMhiResetting) {
        if (m.mhi->rd(kMhiCtrl) & kMhiCtrlReset) return m.phase;
        return mhiStartSbl(m);
    }
    const uint32_t ee = mhiEe(m);
    if (ee == kMhiEeRddm) return mhiFail(m, kMhiErrRddm);
    if ((st & kMhiStatusSysErr) || m.state == kMhiStateSysErr) return mhiFail(m, kMhiErrSysErr);
    switch (m.phase) {
    case kMhiSblLoading: {
        const uint32_t bhi = m.mhi->rd(m.bhi + kBhiStatus);
        m.last_status = bhi;
        if (bhi == 0xffffffffu) return m.phase;
        if ((bhi >> 30) == kMhiXferError) { m.errcode = m.mhi->rd(m.bhi + kBhiErrCode); return mhiFail(m, kMhiErrBhi); }
        if ((bhi >> 30) != kMhiXferSuccess) return m.phase;
        m.phase = kMhiWaitReady;
        return mhiBootStep(m);
    }
    case kMhiWaitReady:
        if ((m.mhi->rd(kMhiCtrl) & kMhiCtrlReset) || !(st & kMhiStatusReady)) return m.phase;
        m.phase = kMhiNeedContexts;
        return m.phase;
    case kMhiWaitSbl:
        if (ee == kMhiEeAmss || ee == kMhiEeWfw) { m.phase = kMhiDone; return m.phase; }
        if (ee != kMhiEeSbl) return m.phase;
        return mhiStartImage(m);
    case kMhiImageLoading: {
        const uint32_t tx = m.mhi->rd(m.bhie + kBhieTxVecStatus);
        m.last_status = tx;
        if ((tx & kMhiSeqMask) != m.seq) return m.phase;
        if ((tx >> 30) == kMhiXferError) return mhiFail(m, kMhiErrBhie);
        if ((tx >> 30) != kMhiXferSuccess) return m.phase;
        m.phase = kMhiWaitMission;
        return mhiBootStep(m);
    }
    case kMhiWaitMission:
        if (ee == kMhiEeAmss || ee == kMhiEeWfw) m.phase = kMhiDone;
        return m.phase;
    default:
        return m.phase;
    }
}

static uint32_t mhiBootContextsDone(MhiBootState &m) {
    if (m.phase != kMhiNeedContexts) return mhiFail(m, kMhiErrState);
    m.mhi->wr(kMhiCtrl, (m.mhi->rd(kMhiCtrl) & ~(0xffu << kMhiStateShift) & ~kMhiCtrlReset) |
        (uint32_t(kMhiStateM0) << kMhiStateShift));
    m.phase = kMhiWaitSbl;
    return mhiBootStep(m);
}

static void wifiProgramContexts(const WifiMmio &mhi, uint32_t mapSz, uint8_t *ctxVa, uint64_t ctxPa) {
    constexpr uint32_t kCtx = 44u, kChannels = 128u, kEventRings = 2u, kElement = 16u;
    static const uint32_t evLen[kEventRings] = { 32u * kElement, 256u * kElement };
    const uint32_t evOff = kChannels * kCtx;
    const uint32_t cmdOff = evOff + kEventRings * kCtx;
    uint32_t cur = (cmdOff + kCtx + 4095u) & ~4095u;
    uint64_t evBase[kEventRings] = {};
    for (uint32_t i = 0; i < kEventRings; ++i) {
        const uint32_t at = evOff + i * kCtx;
        evBase[i] = ctxPa + cur;
        wifiWcW32(ctxVa, at, i == 0 ? 0u : (1u << 16));
        wifiWcW32(ctxVa, at + 4u, 1u);
        wifiWcW32(ctxVa, at + 8u, i + 1u);
        wifiWcW64(ctxVa, at + 12u, evBase[i]);
        wifiWcW64(ctxVa, at + 20u, evLen[i]);
        wifiWcW64(ctxVa, at + 28u, evBase[i]);
        wifiWcW64(ctxVa, at + 36u, evBase[i] + evLen[i] - kElement);
        cur += evLen[i];
    }
    const uint64_t cmdBase = ctxPa + cur;
    wifiWcW64(ctxVa, cmdOff + 12u, cmdBase);
    wifiWcW64(ctxVa, cmdOff + 20u, 8u * kElement);
    wifiWcW64(ctxVa, cmdOff + 28u, cmdBase);
    wifiWcW64(ctxVa, cmdOff + 36u, cmdBase);
    __builtin_arm_dsb(0xf);

    mhi.wr(0x58u, uint32_t(ctxPa));
    mhi.wr(0x5cu, uint32_t(ctxPa >> 32));
    mhi.wr(0x60u, uint32_t(ctxPa + evOff));
    mhi.wr(0x64u, uint32_t((ctxPa + evOff) >> 32));
    mhi.wr(0x68u, uint32_t(ctxPa + cmdOff));
    mhi.wr(0x6cu, uint32_t((ctxPa + cmdOff) >> 32));
    mhi.wr(0x80u, 0u); mhi.wr(0x84u, 0u); mhi.wr(0x88u, 0xffffffffu); mhi.wr(0x8cu, 0u);
    mhi.wr(0x98u, 0u); mhi.wr(0x9cu, 0u); mhi.wr(0xa0u, 0xffffffffu); mhi.wr(0xa4u, 0u);
    mhi.wr(0x10u, (mhi.rd(0x10u) & ~0xffff0000u) | (kEventRings << 16));
    const uint32_t erdb = mhi.rd(0x20u);
    for (uint32_t i = 0; i < kEventRings && erdb + 8u * kEventRings <= mapSz; ++i) {
        const uint64_t tail = evBase[i] + evLen[i] - kElement;
        mhi.wr(erdb + 8u * i, uint32_t(tail));
        mhi.wr(erdb + 8u * i + 4u, uint32_t(tail >> 32));
    }
}

static unsigned wifiEventsAck(const WifiMmio &mhi, const uint8_t *ctxVa) {
    constexpr uint32_t kCtx = 44u, kChannels = 128u, kEventRings = 2u, kElement = 16u;
    static uint64_t acked[kEventRings] = {};
    const uint32_t erdb = mhi.rd(0x20u);
    unsigned moved = 0u;
    for (unsigned r = 0; r < kEventRings; ++r) {
        const uint8_t *c = ctxVa + (kChannels + r) * kCtx;
        const uint64_t base = wifiWcR64(c, 12u);
        const uint64_t len = wifiWcR64(c, 20u);
        const uint64_t rp = wifiWcR64(c, 28u);
        if (rp == acked[r] || rp < base || rp >= base + len) continue;
        acked[r] = rp;
        const uint64_t wp = (rp == base) ? (base + len - kElement) : (rp - kElement);
        wifiWcW64(const_cast<uint8_t *>(c), 36u, wp);
        __builtin_arm_dsb(0xf);
        mhi.wr(erdb + 8u * r, uint32_t(wp));
        mhi.wr(erdb + 8u * r + 4u, uint32_t(wp >> 32));
        ++moved;
    }
    return moved;
}

static void xuanyuan_wifi_s1_worker(void *, wait_result_t) {
    thread_set_thread_name(current_thread(), "xuanyuan-wifi-s1");
    uint32_t xwf = 0;
    if (!PE_parse_boot_argn("xwf", &xwf, sizeof(xwf)) || xwf == 0u) {
        (void)thread_terminate(current_thread());
        return;
    }
    IOSleep(2000);
    kprintf("XGPU XWIFI S1 START mode=%u\n", xwf);

    // 1. RPMh cmd-db lookup & DRV-2 voting
    WifiMmio cmdDbWin(0x81c60000ULL, 0x20000ULL);
    WifiMmio drv2Win(0x16520000ULL, 0x10000ULL);
    if (!cmdDbWin.ok() || !drv2Win.ok()) {
        kprintf("XGPU XWIFI FAIL step=rpmh-map cmd=%d drv2=%d\n", cmdDbWin.ok(), drv2Win.ok());
        (void)thread_terminate(current_thread());
        return;
    }

    auto *db = static_cast<Sm8750CmdDb *>(IOMalloc(sizeof(Sm8750CmdDb)));
    if (!db) {
        kprintf("XGPU XWIFI FAIL step=cmddb-alloc\n");
        (void)thread_terminate(current_thread());
        return;
    }
    const Sm8750RpmhIo dbIo = {&cmdDbWin, WifiMmio::ioRead, nullptr, nullptr};
    const Sm8750RpmhIo drv2Io = {&drv2Win, WifiMmio::ioRead, WifiMmio::ioWrite, WifiMmio::ioDelay};
    const int cpRc = Sm8750CmdDbCopy(&dbIo, db);
    if (cpRc != Sm8750RpmhOk) {
        kprintf("XGPU XWIFI FAIL step=cmddb-copy rc=%d\n", cpRc);
        IOFree(db, sizeof(Sm8750CmdDb));
        (void)thread_terminate(current_thread());
        return;
    }

    struct RailSpec { const char *name; uint32_t mv, mode; bool isClk; uint32_t addr; int rc; };
    RailSpec vrms[] = {
        {"ldof3", 1800, 7, false, 0, -99},
        {"ldof2", 1200, 7, false, 0, -99},
        {"smpd4",  876, 0, false, 0, -99},
        {"smpf5",  876, 0, false, 0, -99},
        {"smpg3", 1860, 0, false, 0, -99},
        {"smpi7", 1312, 0, false, 0, -99},
        {"clka1",    0, 0, true,  0, -99},
        {"clka3",    0, 0, true,  0, -99},
    };
    for (auto &r : vrms) {
        r.rc = Sm8750CmdDbVrm(db, r.name, &r.addr);
    }
    struct BcmSpec { const char *name; uint32_t data; uint32_t addr; int rc; };
    BcmSpec bcms[] = {
        {"SN4", Sm8750BcmCommand(1, 1, 0x1000, 0x1000), 0, -99},
        {"SH1", Sm8750BcmCommand(1, 1, 1, 1), 0, -99},
        {"ACV", Sm8750BcmCommand(1, 1, 1, 1), 0, -99},
        {"SH0", Sm8750BcmCommand(1, 1, 0x1000, 0x1000), 0, -99},
        {"MC0", Sm8750BcmCommand(1, 1, 0x1000, 0x1000), 0, -99},
    };
    for (auto &b : bcms) {
        Sm8750CmdDbEntry ent = {};
        b.rc = Sm8750CmdDbFind(db, b.name, Sm8750CmdDbSlaveBcm, &ent);
        if (b.rc == Sm8750RpmhOk) b.addr = ent.addr;
    }
    IOFree(db, sizeof(Sm8750CmdDb));
    db = nullptr;

    kprintf("XGPU XWIFI CMDDB vrm=%x/%x/%x/%x/%x/%x clks=%x/%x bcm=%x/%x/%x/%x/%x\n",
        vrms[0].addr, vrms[1].addr, vrms[2].addr, vrms[3].addr,
        vrms[4].addr, vrms[5].addr, vrms[6].addr, vrms[7].addr,
        bcms[0].addr, bcms[1].addr, bcms[2].addr, bcms[3].addr, bcms[4].addr);

    if (xwf >= 2u) {
        int vrmFail = 0;
        for (const auto &r : vrms) {
            if (r.rc != Sm8750RpmhOk || !r.addr) { ++vrmFail; continue; }
            Sm8750RpmhCmd cmds[3] = {};
            unsigned n = 0;
            if (!r.isClk) {
                cmds[n++] = {r.addr + 0u, r.mv};
                if (r.mode != 0u) cmds[n++] = {r.addr + 8u, r.mode};
            }
            cmds[n++] = {r.addr + 4u, 1u};
            Sm8750RpmhResult res = {};
            const int wrc = Sm8750RpmhWriteActive(&drv2Io, cmds, n, (1u << n) - 1u, &res);
            if (wrc != Sm8750RpmhOk) {
                ++vrmFail;
                kprintf("XGPU XWIFI VRM FAIL name=%s rc=%d step=%u tcs=%u\n", r.name, wrc, res.step, res.tcs);
            }
        }
        int bcmFail = 0;
        for (const auto &b : bcms) {
            if (b.rc != Sm8750RpmhOk || !b.addr) { ++bcmFail; continue; }
            const Sm8750RpmhCmd cmd = {b.addr, b.data};
            Sm8750RpmhResult res = {};
            const int wrc = Sm8750RpmhWriteActive(&drv2Io, &cmd, 1u, 1u, &res);
            if (wrc != Sm8750RpmhOk) {
                ++bcmFail;
                kprintf("XGPU XWIFI BCM FAIL name=%s rc=%d step=%u tcs=%u\n", b.name, wrc, res.step, res.tcs);
            }
        }
        kprintf("XGPU XWIFI RPMH vrm_fail=%d bcm_fail=%d\n", vrmFail, bcmFail);
        if (vrmFail != 0 || bcmFail != 0) {
            (void)thread_terminate(current_thread());
            return;
        }
    }

    // 2. SPMI PMK8550 GPIO3 (PPID 0x0ba) 32 kHz sleep clock
    WifiMmio spmiCore(0x0c400000ULL, 0x3000ULL);
    WifiMmio spmiCnfg(0x0c42d000ULL, 0x4000ULL);
    WifiMmio spmiObs(0x0c440000ULL, 0x8000ULL);
    if (!spmiCore.ok() || !spmiCnfg.ok() || !spmiObs.ok()) {
        kprintf("XGPU XWIFI FAIL step=spmi-map\n");
        (void)thread_terminate(current_thread());
        return;
    }
    const uint32_t apids = spmiCore.rd(4u) & 0x7ffu;
    int slpApid = -1;
    uint32_t slpOwner = 0xffu;
    if (apids > 0u && apids <= 1024u) {
        for (uint32_t i = 0; i < apids; ++i) {
            const uint32_t map = spmiCore.rd(0x2000u + 4u * i);
            if (map != 0u && ((map >> 8) & 0xfffu) == 0x0bau) {
                const uint32_t own = spmiCnfg.rd(4u * i) & 7u;
                if (slpApid < 0 || own == 0u) {
                    slpApid = int(i);
                    slpOwner = own;
                }
            }
        }
    }
    if (slpApid >= 0) {
        uint8_t b40 = 0xee, b41 = 0xee, b42 = 0xee, b44 = 0xee, b46 = 0xee;
        (void)wifiSpmiRead8(spmiObs, slpApid, 0x40, &b40);
        (void)wifiSpmiRead8(spmiObs, slpApid, 0x41, &b41);
        (void)wifiSpmiRead8(spmiObs, slpApid, 0x42, &b42);
        (void)wifiSpmiRead8(spmiObs, slpApid, 0x44, &b44);
        (void)wifiSpmiRead8(spmiObs, slpApid, 0x46, &b46);
        int wrc = 0;
        if (xwf >= 2u) {
            WifiMmio spmiCh(0x0c500000ULL + 0x1000ULL * uint64_t(slpApid), 0x1000ULL);
            if (!spmiCh.ok()) {
                wrc = -99;
            } else {
                wrc = wifiSpmiWrite8(spmiCh, 0x42, 5);
                if (wrc == 0) wrc = wifiSpmiWrite8(spmiCh, 0x41, 0);
                if (wrc == 0) wrc = wifiSpmiWrite8(spmiCh, 0x44, 2);
                if (wrc == 0) wrc = wifiSpmiWrite8(spmiCh, 0x40, 1);
                if (wrc == 0) wrc = wifiSpmiWrite8(spmiCh, 0x46, 0x80);
            }
        }
        uint8_t a40 = 0xee, a41 = 0xee, a42 = 0xee, a44 = 0xee, a46 = 0xee;
        (void)wifiSpmiRead8(spmiObs, slpApid, 0x40, &a40);
        (void)wifiSpmiRead8(spmiObs, slpApid, 0x41, &a41);
        (void)wifiSpmiRead8(spmiObs, slpApid, 0x42, &a42);
        (void)wifiSpmiRead8(spmiObs, slpApid, 0x44, &a44);
        (void)wifiSpmiRead8(spmiObs, slpApid, 0x46, &a46);
        kprintf("XGPU XWIFI SLPCLK apid=%d own=%u rc=%d bef=%02x/%02x/%02x/%02x/%02x aft=%02x/%02x/%02x/%02x/%02x\n",
            slpApid, slpOwner, wrc, b40, b41, b42, b44, b46, a40, a41, a42, a44, a46);
    }

    // 3. TLMM & GCC snapshot (+ bring-up if xwf >= 2)
    WifiMmio tlmm(0x0f100000ULL, 0x100000ULL);
    WifiMmio gcc(0x00100000ULL, 0x200000ULL);
    if (!tlmm.ok() || !gcc.ok()) {
        kprintf("XGPU XWIFI FAIL step=tlmm-gcc-map\n");
        (void)thread_terminate(current_thread());
        return;
    }
    if (xwf < 2u) goto done;

    wifiTlmmPin(tlmm, 102u, 1u | (1u << 9), 0);
    wifiTlmmPin(tlmm, 103u, 3u | (1u << 2), -1);
    wifiTlmmPin(tlmm, 16u, 1u | (7u << 6) | (1u << 9), 0);
    IOSleep(150);
    wifiTlmmPin(tlmm, 16u, 1u | (7u << 6) | (1u << 9), 1);
    IOSleep(100);

    // 4. GCC GDSCs, clocks, TCSR refclk & BCR resets
    gcc.wr(0x5214cu, gcc.rd(0x5214cu) & ~((1u << 0) | (1u << 2)));
    for (unsigned t = 0; t < 5000u; ++t) {
        if ((gcc.rd(0x6b004u) & (1u << 31)) && (gcc.rd(0x6c000u) & (1u << 31))) break;
        IODelay(10);
    }
    if (!(gcc.rd(0x6b004u) & (1u << 31)) || !(gcc.rd(0x6c000u) & (1u << 31))) {
        kprintf("XGPU XWIFI FAIL step=gdsc g0=%x g1=%x\n", gcc.rd(0x6b004u), gcc.rd(0x6c000u));
        goto done;
    }

    gcc.wr(0x6b088u, 0u);
    gcc.wr(0x6b084u, gcc.rd(0x6b084u) | 1u);
    gcc.wr(0x6b06cu, (6u << 8) | 5u);
    gcc.wr(0x6b068u, gcc.rd(0x6b068u) | 1u);
    (void)wifiWaitClear(gcc, 0x6b084u, 1u, 100u, 100u);
    (void)wifiWaitClear(gcc, 0x6b068u, 1u, 100u, 100u);
    gcc.wr(0x6b080u, (gcc.rd(0x6b080u) & ~3u) | 2u);
    gcc.wr(0x52008u, gcc.rd(0x52008u) | 0x7fu);
    gcc.wr(0x52000u, gcc.rd(0x52000u) | (1u << 11) | (1u << 12) | (1u << 19) | (1u << 22));

    {
        WifiMmio tcsr(0x0f204000ULL, 0x1000ULL);
        if (!tcsr.ok()) {
            kprintf("XGPU XWIFI FAIL step=tcsr-map\n");
            goto done;
        }
        tcsr.wr(8u, tcsr.rd(8u) | 1u);
        IODelay(200);
    }

    {
        static const uint32_t req[4] = {0x6b020u, 0x6b030u, 0x6b040u, 0x6b044u};
        uint32_t offMask = 0u;
        for (unsigned poll = 0; poll < 100u; ++poll) {
            offMask = 0u;
            for (unsigned i = 0; i < 4u; ++i) {
                if (gcc.rd(req[i]) & (1u << 31)) offMask |= (1u << i);
            }
            if (offMask == 0u) break;
            IODelay(100);
        }
        if (offMask != 0u) {
            kprintf("XGPU XWIFI FAIL step=clk-off mask=%x\n", offMask);
            goto done;
        }
    }

    gcc.wr(0x6b000u, gcc.rd(0x6b000u) | 1u);
    IODelay(1000);
    gcc.wr(0x6b000u, gcc.rd(0x6b000u) & ~1u);
    IODelay(1000);
    gcc.wr(0x6c01cu, gcc.rd(0x6c01cu) | 1u);
    IODelay(1000);
    gcc.wr(0x6c01cu, gcc.rd(0x6c01cu) & ~1u);
    IODelay(1000);

    // 5. PARF + QMP PHY + DBI + PERST# + LTSSM
    {
        WifiMmio parf(0x01c00000ULL, 0x3000ULL);
        WifiMmio phy(0x01c06000ULL, 0x2000ULL);
        WifiMmio dbi(0x40000000ULL, 0x1000ULL);
        if (!parf.ok() || !phy.ok() || !dbi.ok()) {
            kprintf("XGPU XWIFI FAIL step=parf-phy-dbi-map\n");
            goto done;
        }
        parf.wr(0x1000u, 4u);
        parf.wr(0x40u, parf.rd(0x40u) & ~1u);
        parf.wr(0x350u, 0x40000000u);
        parf.wr(0x354u, 0u);
        parf.wr(0x634u, 0x40001000u);
        parf.wr(0x638u, 0u);
        parf.wr(0x358u, 0u);
        parf.wr(0x35cu, 0x80000000u);
        parf.wr(0x00u, parf.rd(0x00u) & ~(1u << 29));
        parf.wr(0x174u, parf.rd(0x174u) | (1u << 4));
        parf.wr(0x20u, parf.rd(0x20u) & ~(1u << 5));
        parf.wr(0x1a8u, parf.rd(0x1a8u) | (1u << 31));

        static const uint32_t phySeq[][3] = {
__PHY_SEQ_ROWS__
        };
        for (unsigned i = 0; i < sizeof(phySeq) / sizeof(phySeq[0]); ++i) {
            if (phySeq[i][0] == 0x400u || phySeq[i][0] == 0x444u) continue;
            phy.wr(phySeq[i][0], phySeq[i][1]);
            if (phySeq[i][2]) IODelay(phySeq[i][2]);
        }
        gcc.wr(0x6b080u, gcc.rd(0x6b080u) & ~3u);
        phy.wr(0x400u, 0u);
        phy.wr(0x444u, 3u);
        IODelay(1000);
        const bool phyReady = wifiWaitClear(phy, 0x414u, 1u << 6, 500u, 100u);
        kprintf("XGPU XWIFI PHY ready=%d status=%x pipe=%x\n",
            phyReady ? 1 : 0, phy.rd(0x414u), gcc.rd(0x6b054u));
        if (!phyReady) {
            kprintf("XGPU XWIFI FAIL step=phy\n");
            goto done;
        }

        const uint32_t rpId = dbi.rd(0x00u);
        dbi.wr(0x18u, 0x00010100u);
        dbi.wr(0x04u, dbi.rd(0x04u) | 6u);

        IOSleep(100);
        wifiTlmmPin(tlmm, 102u, 1u | (1u << 9), 1);
        IODelay(1000);
        parf.wr(0x1b0u, parf.rd(0x1b0u) | (1u << 8));

        uint32_t d0 = 0u, d1 = 0u;
        unsigned ms = 0u;
        for (; ms < 1000u; ++ms) {
            d0 = dbi.rd(0x728u);
            d1 = dbi.rd(0x72cu);
            if ((d1 & (1u << 4)) && (d0 & 0x3fu) == 0x11u) break;
            IOSleep(1);
        }
        const uint32_t lnkCtlSt = dbi.rd(0x80u);
        kprintf("XGPU XWIFI LINK up=%d ms=%u rp=%x ltssm=%x dbg1=%x lnk=%x\n",
            ms < 1000u ? 1 : 0, ms, rpId, d0 & 0x3fu, d1, lnkCtlSt);
        if (ms >= 1000u) {
            kprintf("XGPU XWIFI FAIL step=ltssm\n");
            goto done;
        }

        // 6. BDF-to-SID + iATU + Endpoint Config + BAR0 + MHI/BHI
        for (uint32_t i = 0; i < 256u; ++i) parf.wr(0x2000u + 4u * i, 0u);
        parf.wr(0x2c00u, parf.rd(0x2c00u) & ~1u);
        parf.wr(0x2000u + 4u * 0x15u, (0x100u << 16) | (1u << 8));

        WifiMmio atu(0x40001000ULL, 0x1000ULL);
        WifiMmio conf(0x40100000ULL, 0x1000ULL);
        if (!atu.ok() || !conf.ok()) {
            kprintf("XGPU XWIFI FAIL step=atu-conf-map\n");
            goto done;
        }
        atu.wr(0x08u, 0x40100000u);
        atu.wr(0x0cu, 0u);
        atu.wr(0x10u, 0x401fffffu);
        atu.wr(0x20u, 0u);
        atu.wr(0x14u, 1u << 24);
        atu.wr(0x18u, 0u);
        atu.wr(0x00u, 4u);
        atu.wr(0x04u, 1u << 31);
        IODelay(100);

        const uint32_t epId = conf.rd(0x00u);
        const uint32_t epClass = conf.rd(0x08u);
        kprintf("XGPU XWIFI EP id=%x class=%x\n", epId, epClass);
        if ((epId & 0xffffu) != 0x17cbu) {
            kprintf("XGPU XWIFI FAIL step=ep-id\n");
            goto done;
        }

        conf.wr(0x10u, 0xffffffffu);
        conf.wr(0x14u, 0xffffffffu);
        const uint64_t mask = (uint64_t(conf.rd(0x14u)) << 32) | uint64_t(conf.rd(0x10u) & ~0xfu);
        const uint64_t size = ~mask + 1ull;
        const uint64_t bar = (0x40300000ull + size - 1ull) & ~(size - 1ull);
        kprintf("XGPU XWIFI BAR0 size=%llx bar=%llx\n",
            (unsigned long long)size, (unsigned long long)bar);
        if (size == 0ull || size > 0x2000000ull || bar + size > 0x44000000ull) {
            kprintf("XGPU XWIFI FAIL step=bar0-range\n");
            goto done;
        }

        conf.wr(0x10u, uint32_t(bar) | 4u);
        conf.wr(0x14u, uint32_t(bar >> 32));
        dbi.wr(0x20u, uint32_t((bar >> 16) & 0xfff0u) | uint32_t((bar + size - 1ull) & 0xfff00000u));
        atu.wr(0x208u, uint32_t(bar));
        atu.wr(0x20cu, 0u);
        atu.wr(0x210u, uint32_t(bar + size - 1ull));
        atu.wr(0x220u, 0u);
        atu.wr(0x214u, uint32_t(bar));
        atu.wr(0x218u, 0u);
        atu.wr(0x200u, 0u);
        atu.wr(0x204u, 1u << 31);
        IODelay(100);
        conf.wr(0x04u, conf.rd(0x04u) | 6u);
        IODelay(100);

        const uint64_t mapSz = size > 0x100000ull ? 0x100000ull : size;
        WifiMmio mhi(bar, mapSz);
        if (!mhi.ok()) {
            kprintf("XGPU XWIFI FAIL step=mhi-map\n");
            goto done;
        }
        const uint32_t reglen = mhi.rd(0x00u);
        const uint32_t ver = mhi.rd(0x08u);
        const uint32_t bhi = mhi.rd(0x28u);
        const uint32_t bhie = mhi.rd(0x2cu);
        const uint32_t st = mhi.rd(0x48u);
        kprintf("XGPU XWIFI MHI reglen=%x ver=%x bhi=%x bhie=%x st=%x\n", reglen, ver, bhi, bhie, st);

        if (xwf < 3u) goto done;

        // ---- Stage 2A: SMMU 0x1401 DMA + VFS amss20.bin + Peach MhiBoot to Mission Mode ----
        const uint32_t dmaSt = (&native_ufs_extra_stream != nullptr) ? native_ufs_extra_stream : 0u;
        uint8_t *const dmaVa = (&native_ufs_extra_va != nullptr) ? native_ufs_extra_va : nullptr;
        const uint32_t dmaIova = (&native_ufs_extra_iova != nullptr) ? native_ufs_extra_iova : 0u;
        const uint32_t dmaBytes = (&native_ufs_extra_bytes != nullptr) ? native_ufs_extra_bytes : 0u;
        const uint64_t dmaPa = (&native_ufs_extra_phys != nullptr) ? native_ufs_extra_phys : 0ull;
        const uint32_t dmaWc = (&native_ufs_extra_uncached != nullptr) ? native_ufs_extra_uncached : 0u;
        const uint32_t aTested = (&native_ufs_extra_atos[0] != nullptr) ? native_ufs_extra_atos[0] : 0u;
        const uint32_t aFaults = (&native_ufs_extra_atos[1] != nullptr) ? native_ufs_extra_atos[1] : 99u;
        const uint32_t aWrong = (&native_ufs_extra_atos[2] != nullptr) ? native_ufs_extra_atos[2] : 99u;
        const uint32_t aFirst = (&native_ufs_extra_atos[3] != nullptr) ? native_ufs_extra_atos[3] : 0u;
        const uint32_t aParLo = (&native_ufs_extra_atos[4] != nullptr) ? native_ufs_extra_atos[4] : 0u;
        const uint32_t aParHi = (&native_ufs_extra_atos[5] != nullptr) ? native_ufs_extra_atos[5] : 0u;
        const uint32_t aBpaLo = (&native_ufs_extra_atos[6] != nullptr) ? native_ufs_extra_atos[6] : 0u;
        const uint32_t aBpaHi = (&native_ufs_extra_atos[7] != nullptr) ? native_ufs_extra_atos[7] : 0u;
        kprintf("XGPU XWIFI DMA st=%x iova=%x bytes=%x pa=%llx wc=%u atos=%u/%u/%u/%x par=%08x%08x bpa=%08x%08x\n",
            dmaSt, dmaIova, dmaBytes, (unsigned long long)dmaPa, dmaWc,
            aTested, aFaults, aWrong, aFirst, aParHi, aParLo, aBpaHi, aBpaLo);
        if (!dmaVa || dmaBytes < (16u << 20) || aTested == 0u || aFaults != 0u || aWrong != 0u) {
            kprintf("XGPU XWIFI FAIL step=dma\n");
            goto done;
        }

        int addonSt = 0;
        for (unsigned w = 0; w < 30u; ++w) {
            addonSt = (&native_gpu_addon_stage != nullptr) ? native_gpu_addon_stage : 0;
            if (addonSt >= 1) break;
            IOSleep(500);
        }
        uint8_t *fwBuf = nullptr;
        uint32_t fwSize = 0u;
        const int fwErr = (xuanyuan_wifi_vfs_read != nullptr && addonSt >= 1)
            ? xuanyuan_wifi_vfs_read("/private/var/ngpu/firmware/peach/amss20.bin", &fwBuf, &fwSize)
            : -1;
        kprintf("XGPU XWIFI FW err=%d size=%u stage=%d\n", fwErr, fwSize, addonSt);
        if (fwErr != 0 || !fwBuf || fwSize < (512u << 10) || fwSize > (16u << 20)) {
            if (fwBuf && fwSize) IOFreeData(fwBuf, fwSize);
            kprintf("XGPU XWIFI FAIL step=fw-read\n");
            goto done;
        }

        constexpr uint32_t kSegSz = 512u << 10, kSblSz = 512u << 10, kMaxSegs = 32u;
        const uint32_t segments = (fwSize + kSegSz - 1u) / kSegSz;
        if (segments > kMaxSegs) {
            IOFreeData(fwBuf, fwSize);
            kprintf("XGPU XWIFI FAIL step=fw-segs\n");
            goto done;
        }

        uint32_t dmaUsed = 0u;
        auto dmaAlloc = [&](uint32_t reqBytes, uint64_t *iovaOut) -> uint8_t * {
            const uint32_t aligned = (reqBytes + 4095u) & ~4095u;
            if (dmaUsed + aligned > dmaBytes) return nullptr;
            uint8_t *va = dmaVa + dmaUsed;
            *iovaOut = uint64_t(dmaIova) + dmaUsed;
            dmaUsed += aligned;
            wifiDmaZero32(va, reqBytes);
            return va;
        };

        uint64_t segIova[kMaxSegs] = {};
        for (uint32_t i = 0; i < segments; ++i) {
            uint8_t *segVa = dmaAlloc(kSegSz, &segIova[i]);
            if (!segVa) {
                IOFreeData(fwBuf, fwSize);
                kprintf("XGPU XWIFI FAIL step=dma-seg\n");
                goto done;
            }
            const uint32_t left = fwSize - i * kSegSz;
            const uint32_t n = left < kSegSz ? left : kSegSz;
            wifiDmaCopy32(segVa, fwBuf + i * kSegSz, n);
        }
        IOFreeData(fwBuf, fwSize);
        fwBuf = nullptr;

        uint64_t tableIova = 0, ctxIova = 0, sinkIova = 0;
        uint8_t *tableVa = dmaAlloc(4096u, &tableIova);
        uint8_t *ctxVa = dmaAlloc(32u << 10, &ctxIova);
        uint8_t *sinkVa = dmaAlloc(4096u, &sinkIova);
        if (!tableVa || !ctxVa || !sinkVa) {
            kprintf("XGPU XWIFI FAIL step=dma-ctrl\n");
            goto done;
        }
        for (uint32_t i = 0; i < segments; ++i) {
            const uint32_t left = fwSize - i * kSegSz;
            const uint32_t n = left < kSegSz ? left : kSegSz;
            wifiWcW64(tableVa, 16u * i, segIova[i]);
            wifiWcW64(tableVa, 16u * i + 8u, uint64_t(n));
        }
        if (!dmaWc) {
            for (uint32_t off = 0; off < dmaUsed; off += 64u) {
                __asm__ volatile("dc civac, %0" : : "r"(dmaVa + off) : "memory");
            }
        }
        __builtin_arm_dsb(0xf);
        kprintf("XGPU XWIFI STAGE segs=%u used=%x tbl=%llx ctx=%llx sink=%llx\n",
            segments, dmaUsed, (unsigned long long)tableIova,
            (unsigned long long)ctxIova, (unsigned long long)sinkIova);

        // Peach chip_power_up()
        uint32_t curWin = 0xffffffffu;
        auto chipRd = [&](uint32_t off) -> uint32_t {
            if (off < 0x80000u) return mhi.rd(off);
            const uint32_t w = (off >> 19) & 0x3fu;
            if (w != curWin) {
                curWin = w;
                mhi.wr(0x310cu, 0x40000000u | curWin);
                (void)mhi.rd(0x310cu);
            }
            return mhi.rd(0x80000u + (off & 0x7ffffu));
        };
        auto chipWr = [&](uint32_t off, uint32_t val) {
            if (off < 0x80000u) { mhi.wr(off, val); return; }
            const uint32_t w = (off >> 19) & 0x3fu;
            if (w != curWin) {
                curWin = w;
                mhi.wr(0x310cu, 0x40000000u | curWin);
                (void)mhi.rd(0x310cu);
            }
            mhi.wr(0x80000u + (off & 0x7ffffu), val);
        };

        uint32_t lt = chipRd(0x1e081b0u);
        for (unsigned i = 0; lt != 0x111u && i < 5u; ++i) {
            if (lt == 0xffffffffu) IOSleep(5);
            chipWr(0x1e081b0u, 0x111u);
            lt = chipRd(0x1e081b0u);
        }
        chipWr(0x1e40304u, chipRd(0x1e40304u) | 0x10u);
        IOSleep(5);
        chipWr(0x1e08228u, 0xffffffffu);
        chipWr(0x1f8031cu, chipRd(0x1f8031cu) & ~4u);
        chipWr(0x360u, 0u); chipWr(0x368u, 0u); chipWr(0x394u, 0u); chipWr(0x39cu, 0u);
        IOSleep(10);
        chipWr(0x1f80504u, 0u);
        IOSleep(10);
        (void)chipRd(0x1f8060cu);
        const uint32_t grv = chipRd(0x3008u);
        chipWr(0x3008u, grv | 1u);
        (void)chipRd(0x3008u);
        IOSleep(10);
        chipWr(0x3008u, grv & ~1u);
        (void)chipRd(0x3008u);
        IOSleep(10);
        mhi.wr(0x310cu, 0x40000000u | (curWin == 0xffffffffu ? 0u : curWin));
        (void)mhi.rd(0x310cu);
        mhi.wr(0x38u, 2u);
        IOSleep(10);
        const uint32_t mhiBhi = mhi.rd(0x28u);
        const uint32_t chipUpEe = (mhiBhi >= 0x100u && mhiBhi + 0x34u <= mapSz) ? mhi.rd(mhiBhi + 0x28u) : 0xffffffffu;
        kprintf("XGPU XWIFI CHIPUP ver=%x st=%x bhi=%x bhie=%x ee=%u\n",
            mhi.rd(0x08u), mhi.rd(0x48u), mhiBhi, mhi.rd(0x2cu), chipUpEe);

        // Endpoint ASPM off + MSI sink setup
        {
            uint32_t cap = conf.rd(0x34u) & 0xffu;
            uint32_t msiCap = 0u, msiCtrl = 0u;
            for (unsigned guard = 0; cap >= 0x40u && cap + 16u <= 0x1000u && guard < 48u; ++guard) {
                const uint32_t w = conf.rd(cap);
                const uint8_t id = uint8_t(w & 0xffu);
                const uint8_t next = uint8_t((w >> 8) & 0xffu);
                if (id == 0x10u) {
                    conf.wr(cap + 0x10u, conf.rd(cap + 0x10u) & ~3u);
                } else if (id == 0x05u) {
                    const bool is64 = ((w >> 16) & 0x80u) != 0u;
                    conf.wr(cap + 4u, uint32_t(sinkIova));
                    if (is64) {
                        conf.wr(cap + 8u, uint32_t(sinkIova >> 32));
                        conf.wr(cap + 12u, 0u);
                    } else {
                        conf.wr(cap + 8u, 0u);
                    }
                    conf.wr(cap, (w & 0xffffu) | ((((w >> 16) & ~0x70u) | 0x20u | 1u) << 16));
                    msiCap = cap;
                    msiCtrl = conf.rd(cap) >> 16;
                }
                cap = next;
            }
            kprintf("XGPU XWIFI MSI_SET cap=%x sink=%llx ctrl=%x\n",
                msiCap, (unsigned long long)sinkIova, msiCtrl);
        }

        // MhiBoot execution
        MhiBootState boot = {};
        if (mhiBootOpen(boot, mhi, uint32_t(mapSz)) != 0) {
            kprintf("XGPU XWIFI FAIL step=mhi-open bhi=%x bhie=%x\n", mhi.rd(0x28u), mhi.rd(0x2cu));
        } else {
            wifiProgramContexts(mhi, uint32_t(mapSz), ctxVa, ctxIova);
            uint32_t phase = mhiBootBegin(boot, 0u, segIova[0], fwSize < kSblSz ? fwSize : kSblSz,
                tableIova, segments * 16u, 0x5eedu);
            uint32_t last = phase;
            unsigned since = 0u, acks = 0u;
            kprintf("XGPU XWIFI MHI_PHASE p=%u ee=%u st=%u last=%x acks=%u t=0ms\n",
                phase, boot.ee, boot.state, boot.last_status, acks);
            for (unsigned iter = 0u; iter < 4000u && phase != kMhiDone && phase != kMhiFailed; ++iter) {
                if (phase == kMhiNeedContexts) {
                    wifiProgramContexts(mhi, uint32_t(mapSz), ctxVa, ctxIova);
                    phase = mhiBootContextsDone(boot);
                } else {
                    phase = mhiBootStep(boot);
                }
                if (phase != kMhiNeedContexts && phase != kMhiDone && phase != kMhiFailed) {
                    acks += wifiEventsAck(mhi, ctxVa);
                }
                if (phase != last) {
                    kprintf("XGPU XWIFI MHI_PHASE p=%u ee=%u st=%u last=%x acks=%u t=%ums\n",
                        phase, boot.ee, boot.state, boot.last_status, acks, iter * 10u);
                    last = phase;
                    since = 0u;
                } else if (++since > 2000u) {
                    boot.failed_phase = boot.phase;
                    boot.error = kMhiErrTimeout;
                    if (boot.phase == kMhiSblLoading) boot.errcode = mhi.rd(boot.bhi + kBhiErrCode);
                    phase = boot.phase = kMhiFailed;
                }
                IOSleep(10);
            }
            kprintf("XGPU XWIFI MHI_END p=%u err=%u fp=%u ee=%u st=%u bhist=%x bhierr=%x bhiest=%x acks=%u\n",
                phase, boot.error, boot.failed_phase, mhiEe(boot),
                (mhi.rd(kMhiStatus) >> kMhiStateShift) & 0xffu,
                mhi.rd(boot.bhi + kBhiStatus), mhi.rd(boot.bhi + kBhiErrCode),
                mhi.rd(boot.bhie + kBhieTxVecStatus), acks);
        }

        {
            uint32_t flt[8] = {};
            const int ok = (native_ufs_extra_fault != nullptr) ? native_ufs_extra_fault(flt) : 0;
            kprintf("XGPU XWIFI SMMU_FLT ok=%d gfsr=%x fsr=%x far=%08x%08x fsynr=%x sctlr=%x bank=%u\n",
                ok, flt[0], flt[1], flt[3], flt[2], flt[4], flt[5], flt[6]);
        }
    }

done:
    kprintf("XGPU XWIFI S1 DONE\n");
    (void)thread_terminate(current_thread());
}

}  // namespace
'''.replace("__PHY_SEQ_ROWS__", phy_seq_rows.rstrip("\n"))

probe_text = probe_text.replace(diag_anchor, diag_anchor + wifi_code, 1)

fix_call = '        xy_desktop_fixture_tick(tick, nz, x0, y0, x1, y1);\n'
assert probe_text.count(fix_call) == 1
wifi_hook = '''        if (tick == 8u) {
            static bool wifiS1Started = false;
            uint32_t xwfArg = 0;
            if (!wifiS1Started && PE_parse_boot_argn("xwf", &xwfArg, sizeof(xwfArg)) && xwfArg >= 1u) {
                wifiS1Started = true;
                thread_t wifiThread = nullptr;
                if (kernel_thread_start_priority((thread_continue_t)xuanyuan_wifi_s1_worker,
                        nullptr, 46, &wifiThread) == KERN_SUCCESS)
                    thread_deallocate(wifiThread);
            }
        }
'''
probe_text = probe_text.replace(fix_call, fix_call + wifi_hook, 1)
probe_path.write_text(probe_text, newline="\n")
print("Patched A830Probe.cpp with Stage 1 + Stage 2A Wi-Fi MhiBoot probe")
"""

target_in_sh = 'print(f"Patched bl-min cleanly (verify_test={verify_test})")\nPY'
assert dst.count(target_in_sh) == 1
dst = dst.replace(
    target_in_sh,
    'print(f"Patched bl-min cleanly (verify_test={verify_test})")\n' + wifi_patch_code + '\nPY',
    1,
)

out_path = Path('/mnt/f/UniXNU/work-bh547/01-rebuild-wifi-s2a.sh')
out_path.write_text(dst, newline='\n')
print("Wrote", out_path, "bytes=", len(dst))
