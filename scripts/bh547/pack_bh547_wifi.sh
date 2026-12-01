#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 2 ]]; then
    echo "Usage: $0 <tag> <fb-gpu: 0 or 1>"
    exit 1
fi

TAG="$1"
FB_GPU="$2"
if [[ "$FB_GPU" != "0" && "$FB_GPU" != "1" ]]; then
    echo "FAIL: fb-gpu must be 0 or 1, got $FB_GPU"
    exit 1
fi

W=/mnt/c/Users/chiron/Documents/Codex/2026-11-21/15-ultra-xuanyuan-unixnu-24a446-c/work/bh227
M=/mnt/f/UniXNU/work-bh547
ROOT=/root/work/xuanyuan-24A446
BASE=/mnt/f/UniXNU/xuanyuan/work/ipados-27.0.1-24A446
STORAGE=$BASE/sm8750-boot/storage
BUILD=$ROOT/tmp/image4-device-full
V2=${PRELINK_DIR:-$BUILD/v2-ipados27-bh227}
NATIVE=$STORAGE/kernel.storage-runtime-adapters-native.macho
AUDIT=$STORAGE/prelink-runs/image4-backend-audit/board-strict-image4-calls.json
STOCK=/mnt/f/UniXNU/work-bh546/boot-full-image4-bh-546-wallpaper-gpu2
RUN="$M/boot-full-image4-$TAG"
KERNEL="$BUILD/$TAG.macho"
PAYLOAD=::/EFI/UniXNU/Payloads
WDT_SECONDS=360

export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$ROOT/UniXNU/scripts:$ROOT/UniXNU/kits/XnuPrelink"

grep -q 'STEP 0/1 COMPLETE' "${REBUILD_LOG:-$M/rebuild-wifi-s1.log}"
test ! -e "$RUN"
test -f "$V2/kernel.macho"
(cd "$STOCK" && sha256sum -c sha256.txt)

# Build the marked kernel once per TAG (or reuse shared bh-547-disp-diag1.macho if caller set REUSE_KERNEL)
if [[ -n "${REUSE_KERNEL:-}" ]]; then
    test -f "$REUSE_KERNEL"
    KERNEL="$REUSE_KERNEL"
    echo "Reusing marked kernel: $KERNEL ($(sha256sum "$KERNEL" | awk '{print $1}'))"
else
    test ! -e "$KERNEL"
    eval "$(python3 - "$W/compute-probe-addresses.py" "$V2/shifts.json" <<'PY'
from pathlib import Path
import runpy
import sys

main = runpy.run_path(sys.argv[1])["main"]
main.__globals__["SHIFTS"] = Path(sys.argv[2])
main()
PY
    )"
    echo "PREPARE_FN=$PREPARE_FN DELAY_GLOBAL=$DELAY_GLOBAL WDT_STATE=$WDT_STATE"
    echo "WAKE_CAVE_AT=$WAKE_CAVE_AT PANIC_CAVE_AT=$PANIC_CAVE_AT TRAP_CAVE_AT=$TRAP_CAVE_AT RTCLOCK_CAVE_AT=$RTCLOCK_CAVE_AT"

    python3 - "$W" "$PREPARE_FN" "$DELAY_GLOBAL" "$WDT_STATE" "$WDT_SECONDS" <<'PY'
import sys
from pathlib import Path
work = Path(sys.argv[1])
prepare, delay, wdt_state, seconds = sys.argv[2:6]
for src, dst in (("panic-timing.S", "panic-timing.generated.S"),
                 ("trap-timing.S", "trap-timing.generated.S")):
    text = (work / src).read_text()
    assert text.count("__PREPARE_FN__") == 1 and text.count("__DELAY_GLOBAL__") == 1, src
    text = text.replace("__PREPARE_FN__", prepare).replace("__DELAY_GLOBAL__", delay)
    (work / dst).write_text(text, newline="\n")
text = (work / "rtclock-wdt-v4.S").read_text()
assert text.count("__WDT_STATE_ADDR__") == 1 and text.count("__WDT_TICKS__") == 1
text = text.replace("__WDT_STATE_ADDR__", wdt_state).replace("__WDT_TICKS__", str(int(seconds) * 19200000))
(work / "rtclock-wdt-v4.generated.S").write_text(text, newline="\n")
print("generated caves, watchdog seconds:", seconds)
PY

    python3 "$BUILD/mark.py" "$V2/kernel.macho" "$NATIVE" "$AUDIT" \
        "$ROOT/UniXNU/scripts/patch-xnu-entry-probe.py" "$KERNEL" \
        --trap-only \
        --cave-asm "$W/wake-settle-50ms.S" --cave-at "$WAKE_CAVE_AT" \
        --cave-asm "$W/panic-timing.generated.S" --cave-at "$PANIC_CAVE_AT" \
        --cave-asm "$W/trap-timing.generated.S" --cave-at "$TRAP_CAVE_AT" \
        --cave-asm "$W/rtclock-wdt-v4.generated.S" --cave-at "$RTCLOCK_CAVE_AT"
    python3 "$W/patch-applearmcpu.py" "$KERNEL"
    echo "marked $TAG.macho: $(sha256sum "$KERNEL")"

    python3 "$W/verify-sites.py" "$TAG" | tee "$M/site-check-$TAG.txt"
    if grep -qw WRONG "$M/site-check-$TAG.txt"; then
        echo "FAIL: verify-sites.py reported WRONG"
        exit 1
    fi
fi

mkdir -p "$RUN"
cp "$STOCK/"{boot.img,boot.json,esp.img,data-volatile.json} "$RUN/"
cp "$V2/kernel.json" "$RUN/prelink.json"

A830_DV="${A830_DV:-1}"
ANIM_DIAG="${ANIM_DIAG:-0}"
python3 - "$STOCK/unixnu.toml" "$RUN/unixnu.toml" "$FB_GPU" "$A830_DV" "$ANIM_DIAG" <<'PY'
from pathlib import Path
import sys
import os
import tomllib

source, target = map(Path, sys.argv[1:3])
fb_gpu, a830_dv, anim_diag = sys.argv[3], sys.argv[4], sys.argv[5]
text = source.read_text()
assert text.count(' xgd=4 ') == 1
text = text.replace(' xgd=4 ', ' xgd=1 ', 1)
assert text.count(' xy-ufs-cache=256 ') == 1
text = text.replace(' xy-ufs-cache=256 ', ' xy-ufs-cache=3584 ', 1)
assert text.count(' fb-gpu=0 ') == 1
if fb_gpu == '1':
    text = text.replace(' fb-gpu=0 ', ' fb-gpu=1 ', 1)
assert text.count(' a830dv=1 ') == 1
if a830_dv != '1':
    text = text.replace(' a830dv=1 ', f' a830dv={a830_dv} ', 1)
xwf = os.environ.get('XWF_ARG', '2')
assert text.count(' xy-shot2=8 ') == 1
replay_mode = os.environ.get('UI_REPLAY', '0')
assert replay_mode in ('0', '1', '2')
ui_replay = f' xy-ui={replay_mode}' if replay_mode != '0' else ''
flip_mode = os.environ.get('PAGE_FLIP', '0')
assert flip_mode in ('0', '1', '2', '3', '4', '5')
page_flip = f' xflip={flip_mode}' if flip_mode != '0' else ''
pipeline_log = ' log-gpu=1' if os.environ.get('UI_PIPELINE_LOG') == '1' else ''
producer_fence = ' xfence=1' if os.environ.get('A830_PRESENT_FENCE') == '1' else ''
if producer_fence and pipeline_log:
    assert text.count(' armcpu-self-ipi=1 ') == 1
    text = text.replace(' armcpu-self-ipi=1 ', ' ', 1)
text = text.replace(' xy-shot2=8 ', f' xwf={xwf}{ui_replay}{page_flip}{pipeline_log}{producer_fence} ', 1)
args = next(entry['args'] for entry in tomllib.loads(text)['entry'] if entry['id'] == 'xnu')
print("bootargs bytes:", len(args.encode()))
assert len(args.encode()) < 1024
expected = {'xgd=1', 'xgv=2', 'xy-ufs-cache=3584', 'xy-ufs-bulk=1', f'fb-gpu={fb_gpu}', f'a830dv={a830_dv}', f'xwf={xwf}'}
if anim_diag == '1':
    expected.add('diag=1')
assert expected <= set(args.split())
target.write_text(text)
PY

mcopy -o -i "$RUN/esp.img" "$KERNEL" "$PAYLOAD/kernel.macho"
mcopy -o -i "$RUN/esp.img" "$RUN/unixnu.toml" ::/EFI/UniXNU/unixnu.toml
mtype -i "$RUN/esp.img" "$PAYLOAD/kernel.macho" | cmp - "$KERNEL"
mtype -i "$RUN/esp.img" ::/EFI/UniXNU/unixnu.toml | cmp - "$RUN/unixnu.toml"
for item in kernel.macho.adt kernel.macho.trustcache scratch-data.img; do
    mtype -i "$STOCK/esp.img" "$PAYLOAD/$item" > "$RUN/reference.check"
    mtype -i "$RUN/esp.img" "$PAYLOAD/$item" | cmp - "$RUN/reference.check"
done
adt_args=(--board "$BASE/board/board.toml")
if [[ "${XWF_ARG:-2}" -ge 4 ]]; then
    PEACH_FW="$M/peach-fw"
    adt_args+=(--wifi-address-file "$PEACH_FW/wlan_mac.bin")
    python3 "$M/patch_gpuaddon_batch.py" "$RUN" \
        --base-esp "$STOCK/esp.img" \
        --drop wallpaper-floating/Orange-Dark.png \
        --drop wallpaper-floating/Orange-Light.png \
        "firmware/peach/amss20.bin=$PEACH_FW/image/amss20.bin" \
        "firmware/peach/phy_ucode20.elf=$PEACH_FW/image/phy_ucode20.elf" \
        "firmware/peach/aux_ucode20.elf=$PEACH_FW/image/aux_ucode20.elf" \
        "firmware/peach/bd_o1.elf=$PEACH_FW/image/bd_o1.elf" \
        "firmware/peach/qdss_trace_config_v2.cfg=$PEACH_FW/image/qdss_trace_config_v2.cfg" \
        "firmware/peach/regdb.bin=$PEACH_FW/image/regdb_xiaomi.bin" \
        "firmware/peach/wlan_mac.bin=$PEACH_FW/wlan_mac.bin"
else
    mtype -i "$STOCK/esp.img" "$PAYLOAD/kernel.macho.gpuaddon" > "$RUN/reference.check"
    mtype -i "$RUN/esp.img" "$PAYLOAD/kernel.macho.gpuaddon" | cmp - "$RUN/reference.check"
fi
rm -f "$RUN/reference.check"
test "$(stat -c '%s' "$RUN/esp.img")" = 134217728
python3 "$M/patch_adt_homebar.py" "$RUN" "${adt_args[@]}"
sha256sum "$KERNEL" > "$RUN/kernel-checksum.txt"
echo "PACK COMPLETE ($TAG, fb-gpu=$FB_GPU): $RUN"
