#!/usr/bin/env bash
set -euo pipefail

M=/mnt/f/UniXNU/work-bh547
ROOT=/root/work/xuanyuan-24A446
SYSCALLS="$ROOT/out-xuanyuan/xuanyuan/ipados-27.0.1-24A446/xuanyuan_ipados27/tree/.cache/xnu-work/bsd/dev/arm/systemcalls.c"
PROBE="$ROOT/UniXNU-xuanyuan/package/24a446-adapters/A830Probe.cpp"
BTN="$ROOT/UniXNU-xuanyuan/package/24a446-adapters/XuanyuanButtonHid.cpp"
OBJ_BSD="$ROOT/out-xuanyuan/xuanyuan/ipados-27.0.1-24A446/xuanyuan_ipados27/tree/build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837/bsd"

ORIG_SYS_SHA="894f65aba715f4ef1d7039e69013889a44606e5c63951f6a4af2bcdd297736af"
ORIG_PROBE_SHA="f5f8fdfa5eec58f840d9f886291bb16592272100a29b00bce65219ae73212b7c"
ORIG_BTN_SHA="60b2d631b584e1c6fe206c954ad70fe87f8b08635acf2ea21b5aeffaa1705573"

BACKUP_SYS="$M/systemcalls.c.orig"
BACKUP_PROBE="$M/A830Probe.cpp.orig"
BACKUP_BTN="$M/XuanyuanButtonHid.cpp.orig"

test -f "$SYSCALLS"
test -f "$PROBE"
test -f "$BTN"

ACTUAL_SYS_SHA="$(sha256sum "$SYSCALLS" | awk '{print $1}')"
ACTUAL_PROBE_SHA="$(sha256sum "$PROBE" | awk '{print $1}')"
ACTUAL_BTN_SHA="$(sha256sum "$BTN" | awk '{print $1}')"
if [[ "$ACTUAL_SYS_SHA" != "$ORIG_SYS_SHA" ]]; then
    echo "FAIL: systemcalls.c SHA mismatch: $ACTUAL_SYS_SHA != $ORIG_SYS_SHA"
    exit 1
fi
if [[ "$ACTUAL_PROBE_SHA" != "$ORIG_PROBE_SHA" ]]; then
    echo "FAIL: A830Probe.cpp SHA mismatch: $ACTUAL_PROBE_SHA != $ORIG_PROBE_SHA"
    exit 1
fi
if [[ "$ACTUAL_BTN_SHA" != "$ORIG_BTN_SHA" ]]; then
    echo "FAIL: XuanyuanButtonHid.cpp SHA mismatch: $ACTUAL_BTN_SHA != $ORIG_BTN_SHA"
    exit 1
fi

cp "$SYSCALLS" "$BACKUP_SYS"
cp "$PROBE" "$BACKUP_PROBE"
cp "$BTN" "$BACKUP_BTN"

restore_all() {
    cp "$BACKUP_SYS" "$SYSCALLS"
    cp "$BACKUP_PROBE" "$PROBE"
    cp "$BACKUP_BTN" "$BTN"
    cmp "$BACKUP_SYS" "$SYSCALLS"
    cmp "$BACKUP_PROBE" "$PROBE"
    cmp "$BACKUP_BTN" "$BTN"
    local sys_sha probe_sha btn_sha
    sys_sha="$(sha256sum "$SYSCALLS" | awk '{print $1}')"
    probe_sha="$(sha256sum "$PROBE" | awk '{print $1}')"
    btn_sha="$(sha256sum "$BTN" | awk '{print $1}')"
    if [[ "$sys_sha" != "$ORIG_SYS_SHA" || "$probe_sha" != "$ORIG_PROBE_SHA" || "$btn_sha" != "$ORIG_BTN_SHA" ]]; then
        echo "FAIL: restore SHA mismatch sys=$sys_sha probe=$probe_sha btn=$btn_sha"
        exit 99
    fi
    rm -f "$OBJ_BSD/DEVELOPMENT/systemcalls.o" "$OBJ_BSD/DEVELOPMENT/systemcalls.o.json" "$OBJ_BSD/DEVELOPMENT/systemcalls.d"
    echo "Restored systemcalls.c ($sys_sha), A830Probe.cpp ($probe_sha), XuanyuanButtonHid.cpp ($btn_sha)"
}
trap restore_all EXIT

python3 - "$SYSCALLS" "$PROBE" "$BTN" <<'PY'
from pathlib import Path
import sys

# 1. Patch systemcalls.c (KMSG-first, cap=4096u, max=32, spill=k)
sys_path = Path(sys.argv[1])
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
sys_path.write_text(sys_text, newline="\n")

# 2. Patch XuanyuanButtonHid.cpp (add Consumer Usage 0x40 Menu/Home + xuanyuan_home_button_tap)
btn_path = Path(sys.argv[3])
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

tap_anchor = 'extern "C" bool xuanyuan_powerkey_probe_tap(void)\n'
home_fn = '''extern "C" bool xuanyuan_home_button_tap(void)
{
    if (!g_button || (!g_button->bound() && !g_button->ensureBound()))
        return false;
    const IOReturn down = g_button->emit(keyHome);
    IOSleep(85);
    const IOReturn up = g_button->emit(0);
    kprintf("XGPU ANIM HOMEKEY down=%08x up=%08x\\n", down, up);
    return down == kIOReturnSuccess && up == kIOReturnSuccess;
}

'''
assert btn_text.count(tap_anchor) == 1
btn_text = btn_text.replace(tap_anchor, home_fn + tap_anchor, 1)
btn_path.write_text(btn_text, newline="\n")

# 3. Patch A830Probe.cpp with adaptive icon detect, home-bar probe, 125 Hz swipe, Home-key fallback
probe_path = Path(sys.argv[2])
probe_text = probe_path.read_text()

inc_anchor = '#include "XuanyuanGpuInputs.h"\n'
assert probe_text.count(inc_anchor) == 1
probe_text = probe_text.replace(inc_anchor, inc_anchor + '#include "DesktopSwipeReport.h"\n', 1)

fixture_anchor = 'extern "C" bool xuanyuan_desktop_fixture_swipe(void);\n'
anim_code = '''extern "C" bool xuanyuan_touch_hid_ready(void);
extern "C" bool xuanyuan_touch_hid_submit(const touch_v1_frame *frame);
extern "C" bool xuanyuan_home_button_tap(void);
extern "C" volatile uint64_t (*native_legacy_ring)[2];
extern "C" volatile uint32_t native_legacy_ring_cap, native_legacy_ring_count;
extern "C" volatile uint32_t native_adreno_export_stats[4];

static void xy_anim_dump_mtab(const char *phase, bool allRows)
{
    kprintf("XGPU ANIM %s EXP pieces=%u ref=%u gen=%u total=%u\\n",
        phase,
        __atomic_load_n(&native_adreno_export_stats[0], __ATOMIC_RELAXED),
        __atomic_load_n(&native_adreno_export_stats[1], __ATOMIC_RELAXED),
        __atomic_load_n(&native_adreno_export_stats[2], __ATOMIC_RELAXED),
        __atomic_load_n(&native_adreno_export_stats[3], __ATOMIC_RELAXED));
    for (unsigned i = 0; i < 48u; ++i) {
        char row[96] = {};
        memcpy(row, native_adreno_metal_rows[i], sizeof(row) - 1);
        if (!row[0]) continue;
        if (allRows || !strncmp(row, "T ", 2) || !strncmp(row, "SH", 2) || !strncmp(row, "PR", 2) || !strncmp(row, "PG", 2))
            kprintf("XGPU ANIM %s MTAB r%u %s\\n", phase, i, row);
    }
}

static uint64_t xy_anim_now_us(void)
{
    uint64_t ns = 0;
    absolutetime_to_nanoseconds(mach_absolute_time(), &ns);
    return ns / 1000ULL;
}

static uint32_t xy_anim_fast_hash(void)
{
    const uint64_t va = native_legacy_gop_virtual;
    const uint32_t w = native_legacy_gop_width ? native_legacy_gop_width : 1440u;
    const uint32_t h = native_legacy_gop_height ? native_legacy_gop_height : 3200u;
    if (!va || !w || !h)
        return 0u;
    const volatile uint32_t *src = (const volatile uint32_t *)(uintptr_t)va;
    uint32_t hash = 2166136261u;
    for (unsigned gy = 0; gy < 16u; ++gy) {
        const uint32_t y = (uint32_t)(((uint64_t)h * (gy * 2u + 1u)) / 32u);
        for (unsigned gx = 0; gx < 16u; ++gx) {
            const uint32_t x = (uint32_t)(((uint64_t)w * (gx * 2u + 1u)) / 32u);
            const uint32_t v = src[(uint64_t)y * w + x];
            hash = (hash ^ (v & 0x00FFFFFFu)) * 16777619u;
        }
    }
    return hash;
}

static void xy_anim_find_settings(unsigned *outX, unsigned *outY)
{
    const uint64_t va = native_legacy_gop_virtual;
    const uint32_t w = native_legacy_gop_width ? native_legacy_gop_width : 1440u;
    const uint32_t h = native_legacy_gop_height ? native_legacy_gop_height : 3200u;
    unsigned minX = 0xFFFFFFFFu, maxX = 0u, minY = 0xFFFFFFFFu, maxY = 0u, cnt = 0u;
    if (va && w == 1440u && h == 3200u) {
        const volatile uint32_t *src = (const volatile uint32_t *)(uintptr_t)va;
        for (unsigned y = 100u; y <= 520u; y += 4u) {
            for (unsigned x = 760u; x <= 940u; x += 4u) {
                const uint32_t v = src[(uint64_t)y * w + x];
                const int r = (int)((v >> 16) & 0xFFu);
                const int g = (int)((v >> 8) & 0xFFu);
                const int b = (int)(v & 0xFFu);
                const int drg = r > g ? r - g : g - r;
                const int drb = r > b ? r - b : b - r;
                if (r > 180 && g > 180 && b > 180 && drg <= 12 && drb <= 12) {
                    if (x < minX) minX = x;
                    if (x > maxX) maxX = x;
                    if (y < minY) minY = y;
                    if (y > maxY) maxY = y;
                    ++cnt;
                }
            }
        }
    }
    if (cnt >= 10u && maxX >= minX && maxY >= minY) {
        *outX = (minX + maxX) / 2u;
        *outY = (minY + maxY) / 2u;
    } else {
        *outX = 845u;
        *outY = 328u;
    }
    kprintf("XGPU ANIM ICON x=%u y=%u n=%u\\n", *outX, *outY, cnt);
}

static void xy_anim_probe_homebar(const char *tag)
{
    const uint64_t va = native_legacy_gop_virtual;
    const uint32_t w = native_legacy_gop_width ? native_legacy_gop_width : 1440u;
    const uint32_t h = native_legacy_gop_height ? native_legacy_gop_height : 3200u;
    if (!va || w != 1440u || h != 3200u)
        return;
    const volatile uint32_t *src = (const volatile uint32_t *)(uintptr_t)va;
    unsigned dark = 0u, minLuma = 255u, atY = 0u;
    for (unsigned y = 3150u; y <= 3196u; y += 2u) {
        for (unsigned x = 520u; x <= 920u; x += 8u) {
            const uint32_t v = src[(uint64_t)y * w + x];
            const unsigned r = (v >> 16) & 0xFFu, g = (v >> 8) & 0xFFu, b = v & 0xFFu;
            const unsigned luma = (r + g + b) / 3u;
            if (luma < minLuma) {
                minLuma = luma;
                atY = y;
            }
            if (luma < 150u)
                ++dark;
        }
    }
    kprintf("XGPU ANIM HOMEBAR %s dark=%u minLuma=%u atY=%u\\n", tag, dark, minLuma, atY);
}

static bool xy_anim_tap(unsigned x, unsigned y)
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

static bool xy_anim_fast_swipe(void)
{
    if (!xuanyuan_touch_hid_ready())
        return false;
    touch_v1_frame active = {};
    constexpr unsigned finger = 7u;
    constexpr unsigned moves = 30u;
    active.objects = 1u;
    active.contacts = 1u;
    active.active_mask = 1u << finger;
    auto &contact = active.contact[finger];
    contact.active = 1u;
    contact.classification = 1u;
    contact.x = 719u;
    unsigned sent = 0u;
    for (unsigned step = 0u; step <= moves; ++step) {
        contact.y = 3198u - (3198u - 1850u) * step / moves;
        if (!xuanyuan_touch_hid_submit(&active))
            break;
        ++sent;
        IOSleep(8);
    }
    touch_v1_frame empty = {};
    const bool rel = sent && xuanyuan_touch_hid_submit(&empty);
    kprintf("XGPU ANIM FASTSWIPE sent=%u rel=%u\\n", sent, rel ? 1u : 0u);
    return sent == moves + 1u && rel;
}

static void xy_anim_report(const char *phase, uint32_t r0, uint32_t r1, uint64_t t0, uint64_t t1,
    uint64_t subm0, uint64_t subm1, uint64_t gcmp0, uint64_t gcmp1,
    unsigned chg, unsigned firstMs, unsigned lastMs, uint32_t h0, uint32_t hEnd)
{
    const uint32_t cap = native_legacy_ring_cap;
    uint64_t ts[240];
    uint32_t nFrames = 0, valN = 0, retN = 0, blankN = 0;
    if (native_legacy_ring && cap > 0u) {
        if (r1 - r0 > cap)
            r0 = r1 - cap;
        for (uint32_t idx = r0; idx < r1; ++idx) {
            const uint64_t tUs = native_legacy_ring[idx & (cap - 1u)][0];
            const uint64_t word = native_legacy_ring[idx & (cap - 1u)][1];
            const unsigned ev = (unsigned)(word >> 56);
            if (ev == 1u) ++valN;
            else if (ev == 6u) ++retN;
            else if (ev == 8u) ++blankN;
            else if (ev == 7u && nFrames < 240u) ts[nFrames++] = tUs;
        }
    }
    uint32_t dts[240] = {};
    uint32_t sorted[240] = {};
    uint32_t nDt = 0, ok = 0, d1 = 0, d2 = 0, jank = 0;
    uint32_t minMs = 0, maxMs = 0, coreN = 0, coreOk = 0, coreD1 = 0, coreD2 = 0, coreJank = 0, coreMaxMs = 0;
    for (uint32_t i = 1u; i < nFrames; ++i) {
        const uint64_t dUs = ts[i] >= ts[i - 1u] ? (ts[i] - ts[i - 1u]) : 0ULL;
        const uint32_t ms = (uint32_t)((dUs + 500ULL) / 1000ULL);
        dts[nDt] = ms;
        sorted[nDt] = ms;
        ++nDt;
        if (i == 1u || ms < minMs) minMs = ms;
        if (ms > maxMs) maxMs = ms;
        if (dUs <= 20000ULL) ++ok;
        else if (dUs <= 36000ULL) ++d1;
        else if (dUs <= 55000ULL) ++d2;
        else ++jank;
        if (ts[i] <= t0 + 1500000ULL) {
            ++coreN;
            if (ms > coreMaxMs) coreMaxMs = ms;
            if (dUs <= 20000ULL) ++coreOk;
            else if (dUs <= 36000ULL) ++coreD1;
            else if (dUs <= 55000ULL) ++coreD2;
            else ++coreJank;
        }
    }
    for (uint32_t i = 0; i < nDt; ++i) {
        for (uint32_t j = i + 1u; j < nDt; ++j) {
            if (sorted[j] < sorted[i]) {
                uint32_t tmp = sorted[i];
                sorted[i] = sorted[j];
                sorted[j] = tmp;
            }
        }
    }
    const uint32_t p50 = nDt ? sorted[nDt / 2u] : 0u;
    const uint32_t p95 = nDt ? sorted[(nDt * 95u) / 100u] : 0u;
    const uint32_t durMs = (uint32_t)((t1 - t0) / 1000ULL);
    const uint32_t spanMs = (nFrames >= 2u && ts[nFrames - 1u] > ts[0]) ? (uint32_t)((ts[nFrames - 1u] - ts[0]) / 1000ULL) : durMs;
    const uint32_t fps10 = (spanMs > 0u && nFrames >= 2u) ? (uint32_t)(((uint64_t)(nFrames - 1u) * 10000ULL) / spanMs) : 0u;

    kprintf("XGPU ANIM %s total=%u dur=%u val=%u ret=%u fps10=%u ok=%u d1=%u d2=%u jank=%u min=%u p50=%u p95=%u max=%u blank=%u\\n",
        phase, nFrames, durMs, valN, retN, fps10, ok, d1, d2, jank, minMs, p50, p95, maxMs, blankN);
    kprintf("XGPU ANIM %s CORE1500 n=%u ok=%u d1=%u d2=%u jank=%u max=%u subm=%llu gcmp=%llu chg=%u first=%u last=%u h=%08x->%08x\\n",
        phase, coreN, coreOk, coreD1, coreD2, coreJank, coreMaxMs,
        (unsigned long long)(subm1 - subm0), (unsigned long long)(gcmp1 - gcmp0),
        chg, firstMs, lastMs, h0, hEnd);
    {
        const auto &st = adreno830_status;
        const uint64_t aux0 = __atomic_load_n(&st.aux[0], __ATOMIC_RELAXED);
        kprintf("XGPU ANIM %s DCVS mhz=%u lvl=%u bus=%u votes=%u fail=%u busy=%u ceil=%u temp=%u\\n",
            phase,
            __atomic_load_n(&st.mhz, __ATOMIC_RELAXED),
            __atomic_load_n(&st.gmu_level, __ATOMIC_RELAXED),
            __atomic_load_n(&st.bus_level, __ATOMIC_RELAXED),
            __atomic_load_n(&st.votes, __ATOMIC_RELAXED),
            __atomic_load_n(&st.vote_failures, __ATOMIC_RELAXED),
            __atomic_load_n(&st.busy_permille, __ATOMIC_RELAXED),
            uint32_t((aux0 >> 16) & 0xffff),
            uint32_t(aux0 >> A830StatusTempShift));
    }
    xy_anim_dump_mtab(phase, false);
    for (uint32_t chunk = 0; chunk < 3u && chunk * 20u < nDt; ++chunk) {
        char line[160] = {};
        unsigned pos = 0;
        const uint32_t endIdx = (chunk * 20u + 20u < nDt) ? (chunk * 20u + 20u) : nDt;
        for (uint32_t i = chunk * 20u; i < endIdx && pos + 8u < sizeof(line); ++i) {
            int written = snprintf(line + pos, sizeof(line) - pos, i == chunk * 20u ? "%u" : ",%u", dts[i]);
            if (written > 0) pos += (unsigned)written;
        }
        kprintf("XGPU ANIM %s DT%u %s\\n", phase, chunk, line);
    }
}

// mode: 0 = tap, 1 = fast bottom swipe, 2 = HID Home button
static void xy_anim_poll_and_report(const char *phase, unsigned mode, unsigned tapX, unsigned tapY,
    unsigned waitMs, int shotSlot, bool forceShot, bool probeHome, unsigned *outChg, uint32_t *outEndHash)
{
    const uint32_t r0 = native_legacy_ring ? __atomic_load_n(&native_legacy_ring_count, __ATOMIC_RELAXED) : 0u;
    const uint64_t t0 = xy_anim_now_us();
    const uint64_t subm0 = adreno830_status.submits;
    const uint64_t gcmp0 = native_gop_gpu_completions;
    const uint32_t h0 = xy_anim_fast_hash();
    bool ok = false;
    if (mode == 0u) ok = xy_anim_tap(tapX, tapY);
    else if (mode == 1u) ok = xy_anim_fast_swipe();
    else ok = xuanyuan_home_button_tap();
    uint32_t prev = h0;
    unsigned chg = 0, firstMs = 0, lastMs = 0;
    const unsigned steps = waitMs / 50u;
    for (unsigned s = 1u; s <= steps; ++s) {
        IOSleep(50);
        if (probeHome && s == 24u)
            xy_anim_probe_homebar("OPEN1200");
        const uint32_t cur = xy_anim_fast_hash();
        if (cur != prev) {
            const unsigned elapsed = (unsigned)((xy_anim_now_us() - t0) / 1000ULL);
            if (!chg) firstMs = elapsed;
            lastMs = elapsed;
            ++chg;
            prev = cur;
        }
    }
    const uint32_t r1 = native_legacy_ring ? __atomic_load_n(&native_legacy_ring_count, __ATOMIC_RELAXED) : 0u;
    const uint64_t t1 = xy_anim_now_us();
    const uint64_t subm1 = adreno830_status.submits;
    const uint64_t gcmp1 = native_gop_gpu_completions;
    kprintf("XGPU ANIM %s input=%u\\n", phase, ok ? 1u : 0u);
    xy_anim_report(phase, r0, r1, t0, t1, subm0, subm1, gcmp0, gcmp1, chg, firstMs, lastMs, h0, prev);
    if (shotSlot > 0 && (forceShot || chg > 0u)) {
        const int rc = xy_shot_write((unsigned)shotSlot);
        kprintf("XGPU ANIM %s SHOT slot=%d rc=%d\\n", phase, shotSlot, rc);
    }
    if (outChg) *outChg = chg;
    if (outEndHash) *outEndHash = prev;
}

static void xy_settings_anim_tick(unsigned tick)
{
    unsigned enabled = 0;
    if (!PE_parse_boot_argn("xy-swipe", &enabled, sizeof(enabled)) || enabled != 1u)
        return;
    static unsigned gTapX = 845u, gTapY = 328u;
    static uint32_t gHomeHash = 0u;
    static bool gEdgeExited = false;
    unsigned chg = 0u;
    uint32_t endH = 0u;
    if (tick == 9u) {
        xy_anim_dump_mtab("PRE_OPEN", true);
        gHomeHash = xy_anim_fast_hash();
        xy_anim_find_settings(&gTapX, &gTapY);
        xy_anim_poll_and_report("COLD_OPEN", 0u, gTapX, gTapY, 3500u, 1, true, true, &chg, &endH);
    } else if (tick == 10u) {
        xy_anim_poll_and_report("EDGE_EXIT", 1u, 0u, 0u, 3000u, 2, false, false, &chg, &endH);
        gEdgeExited = (endH == gHomeHash || chg >= 5u);
    } else if (tick == 11u) {
        if (!gEdgeExited)
            xy_anim_poll_and_report("HOMEKEY_EXIT", 2u, 0u, 0u, 3000u, 2, true, false, &chg, &endH);
        else
            xy_anim_poll_and_report("WARM_OPEN", 0u, gTapX, gTapY, 3000u, 1, false, false, &chg, &endH);
    } else if (tick == 12u) {
        if (!gEdgeExited)
            xy_anim_poll_and_report("WARM_OPEN", 0u, gTapX, gTapY, 3000u, 1, false, false, &chg, &endH);
        else
            xy_anim_poll_and_report("WARM_EXIT", 1u, 0u, 0u, 3000u, 2, false, false, &chg, &endH);
    } else if (tick == 13u && !gEdgeExited) {
        xy_anim_poll_and_report("WARM_HOMEKEY_EXIT", 2u, 0u, 0u, 3000u, 2, false, false, &chg, &endH);
    } else if (tick == 15u) {
        xy_anim_dump_mtab("POST_EXPORT", true);
    }
}
'''

assert probe_text.count(fixture_anchor) == 1
probe_text = probe_text.replace(fixture_anchor, fixture_anchor + anim_code, 1)

call_anchor = '        xy_desktop_fixture_tick(tick, nz, x0, y0, x1, y1);\n'
assert probe_text.count(call_anchor) == 1
probe_text = probe_text.replace(call_anchor, call_anchor + '        xy_settings_anim_tick(tick);\n', 1)

probe_path.write_text(probe_text, newline="\n")
print("Patched systemcalls.c, XuanyuanButtonHid.cpp, and A830Probe.cpp successfully")
PY

rm -f "$OBJ_BSD/DEVELOPMENT/systemcalls.o" "$OBJ_BSD/DEVELOPMENT/systemcalls.o.json" "$OBJ_BSD/DEVELOPMENT/systemcalls.d"
bash "$M/01-rebuild.sh"
echo "ANIM REBUILD COMPLETE"
