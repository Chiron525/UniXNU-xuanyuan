#!/usr/bin/env bash
set -euo pipefail

tag=${1:?provide a new route4 tag}
metal_tag=${2:?provide a new Metal tag}
variant=${3:-baseline}
[[ "$tag" =~ ^bh-547-ipad11-[a-z0-9-]+[0-9]$ ]]
[[ "$metal_tag" =~ ^bh-547-ipad11-[a-z0-9-]+[0-9]$ && "$metal_tag" != "$tag" ]]
[[ "$variant" == baseline || "$variant" == brightness || "$variant" == wifi ||
    "$variant" == bluetooth || "$variant" == bluetooth-stack || "$variant" == bluetooth-native ]]
scratch=$(mktemp -d "/root/bh547-route4-$tag.XXXXXXXX")
echo "Build staging: $scratch"

if unshare --mount --propagation private bash -s -- "$scratch" "$tag" "$metal_tag" "$variant" <<'ISOLATED'
set -euo pipefail
set -o noclobber
export LC_ALL=C PYTHONDONTWRITEBYTECODE=1

scratch=$1
tag=$2
metal_tag=$3
variant=$4
work=/mnt/f/UniXNU/work-bh547
root=/root/work/xuanyuan-24A446
board=/mnt/f/UniXNU/xuanyuan/work/ipados-27.0.1-24A446
helpers=/mnt/c/Users/chiron/Documents/Codex/2026-11-21/15-ultra-xuanyuan-unixnu-24a446-c/work/bh227
tree=$root/out-xuanyuan/xuanyuan/ipados-27.0.1-24A446/xuanyuan_ipados27/tree
build=$root/tmp/image4-device-full
baseline=$build/v2-ipados27-bh227
prelink=$build/v2-ipados27-$tag
route_dir=boot-full-image4-$tag
metal_dir=boot-full-image4-$metal_tag

cd /
test ! -e "$work/$route_dir"
test ! -e "$work/$metal_dir"
test ! -e "$prelink"
test ! -e "$build/$tag.macho"
test ! -e "$build/$tag.json"
mkdir "$scratch/live-work" "$scratch/live-build"
mount --bind "$work" "$scratch/live-work"
mount --bind "$build" "$scratch/live-build"
evidence=$scratch/live-work/history/$tag
mkdir "$evidence"
if [[ "$variant" == bluetooth-native && -n "${BH547_BT_USERLAND:-}" ]]; then
    # Keep the original daemon readable after the private overlay covers its APFS mount.
    cp "$root/tmp/settings-apfs/os/root/usr/sbin/bluetoothd" "$scratch/bluetoothd.stock"
fi
if [[ -n "${BH547_WIFI_SUPPLICANT:-}" ]]; then
    [[ "${BH547_SAFARI:-0}" == 1 && "$variant" == bluetooth-native ]]
    test -x "$BH547_WIFI_SUPPLICANT"
    cp "$root/tmp/settings-apfs/os/root/System/Library/xpc/launchd.plist" "$scratch/launchd.stock.plist"
fi

isolate() {
    local layer=$scratch/$1 target=$2
    mkdir -p "$layer/upper" "$layer/work"
    mount -t overlay overlay \
        -o "lowerdir=$target,upperdir=$layer/upper,workdir=$layer/work,index=off" "$target"
}
isolate work "$work"
isolate build "$root"
isolate board "$board"
isolate helpers "$helpers"
isolate temp /tmp

if [[ -n "${BH547_PLATFORM_STORAGE_ARCHIVE:-}" ]]; then
    storage_archive=$root/tmp/bh547-ufs-wifi/libXuanyuanStorage.a
    test -f "$BH547_PLATFORM_STORAGE_ARCHIVE"
    test "$(findmnt -n -o FSTYPE -T "$(dirname "$storage_archive")")" = overlay
    cp "$BH547_PLATFORM_STORAGE_ARCHIVE" "$storage_archive"
    sha256sum "$storage_archive" > "$evidence/platform-storage.sha256"
fi
if [[ "${BH547_TRANSLATED_DMA:-0}" == 1 ]]; then
    test -n "${BH547_PLATFORM_STORAGE_ARCHIVE:-}"
    patch --batch -p1 -d "$root/UniXNU-xuanyuan/package/24a446-adapters" \
        -i "$work/platform/apps-smmu-shared-irq.patch" > "$evidence/apps-smmu-shared-irq.log"
    patch --batch -p1 -d "$root/UniXNU-xuanyuan/package/24a446-adapters" \
        -i "$work/platform/apps-smmu-touch-lease.patch" > "$evidence/apps-smmu-touch-lease.log"
fi

save_build_logs() {
    for file in late-archive.log step3.log prelink.log "site-check-$tag.txt"; do
        if [[ -f "$scratch/work/upper/$file" ]]; then
            cat "$work/$file" > "$evidence/$file"
        fi
    done
}
trap save_build_logs EXIT

if [[ "$variant" == baseline || "$variant" == brightness ]]; then
    cp "$work/history/mk-wifi-s2b.py.20261128-0709" "$work/mk-wifi-s2b.py"
fi
cp "$work/history/board.toml.20261128-0709" "$board/board/board.toml"
if [[ "$variant" == baseline ]]; then
    cp "$work/history/patch-gop-pageflip.py.20261128-0709" "$work/patch-gop-pageflip.py"
    cp "$work/history/settings-ui-replay.inc.20261128-0802" "$work/settings-ui-replay.inc"
fi
inputs=(mk-wifi-s2b.py patch-gop-pageflip.py gop-pageflip.inc a830-present-fence.inc settings-ui-replay.inc)
xnu_source=$tree/.cache/xnu-work
log_syscalls=$xnu_source/bsd/dev/arm/systemcalls.c
pmap_source=$xnu_source/osfmk/arm/pmap/pmap.c
source_hash_updates=()
board_amp_patch=$board/board/patches/xnu-12377/xuanyuan-cpu-amp.patch
if [[ "${BH547_CPU_AMP:-0}" == 1 || "${BH547_DMA_WARM_RESET:-0}" == 1 ]]; then
    test "$(findmnt -n -o FSTYPE -T "$xnu_source")" = overlay
    syscalls_before=$(sha256sum "$log_syscalls" | awk '{print $1}')
fi
if [[ "${BH547_CPU_AMP:-0}" == 1 ]]; then
    # Apply to the prepared source, as the other BH547 diagnostic overlays do.
    # Recreating the cache here would discard those overlays before linking.
    if ! git -C "$xnu_source" apply --reverse --check "$board_amp_patch" 2>/dev/null; then
        git -C "$xnu_source" apply "$board_amp_patch"
    fi
    patch --forward --batch --fuzz=0 -p1 -d "$xnu_source" \
        -i "$work/platform/xuanyuan-cpu-amp.patch" > "$evidence/cpu-amp.log"
    inputs+=("$board_amp_patch" platform/xuanyuan-cpu-amp.patch)
elif git -C "$xnu_source" apply --reverse --check "$board_amp_patch" 2>/dev/null; then
    test "$(findmnt -n -o FSTYPE -T "$xnu_source")" = overlay
    git -C "$xnu_source" apply --reverse "$board_amp_patch"
    inputs+=("$board_amp_patch")
fi
if [[ "${BH547_DMA_WARM_RESET:-0}" == 1 ]]; then
    # Keep the first reset events in the ring during the 360-second test.
    python3 -B - "$log_syscalls" > "$evidence/log-window.log" <<'PY'
from pathlib import Path
import re
import sys

path = Path(sys.argv[1])
source, count = re.subn(r'(?m)^#define XY_LOG_MAX_ROUNDS \d+u$',
                        '#define XY_LOG_MAX_ROUNDS 180u', path.read_text())
if count != 1:
    raise ValueError('Cannot locate the XYLOG round limit')
ring = '#define XY_KMSG_SLOTS 64u'
storage = 'static char xy_kmsg[XY_KMSG_SLOTS][XY_KMSG_BYTES];'
if source.count(ring) != 1 or source.count(storage) != 1:
    raise ValueError('Cannot locate the original XYLOG kmsg queue')
# The Wi-Fi rebuild already retains unread messages between rounds. Keep more
# outstanding entries to cover the startup burst without changing disk slots.
source = source.replace(ring, '#define XY_KMSG_SLOTS 256u', 1)
# Use the relocatable writable segment so the ring fits the retained fileset.
source = source.replace(storage, storage[:-1] + '\n'
                        '\t__attribute__((section("__KLDDATA,__xykmsg")));', 1)
path.write_text(source, newline='\n')
print('XYLOG maximum rounds: 180')
print('XYLOG kmsg ring: 256 entries in __KLDDATA')
PY
fi
if [[ "${BH547_CPU_AMP:-0}" == 1 || "${BH547_DMA_WARM_RESET:-0}" == 1 ]]; then
    syscalls_after=$(sha256sum "$log_syscalls" | awk '{print $1}')
    source_hash_updates+=(ORIG_SYS_SHA "$syscalls_before" "$syscalls_after")
fi
if [[ "${BH547_GOP_MEMATTR:-0}" == 1 ]]; then
    test "$(findmnt -n -o FSTYPE -T "$pmap_source")" = overlay
    pmap_before=$(sha256sum "$pmap_source" | awk '{print $1}')
    patch --forward --batch --fuzz=0 -p1 -d "$xnu_source" \
        -i "$work/platform/gop-memory-attributes.patch" > "$evidence/gop-memory-attributes.log"
    pmap_after=$(sha256sum "$pmap_source" | awk '{print $1}')
    source_hash_updates+=(ORIG_PMAP_SHA "$pmap_before" "$pmap_after")
    inputs+=(platform/gop-memory-attributes.patch)
fi
if [[ "${BH547_TRANSLATED_DMA:-0}" == 1 ]]; then
    inputs+=(platform/apps-smmu-shared-irq.patch platform/apps-smmu-touch-lease.patch)
fi
if [[ "${BH547_PEACH_STATION_RX:-0}" == 1 ]]; then
    test -n "$BH547_WIFI_SUPPLICANT"
    test "$(findmnt -n -o FSTYPE -T "$root/tmp/bh547-ath12k")" = overlay
    if [[ "${BH547_TRANSLATED_DMA:-0}" == 1 ]]; then
        patch --batch --fuzz=0 -p1 -d "$root/tmp/bh547-ath12k/Ath12kWifi" \
            -i "$work/platform/ath12k-idr-growth.patch" > "$evidence/ath12k-idr-growth.log"
        inputs+=(platform/ath12k-idr-growth.patch)
    fi
    python3 -B "$work/history/stage-peach-station-rx.py" builder "$work/00-build-ath12k-peach.sh" \
        > "$scratch/build-ath12k-station.sh"
    bash "$scratch/build-ath12k-station.sh" | tee "$evidence/ath12k-station-rx.log"
    inputs+=(00-build-ath12k-peach.sh patch_ath12k_peach.py prepare-settings-wifi.py history/stage-peach-station-rx.py)
fi
if [[ "${BH547_SAFARI:-0}" == 1 ]]; then
    # Use the Bluetooth inputs that passed on-device in bt-runtime15.
    [[ "$variant" == bluetooth-native && -n "${BH547_BT_USERLAND:-}" ]]
    for file in bluetooth-native.inc history/bluetooth-runtime.inc history/build-ganges-qbt.py; do
        cp "$work/history/${file##*/}.20261128-1125" "$work/$file"
    done
    python3 -B "$work/history/stage-safari.py" "$tree" "$work/settings-ui-replay.inc" \
        "$evidence/bh547-safari.patch"
    inputs+=(history/stage-safari.py history/safari-ui-replay.inc)
fi
if [[ "$variant" == bluetooth || "$variant" == bluetooth-stack || "$variant" == bluetooth-native ]]; then
    bt_args=()
    if [[ "$variant" == bluetooth-stack || "$variant" == bluetooth-native ]]; then
        mode=()
        if [[ "$variant" == bluetooth-native ]]; then
            mode=(--native)
            inputs+=(bluetooth-native.inc)
            if [[ -n "${BH547_BT_USERLAND:-}" ]]; then
                for binary in bluetoothd BlueTool QcaBTType0.dylib; do
                    test -s "$BH547_BT_USERLAND/$binary"
                done
                python3 -B "$work/history/prepare-bluetooth-runtime.py" stage-kernel "$tree" \
                    "$evidence/bh547-bluetooth-runtime.patch"
                mode+=(--runtime)
                inputs+=(history/prepare-bluetooth-runtime.py history/bluetooth-runtime.inc)
            fi
        fi
        python3 -B "$work/history/build-ganges-qbt.py" "$tree" "$scratch/qbt" "${mode[@]}"
        cp "$scratch/qbt/report.json" "$evidence/qbt-report.json"
        bt_args=(--archive "$scratch/qbt/libWifiBluetooth.a" "${mode[@]}")
        inputs+=(bluetooth-stack.inc history/build-ganges-qbt.py)
    fi
    python3 -B "$work/history/stage-bluetooth-uart.py" "$work/mk-wifi-s2b.py" \
        "$board/board/board.toml" "${bt_args[@]}"
    cp "$board/board/board.toml" "$evidence/board.toml"
    inputs+=(bluetooth-uart.inc history/stage-bluetooth-uart.py)
fi
if [[ -n "${BH547_WIFI_SUPPLICANT:-}" ]]; then
    python3 -B "$work/history/stage-wifi-association.py" "$tree" "$work/mk-wifi-s2b.py" \
        "$root/UniXNU-sheng" "$evidence/bh547-wifi-association.patch"
    inputs+=(history/stage-wifi-association.py history/pack-wifi-association.py)
    sha256sum "$BH547_WIFI_SUPPLICANT" "$scratch/launchd.stock.plist" > "$evidence/wifi-runtime-inputs.sha256"
fi
if [[ "${BH547_WIFI_WEB_TEST:-0}" == 1 ]]; then
    test -n "$BH547_WIFI_SUPPLICANT"
    python3 -B "$work/history/stage-wifi-web-test.py" replay "$work/settings-ui-replay.inc" \
        "$root/tmp/bh547-ath12k/Ath12kWifi/include/nw_abi.h"
    python3 -B "$work/history/stage-wifi-web-test.py" preflight "$work/mk-wifi-s2b.py"
    python3 -B "$work/history/stage-wifi-web-test.py" calendar "$tree/.cache/xnu-work/osfmk/kern/clock.c"
    inputs+=(history/stage-wifi-web-test.py history/wifi-web-replay.inc)
fi
python3 -B "$work/mk-wifi-s2b.py" > "$evidence/generate-s2b.log"
if (( ${#source_hash_updates[@]} )); then
    # Accept the verified edits in this private overlay and retain the runner's restore checks.
    python3 -B - "$work/01-rebuild-wifi-s2b.sh" "${source_hash_updates[@]}" <<'PY'
from pathlib import Path
import sys

runner = Path(sys.argv[1])
source = runner.read_text()
hash_args = sys.argv[2:]
for index in range(0, len(hash_args), 3):
    key, old_hash, new_hash = hash_args[index:index + 3]
    before = f'{key}="{old_hash}"'
    after = f'{key}="{new_hash}"'
    if source.count(before) != 1:
        raise ValueError(f'The overlay does not match the pinned input for {key}')
    source = source.replace(before, after, 1)
runner.write_text(source, newline='\n')
PY
fi
if [[ "${BH547_DMA_WARM_RESET:-0}" == 1 ]]; then
    [[ "${BH547_TRANSLATED_DMA:-0}" == 1 && "${BH547_PEACH_STATION_RX:-0}" == 1 ]]
    python3 -B "$work/history/stage-wifi-warm-reset.py" runner "$work/01-rebuild-wifi-s2b.sh"
    inputs+=(history/stage-wifi-warm-reset.py history/wifi-warm-reset.inc)
fi
if [[ "${BH547_WIFI_WEB_TEST:-0}" == 1 ]]; then
    python3 -B - "$work/01-rebuild-wifi-s2b.sh" <<'PY'
from pathlib import Path
import sys
runner = Path(sys.argv[1])
source = runner.read_text()
anchor = 'python3 -B "$M/patch-ui-lifecycle.py" "$KERN_EXIT" "$KERN_SIG" "$SYSCALLS"\n'
assert source.count(anchor) == 1
runner.write_text(source.replace(anchor,
    anchor + 'python3 -B "$M/history/stage-wifi-web-test.py" keyboard "$BTN"\n', 1), newline='\n')
PY
fi
early_input=${BH547_EARLY_INPUT:-0}
early_bluetooth=0
if [[ "$variant" == bluetooth-native && -n "${BH547_BT_USERLAND:-}" ]]; then
    early_bluetooth=1
fi
if [[ "$early_input" == 1 || "$early_bluetooth" == 1 ]]; then
    python3 -B - "$work/01-rebuild-wifi-s2b.sh" "$early_input" "$early_bluetooth" <<'PY'
from pathlib import Path
import sys

runner = Path(sys.argv[1])
source = runner.read_text()
anchor = "replace_probe(replay_anchor, replay_code + '\\n' + replay_anchor)\n"
assert source.count(anchor) == 1, "The native adapter staging point changed"
entry = "void xuanyuan_gpu_deferred_body(unsigned seconds)\n{\n"
replacement = entry
if sys.argv[3] == "1":
    replacement = 'extern "C" bool xuanyuan_bt_publish_runtime_identity();\n\n' + replacement + '''    if (xuanyuan_bt_publish_runtime_identity())
        kprintf("XGPU XBT NATIVE early-registry=1\\n");
'''
if sys.argv[2] == "1":
    replacement += '''    if (xuanyuan_gpu_native_stop && IOService::getServiceRoot()) {
        kprintf("XGPU LOCKSCREEN hardware-start tick=%llu\\n",
            static_cast<unsigned long long>(mach_absolute_time()));
        xuanyuan_touch_s3910_start();
        xuanyuan_battery_start();
    }
'''
runner.write_text(source.replace(anchor, anchor + f"replace_probe({entry!r}, {replacement!r})\n", 1), newline="\n")
PY
    printf 'Startup before the deferred GPU delay: touch/battery=%s Bluetooth identity=%s\n' \
        "$early_input" "$early_bluetooth" >> "$evidence/generate-s2b.log"
fi
diff -u "$scratch/live-work/01-rebuild-wifi-s2b.sh" "$work/01-rebuild-wifi-s2b.sh" \
    > "$evidence/s2b-input.diff" || [[ $? == 1 ]]
if [[ -n "${BH547_WIFI_SUPPLICANT:-}" ]]; then
    grep -Fq 'if (systemInterface && nw_wifi_stats.stage >= 4u && !publishAttempted)' "$work/01-rebuild-wifi-s2b.sh"
elif [[ "$variant" == wifi || "$variant" == bluetooth || "$variant" == bluetooth-stack || "$variant" == bluetooth-native ]]; then
    grep -Fq 'if (systemInterface && curGen != 0ull && !publishAttempted)' "$work/01-rebuild-wifi-s2b.sh"
else
    grep -Fq 'if (!systemInterface && nw_wifi_stats.stage >= 4u && !ctrlAttached)' "$work/01-rebuild-wifi-s2b.sh"
fi

if [[ "$variant" == baseline ]]; then
    # The original route4 source can rebuild to the same digest as the shared native file.
    python3 - "$work/01-rebuild-with-cand.sh" <<'PY'
from pathlib import Path
import sys

path = Path(sys.argv[1])
source = path.read_text()
guard = 'if [ "$NEW_SHA" = "$OLD_SHA" ]; then echo "FAIL: native kernel unchanged"; exit 21; fi'
route4_native = '10456e01e317f7fc927e504a87cd1d83716f89a14ae702db75a608f83445c589'
replacement = f'''if [ "$NEW_SHA" = "$OLD_SHA" ]; then
    if [ "$NEW_SHA" != "{route4_native}" ]; then
        echo "FAIL: native kernel unchanged"
        exit 21
    fi
    echo "Native kernel rebuilt to the pinned route4 SHA-256"
fi'''
assert source.count(guard) == 1, 'Unexpected native checksum guard'
path.write_text(source.replace(guard, replacement), newline='\n')
PY
fi

(cd "$work" && sha256sum "${inputs[@]}") > "$evidence/inputs.sha256"
echo "Rebuilding native XNU and the bh227 collection"
rebuild_log=$evidence/rebuild.log
unset BL_VERIFY_TEST
unset A830_CACHE_EXPORT A830_RPMH_TRANSACT_STUB A830_LATE_DIR A830_SKIP_RELOC
tr -d '\r' < "$work/01-rebuild-wifi-s2b.sh" |
    XY_PMAP_TEARDOWN=1 XY_WIFI_SETTINGS=1 PAGE_FLIP_BUILD=1 \
    XY_SETTINGS_ICON_MAPS=1 XY_TIMEOUT_TELEMETRY=1 XY_IPI_CONFIG=1 \
    A830_PRESENT_FENCE=1 A830_GMU_MEMORY_FIRST=1 A830_THERMAL_LOOP=1 \
    bash -s > "$rebuild_log" 2>&1
grep '^Restored ' "$rebuild_log"
if [[ "${BH547_PEACH_STATION_RX:-0}" == 1 ]]; then
    late_objects=58
    # Eight ArmSmmu4K objects are in the early storage archive in this mode.
    if [[ "${BH547_TRANSLATED_DMA:-0}" == 1 ]]; then late_objects=50; fi
    grep -Eq "^archive: $late_objects objects, [1-9][0-9]* bytes$" "$rebuild_log"
    grep -Eq '^external undefined: [0-9]+  missing-in-kernel: 0$' "$rebuild_log"
else
    grep -Fq 'archive: 58 objects, 4446496 bytes' "$rebuild_log"
fi
if [[ "$variant" == baseline ]]; then
    grep -Fq 'native after:  10456e01e317f7fc927e504a87cd1d83716f89a14ae702db75a608f83445c589' "$rebuild_log"
fi

echo "Prelinking IONetworkingFamily"
python3 -B "$work/prelink-settings-network.py" \
    --tree "$tree" --board-status "$board/xuanyuan-status.json" \
    --baseline-dir "$baseline" --output-dir "$prelink" |& tee "$evidence/prelink-network.log"
if [[ "${BH547_CPU_AMP:-0}" == 1 ]]; then
    grep -aFq 'XGPU SMP edge clusters=' "$prelink/kernel.macho"
    grep -aFq 'AMP_UI %s pid=' "$prelink/kernel.macho"
fi
if [[ "${BH547_TRANSLATED_DMA:-0}" == 1 ]]; then
    native=$(python3 -B -c 'import json, sys; print(json.load(open(sys.argv[1]))["native"])' "$prelink/kernel.json")
    sha256sum "$native" > "$evidence/native-symbols.sha256"
    llvm-nm -nm --defined-only "$native" |
        awk '$2 == "(__TEXT_EXEC,__text)" || $2 == "(__KLD,__text)" { print $1, $NF }' \
        > "$evidence/native-text-symbols.txt"
    test -s "$evidence/native-text-symbols.txt"
fi
if [[ "${BH547_PEACH_STATION_RX:-0}" == 1 ]]; then
    if ! LC_ALL=C grep -aFq 'mac: station RX rings reuse-scan' "$prelink/kernel.macho"; then
        echo 'The prelinked kernel omitted the staged Peach station RX object' >&2
        exit 1
    fi
fi
if [[ "$variant" == baseline ]]; then
    cmp "$prelink/kernel.macho" "$build/v2-ipados27-bh547-settings-wifinet-route4/kernel.macho"
fi

echo "Packing $tag"
unset REUSE_KERNEL A830_DV ANIM_DIAG UI_PIPELINE_LOG
tr -d '\r' < "$work/pack_bh547_wifi.sh" |
    XWF_ARG=5 UI_REPLAY=2 PAGE_FLIP=2 A830_PRESENT_FENCE=0 \
    REBUILD_LOG="$rebuild_log" PRELINK_DIR="$prelink" \
    bash -s -- "$tag" 0 > "$evidence/pack.log" 2>&1
tail -n 2 "$evidence/pack.log"
grep -Fqx 'bootargs bytes: 1006' "$evidence/pack.log"
cmp "$work/$route_dir/unixnu.toml" "$work/boot-full-image4-bh-547-ipad11-settings-wifinet-route4/unixnu.toml"
if [[ "$variant" == bluetooth-stack || "$variant" == bluetooth-native ]]; then
    firmware_dir=$work/history/ganges20-android-20261128-1004
    (cd "$firmware_dir" && sha256sum -c sha256.txt) > "$evidence/bt-firmware.log"
    bt_files=()
    for image in "$firmware_dir"/gngbtfw20.mbn "$firmware_dir"/gngbtnv20.b[0-9a-f][0-9a-f] "$firmware_dir"/gngbtnv20.bin; do
        bt_files+=("firmware/bluetooth/${image##*/}=$image")
    done
    python3 -B "$work/patch_gpuaddon_batch.py" "$work/$route_dir" "${bt_files[@]}" >> "$evidence/bt-firmware.log"
fi
if [[ "$variant" == baseline ]]; then
    printf '%s  %s\n' ddfac63ac66cb0e96787dc206c4bc5e9cf86e82d0135586968f5b315a2911743 "$build/$tag.macho" |
        sha256sum -c -
fi

echo "Packing $metal_tag"
python3 -B "$work/pack-display-metal.py" "$work/$route_dir" \
    "$root/tmp/display-metal-memoryless1" "$work/$metal_dir" \
    --baseline-report "$root/UniXNU/build/adreno-metal-plugin27/verified-signatures.json" \
    --gpu-pool-mib 768 --ca-memoryless-off --interrupt-timeout-ms 4 --preemption-timeout-ms 15 \
    > "$evidence/pack-metal.log" 2>&1
tail -n 1 "$evidence/pack-metal.log"
cmp "$work/$metal_dir/unixnu.toml" "$work/boot-full-image4-bh-547-ipad11-settings-wifinet4-r2/unixnu.toml"
if [[ -n "${BH547_WIFI_SUPPLICANT:-}" ]]; then
    python3 -B "$work/history/pack-wifi-association.py" "$work/$metal_dir" \
        "$BH547_WIFI_SUPPLICANT" "$scratch/launchd.stock.plist" "$scratch/wifi-pack" \
        > "$evidence/wifi-runtime.log" 2>&1
    tail -n 4 "$evidence/wifi-runtime.log"
fi
if [[ "$variant" == bluetooth-native && -n "${BH547_BT_USERLAND:-}" ]]; then
    python3 -B "$work/history/prepare-bluetooth-runtime.py" pack "$work/$metal_dir" \
        "$BH547_BT_USERLAND" "$scratch/bluetooth-pack" \
        --original-daemon "$scratch/bluetoothd.stock" > "$evidence/bt-runtime.log" 2>&1
    tail -n 3 "$evidence/bt-runtime.log"
fi

mkdir "$scratch/live-build/${prelink##*/}"
cp -a "$prelink/." "$scratch/live-build/${prelink##*/}/"
for ext in macho json; do
    cat "$build/$tag.$ext" > "$scratch/live-build/$tag.$ext"
done
for dir in "$route_dir" "$metal_dir"; do
    mkdir "$scratch/live-work/$dir"
    cp -a "$work/$dir/." "$scratch/live-work/$dir/"
done
ISOLATED
then
    test "$(realpath "$scratch")" = "$scratch"
    [[ "$scratch" == "/root/bh547-route4-$tag."???????? ]]
    rm -rf -- "$scratch"
else
    status=$?
    echo "Build stopped with exit $status. Isolated files retained in $scratch." >&2
    exit "$status"
fi
