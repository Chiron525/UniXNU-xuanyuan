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

BL_VERIFY_TEST="${BL_VERIFY_TEST:-1}"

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
PY

rm -f "$OBJ_BSD/DEVELOPMENT/systemcalls.o" "$OBJ_BSD/DEVELOPMENT/systemcalls.o.json" "$OBJ_BSD/DEVELOPMENT/systemcalls.d"
A830_THERMAL_LOOP=1 bash "$M/01-rebuild.sh"
echo "BL-MIN REBUILD COMPLETE"
