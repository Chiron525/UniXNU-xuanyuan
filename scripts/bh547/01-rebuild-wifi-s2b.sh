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
PMAP="${SYSCALLS%/bsd/dev/arm/systemcalls.c}/osfmk/arm/pmap/pmap.c"
TIMEOUT="${SYSCALLS%/bsd/dev/arm/systemcalls.c}/osfmk/kern/timeout.c"
IOCLIENT="${SYSCALLS%/bsd/dev/arm/systemcalls.c}/iokit/Kernel/IOUserClient.cpp"
ARMCPU="$ROOT/board-drivers/ArmCpu/ArmCpu.cpp"

ORIG_SYS_SHA="894f65aba715f4ef1d7039e69013889a44606e5c63951f6a4af2bcdd297736af"
ORIG_PROBE_SHA="f5f8fdfa5eec58f840d9f886291bb16592272100a29b00bce65219ae73212b7c"
ORIG_BTN_SHA="60b2d631b584e1c6fe206c954ad70fe87f8b08635acf2ea21b5aeffaa1705573"
ORIG_XBL_SHA="a3b8d4b9d1be251432033cfd2962c29fe567820b9a98fdad2b7287e89f0c36d5"
ORIG_DISP_SHA="40e51fa3b4f4f65cc60ea02c1aac5b021e641107e422c6606cbccc1a578d7df6"
ORIG_PMAP_SHA="9826c789d41f954c030a6409ee1f3f00c42c72ca93b2f62473fb9fe957db322a"
ORIG_TIMEOUT_SHA="76a83c767682c9ff753e47b7d3418496c23ed53ddf27ee697e25a9e99a03a918"
ORIG_ARMCPU_SHA="8f8bb41a0ef51c3d180d5cf463c65da5a66d0100d6878e2270feec5e5b861d53"

BACKUP_SYS="$M/systemcalls.c.orig"
BACKUP_PROBE="$M/A830Probe.cpp.orig"
BACKUP_BTN="$M/XuanyuanButtonHid.cpp.orig"
BACKUP_XBL="$M/XuanyuanBacklight27.cpp.orig"
BACKUP_DISP="$M/NativeLegacyDisplay.cpp.orig"
BACKUP_PMAP=""
BACKUP_TIMEOUT=""
BACKUP_IOCLIENT=""
BACKUP_ARMCPU=""

BL_VERIFY_TEST="${BL_VERIFY_TEST:-0}"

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
if [[ "${XY_PMAP_TEARDOWN:-0}" == 1 ]]; then
    check_sha "$PMAP" "$ORIG_PMAP_SHA" "pmap.c"
    BACKUP_PMAP="$(mktemp)"
    cp "$PMAP" "$BACKUP_PMAP"
fi
if [[ "${XY_TIMEOUT_TELEMETRY:-0}" == 1 ]]; then
    check_sha "$TIMEOUT" "$ORIG_TIMEOUT_SHA" "timeout.c"
    BACKUP_TIMEOUT="$(mktemp)"
    cp "$TIMEOUT" "$BACKUP_TIMEOUT"
fi
if [[ "${XY_SETTINGS_ICON_MAPS:-0}" == 1 ]]; then
    BACKUP_IOCLIENT="$(mktemp)"
    cp "$IOCLIENT" "$BACKUP_IOCLIENT"
fi
if [[ "${XY_IPI_CONFIG:-0}" == 1 ]]; then
    check_sha "$ARMCPU" "$ORIG_ARMCPU_SHA" "ArmCpu.cpp"
    BACKUP_ARMCPU="$(mktemp)"
    cp "$ARMCPU" "$BACKUP_ARMCPU"
fi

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
    if [[ -n "$BACKUP_PMAP" ]]; then
        cp "$BACKUP_PMAP" "$PMAP"
        check_sha "$PMAP" "$ORIG_PMAP_SHA" "restored pmap.c"
        rm -f "$BACKUP_PMAP"
        echo "Restored pmap=$ORIG_PMAP_SHA"
    fi
    if [[ -n "$BACKUP_TIMEOUT" ]]; then
        cp "$BACKUP_TIMEOUT" "$TIMEOUT"
        check_sha "$TIMEOUT" "$ORIG_TIMEOUT_SHA" "restored timeout.c"
        rm -f "$BACKUP_TIMEOUT"
    fi
    if [[ -n "$BACKUP_IOCLIENT" ]]; then
        cp "$BACKUP_IOCLIENT" "$IOCLIENT"
        cmp "$BACKUP_IOCLIENT" "$IOCLIENT"
        rm -f "$BACKUP_IOCLIENT"
    fi
    if [[ -n "$BACKUP_ARMCPU" ]]; then
        cp "$BACKUP_ARMCPU" "$ARMCPU"
        check_sha "$ARMCPU" "$ORIG_ARMCPU_SHA" "restored ArmCpu.cpp"
        rm -f "$BACKUP_ARMCPU"
    fi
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

XNU_SOURCE="${SYSCALLS%/bsd/dev/arm/systemcalls.c}"
KERN_EXIT="$XNU_SOURCE/bsd/kern/kern_exit.c"
KERN_SIG="$XNU_SOURCE/bsd/kern/kern_sig.c"
UI_BACKUP=$(mktemp -d /tmp/xuanyuan-ui-src.XXXXXXXX)
cp "$KERN_EXIT" "$KERN_SIG" "$UI_BACKUP/"
reset_ui_objects() {
    for name in kern_exit kern_sig; do
        rm -f "$OBJ_BSD/DEVELOPMENT/$name.o" "$OBJ_BSD/DEVELOPMENT/$name.o.json" "$OBJ_BSD/DEVELOPMENT/$name.d"
    done
}
restore_with_ui() {
    cp "$UI_BACKUP/kern_exit.c" "$KERN_EXIT"
    cp "$UI_BACKUP/kern_sig.c" "$KERN_SIG"
    cmp "$UI_BACKUP/kern_exit.c" "$KERN_EXIT"
    cmp "$UI_BACKUP/kern_sig.c" "$KERN_SIG"
    reset_ui_objects
    rm -f "$UI_BACKUP/kern_exit.c" "$UI_BACKUP/kern_sig.c"
    rmdir "$UI_BACKUP"
    restore_all
}
trap restore_with_ui EXIT
python3 -B "$M/patch-ui-lifecycle.py" "$KERN_EXIT" "$KERN_SIG" "$SYSCALLS"
reset_ui_objects

if [[ -n "$BACKUP_TIMEOUT" ]]; then
    python3 -B "$M/patch-ui-lifecycle.py" --timeout "$TIMEOUT" "$SYSCALLS"
fi

if [[ -n "$BACKUP_IOCLIENT" ]]; then
    python3 -B "$M/patch-settings-icon-maps.py" "$IOCLIENT"
fi

if [[ -n "$BACKUP_PMAP" ]]; then
    python3 - "$PMAP" <<'PY'
from pathlib import Path
import sys

path = Path(sys.argv[1])
source = path.read_text()
start = source.index("\nstatic void\npmap_tte_remove(")
end = source.index("\nvoid\npmap_tte_deallocate(", start)
old = """\t\tPMAP_UPDATE_TLBS(pmap, va_start, va_end, need_strong_sync, false);"""
new = """\t\t/* A single ASID invalidation bounds the time with preemption disabled on SM8750. */
\t\tif (pmap->type == PMAP_TYPE_USER && pmap->hw_asid != 0 &&
\t\t    va_end - va_start >= 32 * pt_attr_page_size(pt_attr)) {
\t\t\tflush_mmu_tlb_asid_async((uint64_t)pmap->hw_asid << TLBI_ASID_SHIFT, need_strong_sync);
\t\t\tarm64_sync_tlb(need_strong_sync);
\t\t} else {
\t\t\tPMAP_UPDATE_TLBS(pmap, va_start, va_end, need_strong_sync, false);
\t\t}"""
function = source[start:end]
if function.count(old) != 1:
    raise ValueError("Expected exactly one page-table removal invalidation")
source = source[:start] + function.replace(old, new) + source[end:]

start = source.index("\n__mockable void\npmap_remove_options(")
end = source.index("\nvoid\npmap_remove_some_phys(", start)
function = source[start:end]
old = """\t\tif (l > end) {
\t\t\tl = end;
\t\t}"""
new = """\t\t/* Limit each pass through the preemption-disabled user pmap lock. */
\t\tif (pmap->type == PMAP_TYPE_USER) {
\t\t\tconst vm_map_address_t batch = 64 * PAGE_RATIO * pt_attr_page_size(pt_attr);
\t\t\tif (l - va > batch) {
\t\t\t\tl = va + batch;
\t\t\t}
\t\t}
\t\tif (l > end) {
\t\t\tl = end;
\t\t}"""
if function.count(old) != 1:
    raise ValueError("Expected exactly one mapping removal loop")
path.write_text(source[:start] + function.replace(old, new) + source[end:])
print("Applied batched task page-table teardown")
PY
fi

python3 - "$SYSCALLS" "$PROBE" "$BTN" "$XBL" "$DISP" "$BL_VERIFY_TEST" <<'PY'
from pathlib import Path
import sys

sys_path, probe_path, btn_path, xbl_path, disp_path = map(Path, sys.argv[1:6])
verify_test = sys.argv[6] == "1"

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

# 2. XuanyuanBacklight27.cpp: PanelLockGuard + g_lastLitLevel + blank/unblank wake restoration
xbl_text = xbl_path.read_text()

old_const = 'constexpr uint32_t minNitsInt = 2;\nconstexpr uint32_t midNitsInt = 140;\nconstexpr uint32_t minNits = minNitsInt * nitsUnit;\nconstexpr uint32_t midNits = midNitsInt * nitsUnit;\nconstexpr uint32_t secondNits = 1800u * nitsUnit;\nconstexpr uint16_t secondLevel = 12285;\nconstexpr uint32_t maxSdrNits = minNits +\n    uint64_t(maxSdrLevel - minLit) * (secondNits - minNits) / (secondLevel - minLit);'
new_const = 'constexpr uint32_t minNitsInt = 2;\nconstexpr uint32_t minNits = minNitsInt * nitsUnit;\nconstexpr uint32_t secondNits = 1800u * nitsUnit;\nconstexpr uint16_t secondLevel = 12285;\nconstexpr uint32_t maxSdrNits = minNits +\n    uint64_t(maxSdrLevel - minLit) * (secondNits - minNits) / (secondLevel - minLit);\nconstexpr unsigned marketingSamples = 33;\nconstexpr uint32_t marketingNitsAt(unsigned i)\n{\n    constexpr uint64_t last = marketingSamples - 1;\n    const uint64_t ii = uint64_t(i) * uint64_t(i);\n    const uint64_t num = 12ull * ii * last + 88ull * ii * uint64_t(i);\n    const uint64_t den = 100ull * last * last * last;\n    return minNits + uint32_t((uint64_t(maxSdrNits - minNits) * num) / den);\n}\nconstexpr uint32_t midNits = marketingNitsAt((marketingSamples - 1u) / 2u);'
assert xbl_text.count(old_const) == 1
xbl_text = xbl_text.replace(old_const, new_const, 1)

old_cal = '    void publishCalibration() {\n        const int32_t table[] = {int32_t(minNits), int32_t(midNits), int32_t(maxSdrNits)};\n        if (OSData *marketing = OSData::withBytes(table, sizeof(table))) {\n            setProperty("backlight-marketing-table", marketing);\n            marketing->release();\n        }\n        if (OSData *lmax = OSData::withBytes(&table[2], sizeof(table[2]))) {\n            setProperty("LmaxProduct", lmax);\n            lmax->release();\n        }\n        const struct {\n            const char *key;\n            uint32_t val;\n        } products[] = {{"LminProduct", minNitsInt}, {"LmidProduct", midNitsInt}};'
new_cal = '    void publishCalibration() {\n        int32_t table[marketingSamples];\n        for (unsigned i = 0; i < marketingSamples; ++i)\n            table[i] = int32_t(marketingNitsAt(i));\n        if (OSData *marketing = OSData::withBytes(table, sizeof(table))) {\n            setProperty("backlight-marketing-table", marketing);\n            marketing->release();\n        }\n        if (OSData *lmax = OSData::withBytes(&table[marketingSamples - 1u], sizeof(table[0]))) {\n            setProperty("LmaxProduct", lmax);\n            lmax->release();\n        }\n        const struct {\n            const char *key;\n            uint32_t val;\n        } products[] = {{"LminProduct", minNits}, {"LmidProduct", midNits}};'
assert xbl_text.count(old_cal) == 1
xbl_text = xbl_text.replace(old_cal, new_cal, 1)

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
volatile uint32_t g_blankAction = 0;
volatile uint32_t g_lastLitLevel = maxSdrLevel / 2u;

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
    if (!vote.acquire())
        return fail(2, g_mmio.dispcc->read(0x9000), g_mmio.dispAhb->read(0xb0));
    const Aperture &dpu = *g_mmio.dpu;
    const Aperture &dsi = *g_mmio.dsi;
    const uint32_t dsiId = dsi.read(0);
    const uint32_t dsiCtrl = dsi.read(ctrl);
    const uint32_t dpuRev = dpu.read(0x1000);
    if (dsiId != 0x20090000u || (dsiCtrl & 7u) != 5u || (dpuRev >> 28) != 12u)
        return fail(3, dsiId, dsiCtrl);
    CommandWindow window(dsi, dpu);
    if (!window.begin()) {
        const uint32_t v0 = dpu.read(vig0 + sourceAddress);
        const uint32_t v1 = (dpu.read(flush) << 16) | (dsi.read(status) & 0xffffu);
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
    return true;
}

bool panelBrightness(int target, uint16_t *level)
{
    return panelBrightnessDiag(target, level, nullptr, nullptr, nullptr);
}"""

assert xbl_text.count(old_pb) == 1
xbl_text = xbl_text.replace(old_pb, new_pb, 1)

static_anchor = '    static inline bool gImpersonating = false;\n'
assert xbl_text.count(static_anchor) == 1
xbl_text = xbl_text.replace(
    static_anchor,
    static_anchor + '    static inline XuanyuanBacklight27 *g_activeBacklight = nullptr;\n',
    1,
)

old_upd = """    static void updateFired(OSObject *owner, IOTimerEventSource *) {
        auto *self = static_cast<XuanyuanBacklight27 *>(owner);
        if (!self)
            return;
        const uint64_t req = __atomic_exchange_n(&self->pending, 0ull, __ATOMIC_ACQ_REL);
        if (req & reqPresent) {
            self->target = uint16_t(req >> 16);
            self->failures = 0;
        }
        if (self->target == self->applied)
            return;
        uint16_t observed = self->applied;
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
        }
    }"""

new_upd = """    static void updateFired(OSObject *owner, IOTimerEventSource *) {
        auto *self = static_cast<XuanyuanBacklight27 *>(owner);
        if (!self)
            return;
        const uint64_t req = __atomic_exchange_n(&self->pending, 0ull, __ATOMIC_ACQ_REL);
        const uint32_t blankAct = __atomic_exchange_n(&g_blankAction, 0u, __ATOMIC_ACQ_REL);
        bool fromBlank = false;
        if (req & reqPresent) {
            self->target = uint16_t(req >> 16);
            self->failures = 0;
            if (self->target > 0u)
                __atomic_store_n(&g_lastLitLevel, self->target, __ATOMIC_RELEASE);
        }
        if (blankAct == 1u) {
            if (self->target > 0u)
                __atomic_store_n(&g_lastLitLevel, self->target, __ATOMIC_RELEASE);
            self->target = 0u;
            self->failures = 0;
            fromBlank = true;
        } else if (blankAct == 2u) {
            if (self->target == 0u) {
                const uint32_t saved = __atomic_load_n(&g_lastLitLevel, __ATOMIC_ACQUIRE);
                self->target = (saved >= minLit && saved <= maxSdrLevel) ? uint16_t(saved) : (maxSdrLevel / 2u);
                self->failures = 0;
            }
            fromBlank = true;
        }
        if (self->target == self->applied)
            return;
        const uint16_t prev = self->applied;
        uint16_t observed = prev;
        uint32_t fstep = 0, fd0 = 0, fd1 = 0;
        if (panelBrightnessDiag(self->target, &observed, &fstep, &fd0, &fd1)) {
            self->failures = 0;
            self->applied = observed;
            xuanyuan_bl_diag[2] = observed;
            xuanyuan_bl_diag[4] = xuanyuan_bl_diag[4] + 1u;
            if (fromBlank)
                self->publishLevel(observed);
            if (xuanyuan_bl_diag[4] <= 12u || observed == 0u || observed <= 32u || prev == 0u || fromBlank || (xuanyuan_bl_diag[4] % 10u) == 0u) {
                kprintf("XGPU XBL APPLY ok=1 dbv=%u prev=%u blank=%u count=%u\\n",
                    observed, prev, fromBlank ? 1u : 0u, xuanyuan_bl_diag[4]);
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
        }
    }"""

assert xbl_text.count(old_upd) == 1
xbl_text = xbl_text.replace(old_upd, new_upd, 1)

old_pub = """        applied = target = initial;
        xuanyuan_bl_diag[1] = initial;
        xuanyuan_bl_diag[2] = initial;

        gAppleClass = appleMeta;
        __atomic_store_n(&gImpersonating, true, __ATOMIC_RELEASE);
        xuanyuan_bl_diag[7] = 1u;

        setProperty("NativeSandboxGrantProcess", "backboardd");
        setProperty("Built-In", true);
        setProperty("backlight-control", true);
        publishCalibration();
        publishLevel(applied);
        registerService();
        published = true;
        xuanyuan_bl_diag[0] = 4u;"""

new_pub = """        applied = target = initial;
        if (initial > 0u)
            __atomic_store_n(&g_lastLitLevel, initial, __ATOMIC_RELEASE);
        xuanyuan_bl_diag[1] = initial;
        xuanyuan_bl_diag[2] = initial;

        gAppleClass = appleMeta;
        __atomic_store_n(&gImpersonating, true, __ATOMIC_RELEASE);
        xuanyuan_bl_diag[7] = 1u;

        setProperty("NativeSandboxGrantProcess", "backboardd");
        setProperty("Built-In", true);
        setProperty("backlight-control", true);
        publishCalibration();
        publishLevel(applied);
        registerService();
        published = true;
        __atomic_store_n(&g_activeBacklight, this, __ATOMIC_RELEASE);
        xuanyuan_bl_diag[0] = 4u;"""

assert xbl_text.count(old_pub) == 1
xbl_text = xbl_text.replace(old_pub, new_pub, 1)

old_setp = """        xuanyuan_bl_diag[3] = xuanyuan_bl_diag[3] + 1u;
        if (xuanyuan_bl_diag[3] <= 8u) {
            kprintf("XGPU XBL REQ n=%u goal=%u nits=%u\\n",
                xuanyuan_bl_diag[3], goal, xuanyuan_bl_diag[6]);
        }
        __atomic_store_n(&pending, reqPresent | (uint64_t(goal) << 16), __ATOMIC_RELEASE);"""

xbl_text = xbl_text.replace(
    '        if (OSNumber *nits = OSDynamicCast(OSNumber, dictionary->getObject("brightness-nits"))) {',
    '        int32_t reqFixed = -1;\n        if (OSNumber *nits = OSDynamicCast(OSNumber, dictionary->getObject("brightness-nits"))) {',
    1,
)
xbl_text = xbl_text.replace(
    '            const int32_t fixed = int32_t(nits->unsigned32BitValue());',
    '            const int32_t fixed = int32_t(nits->unsigned32BitValue());\n            reqFixed = fixed;',
    1,
)
new_setp = """        if (goal > 0u)
            __atomic_store_n(&g_lastLitLevel, goal, __ATOMIC_RELEASE);
        xuanyuan_bl_diag[3] = xuanyuan_bl_diag[3] + 1u;
        if (xuanyuan_bl_diag[3] <= 12u || goal == 0u || goal <= 32u || applied == 0u || (xuanyuan_bl_diag[3] % 10u) == 0u) {
            const uint32_t fx = reqFixed > 0 ? uint32_t(reqFixed) : 0u;
            kprintf("XGPU XBL REQ n=%u goal=%u app=%u nits=%u.%02u\\n",
                xuanyuan_bl_diag[3], goal, applied, fx >> 16, ((fx & 0xffffu) * 100u) >> 16);
        }
        __atomic_store_n(&pending, reqPresent | (uint64_t(goal) << 16), __ATOMIC_RELEASE);"""

assert xbl_text.count(old_setp) == 1
xbl_text = xbl_text.replace(old_setp, new_setp, 1)

old_free = """    void free() override {
        if (timer) {"""

new_free = """    void scheduleFromBlank() {
        if (published && timer)
            timer->setTimeoutMS(16);
    }

    static void triggerBlank(bool blank) {
        __atomic_store_n(&g_blankAction, blank ? 1u : 2u, __ATOMIC_RELEASE);
        if (auto *bl = __atomic_load_n(&g_activeBacklight, __ATOMIC_ACQUIRE))
            bl->scheduleFromBlank();
    }

    void free() override {
        auto *expected = this;
        (void)__atomic_compare_exchange_n(&g_activeBacklight, &expected, nullptr, false, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE);
        if (timer) {"""

assert xbl_text.count(old_free) == 1
xbl_text = xbl_text.replace(old_free, new_free, 1)

xbl_text += """
extern "C" void xuanyuan_backlight27_display_blank(bool blank)
{
    XuanyuanBacklight27::triggerBlank(blank);
}

extern "C" bool xuanyuan_xbl_hw_test(int target, uint16_t *level, uint32_t *failStep, uint32_t *d0, uint32_t *d1)
{
    return panelBrightnessDiag(target, level, failStep, d0, d1);
}
"""
xbl_path.write_text(xbl_text, newline="\n")

# 3. NativeLegacyDisplay.cpp: blank/unblank transition notification + power snapshot
disp_text = disp_path.read_text()

disp_stat_anchor = 'static volatile uint32_t xyStateCalls;\n'
assert disp_text.count(disp_stat_anchor) == 1
disp_helpers = '''extern "C" void xuanyuan_backlight27_display_blank(bool blank) __attribute__((weak_import));
static volatile uint32_t xyVscDeliveries, xyVscWantMask;
static bool xyDisplayBlanked = false;
static uint32_t xyNonBlankAfterBlank = 0;

static void xyNoteDisplayBlank(bool blank)
{
    if (blank) {
        xyNonBlankAfterBlank = 0;
        if (!xyDisplayBlanked) {
            xyDisplayBlanked = true;
            if (xuanyuan_backlight27_display_blank)
                xuanyuan_backlight27_display_blank(true);
        }
        return;
    }
    if (xyDisplayBlanked && ++xyNonBlankAfterBlank >= 2u) {
        xyDisplayBlanked = false;
        if (xuanyuan_backlight27_display_blank)
            xuanyuan_backlight27_display_blank(false);
    }
}
'''
disp_text = disp_text.replace(disp_stat_anchor, disp_stat_anchor + disp_helpers, 1)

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

blank_anchor = '            stat(8);note(8,-1,request);\n'
assert disp_text.count(blank_anchor) == 1
disp_text = disp_text.replace(
    blank_anchor,
    blank_anchor + '            xyNoteDisplayBlank(true);\n',
    1,
)

direct_anchor = '                stat(9);note(4,slot,request);noteFlipDelay(request);\n'
assert disp_text.count(direct_anchor) == 1
disp_text = disp_text.replace(
    direct_anchor,
    direct_anchor + '                xyNoteDisplayBlank(false);\n',
    1,
)

half_anchor = '''            shadowValid=false;OSSafeReleaseNULL(source);transferred=true;countFormat(9);
            native_legacy_transfer_observed(kIOReturnSuccess,request,length);
            finishTransfer(request);'''
assert disp_text.count(half_anchor) == 1
disp_text = disp_text.replace(
    half_anchor,
    '''            shadowValid=false;OSSafeReleaseNULL(source);transferred=true;countFormat(9);
            xyNoteDisplayBlank(false);
            native_legacy_transfer_observed(kIOReturnSuccess,request,length);
            finishTransfer(request);''',
    1,
)

bgrx_anchor = '''        OSSafeReleaseNULL(source);transferred=true;countFormat(8);
        native_legacy_transfer_observed(kIOReturnSuccess,request,length);
        finishTransfer(request);'''
assert disp_text.count(bgrx_anchor) == 1
disp_text = disp_text.replace(
    bgrx_anchor,
    '''        OSSafeReleaseNULL(source);transferred=true;countFormat(8);
        xyNoteDisplayBlank(false);
        native_legacy_transfer_observed(kIOReturnSuccess,request,length);
        finishTransfer(request);''',
    1,
)

gpu_swap_anchor = '''        if(gpuRetired) {
            // The swap retired when the client took it; its copy ending only releases the next frame. A failed copy loses this frame
            // (the next one takes the CPU copy).
            gpuRetired=false;
            if(status==0)native_legacy_transfer_observed(kIOReturnSuccess,request,gpuLength);
            else {native_legacy_early_failures=native_legacy_early_failures+1;native_legacy_gpu_fallback_observed(status);gpuBypass=true;}
            transferred=false;kickSwapQueue();return;
        }
        if(status==0) {
            native_legacy_transfer_observed(kIOReturnSuccess,request,gpuLength);
            finishTransfer(request,true);return;
        }'''
gpu_swap_new = '''        if(gpuRetired) {
            // The swap retired when the client took it; its copy ending only releases the next frame. A failed copy loses this frame
            // (the next one takes the CPU copy).
            gpuRetired=false;
            if(status==0){native_legacy_transfer_observed(kIOReturnSuccess,request,gpuLength);xyNoteDisplayBlank(false);}
            else {native_legacy_early_failures=native_legacy_early_failures+1;native_legacy_gpu_fallback_observed(status);gpuBypass=true;}
            transferred=false;kickSwapQueue();return;
        }
        if(status==0) {
            xyNoteDisplayBlank(false);
            native_legacy_transfer_observed(kIOReturnSuccess,request,gpuLength);
            finishTransfer(request,true);return;
        }'''
assert disp_text.count(gpu_swap_anchor) == 1
disp_text = disp_text.replace(gpu_swap_anchor, gpu_swap_new, 1)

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

# 4 & 5. Optional 3-cycle automated verification test (PWR_VERIFY_TEST=1)
if verify_test:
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

    probe_text = probe_path.read_text()
    inc_anchor = '#include "XuanyuanGpuInputs.h"\n'
    assert probe_text.count(inc_anchor) == 1
    probe_text = probe_text.replace(inc_anchor, inc_anchor + '#include "DesktopSwipeReport.h"\n', 1)

    diag_anchor = 'extern "C" bool xuanyuan_desktop_fixture_swipe(void);\n'
    assert probe_text.count(diag_anchor) == 1

    fix_code = r'''extern "C" bool xuanyuan_touch_hid_ready(void);
extern "C" bool xuanyuan_touch_hid_submit(const touch_v1_frame *frame);
extern "C" bool xuanyuan_powerkey_tap_ms(unsigned holdMs);
extern "C" bool xuanyuan_xbl_hw_test(int target, uint16_t *level, uint32_t *failStep, uint32_t *d0, uint32_t *d1);
extern "C" void native_legacy_power_snapshot(uint32_t out[8]);
extern "C" volatile uint32_t native_legacy_swap_accepted_count;
extern "C" volatile uint32_t xuanyuan_bl_diag[8];

static uint64_t xy_bl_now_ms(void)
{
    uint64_t ns = 0;
    absolutetime_to_nanoseconds(mach_absolute_time(), &ns);
    return ns / 1000000ULL;
}

static bool xy_bl_drag(unsigned x0, unsigned y0, unsigned x1, unsigned y1, unsigned steps, unsigned stepMs)
{
    if (!xuanyuan_touch_hid_ready())
        return false;
    touch_v1_frame f = {};
    constexpr unsigned finger = 7u;
    f.objects = 1u;
    f.contacts = 1u;
    f.active_mask = 1u << finger;
    f.contact[finger].active = 1u;
    f.contact[finger].classification = 1u;
    unsigned sent = 0u;
    for (unsigned s = 0u; s <= steps; ++s) {
        f.contact[finger].x = x0 + (uint32_t)(((int64_t)x1 - (int64_t)x0) * (int64_t)s / (int64_t)steps);
        f.contact[finger].y = y0 + (uint32_t)(((int64_t)y1 - (int64_t)y0) * (int64_t)s / (int64_t)steps);
        if (!xuanyuan_touch_hid_submit(&f))
            break;
        ++sent;
        IOSleep(stepMs);
    }
    touch_v1_frame empty = {};
    const bool rel = sent && xuanyuan_touch_hid_submit(&empty);
    return sent == steps + 1u && rel;
}

static bool xy_bl_tap(unsigned x, unsigned y)
{
    if (!xuanyuan_touch_hid_ready())
        return false;
    touch_v1_frame f = {};
    constexpr unsigned finger = 7u;
    f.objects = 1u;
    f.contacts = 1u;
    f.active_mask = 1u << finger;
    f.contact[finger].active = 1u;
    f.contact[finger].classification = 1u;
    f.contact[finger].x = x;
    f.contact[finger].y = y;
    touch_v1_frame empty = {};
    const bool down = xuanyuan_touch_hid_submit(&f);
    IOSleep(60);
    const bool up = down && xuanyuan_touch_hid_submit(&empty);
    return down && up;
}

static uint16_t xy_bl_log_snap(const char *tag, uint64_t t0Ms)
{
    uint32_t snap[8] = {};
    native_legacy_power_snapshot(snap);
    uint16_t hwDbv = 0;
    uint32_t fstep = 0, fd0 = 0, fd1 = 0;
    const bool hwOk = xuanyuan_xbl_hw_test(-1, &hwDbv, &fstep, &fd0, &fd1);
    const unsigned relMs = (unsigned)(xy_bl_now_ms() - t0Ms);
    kprintf("XGPU BL MIN SNAP %s t=%ums sw=%u blk=%u xbl=%u/%u/%u/%u hw=%u(%u)\n",
        tag, relMs, snap[0], snap[1],
        xuanyuan_bl_diag[2], xuanyuan_bl_diag[3], xuanyuan_bl_diag[4], xuanyuan_bl_diag[5],
        hwOk ? hwDbv : 99999u, fstep);
    return hwOk ? hwDbv : 9999u;
}

static void xuanyuan_bl_min_worker(void *, wait_result_t)
{
    thread_set_thread_name(current_thread(), "xuanyuan-bl-min");
    for (unsigned i = 0; i < 40u; ++i) {
        if (xuanyuan_bl_diag[3] >= 1u && native_legacy_swap_accepted_count >= 500u && xuanyuan_touch_hid_ready())
            break;
        IOSleep(500);
    }
    const uint64_t t0Ms = xy_bl_now_ms();
    kprintf("XGPU BL MIN VERIFY START xbl_req=%u sw=%u\n",
        xuanyuan_bl_diag[3], native_legacy_swap_accepted_count);

    (void)xy_bl_log_snap("BASE", t0Ms);

    const bool openOk = xy_bl_drag(1300u, 30u, 1300u, 900u, 16u, 12u);
    IOSleep(2000);
    const int shot1 = xy_shot_write(1);
    kprintf("XGPU BL MIN CC_OPEN ok=%u shot1=%d\n", openOk ? 1u : 0u, shot1);
    uint16_t curDbv = xy_bl_log_snap("CC_OPEN", t0Ms);

    unsigned matchedX = 1164u;
    (void)xy_bl_drag(1164u, 420u, 1164u, 980u, 24u, 14u);
    IOSleep(1500);
    curDbv = xy_bl_log_snap("CC_MIN1", t0Ms);

    if (curDbv > 20u) {
        const struct { const char *name; unsigned x, y0, y1; } cands[] = {
            {"CC_FB1", 1220u, 480u, 1050u},
            {"CC_FB2", 1100u, 480u, 1050u},
            {"CC_FB3", 1164u, 600u, 1200u},
        };
        for (const auto &c : cands) {
            (void)xy_bl_drag(c.x, c.y0, c.x, c.y1, 24u, 14u);
            IOSleep(1200);
            const uint16_t prev = curDbv;
            curDbv = xy_bl_log_snap(c.name, t0Ms);
            if (curDbv <= 20u || curDbv < prev)
                matchedX = c.x;
            if (curDbv <= 20u)
                break;
        }
    }

    (void)xy_bl_drag(matchedX, 920u, matchedX, 360u, 20u, 14u);
    IOSleep(1500);
    (void)xy_bl_log_snap("CC_UP", t0Ms);

    (void)xy_bl_drag(matchedX, 420u, matchedX, 980u, 24u, 14u);
    IOSleep(1500);
    (void)xy_bl_log_snap("CC_MIN2", t0Ms);
    const int shot2 = xy_shot_write(2);
    kprintf("XGPU BL MIN CC_MIN2 shot2=%d matchedX=%u\n", shot2, matchedX);

    (void)xy_bl_tap(200u, 2800u);
    IOSleep(1000);

    (void)xuanyuan_powerkey_tap_ms(100);
    IOSleep(4000);
    (void)xy_bl_log_snap("PWR_OFF", t0Ms);

    (void)xuanyuan_powerkey_tap_ms(100);
    IOSleep(4000);
    (void)xy_bl_log_snap("PWR_WAKE", t0Ms);

    kprintf("XGPU BL MIN VERIFY DONE\n");
    (void)thread_terminate(current_thread());
}

'''
    probe_text = probe_text.replace(diag_anchor, diag_anchor + fix_code, 1)

    fix_call = '        xy_desktop_fixture_tick(tick, nz, x0, y0, x1, y1);\n'
    assert probe_text.count(fix_call) == 1
    pwr_hook = '''        if (tick == 12u) {
            static bool blMinStarted = false;
            if (!blMinStarted) {
                blMinStarted = true;
                thread_t blThread = nullptr;
                if (kernel_thread_start_priority((thread_continue_t)xuanyuan_bl_min_worker,
                        nullptr, 46, &blThread) == KERN_SUCCESS)
                    thread_deallocate(blThread);
            }
        }
'''
    probe_text = probe_text.replace(fix_call, fix_call + pwr_hook, 1)
    probe_path.write_text(probe_text, newline="\n")

print(f"Patched bl-min cleanly (verify_test={verify_test})")
# 6. Inject boot-arg-gated (xwf=1/2/3) Stage 1 + Stage 2A Wi-Fi MHI probe into A830Probe.cpp
phy_seq_rows = Path("/mnt/f/UniXNU/work-bh547/peach-fw/xuanyuan_phy_seq.inc").read_text()
assert len(phy_seq_rows.strip().splitlines()) == 128

probe_text = probe_path.read_text()
inc_anchor = '#include "XuanyuanGpuInputs.h"\n'
assert probe_text.count(inc_anchor) == 1
if '#include "Sm8750Rpmh.h"' not in probe_text:
    probe_text = probe_text.replace(inc_anchor, inc_anchor + '#include "Sm8750Rpmh.h"\n#include "Sm8750AossQmp.h"\n', 1)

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
extern "C" int native_ufs_wifi_dma_prepare(uint32_t command) __attribute__((weak_import));
extern "C" void native_ufs_wifi_dma_observe(void) __attribute__((weak_import));
extern "C" int native_ufs_wifi_dma_failed(void) __attribute__((weak_import));

#include "/root/work/xuanyuan-24A446/tmp/bh547-ath12k/Ath12kWifi/include/nw_control.h"
struct nw_lx_platform {
    uint64_t (*now_ms)(void);
    void (*sleep_ms)(unsigned int ms);
    void (*poll)(void);
    void (*log)(int level, const char *line);
    void (*halt)(void);
    void *(*alloc)(size_t n);
    void (*free)(void *p);
    void *(*dma_alloc)(size_t n, uint64_t *bus);
    void (*dma_free)(size_t n, void *p, uint64_t bus);
    uint64_t (*dma_map)(void *p, size_t n, int dir);
    void (*dma_sync)(uint64_t bus, size_t n, int dir);
    int (*fw_get)(const char *name, const uint8_t **data, size_t *size);
    uint64_t (*now_ns)(void);
    uint64_t (*boottime_ns)(void);
    void (*busy_delay_us)(unsigned int us);
    void (*preempt_disable)(void);
    void (*preempt_enable)(void);
};
struct nw_board {
    void *bar;
    size_t bar_len;
    uint16_t device_id, msi_cap;
    int irq_base;
    int (*cfg_read)(int off, int size, uint32_t *v);
    int (*cfg_write)(int off, int size, uint32_t v);
    int (*msi_target)(uint32_t *lo, uint32_t *hi, uint32_t *data);
    void *(*map_phys)(uint64_t pa, size_t n);
    unsigned diagnostics;
};
struct nw_wifi_stats { uint32_t stage, scans, frames, beacons, bss_seen; int last_err; };
struct nw_bss_info {
    uint8_t bssid[6]; uint8_t ssid_len; uint8_t ssid[32];
    uint32_t freq_mhz; int8_t signal_dbm; uint16_t caps, beacon_int; uint32_t age_ms;
    uint16_t ie_len; uint8_t ie[384];
};
typedef int (*nw_packet_reader)(void *context, size_t offset, void *destination, size_t length);
extern "C" {
struct nw_control_transport {
    void *context;
    int (*send)(void *context, uint64_t session, const void *bytes, size_t length);
    void (*wake)(void *context);
};
void nw_wifi_set_platform(const struct nw_lx_platform *p);
int nw_wifi_control_transport_set(const struct nw_control_transport *transport);
int nw_wifi_control_attach(uint64_t *session);
int nw_wifi_control_receive(uint64_t session, size_t length, int (*reader)(void *, void *, size_t), void *context);
int nwk_nw_control_put(struct nw_control_builder *, unsigned, const void *, size_t);
int nw_wifi_start(const struct nw_lx_platform *p, const struct nw_board *b);
int nw_wifi_step(void);
size_t nw_wifi_diag_read(unsigned packet, size_t offset, uint8_t *out, size_t capacity);
void nw_wifi_irq_mode(int delivered);
int nw_wifi_scan(const uint8_t *ssid, size_t len);
int nw_wifi_bss_count(void);
int nw_wifi_bss_get(int i, struct nw_bss_info *out);
int xuanyuan_wifi_publish_net(void) __attribute__((weak_import));
extern struct nw_wifi_stats nw_wifi_stats;
extern volatile uint64_t nw_wifi_where[4];
}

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
    void *va() const { return map_ ? reinterpret_cast<void *>(map_->getVirtualAddress()) : nullptr; }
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


static constexpr unsigned kWifiArenaBlocks = 16384u;
struct WifiArena {
    struct Block { uint32_t off, size; bool used; };
    uint8_t *va = nullptr;
    uint64_t iova = 0;
    size_t bytes = 0;
    Block *blocks = nullptr;
    unsigned count = 0;
    size_t used = 0, peak = 0;
    unsigned failures = 0;
};
static WifiArena gWifiArena;
static WifiMmio *gWifiDrv2 = nullptr;
static WifiMmio *gWifiTlmm = nullptr;
static WifiMmio *gWifiDbi = nullptr;
static WifiMmio *gWifiParf = nullptr;
static WifiMmio *gWifiMhi = nullptr;
struct WifiOlRail { const char *name; uint32_t addr, minMv, maxMv, votedMv; };
static WifiOlRail gWifiOlRails[4] = {
    {"smpf5", 0u,  952u, 1000u,  952u},
    {"smpd4", 0u,  952u, 1036u,  952u},
    {"smpg3", 0u, 1900u, 2000u, 1900u},
    {"smpi7", 0u, 1340u, 1340u, 1340u},
};
static WifiMmio *gWifiConf = nullptr;
static uint32_t gWifiPcieCap = 0, gWifiMsiCap = 0;
static uint32_t gWifiMsiSinkIova = 0;
struct WifiRasDes {
    uint32_t at = 0;
    uint32_t on = 0;
    uint32_t start[11] = {};
};
static const uint16_t kWifiRasCodes[11] = {
    0x0701u, 0x0700u, 0x0707u, 0x0706u,
    0x070cu, 0x070bu, 0x0712u, 0x0711u,
    0x0303u, 0x0304u, 0x0305u,
};
static WifiRasDes *gWifiRasRc = nullptr, *gWifiRasEp = nullptr;

static uint32_t wifiRasFind(WifiMmio *mmio) {
    if (!mmio || !mmio->ok()) return 0u;
    if ((mmio->rd(0u) & 0xffffu) != 0x17cbu) return 0u;
    uint32_t at = 0x100u;
    for (unsigned guard = 0u; at >= 0x100u && at + 0x10u <= 0x1000u && !(at & 3u) && guard < 48u; ++guard) {
        const uint32_t h = mmio->rd(at);
        if (h == 0u || h == 0xffffffffu) return 0u;
        if ((h & 0xffffu) == 0x000bu) {
            const uint32_t v = mmio->rd(at + 4u);
            if ((v & 0xffffu) == 2u && ((v >> 16) & 0xfu) == 4u) return at;
        }
        at = (h >> 20) & 0xffcu;
    }
    return 0u;
}

static void wifiRasArm(WifiMmio *mmio, WifiRasDes &r) {
    r = {};
    r.at = wifiRasFind(mmio);
    if (!r.at) return;
    for (unsigned i = 0u; i < 11u; ++i) {
        const uint32_t sel = uint32_t(kWifiRasCodes[i]) << 16;
        mmio->wr(r.at + 0x08u, sel | (3u << 2));
        if (mmio->rd(r.at + 0x08u) & (1u << 7)) r.on |= (1u << i);
        r.start[i] = mmio->rd(r.at + 0x0cu);
    }
}

static void wifiRasLog(const char *tag, WifiMmio *mmio, const WifiRasDes *r) {
    if (!mmio || !mmio->ok() || !r || !r->at) return;
    uint32_t d[11] = {};
    for (unsigned i = 0u; i < 11u; ++i) {
        if (!((r->on >> i) & 1u)) continue;
        const uint32_t sel = uint32_t(kWifiRasCodes[i]) << 16;
        mmio->wr(r->at + 0x08u, sel);
        d[i] = mmio->rd(r->at + 0x0cu) - r->start[i];
    }
    kprintf("XGPU XWIFI %s on=%x tx=%u/%u/%u/%u rx=%u/%u/%u/%u err=%u/%u/%u\n",
        tag, r->on, d[0], d[1], d[2], d[3], d[4], d[5], d[6], d[7], d[8], d[9], d[10]);
}
static constexpr unsigned kMaxWifiProbeChannels = 512u;
static uint32_t gWifiProbeChannels[kMaxWifiProbeChannels];
static volatile int gWifiProbeChannelCount = -1;
static volatile int gWifiScanResult = -1;
static volatile uint32_t gWifiAthLogs = 0;
static uint64_t gWifiStartMs = 0;
static volatile uint64_t gWifiCtrlGen = 0;

static void wifiLogDiagChunk(unsigned &packet, size_t &offset) {
    uint8_t bytes[48];
    size_t count = nw_wifi_diag_read(packet, offset, bytes, sizeof(bytes));
    if (!count && offset) {
        ++packet;
        offset = 0;
        count = nw_wifi_diag_read(packet, offset, bytes, sizeof(bytes));
    }
    if (!count) return;
    static constexpr char hex[] = "0123456789abcdef";
    char line[2u * sizeof(bytes) + 1u];
    for (size_t i = 0; i < count; ++i) {
        line[2u * i] = hex[bytes[i] >> 4];
        line[2u * i + 1u] = hex[bytes[i] & 0x0fu];
    }
    line[2u * count] = '\0';
    kprintf("XGPU XWIFI FW_DIAG packet=%u offset=%zu bytes=%s\n", packet, offset, line);
    offset += count;
}

static int wifiReadProbeChannels(const struct nw_control_view &view) {
    size_t length = 0;
    const auto *bytes = static_cast<const uint8_t *>(
        nw_control_get(&view, NW_CONTROL_ATTR_CHANNELS, &length));
    constexpr size_t kChannelRecordBytes = 4u * sizeof(uint32_t);
    // The wire format carries cfg80211 flags, including DISABLED and NO_20MHZ.
    constexpr uint32_t kExcludedFlags = (1u << 0) | (1u << 11);
    if (!bytes || length % kChannelRecordBytes != 0u ||
        length / kChannelRecordBytes > kMaxWifiProbeChannels) return 0;

    unsigned count = 0;
    // Scan 5 GHz first, then 2.4 GHz, retaining the driver's order within each group.
    for (unsigned group = 0; group < 2u; ++group) {
        for (size_t offset = 0; offset < length; offset += kChannelRecordBytes) {
            uint32_t frequency, flags;
            memcpy(&frequency, bytes + offset, sizeof(frequency));
            memcpy(&flags, bytes + offset + sizeof(frequency), sizeof(flags));
            if (frequency == 0u || (flags & kExcludedFlags)) continue;
            if ((frequency >= 5000u) != (group == 0u)) continue;
            gWifiProbeChannels[count++] = frequency;
        }
    }
    return int(count);
}

static int wifiCtrlReader(void *ctx, void *dst, size_t len) {
    memcpy(dst, ctx, len);
    return 0;
}

static uint32_t wifiNextCtrlSequence() {
    static uint32_t sequence;
    uint32_t next = __atomic_add_fetch(&sequence, 1u, __ATOMIC_RELAXED);
    if (!next)
        next = __atomic_add_fetch(&sequence, 1u, __ATOMIC_RELAXED);
    return next;
}

static void wifiForwardScanRequest(const struct nw_control_view &event) {
    size_t ssidLength = 0;
    const void *ssid = nw_control_get(&event, NW_CONTROL_ATTR_SSID, &ssidLength);
    size_t frequencyBytes = 0;
    const void *frequencies = nw_control_get(&event, NW_CONTROL_ATTR_SCAN_FREQUENCIES,
                                             &frequencyBytes);
    // Peach enables the scan RX rings and listens for beacons when no
    // SSID attribute is present. Keep directed requests as active scans.
    uint8_t scanSsid[33] = {};
    if (ssidLength >= sizeof(scanSsid) || frequencyBytes % sizeof(uint32_t)) {
        kprintf("XGPU XWIFI IF_SCAN_SUBMIT rc=%d ssid-bytes=%zu channel-bytes=%zu\n",
            int(NW_CONTROL_INVALID), ssidLength, frequencyBytes);
        return;
    }
    scanSsid[0] = static_cast<uint8_t>(ssidLength);
    if (ssidLength)
        memcpy(scanSsid + 1, ssid, ssidLength);

    uint8_t message[512];
    struct nw_control_builder builder = {};
    const auto &header = event.header;
    int rc = nw_control_begin(&builder, message, sizeof(message), NW_CONTROL_REQUEST,
        NW_CONTROL_SCAN, wifiNextCtrlSequence(), header.session, header.generation, NW_CONTROL_OK);
    if (!rc && ssidLength)
        rc = nwk_nw_control_put(&builder, NW_CONTROL_ATTR_SCAN_SSIDS, scanSsid, sizeof(scanSsid));
    if (!rc && frequencyBytes)
        rc = nwk_nw_control_put(&builder, NW_CONTROL_ATTR_SCAN_FREQUENCIES, frequencies, frequencyBytes);
    if (!rc)
        rc = nw_wifi_control_receive(header.session, builder.length, wifiCtrlReader, message);
    kprintf("XGPU XWIFI IF_SCAN_SUBMIT rc=%d channels=%zu directed=%u\n",
        rc, frequencyBytes / sizeof(uint32_t), unsigned(ssidLength != 0));
}

static int wifiCtrlSend(void *, uint64_t, const void *bytes, size_t length) {
    struct nw_control_view view = {};
    if (nw_control_decode(bytes, length, &view) != 0) return 0;
    const struct nw_control_header &hdr = view.header;
    if (hdr.kind == NW_CONTROL_REPLY && hdr.operation == NW_CONTROL_INFO) {
        kprintf("XGPU XWIFI CTRL_INFO status=%d gen=%llu\n", hdr.status, (unsigned long long)hdr.generation);
        if (hdr.status == NW_CONTROL_OK && hdr.generation != 0ull)
            __atomic_store_n(&gWifiCtrlGen, hdr.generation, __ATOMIC_RELEASE);
    } else if (hdr.kind == NW_CONTROL_REPLY && hdr.operation == NW_CONTROL_GET_CHANNELS) {
        const int count = hdr.status == NW_CONTROL_OK ? wifiReadProbeChannels(view) : 0;
        kprintf("XGPU XWIFI CTRL_CHANNELS status=%d allowed=%d\n", hdr.status, count);
        __atomic_store_n(&gWifiProbeChannelCount, count, __ATOMIC_RELEASE);
    } else if (hdr.kind == NW_CONTROL_REPLY && hdr.operation == NW_CONTROL_SCAN) {
        kprintf("XGPU XWIFI CTRL_SCAN_REP status=%d gen=%llu\n", hdr.status, (unsigned long long)hdr.generation);
        if (hdr.status != NW_CONTROL_OK)
            __atomic_store_n(&gWifiScanResult, hdr.status, __ATOMIC_RELEASE);
    } else if (hdr.kind == NW_CONTROL_EVENT && hdr.operation == NW_CONTROL_SCAN_REQUEST) {
        // Queue the command back to cfg80211 while the event's attributes are valid.
        wifiForwardScanRequest(view);
    } else if (hdr.kind == NW_CONTROL_EVENT && hdr.operation == NW_CONTROL_SCAN_DONE) {
        __atomic_store_n(&gWifiScanResult, hdr.status, __ATOMIC_RELEASE);
        kprintf("XGPU XWIFI CTRL_SCAN_DONE status=%d\n", hdr.status);
    }
    return 0;
}

static void wifiCtrlWake(void *) {}

static int wifiSendCtrlReq(uint16_t op, uint64_t session, uint64_t gen,
                           uint32_t frequency = 0u) {
    uint8_t msg[NW_CONTROL_HEADER_SIZE + 8u];
    struct nw_control_builder builder = {};
    int rc = nw_control_begin(&builder, msg, sizeof(msg), NW_CONTROL_REQUEST,
                              op, wifiNextCtrlSequence(), session, gen, NW_CONTROL_OK);
    // One channel per passive request keeps the firmware from choosing a dual-radio scan.
    if (rc == 0 && op == NW_CONTROL_SCAN)
        rc = nw_control_put_u32(&builder, NW_CONTROL_ATTR_SCAN_FREQUENCIES, frequency);
    if (rc != 0) return rc;
    return nw_wifi_control_receive(session, builder.length, wifiCtrlReader, msg);
}

static unsigned wifiScanBand(uint32_t freqMHz) {
    if (freqMHz >= 2400u && freqMHz < 2500u) return 0u;
    if (freqMHz >= 4900u && freqMHz < 5925u) return 1u;
    if (freqMHz >= 5925u && freqMHz <= 7125u) return 2u;
    return 3u;
}

static int wifiLogScanBss() {
    const int count = nw_wifi_bss_count();
    kprintf("XGPU XWIFI SCAN_DONE scans=%u count=%d bss_seen=%u err=%d\n",
        nw_wifi_stats.scans, count, nw_wifi_stats.bss_seen, nw_wifi_stats.last_err);
    constexpr unsigned kBssLogsPerBand = 8u;
    constexpr const char *kBandLabels[] = {"2.4GHz", "5GHz", "6GHz", "other"};
    struct ScanBand {
        unsigned count;
        uint32_t peakFreq;
        int peakSignal;
    } bands[sizeof(kBandLabels) / sizeof(kBandLabels[0])] = {};
    for (int i = 0; i < count; ++i) {
        struct nw_bss_info bss = {};
        if (nw_wifi_bss_get(i, &bss) != 0) continue;
        ScanBand &band = bands[wifiScanBand(bss.freq_mhz)];
        ++band.count;
        if (band.count == 1u || bss.signal_dbm > band.peakSignal) {
            band.peakFreq = bss.freq_mhz;
            band.peakSignal = bss.signal_dbm;
        }
        if (band.count > kBssLogsPerBand) continue;
        char ssid[33];
        const unsigned length = bss.ssid_len < sizeof(bss.ssid) ? bss.ssid_len : sizeof(bss.ssid);
        memcpy(ssid, bss.ssid, length);
        ssid[length] = '\0';
        kprintf("XGPU XWIFI BSS #%d bssid=%02x:%02x:%02x:%02x:%02x:%02x freq=%u rssi=%d caps=%04x ssid=%s\n",
            i, bss.bssid[0], bss.bssid[1], bss.bssid[2], bss.bssid[3], bss.bssid[4], bss.bssid[5],
            bss.freq_mhz, int(bss.signal_dbm), bss.caps, ssid);
    }
    kprintf("XGPU XWIFI BSS_BANDS 2G=%u 5G=%u 6G=%u other=%u\n",
        bands[0].count, bands[1].count, bands[2].count, bands[3].count);
    for (unsigned i = 0; i < sizeof(kBandLabels) / sizeof(kBandLabels[0]); ++i) {
        const ScanBand &band = bands[i];
        if (band.count == 0u) continue;
        kprintf("XGPU XWIFI BSS_BAND_PEAK band=%s freq=%u rssi=%d\n",
            kBandLabels[i], band.peakFreq, band.peakSignal);
    }
    return count;
}

static uint64_t wifiNowNs(void) {
    uint64_t ns = 0;
    absolutetime_to_nanoseconds(mach_absolute_time(), &ns);
    return ns;
}
static uint64_t wifiNowMs(void) { return wifiNowNs() / 1000000ull; }
static void wifiSleepMs(unsigned int ms) { IOSleep(ms); }
static void wifiBusyDelayUs(unsigned int us) { IODelay(us); }
static void wifiPlatPoll(void) {}
static void wifiPlatHalt(void) {
    kprintf("XGPU XWIFI HALT called (staying alive)\n");
    IOSleep(1000);
}

static bool wifiHasSubstr(const char *s, const char *sub) {
    if (!s || !sub || !*sub) return false;
    for (; *s; ++s) {
        const char *a = s, *b = sub;
        while (*a && *b && *a == *b) { ++a; ++b; }
        if (!*b) return true;
    }
    return false;
}

static void wifiOlCpr(const char *line) {
    if (!line) return;
    const char *at = nullptr;
    for (const char *p = line; *p; ++p) {
        if (!strncmp(p, "ol cpr: ", 8)) { at = p + 8; break; }
    }
    if (!at) return;
    char pin[32];
    size_t n = 0;
    while (at[n] && at[n] != ' ' && n < sizeof(pin) - 1u) { pin[n] = at[n]; ++n; }
    pin[n] = '\0';
    const char *w = nullptr;
    for (const char *p = at + n; *p; ++p) {
        if (!strncmp(p, " wake ", 6)) { w = p + 6; break; }
    }
    if (!w) return;
    uint32_t mv = 0u;
    while (*w >= '0' && *w <= '9') { mv = mv * 10u + uint32_t(*w - '0'); ++w; }
    if (mv > 5000u) mv /= 1000u;
    if (mv == 0u) return;

    const char *railName = nullptr;
    if (!strcmp(pin, "VDDD_AON_0P9") || !strcmp(pin, "VDDA_RFA_0P9") ||
        !strcmp(pin, "VDDD_WLCX_0P9") || !strcmp(pin, "VDDD_BTCX_0P9") ||
        !strcmp(pin, "VDDD_BTCMX_0P9")) {
        railName = "smpf5";
    } else if (!strcmp(pin, "VDDD_WLMX_0P9")) {
        railName = "smpd4";
    } else if (!strcmp(pin, "VDDA_RFA_1P9")) {
        railName = "smpg3";
    } else if (!strcmp(pin, "VDDA_RFA_1P3") || !strcmp(pin, "VDDA_PCIE_1P2") ||
               !strcmp(pin, "VDDA_PCIE_0P9")) {
        railName = "smpi7";
    }
    if (!railName) return;

    for (auto &ol : gWifiOlRails) {
        if (strcmp(ol.name, railName) != 0) continue;
        const uint32_t cprMv = (((mv + 3u) & ~3u) + 14u + 3u) & ~3u;
        const uint32_t want = cprMv > ol.maxMv ? ol.maxMv : cprMv;
        if (want > ol.minMv && want > ol.votedMv && gWifiDrv2 && ol.addr) {
            const Sm8750RpmhIo io = {gWifiDrv2, WifiMmio::ioRead, WifiMmio::ioWrite, WifiMmio::ioDelay};
            const Sm8750RpmhCmd cmds[3] = {{ol.addr + 0u, want}, {ol.addr + 8u, 7u}, {ol.addr + 4u, 1u}};
            Sm8750RpmhResult res = {};
            const int wrc = Sm8750RpmhWriteActive(&io, cmds, 3u, 7u, &res);
            if (wrc == Sm8750RpmhOk) ol.votedMv = want;
            kprintf("XGPU XWIFI OLCPR pin=%s rail=%s want=%u rc=%d\n", pin, ol.name, want, wrc);
        }
        break;
    }
}

static void wifiLogLink(const char *tag) {
    const uint32_t lnk = gWifiDbi ? gWifiDbi->rd(0x80u) : 0xffffffffu;
    const uint32_t ltssm = gWifiDbi ? (gWifiDbi->rd(0x728u) & 0x3fu) : 0xffffffffu;
    const uint32_t dbg1 = gWifiDbi ? gWifiDbi->rd(0x72cu) : 0xffffffffu;
    const uint32_t epLnk = (gWifiConf && gWifiPcieCap) ? gWifiConf->rd(gWifiPcieCap + 0x10u) : 0xffffffffu;
    kprintf("XGPU XWIFI LINK_CHK tag=%s lnk=%x ltssm=%x dbg1=%x ep_lnk=%x\n",
        tag ? tag : "?", lnk, ltssm, dbg1, epLnk);
}

static void wifiLogMhiBar(const char *tag) {
    if (!gWifiMhi || !gWifiMhi->ok()) return;
    kprintf("XGPU XWIFI MHI_BAR tag=%s status=%08x ctrl=%08x ee=%08x bhi_sta=%08x bhi_err=%08x\n",
        tag ? tag : "?",
        gWifiMhi->rd(0x48u), gWifiMhi->rd(0x38u),
        gWifiMhi->rd(0x128u), gWifiMhi->rd(0x12cu), gWifiMhi->rd(0x130u));
}

static void wifiSolDump(void) {
    static bool solDone = false;
    if (solDone) return;
    solDone = true;
    wifiLogLink("stuck");
    wifiLogMhiBar("stuck");
    if (gWifiParf && gWifiDbi) {
        kprintf("XGPU XWIFI RC_STAT_STUCK pm=%08x/%08x ltssm=%x/%x rp_dev=%08x rp_lnk=%08x aer=%08x/%08x\n",
            gWifiParf->rd(0x20u), gWifiParf->rd(0x24u),
            gWifiDbi->rd(0x728u) & 0x3fu, gWifiDbi->rd(0x72cu),
            gWifiDbi->rd(0x78u), gWifiDbi->rd(0x80u),
            gWifiDbi->rd(0x104u), gWifiDbi->rd(0x110u));
    }
    if (gWifiMhi && gWifiMhi->ok()) {
        const uint32_t wk = gWifiMhi->rd(0x3004u);
        const uint32_t win0 = gWifiMhi->rd(0x3278u);
        const uint32_t ec = gWifiMhi->rd(0x130u);
        const uint32_t d1 = gWifiMhi->rd(0x134u);
        const uint32_t d2 = gWifiMhi->rd(0x138u);
        const uint32_t d3 = gWifiMhi->rd(0x13cu);
        gWifiMhi->wr(0x3278u, 0x4000003fu);
        const uint32_t win1 = gWifiMhi->rd(0x3278u);
        const uint32_t pwr = gWifiMhi->rd(0x80000u + 0x2cu);
        const uint32_t warm = gWifiMhi->rd(0x80000u + 0x504u);
        const uint32_t rstSh = gWifiMhi->rd(0x80000u + 0x608u);
        const uint32_t rst = gWifiMhi->rd(0x80000u + 0x60cu);
        gWifiMhi->wr(0x3278u, win0);
        kprintf("XGPU XWIFI WLAON_STUCK wk=%08x win=%08x/%08x ec=%08x dbg=%08x/%08x/%08x pwr=%08x warm=%08x rst=%08x/%08x\n",
            wk, win0, win1, ec, d1, d2, d3, pwr, warm, rstSh, rst);
    }
    if (gWifiTlmm) {
        static const uint32_t pins[] = {16u, 18u, 19u, 202u, 203u, 148u, 149u, 150u, 151u};
        for (size_t i = 0; i < sizeof(pins) / sizeof(pins[0]); ++i) {
            const uint32_t p = pins[i];
            kprintf("XGPU XWIFI PIN p=%u cfg=%x io=%x\n",
                p, gWifiTlmm->rd(0x1000u * p), gWifiTlmm->rd(0x1000u * p + 4u));
        }
        wifiTlmmPin(*gWifiTlmm, 202u, 1u | (1u << 6) | (1u << 9), 1);
        uint32_t devSol = 0u, waitMs = 0u;
        for (unsigned i = 0u; i < 30u; ++i) {
            IOSleep(100);
            waitMs = (i + 1u) * 100u;
            devSol = gWifiTlmm->rd(0x1000u * 203u + 4u) & 1u;
            if (devSol) break;
        }
        kprintf("XGPU XWIFI SOL host_cfg=%x host_io=%x dev_sol=%u ms=%u\n",
            gWifiTlmm->rd(0x1000u * 202u), gWifiTlmm->rd(0x1000u * 202u + 4u), devSol, waitMs);
    }
    IOSleep(5000);
    unsigned shown = 0u;
    const size_t limit = (gWifiArena.va && gWifiArena.peak <= gWifiArena.bytes) ? gWifiArena.peak : 0u;
    if (gWifiArena.va && limit > 0u) {
        static const char *const keys[] = {"ssert", ".c:", "FATAL", "atal ", "PANIC", "panic", "xception"};
        size_t start = 0u, run = 0u;
        for (size_t at = 0u; at < limit && shown < 40u; ++at) {
            const uint8_t ch = gWifiArena.va[at];
            if (ch >= 0x20u && ch < 0x7fu) {
                if (run++ == 0u) start = at;
                continue;
            }
            if (run >= 12u) {
                char txt[160];
                const size_t len = run < (sizeof(txt) - 1u) ? run : (sizeof(txt) - 1u);
                memcpy(txt, gWifiArena.va + start, len);
                txt[len] = '\0';
                for (size_t k = 0u; k < sizeof(keys) / sizeof(keys[0]); ++k) {
                    if (wifiHasSubstr(txt, keys[k])) {
                        kprintf("XGPU XWIFI RDDM +%zx: %.150s\n", start, txt);
                        ++shown;
                        break;
                    }
                }
            }
            run = 0u;
        }
    }
    kprintf("XGPU XWIFI RDDM_DONE shown=%u peak=%zu\n", shown, gWifiArena.peak);
    gWifiDrv2 = nullptr;
    gWifiDbi = nullptr;
    gWifiParf = nullptr;
    gWifiConf = nullptr;
    gWifiMhi = nullptr;
    gWifiTlmm = nullptr;
    gWifiRasRc = nullptr;
    gWifiRasEp = nullptr;
    for (;;) {
        IOSleep(60000);
    }
}

static void wifiPlatLog(int level, const char *line) {
    if (!line) return;
    static uint32_t systemErrorLogs = 0;
    if (wifiHasSubstr(line, "System error detected") &&
        __atomic_fetch_add(&systemErrorLogs, 1u, __ATOMIC_RELAXED) >= 4u) {
        return;
    }
    wifiOlCpr(line);
    if (wifiHasSubstr(line, "Disabling freq") ||
        wifiHasSubstr(line, "target_reg ") ||
        wifiHasSubstr(line, "bdf download req") ||
        wifiHasSubstr(line, "qrtr: data from") ||
        wifiHasSubstr(line, "ext irq:") ||
        wifiHasSubstr(line, "rx ce pipe ") ||
        wifiHasSubstr(line, "WMI chan scan list chan[") ||
        wifiHasSubstr(line, "mac channel [")) {
        return;
    }
    const bool imp = (level <= 4) ||
        wifiHasSubstr(line, "ol cpr:") || wifiHasSubstr(line, "htc:") ||
        wifiHasSubstr(line, "core:") || wifiHasSubstr(line, "mac:") ||
        wifiHasSubstr(line, "qmi") || wifiHasSubstr(line, "QMI") ||
        wifiHasSubstr(line, "qdss") || wifiHasSubstr(line, "ready") ||
        wifiHasSubstr(line, "READY") || wifiHasSubstr(line, "mhi") ||
        wifiHasSubstr(line, "MHI") || wifiHasSubstr(line, "htc") ||
        wifiHasSubstr(line, "wmi") || wifiHasSubstr(line, "WMI") ||
        wifiHasSubstr(line, "scan") || wifiHasSubstr(line, "stage") ||
        wifiHasSubstr(line, "bss") || wifiHasSubstr(line, "stuck") ||
        wifiHasSubstr(line, "rddm") || wifiHasSubstr(line, "RDDM") ||
        wifiHasSubstr(line, "board") || wifiHasSubstr(line, "error") ||
        wifiHasSubstr(line, "fail") || wifiHasSubstr(line, "warn") ||
        wifiHasSubstr(line, "assert") || wifiHasSubstr(line, "mac") ||
        wifiHasSubstr(line, "vdev") || wifiHasSubstr(line, "channel") ||
        wifiHasSubstr(line, "wifi:") || wifiHasSubstr(line, "pci") ||
        wifiHasSubstr(line, "calib");
    const uint32_t n = __atomic_fetch_add(const_cast<uint32_t *>(&gWifiAthLogs), 1u, __ATOMIC_RELAXED);
    const bool stationTx = wifiHasSubstr(line, "dp: Peach IPv4 ");
    static uint32_t gWifiDiagLogs = 0u;
    const bool peachDiag =
        wifiHasSubstr(line, "wifi: Peach ") ||
        wifiHasSubstr(line, "wifi: fw stats") ||
        wifiHasSubstr(line, "wifi: firmware statistics");
    const bool diagAllow = peachDiag &&
        (__atomic_fetch_add(&gWifiDiagLogs, 1u, __ATOMIC_RELAXED) < 360u);
    if (stationTx || diagAllow || (imp && n < 600u) || n < 250u) {
        const uint32_t dt = uint32_t(wifiNowMs() - gWifiStartMs);
        kprintf("XGPU XWIFI ATH[%d +%ums] %.180s\n", level, dt, line);
        if ((wifiHasSubstr(line, "wifi: Peach hw sample=1") ||
             wifiHasSubstr(line, "wifi: Peach hw sample=2") ||
             wifiHasSubstr(line, "wifi: Peach hw sample=4")) &&
            gWifiParf && gWifiDbi) {
            kprintf("XGPU XWIFI RC_STAT pm=%08x/%08x ltssm=%x/%x rp_dev=%08x rp_lnk=%08x sys=%08x mhi=%08x ns=%08x rp_aer=%08x/%08x\n",
                gWifiParf->rd(0x20u), gWifiParf->rd(0x24u),
                gWifiDbi->rd(0x728u) & 0x3fu, gWifiDbi->rd(0x72cu),
                gWifiDbi->rd(0x78u), gWifiDbi->rd(0x80u),
                gWifiParf->rd(0x00u), gWifiParf->rd(0x174u), gWifiParf->rd(0x3d4u),
                gWifiDbi->rd(0x104u), gWifiDbi->rd(0x110u));
            kprintf("XGPU XWIFI RC_STAT2 cmd=%08x mem=%08x pmem=%08x d0=%08x d1=%08x fc=%08x/%08x/%08x qsr=%08x rerr=%08x\n",
                gWifiDbi->rd(0x04u), gWifiDbi->rd(0x20u), gWifiDbi->rd(0x24u),
                gWifiDbi->rd(0x728u), gWifiDbi->rd(0x72cu),
                gWifiDbi->rd(0x730u), gWifiDbi->rd(0x734u), gWifiDbi->rd(0x738u),
                gWifiDbi->rd(0x73cu), gWifiDbi->rd(0x130u));
            kprintf("XGPU XWIFI RC_PARF2 pm1=%08x halt=%08x ints=%08x/%08x sid=%08x/%08x\n",
                gWifiParf->rd(0x28u), gWifiParf->rd(0x1a8u),
                gWifiParf->rd(0x220u), gWifiParf->rd(0x224u),
                gWifiParf->rd(0x2c00u), gWifiParf->rd(0x2054u));
            if (wifiHasSubstr(line, "wifi: Peach hw sample=1") ||
                wifiHasSubstr(line, "wifi: Peach hw sample=4")) {
                WifiMmio gcc(0x00100000ULL, 0x80000ULL);
                if (gcc.ok()) {
                    kprintf("XGPU XWIFI RC_GCC gdsc=%08x/%08x slv=%08x mstr=%08x cfg=%08x pipe=%08x anoc=%08x cnoc=%08x qtb=%08x q2a=%08x\n",
                        gcc.rd(0x6b004u), gcc.rd(0x6c000u),
                        gcc.rd(0x6b020u), gcc.rd(0x6b030u), gcc.rd(0x6b040u), gcc.rd(0x6b054u),
                        gcc.rd(0x10068u), gcc.rd(0x10058u), gcc.rd(0x1007cu), gcc.rd(0x6b01cu));
                }
            }
            wifiRasLog("RC_RAS", gWifiDbi, gWifiRasRc);
            wifiRasLog("EP_RAS", gWifiConf, gWifiRasEp);
            if (wifiHasSubstr(line, "wifi: Peach hw sample=4")) {
                uint32_t flt[8] = {};
                const int ok = (native_ufs_extra_fault != nullptr) ? native_ufs_extra_fault(flt) : 0;
                kprintf("XGPU XWIFI SMMU_FLT_S4 ok=%d gfsr=%x fsr=%x far=%08x%08x fsynr=%x bank=%u\n",
                    ok, flt[0], flt[1], flt[3], flt[2], flt[4], flt[6]);
            }
        }
    }
    if (wifiHasSubstr(line, "qmi: Peach CBC started")) {
        wifiLogLink("cbc_go");
    }
    if (wifiHasSubstr(line, "qmi: Peach CBC restarting MHI transport")) {
        wifiLogLink("cbc_off");
    }
    if (wifiHasSubstr(line, "qmi: Peach CBC power up rc=")) {
        wifiLogLink("cbc_up");
    }
    if (wifiHasSubstr(line, "Peach: keeping PCI ASPM disabled")) {
        wifiLogLink("alive");
    }
    if (wifiHasSubstr(line, "SYS_ERR written to MHICTRL")) {
        wifiSolDump();
    }
}

static void *wifiPlatAlloc(size_t n) {
    const size_t total = (n ? n : 1u) + 16u;
    uint8_t *raw = static_cast<uint8_t *>(IOMallocData(total));
    if (!raw) return nullptr;
    *reinterpret_cast<size_t *>(raw) = total;
    bzero(raw + 16u, n);
    return raw + 16u;
}
static void wifiPlatFree(void *p) {
    if (!p) return;
    uint8_t *raw = static_cast<uint8_t *>(p) - 16u;
    const size_t total = *reinterpret_cast<size_t *>(raw);
    IOFreeData(raw, total);
}

static inline void wifiDcacheClean(const void *va, size_t n) {
    if (!va || !n) return;
    uintptr_t p = reinterpret_cast<uintptr_t>(va) & ~uintptr_t(63u);
    const uintptr_t end = reinterpret_cast<uintptr_t>(va) + n;
    for (; p < end; p += 64u) {
        __asm__ volatile("dc cvac, %0" :: "r"(p) : "memory");
    }
    __asm__ volatile("dsb sy" ::: "memory");
}

static inline void wifiDcacheCleanInval(const void *va, size_t n) {
    if (!va || !n) return;
    uintptr_t p = reinterpret_cast<uintptr_t>(va) & ~uintptr_t(63u);
    const uintptr_t end = reinterpret_cast<uintptr_t>(va) + n;
    for (; p < end; p += 64u) {
        __asm__ volatile("dc civac, %0" :: "r"(p) : "memory");
    }
    __asm__ volatile("dsb sy" ::: "memory");
}

static volatile uint32_t gWifiArenaLock = 0u;
static inline void wifiArenaLock(void) {
    while (__atomic_exchange_n(&gWifiArenaLock, 1u, __ATOMIC_ACQUIRE) != 0u) {
        __asm__ volatile("yield" ::: "memory");
    }
}
static inline void wifiArenaUnlock(void) {
    __atomic_store_n(&gWifiArenaLock, 0u, __ATOMIC_RELEASE);
}

static bool wifiArenaInit(uint8_t *va, uint64_t iova, size_t bytes) {
    if (!va || !iova || bytes < (32u << 20)) return false;
    if (!gWifiArena.blocks) {
        gWifiArena.blocks = static_cast<WifiArena::Block *>(
            IOMallocData(kWifiArenaBlocks * sizeof(WifiArena::Block)));
    }
    if (!gWifiArena.blocks) return false;
    gWifiArena.va = va;
    gWifiArena.iova = iova;
    gWifiArena.bytes = bytes;
    gWifiArena.blocks[0] = {4096u, static_cast<uint32_t>(bytes - 4096u), false};
    gWifiArena.count = 1u;
    gWifiArena.used = gWifiArena.peak = 4096u;
    gWifiArena.failures = 0u;
    bzero(va, bytes);
    wifiDcacheClean(va, bytes);
    return true;
}

static void *wifiArenaAlloc(size_t n, uint64_t *bus) {
    if (!gWifiArena.va || !gWifiArena.blocks) return nullptr;
    n = (n + 63u) & ~size_t(63u);
    if (n >= 4096u) n = (n + 4095u) & ~size_t(4095u);
    uint32_t align = 64u;
    if (n >= 4096u) {
        align = 4096u;
        while (align < n && align < (32u << 20)) align <<= 1u;
    }
    wifiArenaLock();
    for (unsigned i = 0; i < gWifiArena.count; ++i) {
        WifiArena::Block &b = gWifiArena.blocks[i];
        if (b.used) continue;
        const uint32_t start = (b.off + align - 1u) & ~(align - 1u);
        const uint32_t pad = start - b.off;
        if (b.size < pad + n) continue;
        const bool tail = b.size > pad + n;
        const unsigned extra = (pad ? 1u : 0u) + (tail ? 1u : 0u);
        if (gWifiArena.count + extra > kWifiArenaBlocks) continue;
        const WifiArena::Block whole = b;
        if (extra) {
            memmove(&gWifiArena.blocks[i + extra], &gWifiArena.blocks[i],
                (gWifiArena.count - i) * sizeof(WifiArena::Block));
            gWifiArena.count += extra;
        }
        unsigned at = i;
        if (pad) { gWifiArena.blocks[at] = {whole.off, pad, false}; ++at; }
        gWifiArena.blocks[at] = {start, static_cast<uint32_t>(n), true};
        if (tail) gWifiArena.blocks[at + 1u] = {start + static_cast<uint32_t>(n), whole.size - pad - static_cast<uint32_t>(n), false};
        uint8_t *p = gWifiArena.va + start;
        gWifiArena.used += n;
        if (gWifiArena.used > gWifiArena.peak) gWifiArena.peak = gWifiArena.used;
        wifiArenaUnlock();
        bzero(p, n);
        wifiDcacheClean(p, n);
        if (bus) *bus = gWifiArena.iova + start;
        return p;
    }
    ++gWifiArena.failures;
    const size_t used = gWifiArena.used, peak = gWifiArena.peak;
    const unsigned count = gWifiArena.count, failures = gWifiArena.failures;
    wifiArenaUnlock();
    if (failures <= 8u) {
        kprintf("XGPU XWIFI DMA_FULL want=%zu used=%zu peak=%zu count=%u\n",
            n, used, peak, count);
    }
    return nullptr;
}

static void wifiArenaFree(size_t, void *p, uint64_t) {
    if (!p || !gWifiArena.va || static_cast<uint8_t *>(p) < gWifiArena.va ||
        static_cast<uint8_t *>(p) >= gWifiArena.va + gWifiArena.bytes) return;
    const uint32_t off = static_cast<uint32_t>(static_cast<uint8_t *>(p) - gWifiArena.va);
    wifiArenaLock();
    for (unsigned i = 0; i < gWifiArena.count; ++i) {
        if (gWifiArena.blocks[i].off != off || !gWifiArena.blocks[i].used) continue;
        gWifiArena.used -= gWifiArena.blocks[i].size;
        gWifiArena.blocks[i].used = false;
        if (i + 1u < gWifiArena.count && !gWifiArena.blocks[i + 1u].used) {
            gWifiArena.blocks[i].size += gWifiArena.blocks[i + 1u].size;
            memmove(&gWifiArena.blocks[i + 1u], &gWifiArena.blocks[i + 2u],
                (gWifiArena.count - i - 2u) * sizeof(WifiArena::Block));
            --gWifiArena.count;
        }
        if (i > 0u && !gWifiArena.blocks[i - 1u].used) {
            gWifiArena.blocks[i - 1u].size += gWifiArena.blocks[i].size;
            memmove(&gWifiArena.blocks[i], &gWifiArena.blocks[i + 1u],
                (gWifiArena.count - i - 1u) * sizeof(WifiArena::Block));
            --gWifiArena.count;
        }
        wifiArenaUnlock();
        return;
    }
    wifiArenaUnlock();
}

static uint64_t wifiDmaMap(void *p, size_t n, int dir) {
    if (!p || !gWifiArena.va) return 0ull;
    const uintptr_t pv = reinterpret_cast<uintptr_t>(p);
    const uintptr_t bv = reinterpret_cast<uintptr_t>(gWifiArena.va);
    if (pv < bv || pv + n > bv + gWifiArena.bytes) return 0ull;
    if (n > 0u) {
        if (dir == 2) wifiDcacheCleanInval(p, n);
        else wifiDcacheClean(p, n);
    }
    return gWifiArena.iova + uint64_t(pv - bv);
}

static void wifiDmaSync(uint64_t bus, size_t n, int dir) {
    if (gWifiArena.va && n > 0u && bus >= gWifiArena.iova &&
        (bus - gWifiArena.iova) + n <= gWifiArena.bytes) {
        const void *va = gWifiArena.va + (bus - gWifiArena.iova);
        if (dir == 1) wifiDcacheClean(va, n);
        else wifiDcacheCleanInval(va, n);
        return;
    }
    __asm__ volatile("dsb sy" ::: "memory");
}

struct WifiFwCacheSlot {
    char req[48];
    uint8_t *data;
    uint32_t size;
    bool tried;
    int err;
};
static WifiFwCacheSlot gWifiFwCache[16] = {};

static int wifiFwGet(const char *path, const uint8_t **data, size_t *size) {
    if (!path || !data || !size) return -1;
    const char *base = path;
    for (const char *c = path; *c; ++c) if (*c == '/') base = c + 1;
    const char *vfsPath = nullptr;
    if (!strcmp(base, "amss.bin") || !strcmp(base, "amss20.bin")) {
        vfsPath = "/private/var/ngpu/firmware/peach/amss20.bin";
    } else if (!strcmp(base, "m3.bin") || !strcmp(base, "phy_ucode20.elf")) {
        vfsPath = "/private/var/ngpu/firmware/peach/phy_ucode20.elf";
    } else if (!strcmp(base, "aux_ucode.bin") || !strcmp(base, "aux_ucode20.elf")) {
        vfsPath = "/private/var/ngpu/firmware/peach/aux_ucode20.elf";
    } else if (!strcmp(base, "bd_o1.elf") || !strcmp(base, "bdwlan.elf") ||
               !strcmp(base, "board-2.bin") || !strcmp(base, "board.bin") ||
               !strncmp(base, "bdwlan.", 7)) {
        vfsPath = "/private/var/ngpu/firmware/peach/bd_o1.elf";
    } else if (!strcmp(base, "qdss_trace_config.cfg") || !strcmp(base, "qdss_trace_config_v2.cfg")) {
        vfsPath = "/private/var/ngpu/firmware/peach/qdss_trace_config_v2.cfg";
    } else if (!strcmp(base, "regdb.bin")) {
        vfsPath = "/private/var/ngpu/firmware/peach/regdb.bin";
    } else if (!strcmp(base, "wlan_mac.bin")) {
        vfsPath = "/private/var/ngpu/firmware/peach/wlan_mac.bin";
    } else {
        kprintf("XGPU XWIFI FW_GET unknown=%s\n", base);
        return -1;
    }

    WifiFwCacheSlot *slot = nullptr;
    for (auto &s : gWifiFwCache) {
        if (s.tried && !strncmp(s.req, vfsPath, sizeof(s.req))) { slot = &s; break; }
    }
    if (!slot) {
        for (auto &s : gWifiFwCache) {
            if (!s.tried) {
                slot = &s;
                strlcpy(s.req, vfsPath, sizeof(s.req));
                s.tried = true;
                s.err = (xuanyuan_wifi_vfs_read != nullptr)
                    ? xuanyuan_wifi_vfs_read(vfsPath, &s.data, &s.size)
                    : -1;
                kprintf("XGPU XWIFI FW_GET req=%s -> %s err=%d size=%u\n",
                    base, vfsPath, s.err, s.size);
                break;
            }
        }
    }
    if (!slot || slot->err != 0 || !slot->data) return -1;
    *data = slot->data;
    *size = slot->size;
    return 0;
}

static int wifiCfgRead(int off, int size, uint32_t *v) {
    if (!gWifiConf || !v) return -1;
    uint32_t o = static_cast<uint32_t>(off);
    if (o & 0x80000000u) o = gWifiPcieCap + (o & 0x7fffffffu);
    if ((o & ~3u) + 4u > 0x1000u) return -1;
    const uint32_t w = gWifiConf->rd(o & ~3u);
    *v = (size == 4) ? w
        : (size == 2) ? ((w >> ((o & 2u) * 8u)) & 0xffffu)
        : ((w >> ((o & 3u) * 8u)) & 0xffu);
    return 0;
}
static int wifiCfgWrite(int off, int size, uint32_t v) {
    if (!gWifiConf) return -1;
    uint32_t o = static_cast<uint32_t>(off);
    if (o & 0x80000000u) o = gWifiPcieCap + (o & 0x7fffffffu);
    if ((o & ~3u) + 4u > 0x1000u) return -1;
    if (size == 4) {
        gWifiConf->wr(o & ~3u, v);
        return 0;
    }
    const unsigned shift = ((size == 2) ? (o & 2u) : (o & 3u)) * 8u;
    const uint32_t mask = (size == 2 ? 0xffffu : 0xffu) << shift;
    const uint32_t cur = gWifiConf->rd(o & ~3u);
    gWifiConf->wr(o & ~3u, (cur & ~mask) | ((v << shift) & mask));
    return 0;
}
static int wifiMsiTarget(uint32_t *lo, uint32_t *hi, uint32_t *data) {
    if (!gWifiMsiSinkIova) return -1;
    if (lo) *lo = gWifiMsiSinkIova;
    if (hi) *hi = 0u;
    if (data) *data = 0u;
    return 0;
}

static void wifiSetupRfPowerRequests(const WifiMmio &tlmm) {
    // xuanyuan stock device tree: cnss-peach qcom,pdc_init_table and qcom,qmp.
    static constexpr const char *messages[] = {
        "{class: wlan_pdc, ss: rf, res: s5f.m, enable: 1}",
        "{class: wlan_pdc, ss: rf, res: s5f.v, enable: 1}",
        "{class: wlan_pdc, ss: rf, res: s5f.v, upval: 952}",
        "{class: wlan_pdc, ss: rf, res: s5f.v, dwnval: 952}",
    };
    WifiMmio msgram(0x0c300000ULL, Sm8750AossQmpMsgramBytes);
    WifiMmio ipcc(0x00406000ULL, 0x1000ULL);
    if (!msgram.ok() || !ipcc.ok()) {
        kprintf("XGPU XWIFI WLAN_PDC map msg=%d ipcc=%d\n", msgram.ok(), ipcc.ok());
        return;
    }

    const Sm8750AossQmpIo qmpMsgram = {&msgram, WifiMmio::ioRead, WifiMmio::ioWrite, WifiMmio::ioDelay};
    const Sm8750AossQmpIo qmpIpcc = {&ipcc, WifiMmio::ioRead, WifiMmio::ioWrite, WifiMmio::ioDelay};
    Sm8750AossQmp qmp = {};
    Sm8750AossQmpInit(&qmp, &qmpMsgram, Sm8750AossQmpMsgramBytes, &qmpIpcc);
    int rc = Sm8750AossQmpOpen(&qmp);
    unsigned sent = 0;
    if (rc == Sm8750AossQmpOk) {
        for (const char *message : messages) {
            rc = Sm8750AossQmpSend(&qmp, message);
            if (rc != Sm8750AossQmpOk) break;
            ++sent;
        }
    }
    kprintf("XGPU XWIFI WLAN_PDC rc=%d sent=%u step=%u reg=%x value=%x\n",
        rc, sent, qmp.step, qmp.reg, qmp.value);
    if (rc != Sm8750AossQmpOk) return;

    static constexpr unsigned pins[] = {18u, 19u};
    for (unsigned pin : pins) {
        const uint32_t reg = 0x1000u * pin;
        const uint32_t cfg = tlmm.rd(reg);
        const uint32_t intr = tlmm.rd(reg + 8u);
        if (!(intr & (1u << 6))) {
            kprintf("XGPU XWIFI RF_REQ pin=%u no_pdc_line intr=%x\n", pin, intr);
            continue;
        }
        const uint32_t selectFunction = (cfg & ~((0xfu << 2) | (1u << 9) | (1u << 12))) | (1u << 2);
        wifiTlmmPin(tlmm, pin, selectFunction, -1);
        tlmm.wr(reg + 8u, intr | (1u << 7));
        kprintf("XGPU XWIFI RF_REQ pin=%u cfg=%x intr=%x\n", pin, tlmm.rd(reg), tlmm.rd(reg + 8u));
    }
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
    gWifiDrv2 = &drv2Win;
    for (auto &ol : gWifiOlRails) {
        ol.addr = 0u;
        ol.votedMv = ol.minMv;
        for (const auto &r : vrms) {
            if (!strcmp(r.name, ol.name) && r.rc == Sm8750RpmhOk) ol.addr = r.addr;
        }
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
    uint32_t antennaVrm = 0u;
    const int antennaLookup = xwf >= 4u ? Sm8750CmdDbVrm(db, "ldok6", &antennaVrm) : 0;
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
        if (xwf >= 4u) {
            int rc = antennaLookup;
            if (rc == Sm8750RpmhOk && antennaVrm) {
                const Sm8750RpmhCmd cmds[] = {
                    {antennaVrm, 1800u}, {antennaVrm + 8u, 7u}, {antennaVrm + 4u, 1u},
                };
                Sm8750RpmhResult res = {};
                rc = Sm8750RpmhWriteActive(&drv2Io, cmds, 3u, 7u, &res);
            }
            kprintf("XGPU XWIFI ANT_SHARE addr=%x mv=1800 rc=%d\n", antennaVrm, rc);
            for (const auto &r : vrms) {
                if (r.isClk || r.mode != 0u || r.rc != Sm8750RpmhOk || !r.addr) continue;
                uint32_t mv = r.mv;
                for (auto &ol : gWifiOlRails) {
                    if (!strcmp(ol.name, r.name)) { mv = ol.minMv; break; }
                }
                const Sm8750RpmhCmd buckCmds[3] = {{r.addr + 0u, mv}, {r.addr + 8u, 7u}, {r.addr + 4u, 1u}};
                Sm8750RpmhResult mres = {};
                const int mrc = Sm8750RpmhWriteActive(&drv2Io, buckCmds, 3u, 7u, &mres);
                if (mrc != Sm8750RpmhOk) {
                    for (auto &ol : gWifiOlRails) {
                        if (!strcmp(ol.name, r.name)) { ol.votedMv = 0u; break; }
                    }
                }
                kprintf("XGPU XWIFI BUCK_NPM name=%s mv=%u rc=%d\n", r.name, mv, mrc);
            }
        }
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
    gWifiTlmm = &tlmm;
    if (xwf >= 4u) wifiSetupRfPowerRequests(tlmm);

    wifiTlmmPin(tlmm, 149u, 1u << 9, 1);
    wifiTlmmPin(tlmm, 151u, 1u << 9, 1);
    wifiTlmmPin(tlmm, 148u, 3u, -1);
    wifiTlmmPin(tlmm, 150u, 3u, -1);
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
    gcc.wr(0x52000u, gcc.rd(0x52000u) | (1u << 11) | (1u << 12) | (1u << 19) | (1u << 20) | (1u << 22));
    gcc.wr(0x10050u, gcc.rd(0x10050u) & ~2u);
    gcc.wr(0x10068u, gcc.rd(0x10068u) & ~2u);
    gcc.wr(0x6b018u, gcc.rd(0x6b018u) & ~2u);
    gcc.wr(0x6b020u, gcc.rd(0x6b020u) & ~2u);
    gcc.wr(0x6b030u, gcc.rd(0x6b030u) & ~2u);
    gcc.wr(0x6b040u, gcc.rd(0x6b040u) & ~2u);
    IODelay(50);
    kprintf("XGPU XWIFI NOC_CG axicg=%x ahbcg=%x slv=%x mstr=%x cfg=%x anoc_ahb=%x\n",
        gcc.rd(0x10068u), gcc.rd(0x6b018u), gcc.rd(0x6b020u),
        gcc.rd(0x6b030u), gcc.rd(0x6b040u), gcc.rd(0x10050u));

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
        gWifiDbi = &dbi;
        gWifiParf = &parf;
        parf.wr(0x1000u, 4u);
        parf.wr(0x40u, parf.rd(0x40u) & ~1u);
        parf.wr(0x350u, 0x40000000u);
        parf.wr(0x354u, 0u);
        parf.wr(0x634u, 0x40001000u);
        parf.wr(0x638u, 0u);
        parf.wr(0x358u, 0u);
        parf.wr(0x35cu, 0x80000000u);
        const uint32_t parfSys0 = parf.rd(0x00u);
        const uint32_t parfMhi0 = parf.rd(0x174u);
        const uint32_t parfHalt0 = parf.rd(0x1a8u);
        const uint32_t parfQ2a0 = parf.rd(0x1acu);
        const uint32_t parfNs0 = parf.rd(0x3d4u);
        parf.wr(0x00u, parfSys0 & ~(1u << 29));
        parf.wr(0x174u, parfMhi0 | (1u << 4));
        parf.wr(0x20u, parf.rd(0x20u) & ~(1u << 5));
        parf.wr(0x1a8u, parfHalt0 | (1u << 31));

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
        dbi.wr(0x10u, 0u);
        dbi.wr(0x14u, 0u);
        dbi.wr(0x18u, 0x00010100u);
        dbi.wr(0x30u, 0x0000ffffu);
        dbi.wr(0x1cu, 0x000000f0u);
        dbi.wr(0x30u, 0u);
        dbi.wr(0x2cu, 0u);
        dbi.wr(0x24u, 0x0000fff0u);
        dbi.wr(0x28u, 0u);
        dbi.wr(0x04u, dbi.rd(0x04u) | 6u);
        uint32_t rpCtl2 = 0xffffffffu;
        {
            uint32_t rpCapPre = dbi.rd(0x34u) & 0xfcu;
            for (unsigned guard = 0; rpCapPre >= 0x40u && rpCapPre < 0x100u && guard < 16u; ++guard) {
                const uint32_t w = dbi.rd(rpCapPre);
                if ((w & 0xffu) == 0x10u) {
                    dbi.wr(rpCapPre + 0x30u, (dbi.rd(rpCapPre + 0x30u) & ~0xfu) | 2u);
                    rpCtl2 = dbi.rd(rpCapPre + 0x30u);
                    break;
                }
                rpCapPre = (w >> 8) & 0xfcu;
            }
        }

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

        const bool translatedDma = xwf >= 3u && native_ufs_wifi_dma_prepare != nullptr;
        if (translatedDma) {
            const uint32_t command = conf.rd(0x04u);
            if (command == 0xffffffffu) goto done;
            conf.wr(0x04u, (command & 0xffffu) & ~4u);
            if (conf.rd(0x04u) & 4u) {
                kprintf("XGPU XWIFI FAIL step=dma-bus-master-off\n");
                goto done;
            }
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
        if (translatedDma) {
            const int rc = native_ufs_wifi_dma_prepare(conf.rd(0x04u));
            if (rc) {
                kprintf("XGPU XWIFI FAIL step=isolated-dma rc=%d\n", rc);
                goto done;
            }
            conf.wr(0x04u, (conf.rd(0x04u) & 0xffffu) | 6u);
            if ((conf.rd(0x04u) & 6u) != 6u) {
                kprintf("XGPU XWIFI FAIL step=dma-bus-master-on\n");
                goto done;
            }
        } else {
        conf.wr(0x04u, conf.rd(0x04u) | 6u);
        }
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
        const bool dmaReady = translatedDma ? (dmaSt & 0x80000000u) && dmaIova != dmaPa :
                              aTested != 0u && aFaults == 0u && aWrong == 0u;
        if (!dmaVa || dmaBytes < (16u << 20) || !dmaReady) {
            kprintf("XGPU XWIFI FAIL step=dma\n");
            goto done;
        }

        if (xwf >= 4u) {
            int addonSt4 = 0;
            for (unsigned w = 0; w < 30u; ++w) {
                addonSt4 = (&native_gpu_addon_stage != nullptr) ? native_gpu_addon_stage : 0;
                if (addonSt4 >= 1) break;
                IOSleep(500);
            }
            if (addonSt4 < 1) {
                kprintf("XGPU XWIFI FAIL step=addon-stage st=%d\n", addonSt4);
                goto done;
            }
            if (!wifiArenaInit(dmaVa, dmaIova, dmaBytes)) {
                kprintf("XGPU XWIFI FAIL step=arena-init\n");
                goto done;
            }
            {
                uint64_t par = 0ull;
                __asm__ volatile("at s1e1r, %1\n\tisb\n\tmrs %0, par_el1" : "=r"(par) : "r"(dmaVa) : "memory");
                kprintf("XGPU XWIFI DMA_PAR par=%016llx\n", (unsigned long long)par);
            }
            {
                const uint32_t wifiSlot = dmaSt & 0xffffu;
                const uint32_t wifiBank = (dmaSt >> 16) & 0xffu;
                if ((dmaSt & 0x80000000u) && wifiBank >= 2u && wifiBank < 128u && wifiSlot < 128u) {
                    WifiMmio smmu(0x15000000ULL, 0x100000ULL);
                    if (smmu.ok()) {
                        const uint32_t cbar = smmu.rd(0x1000u + 4u * wifiBank);
                        const uint32_t s2cr = smmu.rd(0xc00u + 4u * wifiSlot);
                        const uint32_t ufsCbar = smmu.rd(0x1000u + 4u * 1u);
                        kprintf("XGPU XWIFI SMMU_COH bank=%u slot=%u cbar=%x s2cr=%x ufs_cbar=%x\n",
                            wifiBank, wifiSlot, cbar, s2cr, ufsCbar);
                    }
                }
            }
            gWifiConf = &conf;
            gWifiMsiSinkIova = dmaIova;
            gWifiPcieCap = 0u;
            gWifiMsiCap = 0u;
            {
                uint32_t rpDev = 0xffffffffu, rpLnk = 0xffffffffu, rpL1ss = 0xffffffffu;
                uint32_t epDev = 0xffffffffu, epLnk = 0xffffffffu, epL1ss = 0xffffffffu;
                uint32_t cap = conf.rd(0x34u) & 0xffu;
                for (unsigned guard = 0; cap >= 0x40u && cap + 16u <= 0x1000u && guard < 48u; ++guard) {
                    const uint32_t w = conf.rd(cap);
                    const uint8_t id = uint8_t(w & 0xffu);
                    const uint8_t next = uint8_t((w >> 8) & 0xffu);
                    if (id == 0x10u) {
                        gWifiPcieCap = cap;
                        const uint32_t dev0 = conf.rd(cap + 0x08u);
                        conf.wr(cap + 0x08u, (dev0 & 0xffffu) & ~((1u << 4) | (1u << 11)));
                        epDev = conf.rd(cap + 0x08u);
                        const uint32_t lnk0 = conf.rd(cap + 0x10u);
                        conf.wr(cap + 0x10u, (lnk0 & 0xffffu) & ~(3u | (1u << 8)));
                        epLnk = conf.rd(cap + 0x10u);
                    } else if (id == 0x05u) {
                        gWifiMsiCap = cap;
                        const bool is64 = ((w >> 16) & 0x80u) != 0u;
                        conf.wr(cap + 4u, dmaIova);
                        if (is64) { conf.wr(cap + 8u, 0u); conf.wr(cap + 12u, 0u); }
                        else { conf.wr(cap + 8u, 0u); }
                        conf.wr(cap, (w & 0xffffu) | ((((w >> 16) & ~0x70u) | 0x20u | 1u) << 16));
                    }
                    cap = next;
                }
                for (uint32_t ecap = 0x100u, guard = 0u;
                     ecap >= 0x100u && ecap + 12u <= 0x1000u && guard < 32u; ++guard) {
                    const uint32_t hdr = conf.rd(ecap);
                    if (hdr == 0u || hdr == 0xffffffffu) break;
                    if ((hdr & 0xffffu) == 0x1eu) {
                        conf.wr(ecap + 8u, conf.rd(ecap + 8u) & ~0xfu);
                        epL1ss = conf.rd(ecap + 8u);
                        break;
                    }
                    ecap = (hdr >> 20) & 0xffcu;
                }
                uint32_t rpCap = dbi.rd(0x34u) & 0xffu;
                for (unsigned guard = 0; rpCap >= 0x40u && rpCap + 20u <= 0x1000u && guard < 48u; ++guard) {
                    const uint32_t w = dbi.rd(rpCap);
                    if ((w & 0xffu) == 0x10u) {
                        const uint32_t dev0 = dbi.rd(rpCap + 0x08u);
                        dbi.wr(rpCap + 0x08u, (dev0 & 0xffffu) & ~((1u << 4) | (1u << 11)));
                        rpDev = dbi.rd(rpCap + 0x08u);
                        const uint32_t lnk0 = dbi.rd(rpCap + 0x10u);
                        dbi.wr(rpCap + 0x10u, (lnk0 & 0xffffu) & ~(3u | (1u << 8)));
                        rpLnk = dbi.rd(rpCap + 0x10u);
                        break;
                    }
                    rpCap = (w >> 8) & 0xffu;
                }
                for (uint32_t ecap = 0x100u, guard = 0u;
                     ecap >= 0x100u && ecap + 12u <= 0x1000u && guard < 32u; ++guard) {
                    const uint32_t hdr = dbi.rd(ecap);
                    if (hdr == 0u || hdr == 0xffffffffu) break;
                    if ((hdr & 0xffffu) == 0x1eu) {
                        dbi.wr(ecap + 8u, dbi.rd(ecap + 8u) & ~0xfu);
                        rpL1ss = dbi.rd(ecap + 8u);
                        break;
                    }
                    ecap = (hdr >> 20) & 0xffcu;
                }
                kprintf("XGPU XWIFI PCIE_TUNING parf_pm=%08x rp_dev=%08x rp_lnk=%08x rp_l1ss=%08x ep_dev=%08x ep_lnk=%08x ep_l1ss=%08x ol=%u/%u/%u/%u\n",
                    parf.rd(0x20u), rpDev, rpLnk, rpL1ss, epDev, epLnk, epL1ss,
                    gWifiOlRails[0].votedMv, gWifiOlRails[1].votedMv, gWifiOlRails[2].votedMv, gWifiOlRails[3].votedMv);
                kprintf("XGPU XWIFI PARF_INIT sys=%08x->%08x mhi=%08x->%08x halt=%08x->%08x q2a=%08x->%08x ns=%08x->%08x rp_bar=%08x/%08x\n",
                    parfSys0, parf.rd(0x00u), parfMhi0, parf.rd(0x174u),
                    parfHalt0, parf.rd(0x1a8u), parfQ2a0, parf.rd(0x1acu),
                    parfNs0, parf.rd(0x3d4u), dbi.rd(0x10u), dbi.rd(0x14u));
                kprintf("XGPU XWIFI DBI_INIT plk=%08x lws=%08x msi=%08x misc1=%08x coh3=%08x ctl2=%08x\n",
                    dbi.rd(0x710u), dbi.rd(0x80cu), dbi.rd(0x820u), dbi.rd(0x8bcu), dbi.rd(0x8e8u), rpCtl2);
                static_assert(sizeof(WifiRasDes) == 52u, "ras des size");
            }
            WifiRasDes rasRc = {}, rasEp = {};
            wifiRasArm(&dbi, rasRc);
            wifiRasArm(&conf, rasEp);
            gWifiRasRc = &rasRc;
            gWifiRasEp = &rasEp;
            kprintf("XGPU XWIFI RAS_ARM rc=%x/%x ep=%x/%x\n",
                rasRc.at, rasRc.on, rasEp.at, rasEp.on);
            kprintf("XGPU XWIFI S2B_CAPS pcie=%x msi=%x bar=%p mapSz=%llx dma=%uMiB\n",
                gWifiPcieCap, gWifiMsiCap, mhi.va(), (unsigned long long)mapSz, dmaBytes >> 20);
            if (!gWifiPcieCap || !gWifiMsiCap || !mhi.va()) {
                kprintf("XGPU XWIFI FAIL step=caps\n");
                goto done;
            }
            wifiLogLink("caps");

            gWifiStartMs = wifiNowMs();
            static const struct nw_lx_platform plat = {
                wifiNowMs, wifiSleepMs, wifiPlatPoll, wifiPlatLog, wifiPlatHalt,
                wifiPlatAlloc, wifiPlatFree, wifiArenaAlloc, wifiArenaFree, wifiDmaMap, wifiDmaSync,
                wifiFwGet, wifiNowNs, wifiNowNs, wifiBusyDelayUs, nullptr, nullptr,
            };
            static struct nw_board board;
            board.bar = mhi.va();
            board.bar_len = size_t(mapSz);
            board.device_id = uint16_t((epId >> 16) & 0xffffu);
            board.msi_cap = uint16_t(gWifiMsiCap);
            board.irq_base = 1000;
            board.cfg_read = wifiCfgRead;
            board.cfg_write = wifiCfgWrite;
            board.msi_target = wifiMsiTarget;
            board.map_phys = nullptr;
            board.diagnostics = 0u;

            const bool systemInterface = xwf == 5u;
            if (systemInterface && !xuanyuan_wifi_publish_net) {
                kprintf("XGPU XWIFI IF unavailable\n");
                goto done;
            }
            static const struct nw_control_transport ctrlTransport = {
                nullptr, wifiCtrlSend, wifiCtrlWake,
            };
            // cfg80211 binds the transport during startup even without a private client.
            const int ctrlSetRc = nw_wifi_control_transport_set(&ctrlTransport);
            kprintf("XGPU XWIFI CTRL_SET rc=%d\n", ctrlSetRc);
            if (ctrlSetRc != NW_CONTROL_OK) goto done;
            gWifiMhi = &mhi;
            nw_wifi_set_platform(&plat);
            const int startRc = nw_wifi_start(&plat, &board);
            nw_wifi_irq_mode(0);
            kprintf("XGPU XWIFI START rc=%d stage=%u err=%d scans=%u bss=%u\n",
                startRc, nw_wifi_stats.stage, nw_wifi_stats.last_err,
                nw_wifi_stats.scans, nw_wifi_stats.bss_seen);
            wifiLogLink("start");
            wifiLogMhiBar("start");
            if (startRc != 0) {
                uint32_t flt[8] = {};
                const int ok = (native_ufs_extra_fault != nullptr) ? native_ufs_extra_fault(flt) : 0;
                kprintf("XGPU XWIFI START_FAIL rc=%d smmu ok=%d gfsr=%x fsr=%x far=%08x%08x fsynr=%x bank=%u\n",
                    startRc, ok, flt[0], flt[1], flt[3], flt[2], flt[4], flt[6]);
                goto done;
            }

            bool ctrlAttached = false;
            bool infoSent = false;
            bool channelsRequested = false;
            bool scanSweepFinished = false;
            bool scanInFlight = false;
            bool smmuLogged = false;
            bool publishAttempted = false;
            unsigned lastSystemScans = 0u;
            uint64_t ctrlSession = 0ull;
            int nextChannel = 0;
            int scansCompleted = 0;
            uint32_t scanFrequency = 0u;
            uint64_t scanDeadline = 0ull;
            uint64_t nextScanAt = 0ull;
            uint64_t nextStatMs = wifiNowMs() + 3000ull;
            uint64_t busySinceUs = 0ull;
            unsigned nextDiagPacket = 0u;
            size_t nextDiagOffset = 0u;
            uint64_t nextDiagAt = 0ull;
            if (translatedDma) {
                const int scanRc = nw_wifi_scan(nullptr, 0);
                kprintf("XGPU XWIFI DMA_SCAN rc=%d\n", scanRc);
            }
    for (unsigned iter = 0u;; ++iter) {
                if (translatedDma && native_ufs_wifi_dma_failed != nullptr && native_ufs_wifi_dma_failed()) {
                    const uint32_t command = conf.rd(0x04u);
                    conf.wr(0x04u, (command & 0xffffu) & ~4u);
                    uint32_t flt[8] = {};
                    const int ok = native_ufs_extra_fault(flt);
                    kprintf("XGPU XWIFI DMA_QUARANTINE bme=%u status=%d global=%x fsr=%x far=%08x%08x bank=%u\n",
                            !!(conf.rd(0x04u) & 4u), ok, flt[0], flt[1], flt[3], flt[2], flt[6]);
                    // Keep the MMIO and every DMA buffer owned after a fault.
                    for (;;) IOSleep(1000);
                }
                const uint64_t t0 = wifiNowNs();
                const int busy = nw_wifi_step();
                const uint64_t t1 = wifiNowNs();
                if (!busy) {
                    busySinceUs = 0ull;
                    IOSleep(scanSweepFinished ? 20u : 2u);
                } else {
                    busySinceUs += (t1 - t0) / 1000ull;
                    if (busySinceUs >= 2000ull) {
                        busySinceUs = 0ull;
                        IOSleep(1);
                    }
                }
                const uint64_t nowMs = wifiNowMs();
                if (nowMs >= nextDiagAt) {
                    nextDiagAt = nowMs + 200u;
                    wifiLogDiagChunk(nextDiagPacket, nextDiagOffset);
                }
                if (nw_wifi_stats.stage >= 4u && !ctrlAttached) {
                    wifiLogLink("stage4");
                    wifiLogMhiBar("stage4");
                    const int arc = nw_wifi_control_attach(&ctrlSession);
                    ctrlAttached = (arc == 0);
                    kprintf("XGPU XWIFI CTRL_ATTACH rc=%d sess=%llu\n", arc, (unsigned long long)ctrlSession);
                    if (ctrlAttached && !infoSent) {
                        infoSent = true;
                        const int irc = wifiSendCtrlReq(NW_CONTROL_INFO, ctrlSession, 0ull);
                        kprintf("XGPU XWIFI CTRL_INFO_REQ rc=%d\n", irc);
                    }
                }
                const uint64_t curGen = __atomic_load_n(&gWifiCtrlGen, __ATOMIC_ACQUIRE);
                if (systemInterface && curGen != 0ull && !publishAttempted) {
                    publishAttempted = true;
                    const int publishRc = xuanyuan_wifi_publish_net();
                    kprintf("XGPU XWIFI IF_PUBLISH rc=%d\n", publishRc);
                }
                // The Settings interface submits scans through wifid. The
                // private diagnostic sweep is for the standalone probe modes.
                if (!systemInterface && curGen != 0ull && !channelsRequested && nowMs >= nextScanAt) {
                    const int rc = wifiSendCtrlReq(NW_CONTROL_GET_CHANNELS, ctrlSession, curGen);
                    kprintf("XGPU XWIFI CTRL_CHANNELS_REQ rc=%d\n", rc);
                    channelsRequested = (rc == 0);
                    nextScanAt = nowMs + 250u;
                }
                const int channelCount = __atomic_load_n(&gWifiProbeChannelCount, __ATOMIC_ACQUIRE);
                if (!systemInterface && !scanSweepFinished && channelCount >= 0) {
                    const int result = __atomic_exchange_n(&gWifiScanResult, -1, __ATOMIC_ACQ_REL);
                    if (scanInFlight && (result >= 0 || nowMs >= scanDeadline)) {
                        const int status = result >= 0 ? result : NW_CONTROL_TIMED_OUT;
                        kprintf("XGPU XWIFI SCAN_CHANNEL_DONE freq=%u status=%d\n", scanFrequency, status);
                        if (status == NW_CONTROL_OK) ++scansCompleted;
                        scanInFlight = false;
                        nextScanAt = nowMs + 250u;
                    }
                    if (!scanInFlight && nextChannel == channelCount) {
                        kprintf("XGPU XWIFI SCAN_SWEEP_DONE channels=%d completed=%d\n",
                            channelCount, scansCompleted);
                        wifiLogScanBss();
                        scanSweepFinished = true;
                    } else if (!scanInFlight && nowMs >= nextScanAt) {
                        scanFrequency = gWifiProbeChannels[nextChannel++];
                        const int rc = wifiSendCtrlReq(NW_CONTROL_SCAN, ctrlSession, curGen, scanFrequency);
                        kprintf("XGPU XWIFI SCAN_CHANNEL_REQ freq=%u rc=%d\n", scanFrequency, rc);
                        scanInFlight = (rc == 0);
                        scanDeadline = nowMs + 25000u;
                        nextScanAt = nowMs + 250u;
                    }
                }
                if (nowMs >= nextStatMs) {
                    nextStatMs = nowMs + 5000ull;
                    if (systemInterface && nw_wifi_stats.scans != lastSystemScans) {
                        lastSystemScans = nw_wifi_stats.scans;
                        wifiLogScanBss();
                    }
                    kprintf("XGPU XWIFI STAT t=%ums stage=%u scans=%u bss=%u err=%d dma=%zuK/%zuK fail=%u where=%llu/%llx/%llu\n",
                        uint32_t(nowMs - gWifiStartMs), nw_wifi_stats.stage, nw_wifi_stats.scans,
                        nw_wifi_stats.bss_seen, nw_wifi_stats.last_err,
                        gWifiArena.used >> 10, gWifiArena.peak >> 10, gWifiArena.failures,
                        (unsigned long long)nw_wifi_where[0], (unsigned long long)nw_wifi_where[1],
                        (unsigned long long)nw_wifi_where[2]);
                    if (!smmuLogged && (nw_wifi_stats.last_err != 0 || (nowMs - gWifiStartMs) >= 25000ull)) {
                        smmuLogged = true;
                        if (native_ufs_wifi_dma_observe && (native_ufs_extra_stream & 0x80000000u))
                            native_ufs_wifi_dma_observe();
                        uint32_t flt[8] = {};
                        const int ok = (native_ufs_extra_fault != nullptr) ? native_ufs_extra_fault(flt) : 0;
                        kprintf("XGPU XWIFI SMMU_FLT ok=%d gfsr=%x fsr=%x far=%08x%08x fsynr=%x sctlr=%x bank=%u\n",
                            ok, flt[0], flt[1], flt[3], flt[2], flt[4], flt[5], flt[6]);
                    }
                }
            }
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
    gWifiDrv2 = nullptr;
    gWifiDbi = nullptr;
    gWifiParf = nullptr;
    gWifiConf = nullptr;
    gWifiMhi = nullptr;
    gWifiTlmm = nullptr;
    gWifiRasRc = nullptr;
    gWifiRasEp = nullptr;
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

def replace_probe(old, new):
    global probe_text
    assert probe_text.count(old) == 1, old
    probe_text = probe_text.replace(old, new, 1)

include_anchor = '#include "XuanyuanGpuInputs.h"\n'
replace_probe(include_anchor, include_anchor + '#include "TouchCommV1.h"\n')
replace_probe(
    'constexpr unsigned StackshotBlock = 4096;\n',
    'constexpr unsigned StackshotBlock = 4096;\n'
    'constexpr uint64_t StackshotFlags = STACKSHOT_KCDATA_FORMAT | STACKSHOT_THREAD_WAITINFO |\n'
    '    STACKSHOT_SAVE_LOADINFO | STACKSHOT_GET_DQ | STACKSHOT_TRYLOCK | STACKSHOT_NO_IO_STATS;\n',
)
replace_probe(
    '    const uint64_t flags = STACKSHOT_KCDATA_FORMAT | STACKSHOT_THREAD_WAITINFO |\n'
    '        STACKSHOT_SAVE_LOADINFO | STACKSHOT_GET_DQ | STACKSHOT_TRYLOCK | STACKSHOT_NO_IO_STATS;\n',
    '',
)
replace_probe('        flags, 0, 0, &bytes);\n', '        StackshotFlags, 0, 0, &bytes);\n')
replace_probe(
    'static_assert(sizeof(StackshotHeader) == StackshotBlock, "stackshot block layout");\n',
    'static_assert(sizeof(StackshotHeader) == StackshotBlock, "stackshot block layout");\n'
    '// The normal stackshot mode and Settings replay are mutually exclusive.\n'
    'alignas(StackshotBlock) StackshotHeader xy_stackshot_header;\n',
)
replace_probe(
    '    alignas(StackshotBlock) static StackshotHeader header;\n',
    '    auto &header = xy_stackshot_header;\n',
)
replace_probe(
    'int xy_stackshot_persist(StackshotHeader &header, const uint8_t *buffer, unsigned slot)\n',
    'int xy_stackshot_persist(StackshotHeader &header, const uint8_t *buffer, unsigned base)\n',
)
replace_probe('    const unsigned base = StackshotBase + slot * StackshotStride;\n', '')
replace_probe(
    '        persist = xy_stackshot_persist(header, buffer, phase);\n',
    '        persist = xy_stackshot_persist(header, buffer, StackshotBase + phase * StackshotStride);\n',
)
replace_probe(
    'static int xy_shot_write(unsigned slot)\n'
    '{\n'
    '    if (slot == 0 && xy_stackshot_mode()) return -7;\n'
    '    if (!native_ufs_log_write || !native_ufs_log_sync) return -1;\n'
    '    if (slot > 2u) return -6;\n',
    'static int xy_shot_write_at(unsigned scale, uint64_t headerBase)\n'
    '{\n'
    '    if (!native_ufs_log_write || !native_ufs_log_sync) return -1;\n',
)
replace_probe(
    '    static const unsigned scaleOf[3] = {1u, 2u, 4u};\n'
    '    static const uint64_t headerBaseOf[3] = {2048ull, 6548ull, 7679ull};\n'
    '    static const uint64_t pixelBaseOf[3] = {2049ull, 6549ull, 7680ull};\n'
    '    const unsigned scale = scaleOf[slot];\n'
    '    const uint64_t headerBase = headerBaseOf[slot];\n'
    '    const uint64_t pixelBase = pixelBaseOf[slot];\n',
    '    const uint64_t pixelBase = headerBase + 1u;\n',
)
replace_probe(
    '    const uint64_t pixelBlocks = hdr.bytes / 4096ull;\n'
    '    if (!native_ufs_log_write(headerBase, 1, &hdr)) return -4;\n',
    '    const uint64_t pixelBlocks = (hdr.bytes + 4095u) / 4096u;\n'
    '    const uint64_t pixelCount = hdr.bytes / sizeof(uint32_t);\n'
    '    // The rolling logger can already own the window. Each write also checks its bounds.\n'
    '    if (blocks && pixelBase + pixelBlocks > blocks) return -4;\n',
)
replace_probe(
    '                if (scale == 1u) {\n',
    '                if (index >= pixelCount) {\n'
    '                    value = 0u;\n'
    '                } else if (scale == 1u) {\n',
)
replace_probe(
    '    native_ufs_log_sync();\n'
    '    return 0;\n'
    '}\n\n'
    'extern "C" int xuanyuan_shot_quarter(void)\n',
    '    if (!native_ufs_log_sync() || !native_ufs_log_write(headerBase, 1, &hdr)) return -4;\n'
    '    return native_ufs_log_sync() ? 0 : -4;\n'
    '}\n\n'
    'static int xy_shot_write(unsigned slot)\n'
    '{\n'
    '    if (slot > 2u) return -6;\n'
    '    if (slot == 0 && xy_stackshot_mode()) return -7;\n'
    '    static constexpr unsigned scales[] = {1u, 2u, 4u};\n'
    '    static constexpr uint64_t block[] = {2048u, 6548u, 7679u};\n'
    '    return xy_shot_write_at(scales[slot], block[slot]);\n'
    '}\n\n'
    'extern "C" int xuanyuan_shot_quarter(void)\n',
)
replay_code = Path("/mnt/f/UniXNU/work-bh547/settings-ui-replay.inc").read_text()
replay_anchor = 'static void xy_diag_show(unsigned tick)\n'
replace_probe(replay_anchor, replay_code + '\n' + replay_anchor)
replace_probe(fix_call, fix_call + '        xy_ui_replay_tick(tick);\n')

wifi_hook = ("        const bool earlyWifi = tick >= 5u && [] {\n"
    "            uint32_t mode = 0;\n"
    "            return PE_parse_boot_argn(\"xwf\", &mode, sizeof(mode)) && mode == 5u;\n"
    "        }();\n" + wifi_hook.replace("if (tick == 8u)",
    "if (earlyWifi || xy_ui_stress_finished || tick == 8u)", 1))
replay_call = fix_call + "        xy_ui_replay_tick(tick);\n"
replace_probe(replay_call, replay_call + wifi_hook)
probe_path.write_text(probe_text, newline="\n")
print("Patched A830Probe.cpp with Stage 1 + Stage 2A Wi-Fi MhiBoot probe")

PY

if [[ -n "$BACKUP_ARMCPU" ]]; then
    python3 -B "$M/patch-armcpu-ipi.py" "$ARMCPU" "$PROBE"
fi

rm -f "$OBJ_BSD/DEVELOPMENT/systemcalls.o" "$OBJ_BSD/DEVELOPMENT/systemcalls.o.json" "$OBJ_BSD/DEVELOPMENT/systemcalls.d"

python3 - "$BTN" "$M/s3910-edge-events.inc" <<'PY'
from pathlib import Path
import sys

source, include = map(Path, sys.argv[1:])
text = source.read_text()
imports = '#include <pexpert/pexpert.h>\n'
primed = '    bool touchPrimed = false;\n'
submit = '        uint8_t report[TOUCH_HID_REPORT_BYTES] = {};\n'
assert text.count(imports) == text.count(primed) == text.count(submit) == 1
text = text.replace(imports, imports + '\n' + include.read_text() + '\n', 1)
text = text.replace(primed, primed + '    bool touchEdgeInstallAttempted = false;\n', 1)
text = text.replace(submit, """        if (!__atomic_exchange_n(&touchEdgeInstallAttempted, true, __ATOMIC_ACQ_REL)) {
            installTouchEdges(eventDriver);
        }
""" + submit, 1)
source.write_text(text, newline='\n')
PY


if [[ "${PAGE_FLIP_BUILD:-0}" == 1 ]]; then
    python3 -B "$M/patch-gop-pageflip.py" "$DISP" "$PROBE" "$XBL"
fi

UFS_CAND=/root/work/xuanyuan-24A446/tmp/bh547-ufs-wifi/libXuanyuanStorage.a EXTRA_LATE_ARCHIVE=/root/work/xuanyuan-24A446/tmp/bh547-ath12k/libAth12kWifi.a A830_THERMAL_LOOP=1 bash "$M/01-rebuild-with-cand.sh"
echo "WIFI-S2B REBUILD COMPLETE"
