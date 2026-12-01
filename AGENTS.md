# Device agent guide (`xuanyuan`)

This repository owns the Xiaomi 15 Ultra (`xuanyuan`, Qualcomm SM8750, `ipados-27.0.1-24A446`) board configuration, DTS, peripheral adapters, kernel patches, bring-up scripts, and porting records under the [UniXNU](https://unixnu.com/) device repository specification.

## Read first

Read `README.md` and the official UniXNU documentation before changing the port:

| Task | Required reading |
| --- | --- |
| Every port | [Porting](https://unixnu.com/porting/), [device repository](https://unixnu.com/porting/device-repository), [porting records](https://unixnu.com/porting/records), [component catalog](https://unixnu.com/reference/components) |
| Hardware | [Device tree](https://unixnu.com/porting/device-tree), [matching](https://unixnu.com/drivers/device-tree-matching), selected SoC DTSI |
| Kernel | [Source and patches](https://unixnu.com/xnu/source-and-patches), [patch reference](https://unixnu.com/xnu/patch-reference) |
| Images | [Prelink](https://unixnu.com/concepts/prelink), [payload](https://unixnu.com/concepts/payload), [UEFI](https://unixnu.com/porting/uefi-firmware) |
| Verification | [Building](https://unixnu.com/building), [bring-up](https://unixnu.com/porting/bring-up) |

## Repository rules

1. **Maintain `porting.toml` with every code or hardware change.**
   Validate locally with UniXNU's official checker before committing or pushing:
   ```sh
   python3 /path/to/UniXNU/scripts/porting-record.py check --device .
   ```
   Every non-documentation path must belong to at least one `[[area]]` `paths` pattern in `porting.toml`, and `findings` or `evidence` must reflect real observations.

2. **Never commit proprietary blobs, firmware binaries, or credentials.**
   IPSW archives, kernelcaches, APFS/root images, trust caches, Qualcomm Peach/Ganges firmware binaries, build outputs (`/build/`, `/out/`), and temporary Wi-Fi passphrases must never be tracked. Document proprietary inputs in `proprietary-files.txt`.

3. **Keep hardware safety & rescue invariants intact.**
   Before any temporary boot test on physical hardware, always verify the stock `boot_a` / `vendor_boot_a` rescue image SHA-256 (`d0293243c9b2b56b802208b6ff545e7effd5f874cff42f8ff33094e6de165a6c`) and confirm full Android restore afterwards.

4. **Commit conventions.**
   Use Conventional Commit prefixes (`feat(<area>)`, `fix(<area>)`, `docs`, `build(<area>)`, `chore`) as documented at [unixnu.com/zh/contributing/repository](https://unixnu.com/zh/contributing/repository).
