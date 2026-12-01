#!/usr/bin/env bash
set -uo pipefail
W=/mnt/c/Users/chiron/Documents/Codex/2026-11-21/15-ultra-xuanyuan-unixnu-24a446-c/work/bh227
M=/mnt/f/UniXNU/work-bh547
M542=/mnt/f/UniXNU/work-bh542
BASE=/mnt/f/UniXNU/xuanyuan/work/ipados-27.0.1-24A446
STORAGE=$BASE/sm8750-boot/storage
NATIVE=$STORAGE/kernel.storage-runtime-adapters-native.macho
ROOT=/root/work/xuanyuan-24A446
V2=$ROOT/tmp/image4-device-full/v2-ipados27-bh227
V38=/root/work/xuanyuan-v38-irq-v44
export PATH="/opt/unixnu-linux/bin:/opt/unixnu-linux/llvm/bin:$PATH"
export TMPDIR="$ROOT/tmp" PYTHONDONTWRITEBYTECODE=1
export A830_SKIP_SOURCES=""

CAND=/root/work/xuanyuan-24A446/tmp/bh547-ufs-fast/libXuanyuanStorage.a
ARCH=/root/work/xuanyuan-24A446/storage-24A446-runtime/libXuanyuanStorage.a
REF=$STORAGE/libXuanyuanStorageRuntime.a
test -s "$CAND"
cmp "$ARCH" "$REF"
cp "$ARCH" "$M/before-libXuanyuanStorage.a"
restore_archive() {
    cp "$M/before-libXuanyuanStorage.a" "$ARCH"
    cp "$M/before-libXuanyuanStorage.a" "$REF"
    cmp "$ARCH" "$REF"
}
trap restore_archive EXIT
cp "$CAND" "$ARCH"
cp "$CAND" "$REF"
OLD_SHA=$(sha256sum "$NATIVE" | awk '{print $1}')
echo "native before: $OLD_SHA"

echo "=== step A: A830 late archive (fast, no S9 sleeps) ==="
export A830_SRC_DIR=/root/work/xuanyuan-24A446/tmp/a830-src24-bh547-fast
rm -rf "$A830_SRC_DIR"
cp -a /root/work/xuanyuan-24A446/tmp/a830-src24-persist "$A830_SRC_DIR"
python3 - "$A830_SRC_DIR" <<'PY'
import os
from pathlib import Path
import sys

src = Path(sys.argv[1])
pub = src / "NativeAdrenoPublish.cpp"
pub_text = pub.read_text()
count_pub = pub_text.count("    IOSleep(3000);\n")
assert count_pub == 4, f"expected 4 IOSleep(3000) in NativeAdrenoPublish.cpp, got {count_pub}"
pub_text = pub_text.replace("    IOSleep(3000);\n", "")
assert "IOSleep(3000)" not in pub_text
pub.write_text(pub_text, newline="\n")

start = src / "Adreno830Start.cpp"
start_text = start.read_text()
start_text = start_text.replace("    IOSleep(3000);\n", "")
assert "IOSleep(3000)" not in start_text
start.write_text(start_text, newline="\n")
print(f"Stripped {count_pub} IOSleep(3000) from NativeAdrenoPublish.cpp; 0 remain")

if os.environ.get("A830_THERMAL_LOOP") == "1":
    dcvs_path = src / "A830Dcvs.cpp"
    dcvs_text = dcvs_path.read_text()
    old_block = (
        "    if(annibale_) {\n"
        "        /* annibale (kernel-sequences 13, K90's processor rule applied to the GPU): hot at 70 C or without a usable reading\n"
    )
    new_block = (
        "    if(false && annibale_) {\n"
        "        /* annibale (kernel-sequences 13, K90's processor rule applied to the GPU): hot at 70 C or without a usable reading\n"
    )
    assert dcvs_text.count(old_block) == 1, "sampleThermal annibale_ block missing or not unique"
    dcvs_text = dcvs_text.replace(old_block, new_block, 1)
    dcvs_path.write_text(dcvs_text, newline="\n")
    print("Enabled A830Dcvs thermalLoop (95C target / 525MHz floor / 105C emergency)")

if os.environ.get("A830_CACHE_EXPORT") == "1":
    pub_path = src / "NativeAdrenoPublish.cpp"
    pub_src = pub_path.read_text()
    old_stub = (
        'extern "C" int boot_log_export_put(uint32_t,uint32_t,uint32_t,const void *,uint32_t)\n'
        '{\n'
        '    return -1;\n'
        '}\n'
    )
    new_export = (
        'extern "C" uint64_t native_ufs_export_blocks(void);\n'
        'extern "C" int native_ufs_export_write(uint64_t rel, uint32_t blocks, const void *src);\n'
        'extern "C" int native_ufs_log_sync(void);\n'
        'extern "C" int boot_log_export_put(uint32_t generation,uint32_t total,uint32_t offset,const void *data,uint32_t size)\n'
        '{\n'
        '    static IOLock *gExpLock = nullptr;\n'
        '    static uint8_t gExpPage[4096];\n'
        '    static uint32_t gExpGen = 0, gExpTotal = 0, gExpOff = 0, gExpFill = 0, gExpBlk = 0, gExpMax = 0;\n'
        '    if (!data || !size || total <= 16u || total > (128u << 20) || offset > total || size > total - offset) return -1;\n'
        '    IOLock *lk = __atomic_load_n(&gExpLock, __ATOMIC_ACQUIRE);\n'
        '    if (!lk) {\n'
        '        IOLock *cand = IOLockAlloc();\n'
        '        if (!cand) return -1;\n'
        '        IOLock *expNull = nullptr;\n'
        '        if (!__atomic_compare_exchange_n(&gExpLock, &expNull, cand, false, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE)) {\n'
        '            IOLockFree(cand);\n'
        '            lk = expNull;\n'
        '        } else {\n'
        '            lk = cand;\n'
        '        }\n'
        '    }\n'
        '    IOLockLock(lk);\n'
        '    if (offset == 0u) {\n'
        '        const uint64_t eb = native_ufs_export_blocks();\n'
        '        const uint32_t need = (total + 4095u) / 4096u;\n'
        '        if (!eb || eb < need) { IOLockUnlock(lk); return -1; }\n'
        '        gExpGen = generation; gExpTotal = total; gExpOff = 0u; gExpFill = 0u; gExpBlk = 0u; gExpMax = (uint32_t)eb;\n'
        '    }\n'
        '    if (generation != gExpGen || total != gExpTotal || offset != gExpOff) {\n'
        '        IOLockUnlock(lk); return -1;\n'
        '    }\n'
        '    const uint8_t *p = static_cast<const uint8_t *>(data);\n'
        '    uint32_t left = size;\n'
        '    while (left > 0u) {\n'
        '        const uint32_t room = 4096u - gExpFill;\n'
        '        const uint32_t take = left < room ? left : room;\n'
        '        memcpy(gExpPage + gExpFill, p, take);\n'
        '        gExpFill += take; p += take; left -= take;\n'
        '        if (gExpFill == 4096u) {\n'
        '            if (gExpBlk >= gExpMax || !native_ufs_export_write(gExpBlk, 1u, gExpPage)) {\n'
        '                gExpTotal = 0u; IOLockUnlock(lk); return -1;\n'
        '            }\n'
        '            ++gExpBlk; gExpFill = 0u;\n'
        '        }\n'
        '    }\n'
        '    gExpOff += size;\n'
        '    if (gExpOff == gExpTotal) {\n'
        '        if (gExpFill > 0u) {\n'
        '            memset(gExpPage + gExpFill, 0, 4096u - gExpFill);\n'
        '            if (gExpBlk >= gExpMax || !native_ufs_export_write(gExpBlk, 1u, gExpPage)) {\n'
        '                gExpTotal = 0u; IOLockUnlock(lk); return -1;\n'
        '            }\n'
        '            ++gExpBlk; gExpFill = 0u;\n'
        '        }\n'
        '        (void)native_ufs_log_sync();\n'
        '        kprintf("XGPU EXPORT DONE gen=%u total=%u blocks=%u\\n", gExpGen, gExpTotal, gExpBlk);\n'
        '    }\n'
        '    IOLockUnlock(lk);\n'
        '    return 0;\n'
        '}\n'
    )
    assert pub_src.count(old_stub) == 1, "boot_log_export_put stub missing or not unique"
    pub_src = pub_src.replace(old_stub, new_export, 1)
    pub_path.write_text(pub_src, newline="\n")
    print("Enabled A830 boot_log_export_put -> native_ufs_export_write")
PY
rm -rf /tmp/a830-late
cd "$ROOT" || exit 1
python3 "$M/build-adreno830-late2-fast.py" > "$M/late-archive.log" 2>&1
rc=$?
echo "late archive exit=$rc"
tail -4 "$M/late-archive.log"
if [ "$rc" != "0" ]; then echo "FAIL: late archive"; exit 10; fi
test -f /tmp/a830-late/libAdreno830.late.a || { echo "FAIL: no late archive"; exit 11; }

echo "=== step B: build-step3-demand.sh ==="
export UNIXNU_A830_LATE_ARCHIVE=/tmp/a830-late/libAdreno830.late.a
export UNIXNU_A830_RELOCATE_HELPER="$W/relocate-data-to-klddata.py"
export UNIXNU_A830_INCLUDE_COUNT=9
export UNIXNU_A830_INCLUDE_0=$V38/Adreno830-wsl-port
export UNIXNU_A830_INCLUDE_1=$V38/Adreno830-wsl-port/platform/sm8750
export UNIXNU_A830_INCLUDE_2=$V38/adreno-host-deps/smmu-legacy-src
export UNIXNU_A830_INCLUDE_3=$V38/adreno-compile-tree/kits/AdrenoPM4
export UNIXNU_A830_INCLUDE_4=$V38/adreno-compile-tree/kits/Sm8750Platform
export UNIXNU_A830_INCLUDE_5=$V38/adreno-compile-tree/build/adreno830/include/shim
export UNIXNU_A830_INCLUDE_6=/tmp/a830-late/xuanyuan-gpu-inputs
export UNIXNU_A830_INCLUDE_7=$ROOT/UniXNU-xuanyuan/package/24a446-adapters
export UNIXNU_A830_INCLUDE_8=$V38/adreno-compile-tree/kits
bash "$M542/build-step3-demand.sh" > "$M/step3.log" 2>&1
rc=$?
echo "step3 exit=$rc"
if [ "$rc" != "0" ]; then
    echo "--- first attempt failed; tail ---"
    tail -30 "$M/step3.log"
    echo "=== step B retry ==="
    bash "$M542/build-step3-demand.sh" >> "$M/step3.log" 2>&1
    rc=$?
    echo "step3 retry exit=$rc"
    if [ "$rc" != "0" ]; then tail -30 "$M/step3.log"; echo "FAIL: step3"; exit 20; fi
fi
tail -3 "$M/step3.log"
NEW_SHA=$(sha256sum "$NATIVE" | awk '{print $1}')
echo "native after:  $NEW_SHA"
if [ "$NEW_SHA" = "$OLD_SHA" ]; then echo "FAIL: native kernel unchanged"; exit 21; fi
echo "=== verify XGPU FIXUP PRESENT and XGPU XBL VMM-HIDE ABSENT ==="
if ! grep -aq 'XGPU FIXUP' "$NATIVE"; then
    echo "FAIL: XGPU FIXUP missing from native kernel!"
    exit 22
fi
if grep -ao 'XGPU XBL VMM-HIDE' "$NATIVE"; then
    echo "FAIL: VMM-HIDE still present in native kernel!"
    exit 23
fi
echo "OK: XGPU FIXUP present and VMM-HIDE absent"

echo "=== step C: clean prelink ==="
export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
unset UNIXNU_ARM64E_CLANG UNIXNU_ARM64E_KERNEL_LINKER || true
rm -f "$V2/kernel.macho" "$V2/kernel.json" "$V2/kernel.map.json" "$V2/shifts.json"
python3 "$W/prelink-v2-bh227.py" > "$M/prelink.log" 2>&1
rc=$?
echo "prelink exit=$rc"
tail -6 "$M/prelink.log"
if [ "$rc" != "0" ]; then echo "FAIL: prelink"; exit 30; fi
test -s "$V2/shifts.json" || { echo "FAIL: no shifts.json"; exit 31; }
echo "v2 kernel: $(sha256sum "$V2/kernel.macho")"
echo "shifts: $(cat "$V2/shifts.json" | tr -d '\n')"
echo "STEP 0/1 COMPLETE"
exit 0
