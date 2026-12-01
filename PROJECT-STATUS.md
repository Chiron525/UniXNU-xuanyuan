# UniXNU 项目进度看板（PROJECT STATUS）

> **当前状态**：`bh-547-ipad11-wifi-web66` 里程碑全面达成（Peach Wi-Fi 零停滞全双工收发 + Safari 完整渲染 `https://cn.bing.com/` 连续 `2/2` 通关：`bing76`、`bing77`，同镜像前置首通 `bing74` 合计 `3/3` 全项通过）。  
> **安全与基线状态**：原 rescue 分区已恢复并校验通过（`d0293243c9b2b56b802208b6ff545e7effd5f874cff42f8ff33094e6de165a6c`），`/dev/shm` 已清空，ADB 设备 `d4b6c0e7` 在线。

---

## 1. 子系统里程碑追踪

| 子系统 | 当前状态 | 最新验证基线 | 实测关键指标 |
| :--- | :--- | :--- | :--- |
| **启动 / UFS / 内核预链接** | 已通过 | `wifi-web66` (`bing76`/`bing77`) | `round=180`、`panicp=0`、`trapp=0`，40 组件 & 20 绑定预链接通过 |
| **GPU / 显示 / 触摸 / 背光** | 已通过 | `wifi-web66` (`bing76`/`bing77`) | 晚期控制中心亮度 `38→4094→53` / `38→4094→49`（`err=0 read=1 verified=True`） |
| **蓝牙 (`BTFW.GANGES`)** | 已通过 | `wifi-web66` (`bing76`/`bing77`) | 原生 UART `BTFW.GANGES.2.0.0-00355-PATCHZ-2_DEF`，`LE_SCAN rc=0`，设置页可见蓝牙设备列表，MAC `DE:29:A4:28:EF:E2` |
| **Wi-Fi (`Ath12kWifi` Peach)** | 已通过 | `wifi-web66` (`bing76`/`bing77`) | 2.4+5 GHz 双频扫描、`802.11ax` WPA2 关联、完整 DHCP DORA、零 `TCL0`/`CE4`/`GXI`/`WLAON` 停滞、零 `queue full` / `-12` / `rx_null`、`RC_RAS err=0/0/0`，MAC `A4:FF:9F:1E:99:C8` |
| **Safari 网页联网 (`cn.bing.com`)** | 已通过 | `wifi-web66` (`bing76`/`bing77`) | `path-ready=1 ready=1 primary=1 router=1 dns=2`、`getaddrinfo=0`、`bing-navigation=1`、`connected-after-bing=1`，Safari 主页完整渲染 |

---

## 2. `bh547` 阶段关键根治修复清单

1. **Peach PCIe / 出站 DMA (`TCL0` / `CE4` / `GXI`) 停滞根治**
   - 对照 `PianoWifi` 硬件参考路径，在 [work-bh547/patch_ath12k_peach.py](work-bh547/patch_ath12k_peach.py) 恢复 `.supports_shadow_regs = false`（R2 门铃直写）、QMI 特性位 `CNSS_PCIE_PERST_NO_PULL_V01 | CNSS_AUX_UC_SUPPORT_V01`、`qmi.c` 跳过 `Peach CBC` 二次切换、`mac.c` HIF 直读诊断，以及 [work-bh547/src/nw_pci.c](work-bh547/src/nw_pci.c) 保留 EP 默认 `MRRS=512B`。
   - 在 [work-bh547/mk-wifi-s2b.py](work-bh547/mk-wifi-s2b.py) 精简 `PARF_INIT` 至 `PianoWifi`/`bing50` 等效最小配置（保留 Gen2 `ctl2=00010002`、`GCC 0x52000` `anoc_ahb` bit 20、关闭 Type 1 未使用桥窗、`halt=80000014`），并将 `WifiRasDes` TLP/错误统计结构体改为栈分配，消除 `__DATA.__bss` 预链接重叠。
2. **多帧 HTTPS RX 稳定性修复**
   - 修复 `hal.c` D-Cache 清理失效及 `dp_rx.c` / `wifi7/dp_rx.c` 四路 RX 回收路径对空 `msdu` / 空 `desc_info` 的防护，长连接收包持续推进至 `+211s` 零崩溃。
3. **Safari 地址提交后 `TUIInputAssistantHostView` 闪退根治**
   - 通过 [work-bh547/patch-ui-lifecycle.py](work-bh547/patch-ui-lifecycle.py) 与 [work-bh547/history/stage-safari.py](work-bh547/history/stage-safari.py) 捕获 `MobileSafari` 崩溃报告，定位到虚拟 USB 测试键盘未卸载导致网页聚焦时触发 iPadOS 浮动输入栏 `NSLayoutAnchor` 约束异常（`SIGABRT`）。
   - 在 [work-bh547/history/stage-wifi-web-test.py](work-bh547/history/stage-wifi-web-test.py) 导出 `xuanyuan_ui_test_keyboard_close()`，于 [work-bh547/history/wifi-web-replay.inc](work-bh547/history/wifi-web-replay.inc) 提交 `bing-navigation=1` 50 ms 后卸载虚拟测试键盘，彻底解决 Safari 闪退。

---

## 3. 连续 2/2 实机验收记录与截图证据（`bh-547-ipad11-wifi-web66`）

| 轮次 | 结果 | `en0` TX/RX | `rx reo` 末次采样 (`+211s`) | `gxi` / `RC_RAS` 错误 | 晚期控制中心亮度 | Rescue 恢复校验 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `bing74`（首通） | 全项通过 | `rx=18112 tx=10758` | `reo0=564` | `0/0` / `0/0/0` | `38→4094→48` (`verified=True`) | `d0293243...` |
| `bing76`（连续第 1 轮） | 全项通过 | `rx=18280 tx=5419` | `reo0=585` | `0/0` / `0/0/0` | `38→4094→53` (`verified=True`) | `d0293243...` |
| `bing77`（连续第 2 轮） | 全项通过 | `rx=19335 tx=6328` | `reo0=561` | `0/0` / `0/0/0` | `38→4094→49` (`verified=True`) | `d0293243...` |

> 注：以上三次测试均经测试通道自动完成；期间 `bing75` 因关联前偶发测试键盘绑定超时（`XPOWERHID BIND bound=0`）及 `round=132` 偶发 `XYPAN001` 未进入 Safari 流程，已记录于 [work-bh547/HANDOFF-BH547.md](work-bh547/HANDOFF-BH547.md)。

### 精选验收截图（取自 `bing77`）

| Safari 渲染 `cn.bing.com` | Wi-Fi 已连接与双频列表 | 关于本机 MAC | 蓝牙设置与扫描发现 |
| :---: | :---: | :---: | :---: |
| ![Safari Bing Page](docs/milestones/bh547-wifi-safari/ui-verify-bing-page.png) | ![Wi-Fi Connected](docs/milestones/bh547-wifi-safari/ui-verify-wifi-connected.png) | ![About Device](docs/milestones/bh547-wifi-safari/ui-verify-about.png) | ![Bluetooth Settings](docs/milestones/bh547-wifi-safari/ui-verify-bluetooth-settings.png) |

---

## 4. Backlog / 后续待办事项

- [ ] **自动化测试夹具加固**：在 `stage-wifi-web-test.py` 为虚拟测试键盘 `waitForBinding()` 增加有限重试窗口，消除冷启动偶发 `XPOWERHID BIND bound=0`。
- [ ] **偶发堆内存问题排查**：定位冷启动前期偶发的 XNU `XYPAN001`（`element modified after free`，曾出现在 `bing65`/`bing67`/`bing70`/`bing75`）。
- [ ] **锁屏首帧交互同刻取证**：同步验证首个锁屏画面下电量显示与物理触摸响应时序。
- [ ] **下一阶段外设 Bring-up**：推进音频、传感器、摄像头与电源管理等后续硬件子系统（建议在 GitHub Desktop 中从 `main` 拉取新特性分支 `feat/bh548-*` 开发）。

---

## 5. GitHub Desktop 日常项目管理工作流

1. **查看里程碑快照**：在 GitHub Desktop 中切到 `History` 标签页即可查看基线初始化、`work-bh547` 源码脚本与里程碑看板提交，以及标签 `milestone-bh547-wifi-safari`。
2. **发布到 GitHub 远端**：点击右上角 **Publish repository**，按需勾选 Private/Public 后推送 `main` 分支及标签。
3. **后续开发规范**：每开启新子系统（如 `bh548`）通过 **Branch -> New branch** 新建 `feat/<subsystem>` 分支；每次实机验证收敛后更新本看板与对应 `HANDOFF-*.md` 再提交。
