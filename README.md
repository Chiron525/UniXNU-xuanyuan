# UniXNU xuanyuan

Device support repository for **Xiaomi 15 Ultra** (codename `xuanyuan`, Qualcomm **SM8750**), targeting **iPadOS 27.0.1 (`24A446`, `iPad17,2` / `J818AP`)**, organized per the official [UniXNU Device Repository](https://unixnu.com/porting/device-repository) specification.

> **Current Milestone (`milestone-bh547-wifi-safari` / `bh-547-ipad11-wifi-web66`)**:
> End-to-end **Peach Wi-Fi** (`17cb:110e`, 2.4+5 GHz + 802.11ax WPA2 + DHCP DORA) + **Ganges Bluetooth** (`BTFW.GANGES`, `LE_SCAN rc=0`) + **Safari `https://cn.bing.com/`** verified **2/2 consecutive passes (`bing76`, `bing77`)** alongside `bing74`, with `round=180`, `panicp=0`, `trapp=0`, late brightness control (`verified=True`), and verified stock Android rescue restore (`d0293243c9b2b56b802208b6ff545e7effd5f874cff42f8ff33094e6de165a6c`).

## Repository Structure

| Path | Contents |
| --- | --- |
| `board.toml` | Board metadata, component selection, kernel archives, and ADT identity (`J818AP`, `wlan`, `bluetooth`) |
| `porting.toml` | Structured 15-area porting record validated by `UniXNU/scripts/porting-record.py` |
| `feeds.toml` | Pinned upstream UniXNU / reference repository revisions & local SM8750 layout notes |
| `local.toml.example` | Example local override configuration (`local.toml` is gitignored) |
| `proprietary-files.txt` | Required vendor/Apple proprietary inputs NOT stored in Git |
| `.github/workflows/porting-record.yml` | Official `UniXNU/UniXNU` porting record CI workflow |
| `configs/xuanyuan_ipados27_defconfig` | Device kernel defconfig (`CONFIG_XNU_ARM64E` / `SOURCE_STORAGE`) |
| `dts/xuanyuan.dts` | SM8750 memory map, reserved PIL/Peach-DMA/GOP regions, UFS, and 6E+2P CPU cluster policy |
| `patches/` | XNU 12377 & `ArmCpu` board patch series |
| `package/24a446-adapters/` | 24A446 ABI adapters (`LegacyDisplay`, `XuanyuanButtonHid`, `XuanyuanPmicPon`, `XuanyuanBacklight27`, `A830Probe`, touch DMA) |
| `package/storage-runtime/` | SM8750 APPS SMMU + `DadaUfs` compressed read-only root runtime (`libXuanyuanStorage.a` sources) |
| `package/platform/` | Platform qualification suites, SMMU takeover tests, host/device checkers (`check-run.py`) |
| `package/bh547/` | Diagnostic/replay include fragments (`wifi-web-replay.inc`, `bluetooth-*.inc`, `gop-pageflip.inc`, `a830-present-fence.inc`) |
| `scripts/` | Board build (`build-xuanyuan-storage.sh`) & `bh547` Wi-Fi/BT/Safari staging and verification scripts (`scripts/bh547/`) |
| `reports/` | Engineering handoff docs, recipe notes, `PROJECT-STATUS.md`, and verified `bing77` UI screenshots |

## Subsystem Status (`bh-547-ipad11-wifi-web66`)

| Subsystem | Status | Key Verification Evidence |
| --- | --- | --- |
| **Boot / XNU / UFS / Prelink** | Implemented & tested | `round=180`, `panicp=0`, `trapp=0`; 40 components + 20 prelink bindings cleanly built |
| **CPU (6E + 2P Edge AMP) & Memory / SMMU** | Implemented & tested | Timer & IPI advance across all 8 cores; APPS SMMU bank 81 (UFS `0x60`) & bank 82 (Peach `0x1400/0x1401`) |
| **Display / Backlight / GPU / Input** | Implemented & tested | GOP + Adreno 830 presentation; late Control Center brightness `38->4094->53` / `49` (`verified=True`); HID close cleanly removes test keyboard |
| **Network (Peach Wi-Fi + Ganges BT)** | Implemented & verified `2/2` | `bing76` (`rx=18280 tx=5419`, `reo0=585`), `bing77` (`rx=19335 tx=6328`, `reo0=561`), `RC_RAS err=0/0/0`, `BTFW.GANGES` + `LE_SCAN rc=0` |
| **Audio** | Planned | Deferred until next peripheral milestone (`bh548`) |

## Selected `bing77` Verification Screenshots

| Safari (`https://cn.bing.com/`) | Wi-Fi Connected & Dual-Band Scan | About Device (MAC) | Bluetooth Settings & Scan |
| :---: | :---: | :---: | :---: |
| ![Safari Bing](reports/bh547-wifi-safari/ui-verify-bing-page.png) | ![Wi-Fi Connected](reports/bh547-wifi-safari/ui-verify-wifi-connected.png) | ![About Device](reports/bh547-wifi-safari/ui-verify-about.png) | ![Bluetooth Settings](reports/bh547-wifi-safari/ui-verify-bluetooth-settings.png) |

## Validation & Workflow

Validate `porting.toml` and `board.toml` against the official UniXNU checker:

```sh
python3 /path/to/UniXNU/scripts/porting-record.py check --device .
```

See [reports/PROJECT-STATUS.md](reports/PROJECT-STATUS.md), [reports/HANDOFF-BH547.md](reports/HANDOFF-BH547.md), and [reports/BUILD-RECIPE.md](reports/BUILD-RECIPE.md) for detailed bring-up recipes and logs.
