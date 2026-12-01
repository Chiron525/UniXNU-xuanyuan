// SPDX-License-Identifier: BSD-2-Clause-Patent
extern "C" void nw_wifi_stop(void);
extern "C" int nwk_nw_wifi_control_pending(void);
extern "C" int native_ufs_wifi_dma_park(void);
extern "C" int native_ufs_wifi_dma_resume(void);
extern "C" int native_ufs_wifi_dma_quarantine(void);
extern "C" uint32_t native_ufs_wifi_dma_guard(void);
extern "C" int native_ufs_wifi_dma_guard_fault(void);
extern "C" int native_ufs_wifi_dma_ack_fault(void);

static bool wifiBlockBusMaster(const WifiMmio &conf)
{
    const uint32_t command = conf.rd(0x04u);
    if (command == 0xffffffffu) return false;
    conf.wr(0x04u, (command & 0xffffu) & ~4u);
    return !(conf.rd(0x04u) & 4u);
}

static bool wifiResetScan(const char *phase)
{
    const uint64_t readyDeadline = wifiNowMs() + 30000u;
    while (nw_wifi_stats.stage < 4u && wifiNowMs() < readyDeadline && !native_ufs_wifi_dma_failed()) {
        nw_wifi_step();
        IOSleep(5);
    }
    if (nw_wifi_stats.stage < 4u || native_ufs_wifi_dma_failed()) {
        kprintf("XGPU XDMA wifi %s firmware stage=%u err=%d\n", phase, nw_wifi_stats.stage, nw_wifi_stats.last_err);
        return false;
    }
    uint64_t session = 0;
    const int attach = nw_wifi_control_attach(&session);
    if (attach) {
        kprintf("XGPU XDMA wifi %s control attach rc=%d\n", phase, attach);
        return false;
    }
    constexpr int PendingResult = INT32_MIN;
    __atomic_store_n(&gWifiCtrlGen, 0ull, __ATOMIC_RELEASE);
    __atomic_store_n(&gWifiScanResult, PendingResult, __ATOMIC_RELEASE);
    const int info = wifiSendCtrlReq(NW_CONTROL_INFO, session, 0ull);
    const uint64_t infoDeadline = wifiNowMs() + 3000u;
    uint64_t generation = 0;
    while (!info && !(generation = __atomic_load_n(&gWifiCtrlGen, __ATOMIC_ACQUIRE)) &&
           wifiNowMs() < infoDeadline && !native_ufs_wifi_dma_failed()) {
        nw_wifi_step();
        IOSleep(5);
    }
    if (generation)
        kprintf("XGPU XDMA wifi scan-session phase=%s session=%llu generation=%llu\n", phase,
                (unsigned long long)session, (unsigned long long)generation);
    const unsigned previous = nw_wifi_stats.scans;
    const int request = generation ? nw_wifi_scan(nullptr, 0) : -ENOTCONN;
    const uint64_t end = wifiNowMs() + 20000u;
    int result = PendingResult;
    while (!request && (result = __atomic_load_n(&gWifiScanResult, __ATOMIC_ACQUIRE)) == PendingResult &&
           wifiNowMs() < end && !native_ufs_wifi_dma_failed()) {
        nw_wifi_step();
        IOSleep(5);
    }
    const unsigned bss = nw_wifi_bss_count();
    const bool complete = result == NW_CONTROL_OK && nw_wifi_stats.scans > previous && bss > 0u &&
                          !native_ufs_wifi_dma_failed();
    kprintf("XGPU XDMA wifi %s scan=%u bss=%u info=%d request=%d completion=%d\n",
            phase, complete, bss, info, request, result);
    if (complete) {
        if (native_ufs_wifi_dma_observe) native_ufs_wifi_dma_observe();
        wifiLogScanBss();
    }
    nw_wifi_control_detach(session);
    const uint64_t closeDeadline = wifiNowMs() + 3000u;
    while (nwk_nw_wifi_control_pending() && wifiNowMs() < closeDeadline) {
        nw_wifi_step();
        IOSleep(5);
    }
    const bool drained = !nwk_nw_wifi_control_pending();
    if (!drained) kprintf("XGPU XDMA wifi warm-reset failed step=control-close phase=%s\n", phase);
    __atomic_store_n(&gWifiCtrlGen, 0ull, __ATOMIC_RELEASE);
    return complete && drained;
}

// The Linux MHI host selects BHI in the PBL execution environment (0). A
// single descriptor read from the reserved guard page must fault in APPS SMMU.
static bool wifiGuardFetch(const WifiMmio &conf, const WifiMmio &mhi, uint64_t mapBytes)
{
    constexpr uint32_t BhiAddressLow = 0x08u;
    constexpr uint32_t BhiAddressHigh = 0x0cu;
    constexpr uint32_t BhiImageSize = 0x10u;
    constexpr uint32_t BhiDoorbell = 0x18u;
    constexpr uint32_t BhiEnvironment = 0x28u;
    constexpr uint32_t BhiStatus = 0x2cu;
    constexpr uint32_t BhiError = 0x30u;
    constexpr uint32_t BhiDebug3 = 0x3cu;
    constexpr uint32_t BhiSequenceMask = (1u << 30) - 1;
    const uint32_t base = mhi.rd(0x28u);
    if (base < 0x100u || (base & 3u) || uint64_t(base) + BhiDebug3 + 4u > mapBytes) {
        kprintf("XGPU XDMA wifi guard-dma skipped=1 reason=bhi-register-range offset=%x\n", base);
        return false;
    }
    const uint32_t environment = mhi.rd(base + BhiEnvironment);
    if (environment != 0) {
        kprintf("XGPU XDMA wifi guard-dma skipped=1 reason=bhi-primary-bootloader-unavailable ee=%x\n", environment);
        return false;
    }
    const uint32_t command = conf.rd(0x04u);
    const uint32_t previousSequence = mhi.rd(base + BhiDoorbell);
    if (command == 0xffffffffu || (command & 6u) != 2u ||
        previousSequence == 0xffffffffu || native_ufs_wifi_dma_failed()) return false;
    uint32_t sequence = (previousSequence + 1) & BhiSequenceMask;
    if (!sequence) sequence = 1;

    const uint32_t guard = native_ufs_wifi_dma_guard();
    mhi.wr(base + BhiStatus, 0u);
    mhi.wr(base + BhiAddressHigh, 0u);
    mhi.wr(base + BhiAddressLow, guard);
    mhi.wr(base + BhiImageSize, 4096u);
    const bool programmed = (mhi.rd(base + BhiStatus) >> 30) == 0 &&
                            mhi.rd(base + BhiAddressLow) == guard &&
                            mhi.rd(base + BhiAddressHigh) == 0 && mhi.rd(base + BhiImageSize) == 4096u;
    bool issued = false;
    if (programmed) {
        conf.wr(0x04u, (command & 0xffffu) | 4u);
        const uint32_t enabled = conf.rd(0x04u);
        if (enabled != 0xffffffffu && (enabled & 6u) == 6u) {
            mhi.wr(base + BhiDoorbell, sequence);
            issued = true;
            for (unsigned attempt = 0; attempt < 250 && !native_ufs_wifi_dma_failed(); ++attempt)
                IOSleep(1);
        }
    }
    const bool blocked = wifiBlockBusMaster(conf);
    const uint32_t completion = mhi.rd(base + BhiStatus);
    const uint32_t status = completion >> 30;
    const bool denied = issued && blocked && completion != 0xffffffffu &&
                        status != 2u && native_ufs_wifi_dma_guard_fault();
    if (!denied) {
        uint32_t fault[8] = {};
        const int observed = native_ufs_extra_fault ? native_ufs_extra_fault(fault) : 0;
        kprintf("XGPU XDMA wifi guard-status bhi=%x debug=%x/%x/%x raw=%x smmu=%d/%x/%x far=%08x%08x fsynr=%x bank=%u\n",
                mhi.rd(base + BhiError), mhi.rd(base + BhiError + 4u), mhi.rd(base + BhiError + 8u),
                mhi.rd(base + BhiDebug3), completion, observed, fault[0], fault[1], fault[3], fault[2], fault[4], fault[6]);
    }
    kprintf("XGPU XDMA wifi guard-dma denied=%u programmed=%u bus-master-off=%u status=%u issued=%u seq=%x\n",
            denied, programmed, blocked, status, issued, sequence);
    return denied;
}

static bool wifiRootLinkUp(const WifiMmio &dbi)
{
    constexpr uint32_t LinkUp = 1u << 4;
    constexpr uint32_t Training = 1u << 29;
    return (dbi.rd(0x72cu) & (LinkUp | Training)) == LinkUp &&
           (dbi.rd(0x728u) & 0x3fu) == 0x11u;
}

constexpr uint32_t WifiParfLtssm = 0x1b0u;
constexpr uint32_t WifiParfStatus = 0x230u;
constexpr uint32_t WifiLtssmEnable = 1u << 8;
constexpr uint32_t WifiClearFlushMode = 1u << 10;
constexpr uint32_t WifiFlushMode = 1u << 11;

// The cold setup gives Peach (01:00.0) this single entry in the PARF table.
constexpr uint32_t WifiParfBdfCfg = 0x2c00u;
constexpr uint32_t WifiParfPeachEntry = 0x2054u;
constexpr uint32_t WifiPeachRequester = 0x01000100u;
constexpr uint32_t WifiParfBdfBypass = 1u;
constexpr uint32_t WifiPciDmaCommand = 6u;

struct WifiRootDmaState {
    uint32_t command;
    uint32_t config;
    uint32_t entry;

    bool readable() const {
        return command != UINT32_MAX && config != UINT32_MAX && entry != UINT32_MAX;
    }
    bool valid() const {
        return readable() && (command & WifiPciDmaCommand) == WifiPciDmaCommand &&
               !(config & WifiParfBdfBypass) && entry == WifiPeachRequester;
    }
};

static WifiRootDmaState wifiReadRootDmaState(const WifiMmio &parf, const WifiMmio &dbi)
{
    return {dbi.rd(0x04u), parf.rd(WifiParfBdfCfg), parf.rd(WifiParfPeachEntry)};
}

// The endpoint and its SMMU routes stay parked during this restoration.
static bool wifiRestoreRootDmaState(const WifiMmio &parf, const WifiMmio &dbi, const WifiRootDmaState &saved)
{
    const WifiRootDmaState after = wifiReadRootDmaState(parf, dbi);
    if (!after.readable()) {
        kprintf("XGPU XDMA wifi warm-reset failed step=root-dma-read command=%x cfg=%x entry=%x\n",
                after.command, after.config, after.entry);
        return false;
    }
    if (after.entry != saved.entry) parf.wr(WifiParfPeachEntry, saved.entry);
    if (after.config & WifiParfBdfBypass) parf.wr(WifiParfBdfCfg, after.config & ~WifiParfBdfBypass);
    if ((after.command & WifiPciDmaCommand) != WifiPciDmaCommand)
        dbi.wr(0x04u, (after.command & 0xffffu) | WifiPciDmaCommand);

    const WifiRootDmaState restored = wifiReadRootDmaState(parf, dbi);
    const bool verified = restored.valid();
    kprintf("XGPU XDMA wifi sbr root-dma verified=%u command=%x/%x/%x cfg=%x/%x/%x entry=%x/%x/%x\n",
            verified, saved.command, after.command, restored.command, saved.config, after.config,
            restored.config, saved.entry, after.entry, restored.entry);
    return verified;
}

// The Sun PCIe controller can enter flush mode after SBR releases. Follow
// the controller's recovery handshake while the endpoint DMA stays parked.
static bool wifiClearSbrFlush(const WifiMmio &parf, uint32_t &ltssm)
{
    constexpr uint32_t FlushCompleted = 1u << 8;
    uint32_t status = 0;
    for (unsigned retry = 0; retry < 100; ++retry) {
        status = parf.rd(WifiParfStatus);
        if (status == 0xffffffffu || (status & FlushCompleted)) break;
        IODelay(10);
    }
    if (status == 0xffffffffu || !(status & FlushCompleted)) {
        kprintf("XGPU XDMA wifi sbr flush cleared=0 step=drain status=%x\n", status);
        return false;
    }

    const uint32_t before = parf.rd(WifiParfLtssm);
    if (before == 0xffffffffu) return false;
    if (before & WifiFlushMode) parf.wr(WifiParfLtssm, before | WifiClearFlushMode);
    const bool cleared = wifiWaitClear(parf, WifiParfLtssm, WifiFlushMode, 100, 10);
    ltssm = parf.rd(WifiParfLtssm);
    const bool verified = cleared && ltssm != 0xffffffffu && !(ltssm & WifiFlushMode);
    kprintf("XGPU XDMA wifi sbr flush cleared=%u status=%x before=%x after=%x\n",
            verified, status, before, ltssm);
    return verified;
}

// Sun's link-down resets leave the regular PCIe core and PHY resets alone.
static bool wifiPulseSbrRecovery(const WifiMmio &gcc)
{
    constexpr uint32_t LinkDownBcr = 0x6c014u;
    constexpr uint32_t PhyNocsrComBcr = 0x6c028u;
    const uint32_t core = gcc.rd(LinkDownBcr);
    const uint32_t phy = gcc.rd(PhyNocsrComBcr);
    if (core == UINT32_MAX || phy == UINT32_MAX || ((core | phy) & 1u)) {
        kprintf("XGPU XDMA wifi sbr gcc-recovery unavailable core=%x phy=%x\n", core, phy);
        return false;
    }

    gcc.wr(LinkDownBcr, core | 1u);
    gcc.wr(PhyNocsrComBcr, phy | 1u);
    const uint32_t coreHeld = gcc.rd(LinkDownBcr);
    const uint32_t phyHeld = gcc.rd(PhyNocsrComBcr);
    IOSleep(1);
    gcc.wr(PhyNocsrComBcr, phy);
    gcc.wr(LinkDownBcr, core);
    const uint32_t phyReleased = gcc.rd(PhyNocsrComBcr);
    const uint32_t coreReleased = gcc.rd(LinkDownBcr);
    const bool complete = coreHeld != UINT32_MAX && phyHeld != UINT32_MAX && (coreHeld & phyHeld & 1u) &&
                          coreReleased != UINT32_MAX && phyReleased != UINT32_MAX &&
                          !((coreReleased | phyReleased) & 1u);
    kprintf("XGPU XDMA wifi sbr gcc-recovery complete=%u held=%x/%x released=%x/%x\n",
            complete, coreHeld, phyHeld, coreReleased, phyReleased);
    return complete;
}

// The board configures one downstream bus with Peach as its only endpoint.
static bool wifiResetSecondaryBus(const WifiMmio &parf, const WifiMmio &phy, const WifiMmio &dbi,
                                  const WifiMmio &gcc)
{
    constexpr uint32_t BridgeCtrl = 0x3cu;
    constexpr uint32_t SecondaryReset = 1u << (16 + 6);
    constexpr uint32_t DiscardTimerStatus = 1u << (16 + 10);
    const uint32_t header = dbi.rd(0x0cu);
    const uint32_t buses = dbi.rd(0x18u);
    const uint32_t ctrl = dbi.rd(BridgeCtrl);
    const uint32_t ltssmBefore = parf.rd(WifiParfLtssm);
    if (((header >> 16) & 0x7fu) != 1u || (buses & 0xffffffu) != 0x010100u ||
        ctrl == 0xffffffffu || (ctrl & SecondaryReset) || !wifiRootLinkUp(dbi) ||
        ltssmBefore == 0xffffffffu || (ltssmBefore & (WifiLtssmEnable | WifiFlushMode)) != WifiLtssmEnable) {
        kprintf("XGPU XDMA wifi sbr preflight header=%x buses=%x ctrl=%x parf-ltssm=%x\n",
                header, buses, ctrl, ltssmBefore);
        return false;
    }

    const uint32_t savedCtrl = ctrl & ~DiscardTimerStatus;
    dbi.wr(BridgeCtrl, savedCtrl | SecondaryReset);
    const uint32_t assertedCtrl = dbi.rd(BridgeCtrl);
    IOSleep(2); // Hold longer than the secondary bus reset minimum.
    const uint32_t heldState = dbi.rd(0x728u);
    dbi.wr(BridgeCtrl, savedCtrl);
    const uint32_t releasedCtrl = dbi.rd(BridgeCtrl);
    if (assertedCtrl == 0xffffffffu || !(assertedCtrl & SecondaryReset) ||
        releasedCtrl == 0xffffffffu || (releasedCtrl & SecondaryReset)) {
        kprintf("XGPU XDMA wifi sbr ctrl-assert=%x ctrl-release=%x\n", assertedCtrl, releasedCtrl);
        return false;
    }

    const uint32_t ltssmReleased = parf.rd(WifiParfLtssm);
    const uint64_t deadline = wifiNowMs() + 1000u;
    bool flushCleared = false;
    bool rearmed = false;
    do {
        uint32_t state = parf.rd(WifiParfLtssm);
        if (state == 0xffffffffu) break;
        const bool flush = (state & WifiFlushMode) != 0;
        if (flush) {
            if (flushCleared || !wifiClearSbrFlush(parf, state)) break;
            flushCleared = true;
        }
        if (flush || !(state & WifiLtssmEnable)) {
            if (rearmed && !flush) break;
            // Keep training off while resetting the flushed link.
            parf.wr(WifiParfLtssm, state & ~(WifiClearFlushMode | WifiLtssmEnable));
            IOSleep(1);
            const uint32_t stopped = parf.rd(WifiParfLtssm);
            if (stopped == 0xffffffffu || (stopped & (WifiLtssmEnable | WifiFlushMode))) {
                kprintf("XGPU XDMA wifi sbr ltssm-stop failed=1 before=%x readback=%x\n", state, stopped);
                break;
            }
            if (flush && !wifiPulseSbrRecovery(gcc)) break;
            const uint32_t ready = parf.rd(WifiParfLtssm);
            if (ready == UINT32_MAX || (ready & WifiFlushMode)) break;
            parf.wr(WifiParfLtssm, (ready & ~WifiClearFlushMode) | WifiLtssmEnable);
            const uint32_t restarted = parf.rd(WifiParfLtssm);
            kprintf("XGPU XDMA wifi sbr ltssm-rearm before=%x released=%x stopped=%x after=%x\n",
                    state, ltssmReleased, stopped, restarted);
            if (restarted == 0xffffffffu || (restarted & (WifiLtssmEnable | WifiFlushMode)) != WifiLtssmEnable)
                break;
            rearmed = true;
        }
        if (wifiRootLinkUp(dbi)) {
            IOSleep(100); // Allow downstream configuration cycles after recovery.
            const uint32_t settled = parf.rd(WifiParfLtssm);
            if (settled != 0xffffffffu && (settled & (WifiLtssmEnable | WifiFlushMode)) == WifiLtssmEnable &&
                wifiRootLinkUp(dbi)) {
                kprintf("XGPU XDMA wifi sbr link=1 held-ltssm=%x\n", heldState & 0x3fu);
                return true;
            }
        }
        IOSleep(1);
    } while (wifiNowMs() < deadline);
    kprintf("XGPU XDMA wifi sbr link=0 held-ltssm=%x dbg0=%x dbg1=%x parf-ltssm=%x/%x/%x parf-status=%x phy-status=%x\n",
            heldState & 0x3fu, dbi.rd(0x728u), dbi.rd(0x72cu), ltssmBefore, ltssmReleased,
            parf.rd(WifiParfLtssm), parf.rd(WifiParfStatus), phy.rd(0x414u));
    return false;
}

static bool wifiConfirmEndpointReset(const WifiMmio &conf, uint32_t identity, uint32_t beforeCommand,
                                     uint32_t barLow, uint32_t barHigh)
{
    const uint32_t afterIdentity = conf.rd(0x00u);
    const uint32_t afterCommand = conf.rd(0x04u);
    const uint32_t afterBarLow = conf.rd(0x10u);
    const uint32_t afterBarHigh = conf.rd(0x14u);
    const bool cleared = (afterBarLow == 0u || afterBarLow == (barLow & 0xfu)) && !afterBarHigh;
    const bool retained = afterBarLow == barLow && afterBarHigh == barHigh;
    if (afterIdentity != identity || beforeCommand == UINT32_MAX || (beforeCommand & 6u) != 2u ||
        afterCommand == UINT32_MAX || (afterCommand & 6u) || (!cleared && !retained)) {
        kprintf("XGPU XDMA wifi sbr endpoint id=%x command=%x/%x bar=%x/%x\n",
                afterIdentity, beforeCommand, afterCommand, afterBarLow, afterBarHigh);
        return false;
    }
    kprintf("XGPU XDMA wifi sbr endpoint-reset=1 command=%x/%x bar=%s\n",
            beforeCommand, afterCommand, cleared ? "cleared" : "retained");
    return true;
}

// Run before publishing the network interface, so no user clients can submit
// during shutdown. The first scan proves a fully running radio before reset.
static bool wifiWarmReset(const WifiMmio &parf, const WifiMmio &phy,
                          const WifiMmio &dbi, const WifiMmio &conf,
                          const WifiMmio &mhi, const WifiMmio &gcc, uint64_t mapBytes,
                          const nw_lx_platform &plat, const nw_board &board,
                          const nw_control_transport &control, bool guardProbe)
{
    constexpr uint32_t MsiEnable = 1u << 16;
    if (!wifiResetScan("before-reset")) return false;
    if (!gWifiPcieCap || !gWifiMsiCap) {
        kprintf("XGPU XDMA wifi warm-reset failed step=capabilities pcie=%x msi=%x\n",
                gWifiPcieCap, gWifiMsiCap);
        return false;
    }
    const uint32_t identity = conf.rd(0x00u);
    const uint32_t barLow = conf.rd(0x10u), barHigh = conf.rd(0x14u);
    if (identity != 0x110e17cbu || !(barLow & 0xfffffff0u) || barLow == UINT32_MAX || barHigh == UINT32_MAX) {
        kprintf("XGPU XDMA wifi sbr endpoint preflight id=%x bar=%x\n", identity, barLow);
        return false;
    }
    const uint32_t devControl = conf.rd(gWifiPcieCap + 8u);
    const uint32_t msiHeader = conf.rd(gWifiMsiCap);
    const bool msi64 = (msiHeader & (1u << 23)) != 0u;
    const uint32_t msiDataOffset = gWifiMsiCap + (msi64 ? 12u : 8u);
    const uint32_t msiData = conf.rd(msiDataOffset);
    if (devControl == UINT32_MAX || msiHeader == UINT32_MAX || msiData == UINT32_MAX) {
        kprintf("XGPU XDMA wifi warm-reset failed step=save-config\n");
        return false;
    }
    const WifiRootDmaState savedRootDma = wifiReadRootDmaState(parf, dbi);
    if (!savedRootDma.valid()) {
        kprintf("XGPU XDMA wifi warm-reset failed step=root-dma-preflight command=%x cfg=%x entry=%x\n",
                savedRootDma.command, savedRootDma.config, savedRootDma.entry);
        return false;
    }

    nw_wifi_stop();
    if (!wifiBlockBusMaster(conf) ||
        !wifiWaitClear(conf, gWifiPcieCap + 8u, 1u << 21, 1000, 100)) {
        kprintf("XGPU XDMA wifi warm-reset failed step=drain\n");
        return false;
    }
    const bool denied = guardProbe && wifiGuardFetch(conf, mhi, mapBytes);
    if (guardProbe && (!wifiBlockBusMaster(conf) ||
        !wifiWaitClear(conf, gWifiPcieCap + 8u, 1u << 21, 1000, 100))) return false;
    if (native_ufs_wifi_dma_park()) {
        kprintf("XGPU XDMA wifi warm-reset failed step=park\n");
        return false;
    }
    if (guardProbe && !denied) {
        kprintf("XGPU XDMA wifi warm-reset failed step=guard-fault\n");
        return false;
    }
    const uint32_t beforeCommand = conf.rd(0x04u);
    if (beforeCommand == UINT32_MAX || (beforeCommand & 6u) != 2u) {
        kprintf("XGPU XDMA wifi sbr endpoint preflight command=%x\n", beforeCommand);
        return false;
    }
    if (!wifiResetSecondaryBus(parf, phy, dbi, gcc) ||
        !wifiConfirmEndpointReset(conf, identity, beforeCommand, barLow, barHigh) ||
        !wifiRestoreRootDmaState(parf, dbi, savedRootDma)) return false;
    if (denied && native_ufs_wifi_dma_ack_fault()) return false;
    const uint32_t afterMsi = conf.rd(gWifiMsiCap);
    if (afterMsi == UINT32_MAX || (afterMsi & 0xffffu) != (msiHeader & 0xffffu)) {
        kprintf("XGPU XDMA wifi warm-reset failed step=msi-capability\n");
        return false;
    }
    const uint32_t msiAddress = static_cast<uint32_t>(gWifiMsiSinkIova);
    conf.wr(gWifiMsiCap, msiHeader & ~MsiEnable);
    if (conf.rd(gWifiMsiCap) & MsiEnable) return false;
    conf.wr(0x10u, barLow);
    conf.wr(0x14u, barHigh);
    conf.wr(gWifiPcieCap + 8u, devControl & 0xffffu);
    conf.wr(gWifiMsiCap + 4u, msiAddress);
    if (msi64) conf.wr(gWifiMsiCap + 8u, 0u);
    conf.wr(msiDataOffset, msiData & 0xffffu);
    if (conf.rd(0x10u) != barLow || conf.rd(0x14u) != barHigh ||
        conf.rd(gWifiMsiCap + 4u) != msiAddress || (msi64 && conf.rd(gWifiMsiCap + 8u)) ||
        (conf.rd(msiDataOffset) & 0xffffu) != (msiData & 0xffffu)) {
        kprintf("XGPU XDMA wifi warm-reset failed step=restore-config\n");
        return false;
    }
    if (!wifiArenaInit(gWifiArena.va, gWifiArena.iova, gWifiArena.bytes) || native_ufs_wifi_dma_resume()) {
        kprintf("XGPU XDMA wifi warm-reset failed step=reattach\n");
        return false;
    }
    conf.wr(gWifiMsiCap, msiHeader);
    const uint32_t restoredMsi = conf.rd(gWifiMsiCap);
    if (restoredMsi == UINT32_MAX || ((restoredMsi ^ msiHeader) & MsiEnable)) {
        kprintf("XGPU XDMA wifi warm-reset failed step=restore-msi-enable\n");
        return false;
    }
    const int controlRc = nw_wifi_control_transport_set(&control);
    if (controlRc != NW_CONTROL_OK) {
        kprintf("XGPU XDMA wifi warm-reset failed step=transport rc=%d\n", controlRc);
        return false;
    }
    const uint32_t command = conf.rd(0x04u);
    if (command == 0xffffffffu) return false;
    conf.wr(0x04u, (command & 0xffffu) | 6u);
    const uint32_t enabled = conf.rd(0x04u);
    if (enabled == 0xffffffffu || (enabled & 6u) != 6u) return false;
    nw_wifi_set_platform(&plat);
    wifiClearStartupEvidence();
    const int restart = nw_wifi_start(&plat, &board);
    nw_wifi_irq_mode(0);
    const bool complete = !restart && wifiResetScan("after-reset");
    if (!complete) {
        uint32_t fault[8] = {};
        const int observed = native_ufs_extra_fault ? native_ufs_extra_fault(fault) : 0;
        kprintf("XGPU XDMA wifi restart-fault observed=%d gfsr=%x fsr=%x far=%08x%08x fsynr=%x bank=%u\n",
                observed, fault[0], fault[1], fault[3], fault[2], fault[4], fault[6]);
        wifiLogLink("after-reset-failed");
        if (wifiRootLinkUp(dbi)) wifiLogMhiBar("after-reset-failed");
    }
    kprintf("XGPU XDMA wifi warm-reset passed=%u start=%d\n", complete, restart);
    return complete;
}
