# BUILD-RECIPE — bh-547-ipad11-settings-wifinet-route4 and Metal repack

## 1. Reproduce the route4 baseline

Run this from PowerShell 7 with two fresh tags. The runner uses a private WSL mount namespace with copy-on-write build inputs. It publishes the new images to `work-bh547` and build logs to `history/<route-tag>/`.

```powershell
wsl -d UniXNU-F -u root --exec bash -o pipefail -c "tr -d '\r' < /mnt/f/UniXNU/work-bh547/history/reproduce-route4.sh | bash -s -- bh-547-ipad11-route4-repro4 bh-547-ipad11-route4-metal-repro4"
```

The runner takes `mk-wifi-s2b.py`, `patch-gop-pageflip.py` and `board.toml` from `history/*.20261128-0709` inside the namespace. It regenerates `01-rebuild-wifi-s2b.sh` from the archived generator and the existing `01-rebuild-wifi-s2a.sh`. `s2b-input.diff` records the restored `!systemInterface` condition. Here are the build stages the runner executes inside that namespace.

### 1a. Rebuild native XNU and the bh227 collection

```bash
work=/mnt/f/UniXNU/work-bh547
root=/root/work/xuanyuan-24A446
board=/mnt/f/UniXNU/xuanyuan/work/ipados-27.0.1-24A446
tree=$root/out-xuanyuan/xuanyuan/ipados-27.0.1-24A446/xuanyuan_ipados27/tree
build=$root/tmp/image4-device-full

tr -d '\r' < "$work/01-rebuild-wifi-s2b.sh" |
    XY_PMAP_TEARDOWN=1 XY_WIFI_SETTINGS=1 PAGE_FLIP_BUILD=1 \
    XY_SETTINGS_ICON_MAPS=1 XY_TIMEOUT_TELEMETRY=1 XY_IPI_CONFIG=1 \
    A830_PRESENT_FENCE=1 A830_GMU_MEMORY_FIRST=1 A830_THERMAL_LOOP=1 bash -s
```

| Rebuild option | Evidence |
| --- | --- |
| `XY_PMAP_TEARDOWN=1` | Rebuild log shows `Applied batched task page-table teardown`. |
| `XY_WIFI_SETTINGS=1` | Late archive includes `WifiNet.o`. |
| `PAGE_FLIP_BUILD=1` | Applies the archived `patch-gop-pageflip.py` to the display, probe and backlight sources. |
| `XY_SETTINGS_ICON_MAPS=1` | The route4 `NativeAdrenoPublish.o` includes `XGPU XICON BO_CPU_MAP`. |
| `A830_PRESENT_FENCE=1` | The route4 late archive defines `_xuanyuan_a830_present_fences`. |
| `A830_GMU_MEMORY_FIRST=1` | Rebuild log shows GMU firmware memory reserved before the GPU buffer pool. |
| `A830_THERMAL_LOOP=1` | Rebuild log shows the A830Dcvs thermal loop enabled. |
| `XY_TIMEOUT_TELEMETRY=1` | route4 contains `_xuanyuan_note_scheduler_timeout` and the scheduler timeout diagnostic. |
| `XY_IPI_CONFIG=1` | route4 contains `_armcpu_ipi_config` and `XGPU SMP IPI wanted=...`. |

`01-rebuild-wifi-s2b.sh` passes `tmp/bh547-ufs-wifi/libXuanyuanStorage.a` and `tmp/bh547-ath12k/libAth12kWifi.a` to `01-rebuild-with-cand.sh`. The latter builds the GPU archive, runs `build-step3-demand.sh` and runs `prelink-v2-bh227.py`. Expected hashes are in the verification table below. The late archive contains 58 objects and is 4,446,496 bytes before merging the ath12k objects.

The existing native kernel already has the route4 SHA-256. After successful compiler and linker checks, the runner accepts an unchanged digest only when it equals that exact reference. The adjustment to `01-rebuild-with-cand.sh` is confined to the isolated copy.

### 1b. Prelink IONetworkingFamily

```bash
baseline="$build/v2-ipados27-bh227"
prelink="$build/v2-ipados27-$tag"
python3 -B "$work/prelink-settings-network.py" \
    --tree "$tree" \
    --board-status "$board/xuanyuan-status.json" \
    --baseline-dir "$baseline" \
    --output-dir "$prelink"
```

`tag` is the fresh route4 tag. The original output was `v2-ipados27-bh547-settings-wifinet-route4` under `image4-device-full`. The success message is `Settings network prelink passed: 40 components and 20 bound imports`. The WSL build reports, board status and existing route4 output identify the inputs.

### 1c. Pack the route4 kernel base

```bash
tr -d '\r' < "$work/pack_bh547_wifi.sh" |
    XWF_ARG=5 UI_REPLAY=2 PAGE_FLIP=2 A830_PRESENT_FENCE=0 \
    REBUILD_LOG="$rebuild_log" PRELINK_DIR="$prelink" \
    bash -s -- "$tag" 0
```

`PRELINK_DIR` selects the networking collection from step 1b. `REBUILD_LOG` points to `history/<route-tag>/rebuild.log` for the same run, which must contain `STEP 0/1 COMPLETE`. The final positional argument sets `fb-gpu=0`. The compile-time fence flag from step 1a supplies the display interface. The packing value `A830_PRESENT_FENCE=0` reproduces the historical boot line.

The route4 bootargs are exactly 1006 bytes. The defaults and arguments include `xwf=5`, `xflip=2`, `xy-ui=2`, `xpool=1024`, `fb-gpu=0`, `a830dv=1`, and `xbl=1`. The complete comparison uses the `xnu` entry in both ESPs. The pack log records the 360-second watchdog.

## 2. Metal repack

```bash
python3 -B "$work/pack-display-metal.py" \
    "$work/boot-full-image4-$tag" \
    "$root/tmp/display-metal-memoryless1" \
    "$work/boot-full-image4-$metal_tag" \
    --baseline-report "$root/UniXNU/build/adreno-metal-plugin27/verified-signatures.json" \
    --gpu-pool-mib 768 --ca-memoryless-off \
    --interrupt-timeout-ms 4 --preemption-timeout-ms 15
```

The build's `verified-signatures.json` matches the report in `bh-547-ipad11-settings-wifinet4`. The baseline report matches the owner driver pair in the route4 ESP. The repack produces 1021 bytes of bootargs with `xpool=768` and `ca-memoryless=0`. The two timeout options reproduce the `machine-timeouts` node in the wifinet4 ADT.

Expected pack result:

```text
GPUADDON BATCH Z9 OK: count=54-3+3->54, total=34809048->34810808
```

## 3. Verification

On 2026-11-28, `bh-547-ipad11-route4-repro3` and `bh-547-ipad11-route4-metal-repro3` reproduced the historical route4 and wifinet4 payloads. Both packed kernels matched the SHA-256 below. The bootargs matched byte for byte at 1006 and 1021 bytes, respectively. Each whole ESP comparison differed only in FAT directory timestamps.

Evidence is in `history/bh-547-ipad11-route4-repro3/verify.log`. The same directory holds the rebuild, network prelink and two packing logs. The source hashes from the restore log also match the shared WSL tree.

| Stage | Expected SHA-256 |
| --- | --- |
| Native XNU | `10456e01e317f7fc927e504a87cd1d83716f89a14ae702db75a608f83445c589` |
| bh227 collection | `cd233f6476cd4c77144890151221d98bcc1d4a2d57f6366b11cc71b77ee3b111` |
| Settings network prelink | `b13fe5519e06506c34f8b8f382e2666e39948dd02c4fdd431003fcb09f913a2b` |
| Packed `kernel.macho` in both ESPs | `ddfac63ac66cb0e96787dc206c4bc5e9cf86e82d0135586968f5b315a2911743` |

Check the `Restored` lines in `rebuild.log` for the original source hashes. Use `sha256sum -c sha256.txt` in each new image directory and `mtype -i esp.img ::/EFI/UniXNU/Payloads/kernel.macho | sha256sum` to check the kernel inside the ESP. Compare `::/EFI/UniXNU/unixnu.toml` and the ADT with the matching historical ESP.

The first offline attempt (`bh-547-ipad11-route4-repro1`) used the options recorded in the handoff. `NativeAdrenoPublish.o` differed from the retained route4 object, and linking stopped on `_xuanyuan_a830_present_fences`. Comparing the route4 and rebuilt source and archive recovered `XY_SETTINGS_ICON_MAPS=1` and `A830_PRESENT_FENCE=1`. The second attempt (`bh-547-ipad11-route4-repro2`) matched the historical merged archive, then emitted native SHA-256 `cbc51e24…`. Comparing the native Mach-O symbols and strings recovered `XY_TIMEOUT_TELEMETRY=1` and `XY_IPI_CONFIG=1`. Both attempts' logs are under `history/<route-tag>/`.

## 4. Device verification

For a device-test round, pass the fresh tag of the **Metal repack** to both scripts in PowerShell 7.

```powershell
& 'F:\UniXNU\work-bh547\run-unattended.ps1' -Tag $metalTag
& 'F:\UniXNU\work-bh547\collect-display.ps1' -Tag $metalTag
```

Use the device results and `F:\UniXNU\work-bh491\xylog-<tag>.txt` for the G1–G5 gates in `CODEX-HANDOFF.md`. Step a is the offline reproducibility checkpoint.
