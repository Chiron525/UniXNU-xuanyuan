#!/usr/bin/env bash
set -euo pipefail

ROOT=/root/work/xuanyuan-24A446
WORK="$ROOT/tmp/bh547-ath12k"
MOD="$WORK/Ath12kWifi"
OBJ_RAW="$WORK/obj/raw"
OBJ_PFX="$WORK/obj/prefixed"
CLANG="$ROOT/clang-ptrauth/build/bin/clang-24"
LLVM_NM="$ROOT/clang-ptrauth/build/bin/llvm-nm"
LLVM_OBJCOPY="$ROOT/clang-ptrauth/build/bin/llvm-objcopy"
LLVM_AR=/usr/bin/llvm-ar
NATIVE=/mnt/f/UniXNU/xuanyuan/work/ipados-27.0.1-24A446/sm8750-boot/storage/kernel.storage-runtime-adapters-native.macho

export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
export TMPDIR="$ROOT/tmp"
export PYTHONDONTWRITEBYTECODE=1

test -x "$CLANG"
test -x "$LLVM_NM"
test -x "$LLVM_OBJCOPY"
test -x "$LLVM_AR"
test -f "$NATIVE"
test -d "$MOD/deps/linux/drivers/net/wireless/ath/ath12k"

cd "$MOD"
rm -rf out "$OBJ_RAW" "$OBJ_PFX" "$WORK/libAth12kWifi.a"
bash tools/fetch-sources.sh >/dev/null
bash tools/prepare.sh
python3 /mnt/f/UniXNU/work-bh547/patch_ath12k_peach.py "$MOD"
if [[ "${BH547_DMA_WARM_RESET:-0}" == 1 ]]; then
    python3 /mnt/f/UniXNU/work-bh547/history/stage-wifi-warm-reset.py mhi "$MOD"
fi

RES_INC=$("$CLANG" -print-resource-dir)/include
mkdir -p "$OBJ_RAW" "$OBJ_PFX"

python3 - "$MOD" "$CLANG" "$RES_INC" "$OBJ_RAW" "$OBJ_PFX" "$LLVM_NM" "$LLVM_OBJCOPY" "$LLVM_AR" "$NATIVE" "$WORK/libAth12kWifi.a" <<'PY'
import hashlib
import json
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

mod = Path(sys.argv[1])
clang = sys.argv[2]
res_inc = sys.argv[3]
obj_raw = Path(sys.argv[4])
obj_pfx = Path(sys.argv[5])
llvm_nm = sys.argv[6]
llvm_objcopy = sys.argv[7]
llvm_ar = sys.argv[8]
native_macho = Path(sys.argv[9])
archive_out = Path(sys.argv[10])

base_flags = [
    "--target=arm64e-apple-ios27.0",
    "-fptrauth-function-pointer-type-discrimination",
    "-mkernel",
    "-O2",
    "-g0",
    "-ffreestanding",
    "-fno-builtin",
    "-fno-common",
    "-fno-strict-aliasing",
    "-fwrapv",
    "-fno-stack-protector",
    "-Wno-incompatible-pointer-types",
    "-Wno-error",
    "-fno-delete-null-pointer-checks",
    "-mgeneral-regs-only",
    "-momit-leaf-frame-pointer",
    "-std=gnu11",
    "-w",
    "-DCONFIG_ATH12K_DEBUG",
    "-DCONFIG_CFG80211=1",
    "-DCONFIG_MAC80211=1",
    "-DCONFIG_MAC80211_STA_HASH_MAX_SIZE=0",
    '-DCONFIG_MAC80211_RC_DEFAULT=""',
    "-nostdinc",
    "-isystem", str(mod / "shim/libc"),
    "-isystem", res_inc,
    "-include", "lx_pci.h",
    "-I", str(mod / "shim/include"),
    "-I", str(mod / "include"),
    "-I", str(mod / "out/pinned"),
    "-I", str(mod / "src"),
    "-I", str(mod / "out"),
]

trees = {
    "ath12k": ["-I", str(mod / "out/ath12k-src"), "-I", str(mod / "out/ath12k-src/wifi7")],
    "mhi": ["-I", str(mod / "out/mhi-src")],
    "qmi": ["-I", str(mod / "out/os-src")],
    "mac80211": ["-I", str(mod / "out/mac80211")],
    "cfg80211": ["-I", str(mod / "out/cfg80211")],
    "generated": ["-I", str(mod / "out/cfg80211")],
    "crypto": ["-I", str(mod / "shim/crypto"), "-I", str(mod / "out/crypto")],
}

jobs = []
for raw_line in (mod / "tools/sources.txt").read_text().splitlines():
    line = raw_line.strip()
    if not line or line.startswith("#"):
        continue
    tree, _, name = line.partition(":") if ":" in line else ("", "", line)
    if tree == "ath12k":
        src = mod / "out/ath12k-src" / name
    elif tree == "mhi":
        src = mod / "out/mhi-src" / name
    elif tree == "qmi":
        src = mod / "out/os-src" / name
    elif tree in ("mac80211", "cfg80211", "crypto"):
        src = mod / "out" / tree / name
    elif tree == "generated":
        src = mod / "out" / name
    else:
        src = mod / name

    stem = src.stem
    prefix = "w7_" if "/wifi7/" in str(src) else (tree + "_" if tree else "")
    obj_name = prefix + stem + ".o"
    extra = list(trees.get(tree, trees["ath12k"] if name.startswith("src/") else []))
    if name.startswith("src/nw_cfg80211_"):
        extra = list(trees["cfg80211"])
    if name == "src/nw_fils.c":
        extra = list(trees["mac80211"])
    if name == "src/nw_crypto_mac80211.c":
        extra = list(trees["crypto"]) + list(trees["mac80211"])
    if tree == "crypto" and name == "aes-siv.c":
        extra += ["-Daes_siv_encrypt=nw_aes_siv_encrypt", "-Daes_siv_decrypt=nw_aes_siv_decrypt"]
    jobs.append((src, obj_raw / obj_name, obj_pfx / obj_name, extra))


def compile_one(job):
    src, raw_obj, _, extra = job
    cmd = [clang, "-c", *extra, *base_flags, str(src), "-o", str(raw_obj)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        return (src, r.stderr)
    return (src, "")


with ThreadPoolExecutor(8) as pool:
    results = list(pool.map(compile_one, jobs))

errs = [(s, e) for s, e in results if e]
if errs:
    for s, e in errs[:8]:
        sys.stderr.write(f"=== COMPILE ERROR: {s} ===\n{e}\n")
    raise SystemExit(f"{len(errs)} compile errors")
print(f"Compiled {len(jobs)} objects with clang-24 arm64e PAC cleanly")

keep = {
    "_nw_wifi_start", "_nw_wifi_step", "_nw_wifi_stop", "_nw_wifi_stats",
    "_nw_wifi_set_events", "_nw_wifi_scan", "_nw_wifi_scan_frequencies",
    "_nw_wifi_bss_count", "_nw_wifi_bss_get", "_nw_wifi_connect",
    "_nw_wifi_disconnect", "_nw_wifi_tx", "_nw_wifi_status_get",
    "_nw_wifi_where", "_nw_wifi_power", "_nw_wifi_tx_packet",
    "_nw_wifi_link_state", "_nw_wifi_tx_reasons", "_nw_wifi_buffer_stats_get",
    "_nw_wifi_buffer_pool_configure", "_nw_wifi_buffer_pool_trim",
    "_nw_wifi_irq_mode", "_nw_wifi_irq_pending", "_nw_wifi_wait_ms",
    "_nw_wifi_poll", "_nw_wifi_control_transport_set",
    "_nw_wifi_control_attach", "_nw_wifi_control_detach",
    "_nw_wifi_control_receive", "_nw_wifi_control_writable",
    "_nw_wifi_control_stats_get", "_nw_wifi_set_platform", "_nw_wifi_diag_read",
    "_nw_control_begin", "_nw_control_put_u32", "_nw_control_decode", "_nw_control_get",
}

defined_syms = set()
for _, raw_obj, _, _ in jobs:
    nm_out = subprocess.check_output([llvm_nm, "-g", "--defined-only", str(raw_obj)], text=True)
    for line in nm_out.splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[2] not in keep:
            defined_syms.add(parts[2])

rename_map = obj_pfx.parent / "rename.txt"
rename_map.write_text("".join(f"{s} _nwk{s}\n" for s in sorted(defined_syms)))

pfx_objs = []
for _, raw_obj, pfx_obj, _ in jobs:
    shutil.copyfile(raw_obj, pfx_obj)
    subprocess.run([llvm_objcopy, f"--redefine-syms={rename_map}", str(pfx_obj)], check=True)
    pfx_objs.append(pfx_obj)

subprocess.run([llvm_ar, "rcs", str(archive_out), *[str(o) for o in pfx_objs]], check=True)
print(f"Archived {len(pfx_objs)} prefixed objects -> {archive_out} ({archive_out.stat().st_size} bytes)")

# Audit external undefined symbols against native kernel
arch_nm = subprocess.check_output([llvm_nm, str(archive_out)], text=True)
a_def, a_undef = set(), set()
for line in arch_nm.splitlines():
    parts = line.split()
    if len(parts) == 2 and parts[0] == "U":
        a_undef.add(parts[1])
    elif len(parts) == 3 and parts[1] != "U":
        a_def.add(parts[2])
ext_undef = sorted(a_undef - a_def)

kern_nm = subprocess.check_output([llvm_nm, str(native_macho)], text=True)
kern_def = set()
for line in kern_nm.splitlines():
    parts = line.split()
    if len(parts) == 3 and parts[1] != "U":
        kern_def.add(parts[2])

missing = [s for s in ext_undef if s not in kern_def]
print(f"External undefined: {len(ext_undef)}, present in native kernel: {len(ext_undef) - len(missing)}, missing: {len(missing)}")
print("External undefined list:", ext_undef)
if missing:
    print("MISSING SYMBOLS:", missing)
    raise SystemExit(2)
print("AUDIT PASSED: 0 missing symbols")
PY
sha256sum "$WORK/libAth12kWifi.a"
