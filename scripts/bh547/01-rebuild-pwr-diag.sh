#!/usr/bin/env bash
set -euo pipefail

M=/mnt/f/UniXNU/work-bh547
ROOT=/root/work/xuanyuan-24A446
SYSCALLS="$ROOT/out-xuanyuan/xuanyuan/ipados-27.0.1-24A446/xuanyuan_ipados27/tree/.cache/xnu-work/bsd/dev/arm/systemcalls.c"
PROBE="$ROOT/UniXNU-xuanyuan/package/24a446-adapters/A830Probe.cpp"
BTN="$ROOT/UniXNU-xuanyuan/package/24a446-adapters/XuanyuanButtonHid.cpp"
XBL="$ROOT/UniXNU-xuanyuan/package/24a446-adapters/XuanyuanBacklight27.cpp"
DISP="$ROOT/UniXNU/drivers/GopFramebuffer/NativeLegacyDisplay.cpp"
OBJ_BSD="$ROOT/out-xuanyuan/xuanyuan/ipados-27.0.1-24A446/xuanyuan_ipados27/tree/build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837/bsd"

ORIG_SYS_SHA="894f65aba715f4ef1d7039e69013889a44606e5c63951f6a4af2bcdd297736af"
ORIG_PROBE_SHA="f5f8fdfa5eec58f840d9f886291bb16592272100a29b00bce65219ae73212b7c"
ORIG_BTN_SHA="60b2d631b584e1c6fe206c954ad70fe87f8b08635acf2ea21b5aeffaa1705573"
ORIG_XBL_SHA="a3b8d4b9d1be251432033cfd2962c29fe567820b9a98fdad2b7287e89f0c36d5"
ORIG_DISP_SHA="40e51fa3b4f4f65cc60ea02c1aac5b021e641107e422c6606cbccc1a578d7df6"

BACKUP_SYS="$M/systemcalls.c.orig"
BACKUP_PROBE="$M/A830Probe.cpp.orig"
BACKUP_BTN="$M/XuanyuanButtonHid.cpp.orig"
BACKUP_XBL="$M/XuanyuanBacklight27.cpp.orig"
BACKUP_DISP="$M/NativeLegacyDisplay.cpp.orig"

for f in "$SYSCALLS" "$PROBE" "$BTN" "$XBL" "$DISP"; do
    test -f "$f"
done

check_sha() {
    local file="$1" expected="$2" label="$3"
    local actual
    actual="$(sha256sum "$file" | awk '{print $1}')"
    if [[ "$actual" != "$expected" ]]; then
        echo "FAIL: $label SHA mismatch: $actual != $expected"
        exit 1
    fi
}

check_sha "$SYSCALLS" "$ORIG_SYS_SHA" "systemcalls.c"
check_sha "$PROBE" "$ORIG_PROBE_SHA" "A830Probe.cpp"
check_sha "$BTN" "$ORIG_BTN_SHA" "XuanyuanButtonHid.cpp"
check_sha "$XBL" "$ORIG_XBL_SHA" "XuanyuanBacklight27.cpp"
check_sha "$DISP" "$ORIG_DISP_SHA" "NativeLegacyDisplay.cpp"

cp "$SYSCALLS" "$BACKUP_SYS"
cp "$PROBE" "$BACKUP_PROBE"
cp "$BTN" "$BACKUP_BTN"
cp "$XBL" "$BACKUP_XBL"
cp "$DISP" "$BACKUP_DISP"

restore_all() {
    cp "$BACKUP_SYS" "$SYSCALLS"
    cp "$BACKUP_PROBE" "$PROBE"
    cp "$BACKUP_BTN" "$BTN"
    cp "$BACKUP_XBL" "$XBL"
    cp "$BACKUP_DISP" "$DISP"
    cmp "$BACKUP_SYS" "$SYSCALLS"
    cmp "$BACKUP_PROBE" "$PROBE"
    cmp "$BACKUP_BTN" "$BTN"
    cmp "$BACKUP_XBL" "$XBL"
    cmp "$BACKUP_DISP" "$DISP"
    local s1 s2 s3 s4 s5
    s1="$(sha256sum "$SYSCALLS" | awk '{print $1}')"
    s2="$(sha256sum "$PROBE" | awk '{print $1}')"
    s3="$(sha256sum "$BTN" | awk '{print $1}')"
    s4="$(sha256sum "$XBL" | awk '{print $1}')"
    s5="$(sha256sum "$DISP" | awk '{print $1}')"
    if [[ "$s1" != "$ORIG_SYS_SHA" || "$s2" != "$ORIG_PROBE_SHA" || "$s3" != "$ORIG_BTN_SHA" || "$s4" != "$ORIG_XBL_SHA" || "$s5" != "$ORIG_DISP_SHA" ]]; then
        echo "FAIL: restore SHA mismatch sys=$s1 probe=$s2 btn=$s3 xbl=$s4 disp=$s5"
        exit 99
    fi
    rm -f "$OBJ_BSD/DEVELOPMENT/systemcalls.o" "$OBJ_BSD/DEVELOPMENT/systemcalls.o.json" "$OBJ_BSD/DEVELOPMENT/systemcalls.d"
    echo "Restored sys=$s1 probe=$s2 btn=$s3 xbl=$s4 disp=$s5"
}
trap restore_all EXIT

python3 - "$SYSCALLS" "$PROBE" "$BTN" "$XBL" "$DISP" <<'PY'
from pathlib import Path
import sys

sys_path, probe_path, btn_path, xbl_path, disp_path = map(Path, sys.argv[1:6])

# 1. systemcalls.c: KMSG-first + XPOWER/XPON/XPN capture
sys_text = sys_path.read_text()
anchor = """\toff += (size_t)n;

\tproc_list_lock();"""
old_kmsg = """\t{
\t\tuint32_t seq = __atomic_load_n(&xy_kmsg_head, __ATOMIC_RELAXED);
\t\tuint32_t first_seq = xy_kmsg_printed;
\t\tuint32_t shown = 0;
\t\tuint32_t k;
\t\tif (seq - first_seq > XY_KMSG_SLOTS) {
\t\t\tfirst_seq = seq - XY_KMSG_SLOTS;
\t\t}
\t\tfor (k = first_seq; k < seq && off + 300 < cap && shown < 24u; k++, shown++) {
\t\t\tconst char *t = xy_kmsg[k % XY_KMSG_SLOTS];
\t\t\tn = snprintf(buf + off, cap - off, "KMSG #%u %s\\n", k, t);
\t\t\tif (n > 0 && (size_t)n < cap - off) {
\t\t\t\toff += (size_t)n;
\t\t\t}
\t\t}
\t\txy_kmsg_printed = seq;
\t}"""
new_kmsg = """\t{
\t\tuint32_t seq = __atomic_load_n(&xy_kmsg_head, __ATOMIC_RELAXED);
\t\tuint32_t first_seq = xy_kmsg_printed;
\t\tuint32_t shown = 0;
\t\tuint32_t k;
\t\tif (seq - first_seq > XY_KMSG_SLOTS) {
\t\t\tfirst_seq = seq - XY_KMSG_SLOTS;
\t\t}
\t\tfor (k = first_seq; k < seq && off + 300 < 4096u && shown < 32u; k++, shown++) {
\t\t\tconst char *t = xy_kmsg[k % XY_KMSG_SLOTS];
\t\t\tn = snprintf(buf + off, cap - off, "KMSG #%u %s\\n", k, t);
\t\t\tif (n > 0 && (size_t)n < cap - off) {
\t\t\t\toff += (size_t)n;
\t\t\t}
\t\t}
\t\txy_kmsg_printed = k;
\t}"""
assert sys_text.count(anchor) == 1
assert sys_text.count(old_kmsg) == 1
sys_text = sys_text.replace(old_kmsg + "\n", "", 1)
sys_text = sys_text.replace(anchor, "\toff += (size_t)n;\n\n" + new_kmsg + "\n\n\tproc_list_lock();", 1)

words_anchor = '\t\t"XDESK ", "XSTACK491 ", "XWDT ",\n'
words_new = '\t\t"XDESK ", "XSTACK491 ", "XWDT ", "XPOWER", "XPON", "XPN ",\n'
assert sys_text.count(words_anchor) == 1
sys_text = sys_text.replace(words_anchor, words_new, 1)
sys_path.write_text(sys_text, newline="\n")

# 2. XuanyuanBacklight27.cpp: panelBrightnessDiag + xuanyuan_xbl_hw_test + rich REQ/APPLY/PROP-OTHER logging
xbl_text = xbl_path.read_text()

inc_xbl = '#include <libkern/c++/OSData.h>\n'
assert xbl_text.count(inc_xbl) == 1
xbl_text = xbl_text.replace(
    inc_xbl,
    inc_xbl + '#include <libkern/c++/OSCollectionIterator.h>\n#include <libkern/c++/OSSerialize.h>\n',
    1,
)

old_pb = """bool panelBrightness(int target, uint16_t *level)
{
    if (!level || target < -1 || target > 0x3fff || !g_mmio.initOnce())
        return false;
    DesktopAhbVote vote(g_mmio);
    if (!vote.acquire())
        return false;
    const Aperture &dpu = *g_mmio.dpu;
    const Aperture &dsi = *g_mmio.dsi;
    if (dsi.read(0) != 0x20090000u || (dsi.read(ctrl) & 7u) != 5u || (dpu.read(0x1000) >> 28) != 12u)
        return false;
    CommandWindow window(dsi, dpu);
    if (!window.begin())
        return false;
    if (target >= 0) {
        const uint16_t val = uint16_t(target);
        const uint32_t payload = 0xff000000u | setBrightness | (uint32_t(val >> 8) << 8) | (uint32_t(val & 0xffu) << 16);
        if (!window.send(0xc0390003u, payload, true, false))
            return false;
    }
    if (!window.send(0x80370002u, 0, false, false) ||
        !window.send(0xa0060000u | getBrightness, 0, false, true))
        return false;
    const uint32_t count = dsi.read(rxControl) >> 16;
    const uint32_t data = dsi.read(rxData);
    const unsigned type = (data >> 24) & 0x3fu;
    const uint16_t got = uint16_t((data >> 8) & 0xffffu);
    if ((count != 4u && count != 8u) || type != 0x22u || got > 0x3fffu)
        return false;
    *level = got;
    return target < 0 || got == uint16_t(target);
}"""

new_pb = """IOLock *g_panelLock = nullptr;

struct PanelLockGuard {
    IOLock *lock = nullptr;
    PanelLockGuard() {
        IOLock *lk = __atomic_load_n(&g_panelLock, __ATOMIC_ACQUIRE);
        if (!lk) {
            IOLock *cand = IOLockAlloc();
            IOLock *expected = nullptr;
            if (cand && __atomic_compare_exchange_n(&g_panelLock, &expected, cand, false, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE)) {
                lk = cand;
            } else {
                if (cand) IOLockFree(cand);
                lk = expected;
            }
        }
        lock = lk;
        if (lock) IOLockLock(lock);
    }
    ~PanelLockGuard() {
        if (lock) IOLockUnlock(lock);
    }
};

bool panelBrightnessDiag(int target, uint16_t *level, uint32_t *failStep, uint32_t *d0, uint32_t *d1)
{
    uint32_t step = 0, v0 = 0, v1 = 0;
    auto fail = [&](uint32_t s, uint32_t a, uint32_t b) -> bool {
        if (failStep) *failStep = s;
        if (d0) *d0 = a;
        if (d1) *d1 = b;
        return false;
    };
    if (failStep) *failStep = 0;
    if (d0) *d0 = 0;
    if (d1) *d1 = 0;
    if (!level || target < -1 || target > 0x3fff)
        return fail(1, uint32_t(target), 0);
    PanelLockGuard guard;
    if (!g_mmio.initOnce())
        return fail(1, 0xdead0001u, 0);
    DesktopAhbVote vote(g_mmio);
    if (!vote.acquire()) {
        v0 = g_mmio.dispcc->read(0x9000);
        v1 = g_mmio.dispAhb->read(0xb0);
        return fail(2, v0, v1);
    }
    const Aperture &dpu = *g_mmio.dpu;
    const Aperture &dsi = *g_mmio.dsi;
    const uint32_t dsiId = dsi.read(0);
    const uint32_t dsiCtrl = dsi.read(ctrl);
    const uint32_t dpuRev = dpu.read(0x1000);
    if (dsiId != 0x20090000u || (dsiCtrl & 7u) != 5u || (dpuRev >> 28) != 12u)
        return fail(3, dsiId, dsiCtrl);
    CommandWindow window(dsi, dpu);
    if (!window.begin()) {
        v0 = dpu.read(vig0 + sourceAddress);
        v1 = (dpu.read(flush) << 16) | (dsi.read(status) & 0xffffu);
        return fail(4, v0, v1);
    }
    if (target >= 0) {
        const uint16_t val = uint16_t(target);
        const uint32_t payload = 0xff000000u | setBrightness | (uint32_t(val >> 8) << 8) | (uint32_t(val & 0xffu) << 16);
        if (!window.send(0xc0390003u, payload, true, false))
            return fail(5, dsi.read(status), dsi.read(interrupts));
    }
    if (!window.send(0x80370002u, 0, false, false) ||
        !window.send(0xa0060000u | getBrightness, 0, false, true))
        return fail(6, dsi.read(status), dsi.read(interrupts));
    const uint32_t count = dsi.read(rxControl) >> 16;
    const uint32_t data = dsi.read(rxData);
    const unsigned type = (data >> 24) & 0x3fu;
    const uint16_t got = uint16_t((data >> 8) & 0xffffu);
    if ((count != 4u && count != 8u) || type != 0x22u || got > 0x3fffu)
        return fail(7, (count << 16) | type, got);
    *level = got;
    if (target >= 0 && got != uint16_t(target))
        return fail(7, (count << 16) | type, got);
    (void)step;
    return true;
}

bool panelBrightness(int target, uint16_t *level)
{
    return panelBrightnessDiag(target, level, nullptr, nullptr, nullptr);
}"""

assert xbl_text.count(old_pb) == 1
xbl_text = xbl_text.replace(old_pb, new_pb, 1)

old_upd = """        uint16_t observed = self->applied;
        if (panelBrightness(self->target, &observed)) {
            self->failures = 0;
            self->applied = observed;
            xuanyuan_bl_diag[2] = observed;
            xuanyuan_bl_diag[4] = xuanyuan_bl_diag[4] + 1u;
            if (xuanyuan_bl_diag[4] <= 8u) {
                kprintf("XGPU XBL APPLY ok=1 dbv=%u count=%u\\n", observed, xuanyuan_bl_diag[4]);
            }
        } else {
            ++self->failures;
            xuanyuan_bl_diag[5] = xuanyuan_bl_diag[5] + 1u;
            if (xuanyuan_bl_diag[5] <= 4u) {
                kprintf("XGPU XBL APPLY ok=0 target=%u attempt=%u\\n", self->target, self->failures);
            }
            if (self->failures < 3u && self->timer)
                self->timer->setTimeoutMS(stepMs);
        }"""

new_upd = """        const uint16_t prev = self->applied;
        uint16_t observed = prev;
        uint32_t fstep = 0, fd0 = 0, fd1 = 0;
        if (panelBrightnessDiag(self->target, &observed, &fstep, &fd0, &fd1)) {
            self->failures = 0;
            self->applied = observed;
            xuanyuan_bl_diag[2] = observed;
            xuanyuan_bl_diag[4] = xuanyuan_bl_diag[4] + 1u;
            if (xuanyuan_bl_diag[4] <= 8u || observed == 0u || prev == 0u || (xuanyuan_bl_diag[4] % 20u) == 0u) {
                kprintf("XGPU XBL APPLY ok=1 dbv=%u prev=%u count=%u\\n", observed, prev, xuanyuan_bl_diag[4]);
            }
        } else {
            ++self->failures;
            xuanyuan_bl_diag[5] = xuanyuan_bl_diag[5] + 1u;
            if (xuanyuan_bl_diag[5] <= 32u) {
                kprintf("XGPU XBL APPLY ok=0 target=%u att=%u step=%u d0=0x%x d1=0x%x\\n",
                    self->target, self->failures, fstep, fd0, fd1);
            }
            if (self->failures < 3u && self->timer)
                self->timer->setTimeoutMS(stepMs);
        }"""

assert xbl_text.count(old_upd) == 1
xbl_text = xbl_text.replace(old_upd, new_upd, 1)

old_setp = """        if (!hasChange)
            return kIOReturnSuccess;

        xuanyuan_bl_diag[3] = xuanyuan_bl_diag[3] + 1u;
        if (xuanyuan_bl_diag[3] <= 8u) {
            kprintf("XGPU XBL REQ n=%u goal=%u nits=%u\\n",
                xuanyuan_bl_diag[3], goal, xuanyuan_bl_diag[6]);
        }"""

new_setp = """        if (!hasChange) {
            static uint32_t otherLogs = 0;
            if (otherLogs < 32u) {
                ++otherLogs;
                char buf[160] = {};
                unsigned pos = 0;
                if (auto *it = OSCollectionIterator::withCollection(dictionary)) {
                    while (auto *k = OSDynamicCast(OSSymbol, it->getNextObject())) {
                        const int w = snprintf(buf + pos, sizeof(buf) - pos, "%s%s",
                            pos ? "," : "", k->getCStringNoCopy());
                        if (w <= 0 || pos + unsigned(w) >= sizeof(buf)) break;
                        pos += unsigned(w);
                    }
                    it->release();
                }
                kprintf("XGPU XBL PROP-OTHER keys=%.140s\\n", buf);
            }
            return kIOReturnSuccess;
        }

        xuanyuan_bl_diag[3] = xuanyuan_bl_diag[3] + 1u;
        if (xuanyuan_bl_diag[3] <= 8u || goal == 0u || applied == 0u || (xuanyuan_bl_diag[3] % 20u) == 0u) {
            kprintf("XGPU XBL REQ n=%u goal=%u app=%u nits=%u\\n",
                xuanyuan_bl_diag[3], goal, applied, xuanyuan_bl_diag[6]);
        }"""

assert xbl_text.count(old_setp) == 1
xbl_text = xbl_text.replace(old_setp, new_setp, 1)

xbl_text += """
extern "C" bool xuanyuan_xbl_hw_test(int target, uint16_t *level, uint32_t *failStep, uint32_t *d0, uint32_t *d1)
{
    return panelBrightnessDiag(target, level, failStep, d0, d1);
}
"""
xbl_path.write_text(xbl_text, newline="\n")

# 3. NativeLegacyDisplay.cpp: PM / applyStateRequest / vsync snapshot
disp_text = disp_path.read_text()

disp_stat_anchor = 'static volatile uint32_t xyStateCalls;\n'
assert disp_text.count(disp_stat_anchor) == 1
disp_text = disp_text.replace(
    disp_stat_anchor,
    disp_stat_anchor + 'static volatile uint32_t xyVscDeliveries, xyVscWantMask, xyPmLogs, xyStateReqLogs;\n',
    1,
)

vsync_anchor = '        const bool want5=vsyncWantedType(5),want0=vsyncWantedType(0);\n'
assert disp_text.count(vsync_anchor) == 1
disp_text = disp_text.replace(
    vsync_anchor,
    vsync_anchor + '        xyVscWantMask=(want5?2u:0u)|(want0?1u:0u);\n',
    1,
)
vsc_inc_anchor = '        ++vscDeliveries;\n'
assert disp_text.count(vsc_inc_anchor) == 1
disp_text = disp_text.replace(
    vsc_inc_anchor,
    vsc_inc_anchor + '        xyVscDeliveries=vscDeliveries;\n',
    1,
)

old_pm = """    IOReturn setPowerState(unsigned long ordinal,IOService *device) override {
        xyTrace("setPowerState");
        if(!logicalPM)return IOMobileFramebufferLegacy::setPowerState(ordinal,device);
        if(ordinal>1 || !bootMapping){native_legacy_pm_observed(3,kIOReturnUnsupported,ordinal);return kIOReturnUnsupported;}
        native_legacy_pm_observed(3,kIOReturnSuccess,ordinal);
        IOReturn status=IOMobileFramebufferLegacy::setPowerState(ordinal,device);
        native_legacy_pm_observed(4,status,ordinal);return status;
    }"""

new_pm = """    IOReturn setPowerState(unsigned long ordinal,IOService *device) override {
        xyTrace("setPowerState");
        const uint32_t flBefore=*(volatile uint32_t *)((unsigned char *)this+0x1c0c);
        const uint32_t nLog=__atomic_fetch_add(&xyPmLogs,1u,__ATOMIC_RELAXED);
        if(nLog<64u)
            kprintf("XGPU PM setPowerState ord=%lu logPM=%u fl=0x%x\\n",ordinal,logicalPM?1u:0u,flBefore);
        IOReturn status=kIOReturnSuccess;
        if(!logicalPM){
            status=IOMobileFramebufferLegacy::setPowerState(ordinal,device);
        } else if(ordinal>1 || !bootMapping){
            native_legacy_pm_observed(3,kIOReturnUnsupported,ordinal);
            status=kIOReturnUnsupported;
        } else {
            native_legacy_pm_observed(3,kIOReturnSuccess,ordinal);
            status=IOMobileFramebufferLegacy::setPowerState(ordinal,device);
            native_legacy_pm_observed(4,status,ordinal);
        }
        const uint32_t flAfter=*(volatile uint32_t *)((unsigned char *)this+0x1c0c);
        if(nLog<64u)
            kprintf("XGPU PM setPowerState-ret ord=%lu st=0x%x fl=0x%x\\n",ordinal,(unsigned)status,flAfter);
        return status;
    }"""

assert disp_text.count(old_pm) == 1
disp_text = disp_text.replace(old_pm, new_pm, 1)

old_asr = """    int applyStateRequest(OriginalLegacyStateRequest *request,bool force) override {
        xyTrace("applyStateRequest");
        const int result=IOMobileFramebufferLegacy::applyStateRequest(request,force);
        if(request) {
            xyLastState[0]=request->skipRequested;xyLastState[1]=request->requested;
            xyLastState[2]=request->skipPowered;xyLastState[3]=request->powered;
            xyLastState[4]=(uint32_t)request->changed;xyLastState[5]=(uint32_t)result;
            __atomic_add_fetch(&xyStateCalls,1u,__ATOMIC_RELAXED);
        }
        return result;
    }"""

new_asr = """    int applyStateRequest(OriginalLegacyStateRequest *request,bool force) override {
        xyTrace("applyStateRequest");
        const int result=IOMobileFramebufferLegacy::applyStateRequest(request,force);
        if(request) {
            xyLastState[0]=request->skipRequested;xyLastState[1]=request->requested;
            xyLastState[2]=request->skipPowered;xyLastState[3]=request->powered;
            xyLastState[4]=(uint32_t)request->changed;xyLastState[5]=(uint32_t)result;
            __atomic_add_fetch(&xyStateCalls,1u,__ATOMIC_RELAXED);
            if((request->skipRequested==0 || request->skipPowered==0) &&
               __atomic_load_n(&xyStateReqLogs,__ATOMIC_RELAXED)<64u) {
                __atomic_fetch_add(&xyStateReqLogs,1u,__ATOMIC_RELAXED);
                const uint32_t flAfter=*(volatile uint32_t *)((unsigned char *)this+0x1c0c);
                kprintf("XGPU PM applyState skipR=%u req=%u skipP=%u pow=%u chg=%u frc=%u res=0x%x fl=0x%x\\n",
                    request->skipRequested,request->requested,request->skipPowered,request->powered,
                    (unsigned)request->changed,force?1u:0u,(unsigned)result,flAfter);
            }
        }
        return result;
    }"""

assert disp_text.count(old_asr) == 1
disp_text = disp_text.replace(old_asr, new_asr, 1)

disp_text += """
extern "C" volatile uint32_t native_legacy_swap_accepted_count;
extern "C" void native_legacy_power_snapshot(uint32_t out[8])
{
    out[0]=native_legacy_swap_accepted_count;
    out[1]=native_legacy_swapstat[8];
    out[2]=native_legacy_swapstat[7];
    out[3]=native_legacy_swapstat[11];
    out[4]=xyDisplayObject?*(volatile uint32_t *)((unsigned char *)(uintptr_t)xyDisplayObject+0x1c0c):0xdeadbeefu;
    out[5]=xyVscDeliveries;
    out[6]=xyVscWantMask;
    out[7]=xyStateCalls;
}
"""
disp_path.write_text(disp_text, newline="\n")

# 4. XuanyuanButtonHid.cpp: Home usage 0x40 + xuanyuan_home_button_tap + xuanyuan_powerkey_tap_ms
btn_text = btn_path.read_text()

old_desc = """    0x95, 0x03,        //   Report Count (3)
    0x09, 0x30,        //   Usage (Power)
    0x09, 0xE9,        //   Usage (Volume Increment)
    0x09, 0xEA,        //   Usage (Volume Decrement)
    0x81, 0x02,        //   Input (Data, Variable, Absolute)
    0x95, 0x05,        //   Report Count (5)
    0x81, 0x03,        //   Input (Constant, Variable, Absolute)
    0xC0,              // End Collection
};
constexpr uint8_t keyPower = 0x01, keyVolumeUp = 0x02, keyVolumeDown = 0x04;"""

new_desc = """    0x95, 0x04,        //   Report Count (4)
    0x09, 0x30,        //   Usage (Power)
    0x09, 0xE9,        //   Usage (Volume Increment)
    0x09, 0xEA,        //   Usage (Volume Decrement)
    0x09, 0x40,        //   Usage (Menu)
    0x81, 0x02,        //   Input (Data, Variable, Absolute)
    0x95, 0x04,        //   Report Count (4)
    0x81, 0x03,        //   Input (Constant, Variable, Absolute)
    0xC0,              // End Collection
};
constexpr uint8_t keyPower = 0x01, keyVolumeUp = 0x02, keyVolumeDown = 0x04, keyHome = 0x08;"""

assert btn_text.count(old_desc) == 1
btn_text = btn_text.replace(old_desc, new_desc, 1)

bound_anchor = '    bool bound() const { return eventDriver && !eventDriver->isInactive(); }\n'
assert btn_text.count(bound_anchor) == 1
btn_text = btn_text.replace(
    bound_anchor,
    bound_anchor + '    bool isDriverOpen() const { return eventDriver && !eventDriver->isInactive() && eventDriver->isOpen(); }\n',
    1,
)

tap_anchor = 'extern "C" bool xuanyuan_powerkey_probe_tap(void)\n'
pwr_fns = '''extern "C" bool xuanyuan_home_button_tap(void)
{
    if (!g_button || (!g_button->bound() && !g_button->ensureBound()))
        return false;
    const IOReturn down = g_button->emit(keyHome);
    IOSleep(85);
    const IOReturn up = g_button->emit(0);
    kprintf("XGPU PWR HOMEKEY down=0x%x up=0x%x\\n", down, up);
    return down == kIOReturnSuccess && up == kIOReturnSuccess;
}

extern "C" bool xuanyuan_powerkey_tap_ms(unsigned holdMs)
{
    if (!g_button || (!g_button->bound() && !g_button->ensureBound())) {
        kprintf("XGPU PWR TAP hold=%u bound=0\\n", holdMs);
        return false;
    }
    const bool isOpen = g_button->isDriverOpen();
    const IOReturn down = g_button->emit(keyPower);
    IOSleep(holdMs);
    const IOReturn up = g_button->emit(0);
    kprintf("XGPU PWR TAP hold=%u bound=%u open=%u down=0x%x up=0x%x reps=%u rej=%u\\n",
        holdMs, g_button->bound() ? 1u : 0u, isOpen ? 1u : 0u, down, up,
        g_button->reportCount(), g_button->rejectedCount());
    return down == kIOReturnSuccess && up == kIOReturnSuccess;
}

'''
assert btn_text.count(tap_anchor) == 1
btn_text = btn_text.replace(tap_anchor, pwr_fns + tap_anchor, 1)
btn_path.write_text(btn_text, newline="\n")

# 5. A830Probe.cpp: automated 2-press + Home + 200ms + HW-DBV diagnostic worker at tick == 12u
probe_text = probe_path.read_text()

diag_anchor = 'extern "C" bool xuanyuan_desktop_fixture_swipe(void);\n'
assert probe_text.count(diag_anchor) == 1

pwr_code = '''extern "C" int xuanyuan_pmic_pon_read(unsigned *status);
extern "C" bool xuanyuan_home_button_tap(void);
extern "C" bool xuanyuan_powerkey_tap_ms(unsigned holdMs);
extern "C" bool xuanyuan_xbl_hw_test(int target, uint16_t *level, uint32_t *failStep, uint32_t *d0, uint32_t *d1);
extern "C" void native_legacy_power_snapshot(uint32_t out[8]);
extern "C" volatile uint32_t native_legacy_pm_stage, native_legacy_pm_calls;
extern "C" volatile uint32_t native_legacy_pm_callbacks, native_legacy_pm_ordinal;
extern "C" volatile int native_legacy_pm_status;
extern "C" volatile uint32_t native_legacy_swap_accepted_count;
extern "C" volatile uint64_t native_legacy_gop_virtual, native_legacy_gop_bytes;
extern "C" volatile uint32_t native_legacy_gop_width, native_legacy_gop_height;
extern "C" volatile uint32_t xuanyuan_bl_diag[8];
extern "C" volatile uint32_t xy_pwr_diag_active = 0;

static uint64_t xy_pwr_now_ms(void)
{
    uint64_t ns = 0;
    absolutetime_to_nanoseconds(mach_absolute_time(), &ns);
    return ns / 1000000ULL;
}

static uint32_t xy_pwr_fb_sample(unsigned *nonBlackOut)
{
    const uint64_t va = native_legacy_gop_virtual;
    const uint64_t bytes = native_legacy_gop_bytes;
    const uint32_t w = native_legacy_gop_width ? native_legacy_gop_width : 1440u;
    const uint32_t h = native_legacy_gop_height ? native_legacy_gop_height : 3200u;
    unsigned nb = 0;
    uint32_t hash = 2166136261u;
    if (va && bytes >= uint64_t(w) * uint64_t(h) * 4ULL) {
        const volatile uint32_t *src = (const volatile uint32_t *)(uintptr_t)va;
        for (unsigned gy = 0; gy < 8u; ++gy) {
            const uint32_t y = (uint32_t)(((uint64_t)h * (gy * 2u + 1u)) / 16u);
            for (unsigned gx = 0; gx < 8u; ++gx) {
                const uint32_t x = (uint32_t)(((uint64_t)w * (gx * 2u + 1u)) / 16u);
                const uint32_t v = src[(uint64_t)y * w + x] & 0x00FFFFFFu;
                if (v != 0u) ++nb;
                hash = (hash ^ v) * 16777619u;
            }
        }
    }
    *nonBlackOut = nb;
    return hash;
}

static void xy_pwr_log_snap(const char *tag, uint64_t t0Ms)
{
    uint32_t snap[8] = {};
    native_legacy_power_snapshot(snap);
    unsigned ponRaw = 0;
    const int ponRc = xuanyuan_pmic_pon_read(&ponRaw);
    if (ponRc != 0) ponRaw = 0xffu;
    uint16_t hwDbv = 0;
    uint32_t fstep = 0, fd0 = 0, fd1 = 0;
    const bool hwOk = xuanyuan_xbl_hw_test(-1, &hwDbv, &fstep, &fd0, &fd1);
    unsigned nb = 0;
    const uint32_t fbHash = xy_pwr_fb_sample(&nb);
    const unsigned relMs = (unsigned)(xy_pwr_now_ms() - t0Ms);
    kprintf("XGPU PWR SNAP %s t=%ums sw=%u blk=%u cpy=%u ret=%u fl=%x vsc=%u vw=%u pm=%u/%u/%u/%u/%d xbl=%u/%u/%u/%u hw=%u(%u,%u) pon=%02x fb=%u/%08x\\n",
        tag, relMs, snap[0], snap[1], snap[2], snap[3], snap[4], snap[5], snap[6],
        native_legacy_pm_stage, native_legacy_pm_calls, native_legacy_pm_callbacks,
        native_legacy_pm_ordinal, native_legacy_pm_status,
        xuanyuan_bl_diag[2], xuanyuan_bl_diag[3], xuanyuan_bl_diag[4], xuanyuan_bl_diag[5],
        hwOk ? hwDbv : 99999u, fstep, fd1, ponRaw & 0xffu, nb, fbHash);
}

static void xuanyuan_pwr_diag_worker(void *, wait_result_t)
{
    thread_set_thread_name(current_thread(), "xuanyuan-pwr-diag");
    for (unsigned i = 0; i < 40u; ++i) {
        if (xuanyuan_bl_diag[3] >= 1u && native_legacy_swap_accepted_count >= 500u)
            break;
        IOSleep(500);
    }
    __atomic_store_n(&xy_pwr_diag_active, 1u, __ATOMIC_RELEASE);
    const uint64_t t0Ms = xy_pwr_now_ms();
    kprintf("XGPU PWR DIAG START xbl_req=%u sw=%u\\n",
        xuanyuan_bl_diag[3], native_legacy_swap_accepted_count);

    xy_pwr_log_snap("BASE", t0Ms);
    IOSleep(2000);
    xy_pwr_log_snap("BASE2", t0Ms);

    (void)xuanyuan_powerkey_tap_ms(100);
    for (unsigned s = 1u; s <= 8u; ++s) {
        IOSleep(1000);
        char tag[16];
        snprintf(tag, sizeof(tag), "OFF_%us", s);
        xy_pwr_log_snap(tag, t0Ms);
    }

    (void)xuanyuan_powerkey_tap_ms(100);
    for (unsigned s = 1u; s <= 8u; ++s) {
        IOSleep(1000);
        char tag[16];
        snprintf(tag, sizeof(tag), "WAKE1_%us", s);
        xy_pwr_log_snap(tag, t0Ms);
    }

    (void)xuanyuan_home_button_tap();
    for (unsigned s = 1u; s <= 6u; ++s) {
        IOSleep(1000);
        char tag[16];
        snprintf(tag, sizeof(tag), "HOME_%us", s);
        xy_pwr_log_snap(tag, t0Ms);
    }

    (void)xuanyuan_powerkey_tap_ms(200);
    for (unsigned s = 1u; s <= 6u; ++s) {
        IOSleep(1000);
        char tag[16];
        snprintf(tag, sizeof(tag), "WAKE2_%us", s);
        xy_pwr_log_snap(tag, t0Ms);
    }

    uint16_t hwDbv = 0, obs = 0;
    uint32_t fstep = 0, fd0 = 0, fd1 = 0;
    const bool readOk = xuanyuan_xbl_hw_test(-1, &hwDbv, &fstep, &fd0, &fd1);
    if (readOk && hwDbv == 0u) {
        const bool wrOk = xuanyuan_xbl_hw_test(1183, &obs, &fstep, &fd0, &fd1);
        kprintf("XGPU PWR HWDBV-TEST ok=%u obs=%u st=%u d0=0x%x d1=0x%x\\n",
            wrOk ? 1u : 0u, obs, fstep, fd0, fd1);
        IOSleep(2000);
        xy_pwr_log_snap("AFTER_HWDBV", t0Ms);
    } else {
        kprintf("XGPU PWR HWDBV-SKIP read=%u dbv=%u st=%u d0=0x%x d1=0x%x\\n",
            readOk ? 1u : 0u, hwDbv, fstep, fd0, fd1);
    }

    __atomic_store_n(&xy_pwr_diag_active, 0u, __ATOMIC_RELEASE);
    kprintf("XGPU PWR DIAG DONE\\n");
    (void)thread_terminate(current_thread());
}

'''

probe_text = probe_text.replace(diag_anchor, diag_anchor + pwr_code, 1)

fix_call = '        xy_desktop_fixture_tick(tick, nz, x0, y0, x1, y1);\n'
assert probe_text.count(fix_call) == 1
pwr_hook = '''        if (tick == 12u) {
            static bool pwrDiagStarted = false;
            if (!pwrDiagStarted) {
                pwrDiagStarted = true;
                thread_t pwrThread = nullptr;
                if (kernel_thread_start_priority((thread_continue_t)xuanyuan_pwr_diag_worker,
                        nullptr, 46, &pwrThread) == KERN_SUCCESS)
                    thread_deallocate(pwrThread);
            }
        }
'''
probe_text = probe_text.replace(fix_call, fix_call + pwr_hook, 1)
probe_path.write_text(probe_text, newline="\n")

print("Patched all 5 files for pwr-diag1 cleanly")
PY

rm -f "$OBJ_BSD/DEVELOPMENT/systemcalls.o" "$OBJ_BSD/DEVELOPMENT/systemcalls.o.json" "$OBJ_BSD/DEVELOPMENT/systemcalls.d"
A830_THERMAL_LOOP=1 bash "$M/01-rebuild.sh"
echo "PWR-DIAG REBUILD COMPLETE"
