# Xiaomi 15 Ultra (`xuanyuan`) Peach Wi-Fi Stage 2B 交接文档（截至 `bh-547-wifi-s2h`）

> **交接结论**：`bh-547-wifi-s2h` 已彻底打通 `ath12k_mac_start()` 全部 WMI 初始化流程，固件在 360 s 全程保持存活（`panicp=0`、`trapp=0`）。距离看到真实空口 Wi-Fi 扫描结果（`XGPU XWIFI BSS #...`）仅剩 **1 个 1 行级扫描参数 Bug**（`rdev-ops.h:463` / `nw_cfg80211_control.c:75`），下一轮 `bh-547-wifi-s2i` 可直接按本文档执行并结项 Stage 2B。

---

## 1. 当前里程碑总览（截至 `bh-547-wifi-s2h`）

- **目标平台**：Xiaomi 15 Ultra（`xuanyuan` / `25019PNF3C`，SM8750，ADB 序列号 `d4b6c0e7`）running iPadOS 27.0.1 (`24A446`) on UniXNU (`xnu-12377`)
- **Wi-Fi 硬件**：Qualcomm Peach (`17cb:110e`, WCN7880 / FastConnect 7900)，驱动为 `UniXNU/Ath12kWifi`（Linux v7.0.14 `ath12k`）
- **设备当前状态**：
  - 手机健康停留在 Android（`sys.boot_completed=1`）
  - `rescue` 分区已恢复为干净基线 SHA-256：`d0293243c9b2b56b802208b6ff545e7effd5f874cff42f8ff33094e6de165a6c`
  - 5 个 XNU / adapter 原文件（`systemcalls.c`、`A830Probe.cpp`、`XuanyuanButtonHid.cpp`、`XuanyuanBacklight27.cpp`、`NativeLegacyDisplay.cpp`）均已在构建结束时通过 `trap restore_all EXIT` 自动校验恢复为基线 SHA
- **本轮（`bh-547-wifi-s2h`）重大突破**：
  - 连续 4 轮（`s2d`/`s2e`/`s2f`/`s2g`）卡死在 `ath12k_mac_start()` -> `WMI_PDEV_PARAM_PMF_QOS` 导致后续 `WMI_PDEV_PARAM_DYNAMIC_BW` 超时 (`rc=-11`) 的根因已**彻底解决**。
  - `ath12k_mac_start()` **首次 100% 通过**，全过程仅耗时 **10 ms**（`+1074ms` -> `+1084ms`）：
    - `mac: start step=pmf_qos rc=0`（`ce3` HW HP/TP 立即从 `hw=4/4` 推进到 `hw=8/8`）
    - `mac: start step=dyn_bw rc=0`
    - `mac: start step=arp_ac rc=0`
    - `mac: start step=chan_list rc=0`
    - `mac: start ok`
  - 控制通道成功附着并握手：`CTRL_ATTACH rc=0 sess=1` -> `CTRL_INFO status=0 gen=2` -> `SCAN_TRIG rc=0 gen=2 retry=0 stage=4`。
  - 固件全程保持健康与 0 panic/trap：`round=180`、`cexit=0`、`panicp=0`、`trapp=0`，`wmi: rx #12..#32 id=0x1d011`（`WMI_GRP_MISC` 周期性固件事件）持续正常上报至 `+150070ms`。
- **距离真实空口 BSS 仅剩最后 1 个 1 行级阻碍**：
  - `SCAN_TRIG rc=0` 发出后，立刻命中 `out/cfg80211/rdev-ops.h:463` 的 `WARN_ON_ONCE(!request->req.n_ssids && request->req.ssids)`，返回 `-EINVAL`（`CTRL_SCAN_REP status=1 gen=2`）。
  - **100% 明确根因**：`mk-wifi-s2b.py` 的 `wifiSendCtrlReq(2u, ...)` 未附带 `NW_CONTROL_ATTR_SCAN_SSIDS`，且 `Ath12kWifi/src/nw_cfg80211_control.c:75` 无条件将 `request->req.ssids` 设为非空指针 `(void *)((u8 *)request + ssid_offset)`，即使 `ssid_bytes == 0`（`n_ssids == 0`）。

---

## 2. 关键证据、历史轮次对比与已验证产物

### 2.1 最近 4 轮实测对比（`s2e` ~ `s2h`）

| 轮次 Tag | 核心改动 | `ath12k_mac_start()` 结果 | 固件健康度 (`xylog` header) |
| :--- | :--- | :--- | :--- |
| `bh-547-wifi-s2e` | `htc` `credits=1` + 跳过 `set_hw_mode(DBS)`/`NSS`/`STA_PS` | `pmf_qos rc=0`，随后 `dyn_bw rc=-11` 超时并触发 `SYS_ERR` | `round=180`, `cexit=0`, `panicp=0`, `trapp=0` |
| `bh-547-wifi-s2f` | 增加 `ce3` 诊断 | `pmf_qos rc=0`，`dyn_bw rc=-11`；RDDM dump 成功但报 `FATAL from platform sram retention driver` | `round=180`, `cexit=0`, `panicp=1`, `trapp=0` |
| `bh-547-wifi-s2g` | `hal.c` + `mk-wifi-s2b.py` DRAM `dc cvac/civac`；关 ASPM；测试 `nm_modem=0x04`；MHI BAR 诊断 | `MHI` 确认在 `M0`（`00000201/00000200`）、`ce3 rb=4` 正常，仍 `dyn_bw rc=-11` | `round=167`, `cexit=0`, `panicp=1`, `trapp=0` |
| **`bh-547-wifi-s2h`** | 回退 `nm_modem`；**推迟 `dp_rx_htt_setup` 与 `hif_irq_enable` 到首次 `vdev_create` 之后**；补齐 `ce3 hw_hp/hw_tp` 与 `SYS_ERR` 后置 RDDM 日志 | **`pmf_qos/dyn_bw/arp_ac/chan_list` 全部 `rc=0` -> `mac: start ok`！** 在 `rdev-ops.h:463` 因空 `ssids` 参数提前返回 `-EINVAL` | **`round=180`, `cexit=0`, `panicp=0`, `trapp=0`, `wmi: rx` 持续到 `+150s`** |

### 2.2 `xylog-bh-547-wifi-s2h.txt` 核心 KMSG 证据

日志文件：[xylog-bh-547-wifi-s2h.txt](file:///F:/UniXNU/work-bh491/xylog-bh-547-wifi-s2h.txt)

```text
# xylog header base=0 magic=b'XYLOG001' round=180 slot=180 tick=7283827093 procs=319 sysn=12853909 blkn=8770331 slots=512 first_lba=128615419 blocks=8192 cexit=0 ignore=0 panicp=0 trapp=0 cexit_h=0 disp_h=0 exit_h=198 evt_h=0
KMSG #23   XGPU XWIFI UFS_SMMU bypass=1 id0=4c017e7f id1=60000053 ufs_bank=1 wifi_bank=82 slot=126 rp_slot=125 pa=e3800000 bytes=8000000 cb=1
...
KMSG #1280 XGPU XWIFI START rc=0 stage=2 err=0 scans=0 bss=0
KMSG #1281 XGPU XWIFI LINK_CHK tag=start lnk=30230008 ltssm=11 dbg1=8000010 ep_lnk=10230000
KMSG #1282 XGPU XWIFI MHI_BAR tag=start status=00000201 ctrl=00000200 ee=00000002 bhi_sta=8b9a74ae bhi_err=cafecace
...
KMSG #1298 XGPU XWIFI FW_GET req=regdb.bin -> /private/var/ngpu/firmware/peach/regdb.bin err=0 size=24278
KMSG #1304 XGPU XWIFI FW_GET req=qdss_trace_config.cfg -> /private/var/ngpu/firmware/peach/qdss_trace_config_v2.cfg err=0 size=6241
KMSG #1305 XGPU XWIFI ATH[6 +835ms] qmi qdss: trace configuration sent, 6241 bytes in 2 pieces
KMSG #1306 XGPU XWIFI ATH[6 +839ms] qmi: FW_READY
KMSG #1307 XGPU XWIFI ATH[6 +907ms] Peach: keeping PCI ASPM disabled
KMSG #1308 XGPU XWIFI ATH[6 +911ms] htc: target credits=2 size=2176 (cap=1)
...
KMSG #1318 XGPU XWIFI ATH[6 +1069ms] core: skip set_hw_mode DBS (peach cld3)
KMSG #1323 XGPU XWIFI ATH[6 +1071ms] dp: deferring rx_htt_setup until post-vdev_create
KMSG #1324 XGPU XWIFI ATH[6 +1071ms] core: deferring hif_irq_enable until post-vdev_create
KMSG #1327 XGPU XWIFI CTRL_ATTACH rc=0 sess=1
KMSG #1328 XGPU XWIFI CTRL_INFO_REQ rc=0
KMSG #1329 XGPU XWIFI ATH[6 +1074ms] mac: start enter pdev=0
KMSG #1330 XGPU XWIFI ATH[6 +1074ms] mac: pre_pmf mhi=00000201/00000200 ce3=984 hp=4 tp=4 rb=4 treg=1b86400 hw=4/4 d0=e380dc60/01540000/00000002/00000000 d1=00000000/00000000/00000000/00000000
KMSG #1331 XGPU XWIFI ATH[6 +1074ms] mac: start step=pmf_qos rc=0
KMSG #1332 XGPU XWIFI ATH[6 +1074ms] mac: post_pmf mhi=00000201/00000200 ce3=984 hp=8 tp=4 rb=8 treg=1b86400 hw=8/8 d0=e380dc60/01540000/00000002/00000000 d1=e3807ea0/001c0000/00000002/00000000
KMSG #1333 XGPU XWIFI ATH[6 +1075ms] mac: start step=dyn_bw rc=0
KMSG #1334 XGPU XWIFI ATH[6 +1077ms] mac: start step=arp_ac rc=0
KMSG #1335 XGPU XWIFI ATH[6 +1082ms] mac: start step=chan_list rc=0
KMSG #1336 XGPU XWIFI ATH[6 +1084ms] mac: start ok
KMSG #1337 XGPU XWIFI CTRL_INFO status=0 gen=2
KMSG #1338 XGPU XWIFI SCAN_TRIG rc=0 gen=2 retry=0 stage=4
KMSG #1339 XGPU XWIFI ATH[4 +1085ms] warning at /root/work/xuanyuan-24A446/tmp/bh547-ath12k/Ath12kWifi/out/cfg80211/rdev-ops.h:463
KMSG #1340 XGPU XWIFI CTRL_SCAN_REP status=1 gen=2
KMSG #1343 XGPU XWIFI ATH[6 +4325ms] wmi: rx #11 id=0x1d00a len=16
KMSG #1386 XGPU XWIFI SMMU_FLT ok=1 gfsr=0 fsr=400 far=0000e7fbeb7ee8cd fsynr=75010d sctlr=0 bank=82
KMSG #1462 XGPU XWIFI ATH[6 +77064ms] wmi: rx #12 id=0x1d011 len=1452
...
KMSG #1573 XGPU XWIFI ATH[6 +150070ms] wmi: rx #32 id=0x1d011 len=1484
```

### 2.3 `bh-547-wifi-s2h` 已验证产物与校验和

- **WSL `libAth12kWifi.a`**（`/root/work/xuanyuan-24A446/tmp/bh547-ath12k/libAth12kWifi.a`）：
  - 大小：`1,993,304` 字节（125 个目标文件，13 个内核外部符号，`AUDIT PASSED: 0 missing symbols`）
  - SHA-256：`bcbb83a18070dac2e8681dd06de68fdc8375a88f946acf8b7d65d911d75e7a0a`
- **WSL 内核**（`/root/work/xuanyuan-24A446/tmp/image4-device-full/bh-547-wifi-s2h.macho`）：
  - 大小：`96,370,688` 字节（`prelink` 通过，`relocate-ath12k-data.py` 迁移 82 个 `__DATA` section）
  - SHA-256：`f809947340e87525c1b6343afa409cff93235299a55d539fd71cbae1d7da4759`
- **镜像包**（`F:\UniXNU\work-bh547\boot-full-image4-bh-547-wifi-s2h\`）：
  - `boot.img` SHA-256：`a65330055dd4a103accd2109f0d413a99988821860863a694bc170d96fd6ea77`
  - `esp.img` SHA-256：`29205d16261d852c1eae305d3e18866e44a9035baf56b6fcf27da40b841e4aec`（`bootargs` = `990` B，含 `xwf=4`；内含全部 7 个 `firmware/peach/*` 文件，其中 `regdb.bin` 使用小米版 `regdb_xiaomi.bin`）
  - `device-result.json`：`boot_exit_code=0`、`android_adb_seconds=390.0`、`android_complete=true`
  - 解码日志：[xylog-bh-547-wifi-s2h.txt](file:///F:/UniXNU/work-bh491/xylog-bh-547-wifi-s2h.txt)

---

## 3. 已解决的核心根因与已排除假设（切勿走回头路）

### 3.1 核心突破：初始化顺序 mismatch（已于 `s2h` 解决）

- **对比发现**：`xuanwu` 上早期可用版本（`f6bf561`，实测 14 次扫描）在 `ath12k_core_pdev_create()`（包含 `ath12k_dp_rx_htt_setup()` 通过 CE4 发送 9 条 HTT 消息）和 `ath12k_hif_irq_enable()` **之前**执行了 `ieee80211_register_hw` -> `ath12k_mac_op_start()` + `vdev_create()`。而当前上游 `Ath12kWifi`（`84e02e0`）调整了顺序，在 `ath12k_mac_op_start()` 之前就执行了 `dp_rx_htt_setup` 与 `hif_irq_enable`，导致 Peach 固件在 `PMF_QOS` 之前就已经把 CE3 WMI 通道卡死。
- **已验证修复**（[patch_ath12k_peach.py](file:///F:/UniXNU/work-bh547/patch_ath12k_peach.py)）：
  - `out/ath12k-src/dp.c`：跳过原位 `ath12k_dp_rx_htt_setup(ab)`，打印 `dp: deferring rx_htt_setup until post-vdev_create`。
  - `out/ath12k-src/core.c`：跳过原位 `ath12k_hif_irq_enable(ab)`，打印 `core: deferring hif_irq_enable until post-vdev_create`。
  - `out/ath12k-src/mac.c`：在 `ath12k_mac_vdev_create()` 末尾（`ath12k_dp_vdev_tx_attach(ar, arvif);` 之后）用静态 `nw_htt_setup_done` 一次性补调 `ath12k_dp_rx_htt_setup(ab)` + `ath12k_hif_irq_enable(ab)`。

### 3.2 ARM64 DMA 缓存一致性（已保留并验证无 fault）

- 128 MiB DMA arena（基址 `0xE3800000`，由 `00-build-ufs-wifi.sh` 在 SMMU `0x1401` / `0x1400` 配为 bypass）采用 **`kIOMapCopybackCache`**，并在以下两处显式执行 ARM64 D-cache 维护（**仅限 DRAM 地址，严禁对 MMIO BAR 调用**）：
  1. [mk-wifi-s2b.py](file:///F:/UniXNU/work-bh547/mk-wifi-s2b.py)：`wifiDcacheClean` / `wifiDcacheCleanInval`（`dc cvac` / `dc civac` + `dsb sy`）接入 `wifiArenaInit`、`wifiArenaAlloc`、`wifiDmaMap`、`wifiDmaSync`。
  2. [patch_ath12k_peach.py](file:///F:/UniXNU/work-bh547/patch_ath12k_peach.py)：`out/ath12k-src/hal.c` 在 `ath12k_hal_srng_access_begin` / `ath12k_hal_srng_access_end` 中对 DRAM `tp_addr` / `hp_addr` 与 `ring_base_vaddr` 刷缓存。
- **警告：切勿将 DMA arena 改为 `WCOMB` / Non-cacheable**：`WCOMB` 会导致 `bzero`/`memcpy` 使用 `DC ZVA` 或非对齐访存时触发同步异常（data abort）。

### 3.3 已集成在 `patch_ath12k_peach.py` 与打包脚本中的 Peach 适配清单

1. `wifi7/pci.c`：增加 `PEACH_DEVICE_ID 0x110e` 并保持 PCIe ASPM 关闭（跳过 `ath12k_pci_aspm_restore`）。
2. `wifi7/hal_qcc2072.c`：`gcc_gcc_pcie_hot_rst = 0x1e40304`。
3. `wifi7/hw.c` (`qcc2072 hw1.0`)：`internal_sleep_clock = false`、`idle_ps = false`、`qmi_cnss_feature_bitmap = BIT(CNSS_AUX_UC_SUPPORT_V01)`。
4. `qmi.h` / `qmi.c`：去掉 TLV `0x33` (`on_demand_mem`)，解析 OL CPR TLV `0x22`，AUX 请求失败非致命，AUX 之后通过 QMI `0x0044` 下载 `qdss_trace_config.cfg`。
5. `core.c`：优先请求 `bdwlan.e<id>` / `bdwlan.elf`（VFS 映射到 `bd_o1.elf`），跳过 `WMI_PDEV_SET_HW_MODE(DBS)`；`pack_bh547_wifi.sh` 使用 `regdb_xiaomi.bin` 作为 `firmware/peach/regdb.bin`。
6. `htc.c`：`total_transmit_credits` 封顶为 `1`；`mac.c`：跳过 `vdev_create` 后的 `WMI_VDEV_PARAM_NSS` 和 `WMI_STA_PS_PARAM_*` burst。
7. `mhi-src/pm.c`：`flush_work` 替换为 `cancel_work_sync` + 直接运行 `st_worker`，并在 `mhi_set_mhi_state(MHI_STATE_SYS_ERR)` 之后打印 `"SYS_ERR written to MHICTRL"`（配合 `mk-wifi-s2b.py` 避免在写 `MHICTRL` 前抢先 `wifiSolDump()`）。

### 3.4 已证伪/废弃的方向（不要再试）

- `nm_modem_valid=1, nm_modem=HOST_CSTATE_BIT(0x04)`：已在 `s2g` 验证无助于 `PMF_QOS`，已于 `s2h` 回退。
- `stage4` 人为 `IOSleep(200)`：已移除。
- 怀疑 MHI 进入低功耗或 shadow register 写入无效：`s2g`/`s2h` 已实测 `mhi=00000201/00000200`（M0）且 `ce3` shadow reg 与 HW register 同步跳转到 `hw=8/8`。

---

## 4. 下一步（`bh-547-wifi-s2i`）精确修复方案：打通首次真实空口扫描

### 4.1 报错现场与代码根因

在 `bh-547-wifi-s2h` 中，虽然 `ath12k_mac_start()` 在 `+1084ms` 已经完全成功，但 `+1085ms` 触发扫描立刻失败：

1. [mk-wifi-s2b.py#L173-L184](file:///F:/UniXNU/work-bh547/mk-wifi-s2b.py#L173-L184) 发送的 `wifiSendCtrlReq(2u, ++ctrlSeq, ctrlSession, curGen)` 只发送了 40 字节的 `nw_control_header`，**没有携带任何 TLV 属性**：
   ```cpp
   hdr.operation = 2u; // NW_CONTROL_SCAN
   hdr.length = sizeof(hdr); // 40 bytes
   ```
2. WSL 端 `/root/work/xuanyuan-24A446/tmp/bh547-ath12k/Ath12kWifi/src/nw_cfg80211_control.c:59-81` 处理 `NW_CONTROL_SCAN` 时，未读取任何 `NW_CONTROL_ATTR_SCAN_SSIDS`（`ssid_bytes == 0`），却在第 `75-76` 行写出：
   ```c
   request->req.ssids = (void *)((u8 *)request + ssid_offset);
   request->req.n_ssids = ssid_bytes / 33;
   ```
   导致 `n_ssids == 0` 的同时 `ssids` 仍为**非 NULL 指针**！
3. 进入 `/root/work/xuanyuan-24A446/tmp/bh547-ath12k/Ath12kWifi/out/cfg80211/rdev-ops.h:463` 时直接触发拦截：
   ```c
   if (WARN_ON_ONCE(!request->req.n_ssids && request->req.ssids))
       return -EINVAL;
   ```
   返回 `-EINVAL`（映射为 `NW_CONTROL_INVALID` -> `CTRL_SCAN_REP status=1`），甚至尚未进入 `ath12k_mac_op_hw_scan()` 与懒创建的 `ath12k_mac_vdev_create()`！

### 4.2 推荐修复方案（建议 A + B 同时实施，最低成本也必须做 A）

> **说明**：在 Wi-Fi 7 MLO `ath12k` 中，`ath12k_mac_vdev_create()` 并非在 `dev_open()` 时调用，而是在 `ath12k_mac_initiate_hw_scan()` 期间触发。修好此问题后，下一轮 `bh-547-wifi-s2i` 将首次真正进入 `hw_scan` -> `vdev_create` ->（我们推迟的 `dp_rx_htt_setup` + `hif_irq_enable`）-> `WMI_START_SCAN`。

#### Fix A（必做，仅改 `mk-wifi-s2b.py` 即可生效）：为 `NW_CONTROL_SCAN` 附带 1 条 Wildcard `NW_CONTROL_ATTR_SCAN_SSIDS` TLV

根据 `Ath12kWifi/include/nw_control.h` 与 `src/nw_control_wire.c:32-39` 已确认的 wire 格式：
- `NW_CONTROL_ATTR_SCAN_SSIDS` 枚举值为 **`19`**。
- 每个 `NW_CONTROL_ATTR_SCAN_SSIDS` 记录为 33 字节：`(u8 ssid_len, u8 ssid[32])`。发 1 条全零记录代表 **`n_ssids = 1` 的主动通配符探测扫描（wildcard Probe Request）**，比纯被动扫描更快捕获 AP。
- TLV 头 + 对齐格式：
  - `u16 type = 19`
  - `u16 size = 4 + 33 = 37`
  - `u8 payload[33] = {0}`
  - `u8 pad[3] = {0}`（`nw_control_decode` 第 61 行严格校验填充字节必须为 `0`，且总长度 4 字节对齐：`40 + 40 = 80` 字节）

直接将 [mk-wifi-s2b.py#L169-L184](file:///F:/UniXNU/work-bh547/mk-wifi-s2b.py#L169-L184) 中的 `wifiCtrlReader` 与 `wifiSendCtrlReq` 替换为：

```cpp
static int wifiCtrlReader(void *ctx, void *dst, size_t len) {
    memcpy(dst, ctx, len);
    return 0;
}
static int wifiSendCtrlReq(uint16_t op, uint32_t seq, uint64_t session, uint64_t gen) {
    uint8_t msg[80] = {};
    struct nw_control_header hdr = {};
    hdr.magic = 0x3143574eu;
    hdr.version = 1u;
    hdr.kind = 1u;
    hdr.operation = op;
    hdr.sequence = seq;
    hdr.length = (op == 2u) ? 80u : uint32_t(sizeof(hdr));
    hdr.session = session;
    hdr.generation = gen;
    memcpy(msg, &hdr, sizeof(hdr));
    if (op == 2u) {
        // TLV: NW_CONTROL_ATTR_SCAN_SSIDS (19), len = 4 + 33 = 37, padded to 40 bytes (zeros = wildcard SSID)
        const uint16_t attr = 19u;
        const uint16_t tlvLen = 37u;
        memcpy(msg + 40u, &attr, 2u);
        memcpy(msg + 42u, &tlvLen, 2u);
    }
    return nw_wifi_control_receive(session, hdr.length, wifiCtrlReader, msg);
}
```

#### Fix B（强烈建议同步加上，根治驱动侧被动扫描隐患）：修复 `nw_cfg80211_control.c:75`

在 `Ath12kWifi/src/nw_cfg80211_control.c:75` 将：
```c
request->req.ssids = (void *)((u8 *)request + ssid_offset);
request->req.n_ssids = ssid_bytes / 33;
```
改为：
```c
request->req.n_ssids = ssid_bytes / 33;
request->req.ssids = ssid_bytes ? (void *)((u8 *)request + ssid_offset) : NULL;
```
> **注意**：`src/nw_cfg80211_control.c` 位于 `$MOD/src/`（不在 `out/`），若通过 `patch_ath12k_peach.py` 修改请做成幂等（`if old in s:`），修改后需执行一次 `00-build-ath12k-peach.sh` 重新编译 `libAth12kWifi.a`。如果只想最小改动快速验证 `s2i`，可以**仅做 Fix A**（无需重编 `libAth12kWifi.a`，只跑 `01-rebuild-wifi-s2b.sh` + `pack_bh547_wifi.sh`）。

### 4.3 下一轮 `bh-547-wifi-s2i` 完整执行命令

1. **（仅当修改了 `patch_ath12k_peach.py` 或 `Ath12kWifi/src/`，即包含 Fix B 时需要）重编 `libAth12kWifi.a`**：
   ```powershell
   wsl -d UniXNU-F -u root bash -c "tr -d '\r' < /mnt/f/UniXNU/work-bh547/00-build-ath12k-peach.sh | bash -s"
   ```
   确认输出包含 `AUDIT PASSED: 0 missing symbols`。

2. **重编内核（应用 `mk-wifi-s2b.py` 改动，同时保留完整日志供打包脚本检查）**：
   ```powershell
   wsl -d UniXNU-F -u root bash -c "tr -d '\r' < /mnt/f/UniXNU/work-bh547/01-rebuild-wifi-s2b.sh | bash -s 2>&1 | tee /mnt/f/UniXNU/work-bh547/rebuild-wifi-s2b.log"
   ```
   确认末尾输出 `STEP 0/1 COMPLETE` 与 `WIFI-S2B REBUILD COMPLETE`，且 5 个源文件 SHA 自动恢复完毕。

3. **打包 `bh-547-wifi-s2i`（注意 `XWF_ARG=4` 环境变量与 2 个位置参数 `bh-547-wifi-s2i 0`）**：
   ```powershell
   wsl -d UniXNU-F -u root bash -c "REBUILD_LOG=/mnt/f/UniXNU/work-bh547/rebuild-wifi-s2b.log XWF_ARG=4 bash <(tr -d '\r' < /mnt/f/UniXNU/work-bh547/pack_bh547_wifi.sh) bh-547-wifi-s2i 0"
   ```
   确认输出 `PACK COMPLETE (bh-547-wifi-s2i, fb-gpu=0)` 且 `bootargs bytes < 1000`。

4. **上机测试（必须在 PowerShell 7 `pwsh` 中直接执行，禁止使用 `powershell.exe`）**：
   ```powershell
   & 'F:\UniXNU\work-bh547\run-unattended.ps1' -Tag bh-547-wifi-s2i
   ```
   确认退出码为 0、`rescue` 校验等于 `d0293243c9b2b56b802208b6ff545e7effd5f874cff42f8ff33094e6de165a6c`，且随后设备回到 Android (`sys.boot_completed=1`)。

5. **拉取并解码 Active XYLOG 到 `F:\UniXNU\work-bh491\xylog-bh-547-wifi-s2i.txt`**：
   ```powershell
   & 'F:\UniXNU\work-bh547\collect-display.ps1' -Tag bh-547-wifi-s2i
   ```

---

## 5. `bh-547-wifi-s2i` 验收标准与排查预案

### 5.1 预期通过信号（Stage 2B 结项标志）

在 `xylog-bh-547-wifi-s2i.txt` 中检查以下序列全部出现：
1. `XGPU XWIFI CTRL_SCAN_REP status=0 gen=2`（不再出现 `rdev-ops.h:463` 警告）
2. `mac: hw_scan n_chan=...`
3. `mac: vdev_create id=0 rc=0`
4. `mac: deferred dp_rx_htt_setup rc=0` 与 `mac: deferred hif_irq_enable done`
5. `XGPU XWIFI SCAN_DONE scans=1 count=<N> ...`（`N > 0`）与 `XGPU XWIFI BSS #0 bssid=... freq=... rssi=... caps=... ssid=...`

### 5.2 若未一次出 BSS 时的 3 条排查分支

1. **`deferred dp_rx_htt_setup` 引起异常/卡死**：
   - 由于我们把 `dp_rx_htt_setup` + `hif_irq_enable` 放在了 `ath12k_mac_vdev_create()` 末尾，`s2i` 是第一次真正运行它。
   - 若发现 `vdev_create` 成功但 `deferred dp_rx_htt_setup` 报错（`rc != 0`）或导致紧随其后的 `WMI_START_SCAN` 超时：注意扫描阶段的 Beacon / Probe Response 均通过 **WMI 事件**（`WMI_MGMT_RX_EVENTID`）而非 HTT DP RX 环接收！可先将 `ath12k_dp_rx_htt_setup(ab)` 进一步推迟到首次扫描完成之后（或保留 `ath12k_hif_irq_enable` 单独开启以保证 CE0-CE3 WMI 收发），先拿到真实 `XGPU XWIFI BSS` 再单独排查 HTT RX 环。
2. **`SMMU_FLT` 观察**：
   - `s2h` 曾出现一次 `KMSG #1386 (+28785ms) SMMU_FLT ok=1 gfsr=0 fsr=400 far=0000e7fbeb7ee8cd fsynr=75010d sctlr=0 bank=82`（其中 `gfsr=0`、`sctlr=0` 说明 bank 82 处于 bypass 模式，未阻塞后续 `+150s` 的 WMI 收发）。
   - `s2i` 启用 `dp_rx_htt_setup` 与 scan DMA 后，需确认没有出现真正的 `gfsr != 0` 或 `fsr` fault 位。
3. **`SCAN_DONE scans=1 count=0`（扫描完成但 0 个 BSS）**：
   - 检查 `regdb.bin` 对信道的影响（2.4G/5G/6G 信道是否被标 `DISABLED` / `NO_IR`）。
   - 放开 `wmi.c` 的 RX event 日志打印（当前只打前 32 条 `nw_wmi_rx_n < 32`），确认是否收到 `WMI_MGMT_RX_EVENTID` / `WMI_SCAN_EVENTID` 及固件上报的 RSSI/信道/错误码。

---

## 6. Stage 3 路线图（Stage 2B 拿到真实 BSS 后开启）

1. **清理 Stage 2B 诊断代码**：在 `patch_ath12k_peach.py` 中收敛冗余高频日志（例如 `pre_pmf`/`post_pmf`、全量 `wmi: rx` 计数器），保留所有稳定必要的 Peach 修复。
2. **接入网络控制面与网卡接口（`WifiNet.cpp`）**：
   - 注册 `IO80211` / `IONetworkInterface`（`en0`）并与 `nw_wifi_control_*` 对接。
   - 确认 `ath12k_dp_rx_htt_setup` 与完整 DP TX/RX 环稳定运行。
3. **联调 `wpa_supplicant 2.12`**：
   - 跑通开放网络或 WPA2/WPA3-SAE 扫描 -> 选网 -> Auth/Assoc -> 4-way handshake -> `NW_CONTROL_SET_KEY` / `NW_CONTROL_SET_PORT`。
   - 打通 DHCP 获取 IP 与基础 TCP/UDP 数据面收发（`ping` / HTTP 验证）。

---

## 7. 铁律与日常操作避坑清单

- **绝对禁止永久修改的文件/目录**：
  - stock `esp.img`（`F:\UniXNU\work-bh546\boot-full-image4-bh-546-wallpaper-gpu2\esp.img`）
  - `board-drivers/DadaUfs27`
  - `F:\UniXNU\work-bh547\src`
  - `01-rebuild.sh`、`01-rebuild-wifi-s2a.sh`
  - 5 个内核/adapter 原文件（仅通过 `01-rebuild-wifi-s2b.sh` 的 `trap restore_all EXIT` 临时打补丁并校验自动复原）
- **引导参数与看门狗铁律**：
  - `WDT_SECONDS` 固定 `360`（有限看门狗）
  - `unixnu.toml` `args` 严格 `< 1000` 字节（当前 `990` B，含 `xwf=4`）
  - 严禁传 `diag=1`，严禁隐藏 `vmm-present`
- **工具链坑位提醒**：
  - **Shell 选择**：上机脚本 `run-unattended.ps1` 必须在 **`pwsh`（PowerShell 7）** 直接运行，**不能用 `powershell.exe`**（`adb push` 写 stderr 会触发 `NativeCommandError` 中断）。
  - **CRLF 问题**：从 WSL 调用 `F:\UniXNU\work-bh547\*.sh` 时务必经过 `tr -d '\r'` 去除回车符。
  - **Windows ADB 路径**：`F:\PS1018\k20proWOA\adb工具大全\adb control\adb\adb.exe`（`run-unattended.ps1` 内部使用 `F:\UniXNU\xuanyuan\tools\platform-tools\adb.exe`）。
