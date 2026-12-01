#!/usr/bin/env python3
from pathlib import Path

src = Path('/mnt/f/UniXNU/work-bh547/01-rebuild-bl-min.sh').read_text()
assert 'BL_VERIFY_TEST="${BL_VERIFY_TEST:-1}"' in src
dst = src.replace('BL_VERIFY_TEST="${BL_VERIFY_TEST:-1}"', 'BL_VERIFY_TEST="${BL_VERIFY_TEST:-0}"', 1)
dst = dst.replace('echo "BL-MIN REBUILD COMPLETE"', 'echo "WIFI-S1 REBUILD COMPLETE"', 1)

anchor = 'print(f"Patched bl-min cleanly (verify_test={verify_test})")\nPY'
assert dst.count(anchor) == 1

wifi_patch_code = r"""# 6. Inject boot-arg-gated (xwf=1/2) Stage 1 Wi-Fi PCIe0 probe into A830Probe.cpp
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
    kprintf("XGPU XWIFI CMDDB_RC vrm=%d/%d/%d/%d/%d/%d clks=%d/%d bcm=%d/%d/%d/%d/%d\n",
        vrms[0].rc, vrms[1].rc, vrms[2].rc, vrms[3].rc,
        vrms[4].rc, vrms[5].rc, vrms[6].rc, vrms[7].rc,
        bcms[0].rc, bcms[1].rc, bcms[2].rc, bcms[3].rc, bcms[4].rc);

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
    } else {
        kprintf("XGPU XWIFI SLPCLK apid=-1 apids=%u\n", apids);
    }

    // 3. TLMM & GCC snapshot (+ bring-up if xwf >= 2)
    WifiMmio tlmm(0x0f100000ULL, 0x100000ULL);
    WifiMmio gcc(0x00100000ULL, 0x200000ULL);
    if (!tlmm.ok() || !gcc.ok()) {
        kprintf("XGPU XWIFI FAIL step=tlmm-gcc-map\n");
        (void)thread_terminate(current_thread());
        return;
    }
    const unsigned watchPins[6] = {16u, 18u, 19u, 102u, 103u, 104u};
    kprintf("XGPU XWIFI PINS0 p16=%x/%x p18=%x p19=%x p102=%x/%x p103=%x p104=%x\n",
        tlmm.rd(0x1000u * watchPins[0]), tlmm.rd(0x1000u * watchPins[0] + 4u),
        tlmm.rd(0x1000u * watchPins[1]), tlmm.rd(0x1000u * watchPins[2]),
        tlmm.rd(0x1000u * watchPins[3]), tlmm.rd(0x1000u * watchPins[3] + 4u),
        tlmm.rd(0x1000u * watchPins[4]), tlmm.rd(0x1000u * watchPins[5]));
    kprintf("XGPU XWIFI GCC0 gdsc=%x/%x col=%x v0=%x v8=%x slv=%x mstr=%x ahb=%x aux=%x pipe=%x\n",
        gcc.rd(0x6b004u), gcc.rd(0x6c000u), gcc.rd(0x5214cu), gcc.rd(0x52000u), gcc.rd(0x52008u),
        gcc.rd(0x6b020u), gcc.rd(0x6b030u), gcc.rd(0x6b040u), gcc.rd(0x6b044u), gcc.rd(0x6b054u));

    if (xwf < 2u) {
        goto do_smmu_audit;
    }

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
    {
        const uint32_t g0 = gcc.rd(0x6b004u), g1 = gcc.rd(0x6c000u);
        if (!(g0 & (1u << 31)) || !(g1 & (1u << 31))) {
            kprintf("XGPU XWIFI FAIL step=gdsc g0=%x g1=%x\n", g0, g1);
            goto done;
        }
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
        kprintf("XGPU XWIFI TCSR clkref=%x\n", tcsr.rd(8u));
    }

    {
        static const struct { const char *name; uint32_t off; } branches[11] = {
            {"slv_axi", 0x6b020u}, {"mstr_axi", 0x6b030u}, {"cfg_ahb", 0x6b040u}, {"aux", 0x6b044u},
            {"pipe", 0x6b054u}, {"slv_q2a", 0x6b01cu}, {"cnoc_sf", 0x10058u}, {"aggre_noc", 0x10068u},
            {"ddrss_qtb", 0x1007cu}, {"rchng", 0x6b064u}, {"qmip_ahb", 0x6b018u},
        };
        uint32_t offMask = 0u;
        for (unsigned poll = 0; poll < 100u; ++poll) {
            offMask = 0u;
            for (unsigned i = 0; i < 11u; ++i) {
                if (gcc.rd(branches[i].off) & (1u << 31)) offMask |= (1u << i);
            }
            if ((offMask & 0xfu) == 0u) break;
            IODelay(100);
        }
        kprintf("XGPU XWIFI CLK1 offmask=%x gdsc=%x/%x pipe=%x noc=%x qmip=%x\n",
            offMask, gcc.rd(0x6b004u), gcc.rd(0x6c000u), gcc.rd(0x6b054u),
            gcc.rd(0x10068u), gcc.rd(0x6b018u));
        if ((offMask & 0xfu) != 0u) {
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

        // 6. BDF-to-SID + iATU + Endpoint Config + BAR0 + MHI/BHI + MSI Cap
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
        const uint32_t epBarOrig = conf.rd(0x10u);
        kprintf("XGPU XWIFI EP id=%x class=%x bar0orig=%x\n", epId, epClass, epBarOrig);
        if ((epId & 0xffffu) != 0x17cbu) {
            kprintf("XGPU XWIFI FAIL step=ep-id\n");
            goto done;
        }

        uint32_t cap = conf.rd(0x34u) & 0xffu;
        uint32_t msiCap = 0u, msiCtrl = 0u;
        for (unsigned guard = 0; cap >= 0x40u && cap + 16u <= 0x1000u && guard < 48u; ++guard) {
            const uint32_t w = conf.rd(cap);
            if ((w & 0xffu) == 0x05u) {
                msiCap = cap;
                msiCtrl = w >> 16;
                break;
            }
            cap = (w >> 8) & 0xffu;
        }
        kprintf("XGPU XWIFI MSI cap=%x ctrl=%x devctl2=%x l1ss=%x\n",
            msiCap, msiCtrl, conf.rd(0x98u), conf.rd(0x204u));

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
        const uint32_t cfg = mhi.rd(0x10u);
        const uint32_t bhi = mhi.rd(0x28u);
        const uint32_t bhie = mhi.rd(0x2cu);
        const uint32_t ctrl = mhi.rd(0x38u);
        const uint32_t st = mhi.rd(0x48u);
        kprintf("XGPU XWIFI MHI reglen=%x ver=%x cfg=%x bhi=%x bhie=%x ctrl=%x st=%x\n",
            reglen, ver, cfg, bhi, bhie, ctrl, st);
        if (bhi != 0u && bhi < uint32_t(mapSz) - 0x40u) {
            kprintf("XGPU XWIFI BHI v=%x/%x ee=%u st=%x err=%x\n",
                mhi.rd(bhi), mhi.rd(bhi + 4u), mhi.rd(bhi + 0x28u),
                mhi.rd(bhi + 0x2cu), mhi.rd(bhi + 0x30u));
        }
    }

do_smmu_audit:
    // 7. Read-only apps_smmu@0x15000000 stream 0x1401 audit under UFS lease
    {
        bool tookLease = false;
        if (sm8750_smmu_configuration_take != nullptr) {
            for (unsigned i = 0; i < 20000u; ++i) {
                if (sm8750_smmu_configuration_take(0x57494649u) == 0) {
                    tookLease = true;
                    break;
                }
                IODelay(100);
            }
        }
        if (!tookLease) {
            kprintf("XGPU XWIFI SMMU lease=0\n");
        } else {
            WifiMmio smmu(0x15000000ULL, 0x20000ULL);
            if (smmu.ok()) {
                const uint32_t idr0 = smmu.rd(0x20u);
                const uint32_t idr1 = smmu.rd(0x24u);
                const uint32_t nsmr = (idr0 & 0xffu) < 128u ? (idr0 & 0xffu) : 128u;
                unsigned used = 0u, freeSlots = 0u;
                int matchSlot = -1;
                uint32_t matchS2cr = 0u;
                for (unsigned i = 0; i < nsmr; ++i) {
                    const uint32_t smr = smmu.rd(0x800u + 4u * i);
                    if (smr & (1u << 31)) {
                        ++used;
                        const uint32_t mask = (smr >> 16) & 0x7fffu;
                        if (((smr ^ 0x1401u) & 0x7fffu & ~mask) == 0u) {
                            matchSlot = int(i);
                            matchS2cr = smmu.rd(0xc00u + 4u * i);
                        }
                    } else {
                        ++freeSlots;
                    }
                }
                kprintf("XGPU XWIFI SMMU idr0=%x idr1=%x nsmr=%u used=%u free=%u m1401=%d s2cr=%x\n",
                    idr0, idr1, nsmr, used, freeSlots, matchSlot, matchS2cr);
            } else {
                kprintf("XGPU XWIFI SMMU map=0\n");
            }
            if (sm8750_smmu_configuration_give != nullptr) {
                (void)sm8750_smmu_configuration_give(0x57494649u);
            }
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
print("Patched A830Probe.cpp with Stage 1 Wi-Fi probe")
"""

target_in_sh = 'print(f"Patched bl-min cleanly (verify_test={verify_test})")\nPY'
assert dst.count(target_in_sh) == 1
dst = dst.replace(
    target_in_sh,
    'print(f"Patched bl-min cleanly (verify_test={verify_test})")\n' + wifi_patch_code + '\nPY',
    1,
)

out_path = Path('/mnt/f/UniXNU/work-bh547/01-rebuild-wifi-s1.sh')
out_path.write_text(dst, newline='\n')
print("Wrote", out_path, "bytes=", len(dst))
