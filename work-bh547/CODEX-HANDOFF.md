# Codex 交接本 — bh-547（小米 15 Ultra 跑 iPadOS 27）

> 生成时间：2026-11-28 07:30（Asia/Shanghai）
> 用法：把整份文件交给 Codex，工作目录设为 `F:\UniXNU\work-bh547`。
> 更详细的历史、每轮结果和证据见同目录的 `HANDOFF-BH547.md`（第 3、4、6 节）。本交接本与它冲突时，以本交接本为准。

---

## 0. 一句话任务

在 `bh-547-ipad11-*` 这条线上持续迭代：**修好亮度 → 设置里 Wi-Fi 能打开并列出周围网络 → 设置里蓝牙能打开 → 主屏幕上的 Safari 能启动**。每一轮都**不能让已经能用的功能退步**，所有已有进度都**不能丢**。

---

## 1. 环境

| 项目 | 值 |
|---|---|
| 主机 | Windows，`chiron` |
| 目标设备 | Xiaomi 15 Ultra（`xuanyuan`，SM8750），ADB 序列号 `d4b6c0e7` |
| 系统 | iPadOS 27.0.1（`24A446`）on UniXNU（`xnu-12377`），ADT 身份 `iPad17,2` |
| Wi-Fi | Qualcomm Peach（`17cb:110e`，WCN7880），驱动 `Ath12kWifi`（Linux `ath12k` 移植） |
| 项目目录 | `F:\UniXNU\work-bh547`（WSL 里是 `/mnt/f/UniXNU/work-bh547`） |
| 设备日志 | `F:\UniXNU\work-bh491\xylog-<tag>.txt` |
| WSL | 发行版 `UniXNU-F`，用 root；根目录 `/root/work/xuanyuan-24A446` |
| 早期辅助脚本 | `C:\Users\chiron\Documents\Codex\2026-11-21\15-ultra-xuanyuan-unixnu-24a446-c\work\bh227`（打包脚本里的 `$W`） |

**调用约定**
- WSL 脚本：`wsl -d UniXNU-F -u root bash -c "tr -d '\r' < /mnt/f/UniXNU/work-bh547/<script>.sh | bash -s ..."`。一定要先去掉 CR。
- 上机脚本只能用 **PowerShell 7（`pwsh`）**，不能用 `powershell.exe`：adb 写 stderr 会触发 `NativeCommandError`。

---

## 2. 当前状态（截至 2026-11-28 07:30）

### 2.1 最近一次可用的基线
- **`bh-547-ipad11-settings-wifinet4-r2`**（11-27 23:11 上机）
  - `round=180`、`panicp=0`；rescue 已恢复到基线。
  - `XWIFI START rc=0`、`IF_PUBLISH rc=0`、`en0 is up`。
  - 设置页能看到 Wi-Fi 接口，但扫描不出网络（原因见 3.2）。
- 内核基底：`boot-full-image4-bh-547-ipad11-settings-wifinet-route4`（kernel macho sha256 `ddfac63ac66cb0e96787dc206c4bc5e9cf86e82d0135586968f5b315a2911743`）。
- **亮度的参照轮**：`bh-547-ipad11-about1` / `bh-547-ipad11-net2`。这两轮拖动亮度滑块时，每次请求都写进了面板（`XBL APPLY ok=1`，`err=0`）。

### 2.2 已改动、但还没编译和上机验证的文件
这些是 Kiro 改的，它因额度用完停在这里。原文件都备份在 `history\*.20261128-0709`。

| 文件 | 改动 | 目的 |
|---|---|---|
| `patch-gop-pageflip.py` | `patch_backlight()` 中 `CommandWindow::begin()` 改为最多轮询 50 ms，等 scanout 回到 splash 缓冲、DSI `pattern==0`（读到 `UINT32_MAX` 仍立即失败）；重试上限 `failures < 3u` 改为 `< 16u` | 修亮度 |
| `mk-wifi-s2b.py` 和由它重新生成的 `01-rebuild-wifi-s2b.sh` | attach 块去掉 `!systemInterface` 条件，xwf=5 下也会执行 `nw_wifi_control_attach()` 和 `NW_CONTROL_INFO` | 修 Wi-Fi 扫描 |
| `F:\UniXNU\xuanyuan\work\ipados-27.0.1-24A446\board\board.toml` | `[adt.bluetooth]` 增加 `transport-speed = 3200000` | 修蓝牙发布 |
| `BUILD-RECIPE.md`（新建） | 构建命令还原稿，**未验证，且缺 prelink 步骤**，见第 4 节 | 构建复现 |

**`mk-wifi-s2b.py` 改动的副作用**：attach 之后，后面的 `GET_CHANNELS` 和内核自带的 26 信道扫描在 xwf=5 下也会跑。这能让开机后很快就有 BSS 列表，但可能和 wifid 的扫描撞车（cfg80211 返回 `-EBUSY`）。上机后看日志：如果冲突，就给信道扫描循环加上 `!systemInterface` 条件，只保留 attach/INFO。

---

## 3. 已定位的根因（核实即可，不用重新调查）

### 3.1 亮度失效
- 从 `ipad11-display-flip1` 起，启动参数里有 `xflip`（GOP 页面翻转，现在是 `xflip=2`），之后亮度写入就间歇性失败：
  `XGPU XBL APPLY ok=0 target=.. att=N step=4 d0=0xfc800000|0xfda00000 d1=0x30000|0x30005`
- `step=4` 表示 `CommandWindow::begin()` 拒绝开窗。`d1 = (CTL flush << 16) | (DSI status & 0xffff)`：翻转已提交、还没在 vsync 生效，或 DSI 正忙时，`begin()` 直接返回失败。`updateFired` 只重试 3 次、每次隔 32 ms 就放弃。
- 典型轮次：
  - `display-sync2`：失败 41 次。
  - `sync3`、`sync-irq1`、`batched1-repeat`：开机写亮度的 3 次重试全部失败，亮度卡在 614。
  - `radio1`、`wifinet3`：前 2 次失败，第 3 次才成功。
- 翻转线程是通过 `xuanyuan_dpu_with_clock()` 在同一把 `PanelLockGuard` 下发起翻转的。所以在锁内轮询等待时，不会有新的翻转插进来。

### 3.2 Wi-Fi 设置页扫不到网络
- xwf=5（systemInterface，由 WifiNet 适配层接管）时，`mk-wifi-s2b.py` 跳过了 `nw_wifi_control_attach()`，`Ath12kWifi/src/nw_cfg80211_control.c` 里的 `owner` 一直是 0。
- 链路：wifid 发 `set type 10 (SCAN_REQ)` → `WifiNet.cpp` 调 `nw_wifi_scan_frequencies()`，存下请求并返回 0 → `nw_mainline_run()` 调 `nw_cfg80211_event_send()`，因 `owner==0` 返回 `NW_CONTROL_NOT_READY`，`rdev->ops->scan` 从未被调用 → 12 s 后超时，回报一个空的 scan_done。
- 所以日志里 `STAT scans=0 bss=0`，`get type 11 → 5(EIO)`（列表为空），`get type 103 → 2(ENOENT)`（没有已连接网络）。
- 对照：非 xwf=5 的构建（比如 `ipad11-settings-map1`）里，内核自扫能得到 `SCAN_DONE scans=26 count=63`。
- 源码位置（WSL）：
  - 适配层原稿：`/root/work/xuanyuan-24A446/UniXNU-sheng/package/WifiNet.cpp`
  - 实际参与构建的版本：`/root/work/xuanyuan-24A446/tmp/a830-src24-persist/WifiNet.cpp`（由 `prepare-settings-wifi.py` 生成）
  - 驱动：`/root/work/xuanyuan-24A446/tmp/bh547-ath12k/Ath12kWifi`

### 3.3 蓝牙
- 设备上 `bluetoothd`（pid 94）已经在跑。
- `BluetoothProbe.cpp:259-261` 要求 ADT `/arm-io/bluetooth` 同时满足 `transport-encoding == 1` 和 `transport-speed == 3200000` 才发布服务。原 `board.toml` 缺 `transport-speed`，已补上（见 2.2）。
- 还要核对：`transport-speed` 在 ADT 里的编码类型是否和 `BluetoothProbe.cpp` 的读取方式一致（4 字节小端整数）；该节点用到的 UART/GENI 地址（UART14 `0x00898000`）是否适用于 SM8750。
- ADT 由 `patch_adt_homebar.py` 写入，在打包的最后一步执行，读的是 `board.toml`。

### 3.4 Safari
- 系统 APFS 镜像的 `/Applications/` 里**没有** `MobileSafari.app`，只有 `SafariViewService.app`、`Web.app`、`WebSheet.app`。
- `MobileSafari.app` 在 `/private/var/staged_system_apps/`，是要在首次启动时装进数据卷的预置系统应用。日志的 PROC 列表里从来没出现过 `MobileSafari`。
- 下一步：查清这一步安装为什么没发生（installd、SpringBoard 首启迁移、trustcache、数据卷是否每轮重置，等等），再用最小的改动修复。

### 3.5 已知的偶发故障（不是退步）
- `XGPU XWIFI FAIL step=tlmm-gcc-map`：S1 上电时映射 TLMM（`0x0f100000`）或 GCC（`0x00100000`）偶尔失败。`wifi-s2n`、`display-flip-pmap1`、`settings-wifinet4` 都出现过，同一镜像原样重跑就正常。遇到时先原样重跑一次，再下结论。
- 可选加固：在 `mk-wifi-s2a.py` 第 539–546 行加映射重试（最多 4 次、间隔 200 ms），并分别记录 TLMM/GCC。

---

## 4. 构建与上机流程

### 4.1 三个阶段
1. **内核基底**：`01-rebuild-wifi-s2b.sh` → `prelink-settings-network.py` → `pack_bh547_wifi.sh`，产出 `boot-full-image4-<tag>-routeN\`。
2. **Metal 二次打包**：`pack-display-metal.py <base> <build> <out> ...`，把 `NativeAdrenoMetal.bundle` 换进 esp。**这个才是上机用的镜像**。
3. **上机**：`run-unattended.ps1`，再用 `collect-display.ps1` 取日志。

### 4.2 已确认的参数（route4 / wifinet4）
- **rebuild 环境变量**：`XY_PMAP_TEARDOWN=1 XY_WIFI_SETTINGS=1 PAGE_FLIP_BUILD=1 A830_GMU_MEMORY_FIRST=1 A830_THERMAL_LOOP=1`（`XY_IPI_CONFIG` 不设）。脚本里都有对应变量（`${XY_PMAP_TEARDOWN:-0}`、`01-rebuild-with-cand.sh` 的 `${XY_WIFI_SETTINGS:-0}`、`${PAGE_FLIP_BUILD:-0}` 等）。
- **pack 环境变量**：`XWF_ARG=5 UI_REPLAY=2 PAGE_FLIP=2 REBUILD_LOG=<对应的 rebuild 日志> PRELINK_DIR=<对应的 prelink 输出目录>`，位置参数是 `<tag> 0`（fb-gpu=0）。
- **route4 启动参数要点**：`xwf=5 xflip=2 xy-ui=2 xpool=1024 fb-gpu=0 a830dv=1 xbl=1 ...`，`bootargs bytes: 1006`。
- **Metal 二次打包**：wifinet4 相对 route4 改成 `xpool=768`，并加了 `ca-memoryless=0`，对应参数是 `--gpu-pool-mib 768 --ca-memoryless-off`。

### 4.3 还缺的部分（第一步就补）
- **prelink 步骤**：route4 的 prelink 输出在 `/root/work/xuanyuan-24A446/tmp/image4-device-full/v2-ipados27-bh547-settings-wifinet-route4/`，由
  `prelink-settings-network.py --tree ... --board-status ... --baseline-dir ... --output-dir <该目录>`
  生成（日志：`prelink-ipad11-settings-wifinet-route4.log`，结尾 `Settings network prelink passed: 40 components and 20 bound imports`）。三个参数的实际路径没记在任何脚本里，去 WSL 的 `/root/.bash_history` 找。
- **漏掉的后果**：打包时没带 `PRELINK_DIR`，`pack_bh547_wifi.sh` 会退回默认的 `v2-ipados27-bh227`，内核里就没有 `IONetworkingFamily`，设置里的 Wi-Fi 会直接消失。
- **Metal 二次打包参数**：`build` 目录和 `--baseline-report` 的真实路径同样要从命令历史里核实（`BUILD-RECIPE.md` 第 2 节里是推测的）。

### 4.4 上机
```powershell
# pwsh 7
& 'F:\UniXNU\work-bh547\run-unattended.ps1' -Tag <tag>       # 约 6–7 分钟；结束时校验 rescue 回到基线，不一致就报错
& 'F:\UniXNU\work-bh547\collect-display.ps1' -Tag <tag>      # 日志 -> F:\UniXNU\work-bh491\xylog-<tag>.txt，截图 -> 镜像目录 scanout.png
```
- 同一镜像原样重跑，用 `auto-rerun.ps1 -Source <旧tag> -Tag <新tag>`：复制打包产物、校验 SHA、上机、取日志，并输出摘要。
- `run-unattended.ps1` 发现镜像目录里已有 `device-result.json` 就会拒绝运行，所以每轮都要用新目录。

### 4.5 UI 自动操作（截图验证）
- 自动操作由 `settings-ui-replay.inc` 驱动（`xy-ui=2`），日志里是 `XGPU XUI INPUT ...` 和 `XGPU XUI SHOT ...`。
- 需要扩展：打开 设置 → Wi-Fi、设置 → 蓝牙，再点 Safari，每一步都截图。
- 验证亮度要拖动亮度滑块：`ipad11-about1` / `ipad11-net2` 那几轮的操作里有拖滑块（日志里 `XBL REQ` 连续变化），可以参照它们。

---

## 5. 推进顺序与汇报点

每到一个汇报点就**停下来，把结果交给用户**，等用户说"继续"再往下做。

| 步骤 | 内容 | 完成标准（汇报点） |
|---|---|---|
| a | 补全并验证 `BUILD-RECIPE.md`：用当前**原始**输入（`history\` 里改动前的版本，加原 `board.toml`）原样重编 route4，起新 tag | kernel macho sha256 等于 `ddfac63a…`，bootargs 一致；不一致要解释原因 |
| b | 应用亮度修复，编译、上机，操作里拖动亮度滑块 | 全部 `XBL APPLY ok=1`，最终 `err=0`，滑块请求都写进面板 |
| c | 应用 Wi-Fi 修复 | 设置 → Wi-Fi 列出真实网络（截图），日志里有 ath12k 真实扫描和 `scans>0` |
| d | 应用蓝牙修复 | 设置 → 蓝牙的开关能打开并保持（截图） |
| e | Safari | 主屏幕有 Safari 图标，点开不崩溃（截图）；等 Wi-Fi 能连网后再验证能打开网页 |

另外，以下情况也要提前停下汇报：连续 6 轮没有进展；某个检查项退步且修不好；遇到第 7 节的任何情况。

---

## 6. 每轮必须通过的检查（防止退步）

| 编号 | 检查项 | 基线 |
|---|---|---|
| G1 | xylog 头 `round=180`、`panicp=0`、`trapp=0`；手机回到 Android；`run-unattended.ps1` 确认 rescue 恢复到 `d0293243c9b2b56b802208b6ff545e7effd5f874cff42f8ff33094e6de165a6c` | wifinet4-r2 |
| G2 | `XGPU XWIFI START rc=0`（单次 `tlmm-gcc-map` 先原样重跑一次） | wifinet4-r2 |
| G3 | 所有 `XGPU XBL APPLY` 都是 `ok=1`，最终 `XBL st=... err=0`；滑块请求都写进面板 | about1 |
| G4 | UI 操作 `INPUT ... ok=1`，截图都取到，没有比基线多出来的 XFLIP/fence 超时 | wifinet4-r2 |
| G5 | （从步骤 e 起）Safari 能启动，没有新增的 MobileSafari/WebContent 崩溃 | — |

**不允许**靠关掉已经能用的功能来通过检查。有一项退步，就先修好或撤回改动。

---

## 7. 保护已有进度（用户硬性要求）

- 每一轮用**新的唯一 tag**（`bh-547-ipad11-<主题><N>`），**不覆盖、不删除**任何已有的 `boot-full-image4-*` 目录、日志和 xylog。
- 修改任何已有脚本或补丁前，先复制到 `history\<文件名>.<YYYYMMDD-HHMM>`。能加新补丁脚本就不要重写已经能用的脚本。
- 每轮结束，在 `HANDOFF-BH547.md` 末尾新建或追加 **"## 9. 进度日志"** 表格，**用中文**，列为：时间 | tag | 改动 | G1–G5 | Wi-Fi/蓝牙/Safari 结果 | 下一步。同时记下"当前最好的可用镜像"。

---

## 8. 铁律

- **绝对不能修改**：`F:\UniXNU\work-bh547\src`、`F:\UniXNU\work-bh546\boot-full-image4-bh-546-wallpaper-gpu2\esp.img`（stock）、`board-drivers/DadaUfs27`、`01-rebuild.sh`、`01-rebuild-wifi-s2a.sh`。后者确实需要重新生成时，只能通过 `mk-wifi-s2a.py`，并且记录下来。
- 5 个内核/适配层原文件（`systemcalls.c`、`A830Probe.cpp`、`XuanyuanButtonHid.cpp`、`XuanyuanBacklight27.cpp`、`NativeLegacyDisplay.cpp`）只能在重编脚本里临时打补丁，靠 `trap restore_all EXIT` 自动还原。每次编译后确认日志里的 `Restored ...` SHA 都已还原。
- `WDT_SECONDS=360`；**禁止** `diag=1`；**禁止**隐藏 `vmm-present`；bootargs 必须 `< 1024` 字节（`pack_bh547_wifi.sh` 会断言）。
- DMA arena 保持 `kIOMapCopybackCache`，不要改成 WCOMB 或 Non-cacheable。
- **rescue 校验失败，或 adb 找不到手机：立即停下汇报，绝不手动刷写分区。**

---

## 9. 开工指令（可直接粘贴给 Codex）

> 请先完整阅读 `F:\UniXNU\work-bh547\CODEX-HANDOFF.md`，再看 `HANDOFF-BH547.md` 的第 3、4、6 节。按交接本第 5 节的顺序，从步骤 a 开始：补全 `BUILD-RECIPE.md`（尤其是 prelink 步骤，以及 `PRELINK_DIR` 和 Metal 二次打包的真实参数，从 WSL `/root/.bash_history` 和各日志核实），用改动前的原始输入原样重编 route4，起新 tag，并比对内核 SHA。完成后停下汇报。全程遵守第 6–8 节的检查、进度保护和铁律。
