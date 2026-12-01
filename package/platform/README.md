# xuanyuan 平台与内存

本轮以小米 15 Ultra（`25019PNF3C`、SM8750）、iPadOS 27.0.1 `24A446` 和通过联网测试的 `wifi-web66` 为基线。核对范围包括 ARM CPU、中断、定时器、固件到 XNU 的内存交接，以及已启用设备的 DMA。 [官方验收范围](https://unixnu.com/zh/porting/platform) · [板级移植记录](F:/UniXNU/xuanyuan/work/ipados-27.0.1-24A446/board/porting.toml)

## 固定已验收的成果

基线镜像保留原标签、字节和实机记录。后续改动使用独立构建标签和输出目录。比较候选时，从 `work-bh547` 运行 `sha256sum --strict -c platform/accepted-baselines.sha256` 核对已有产物，再按对应的实机验收项验证候选。 [基线 SHA-256](F:/UniXNU/work-bh547/platform/accepted-baselines.sha256)

| 基线 | 已验收范围 |
| --- | --- |
| `safari2` | 亮度、触控、设置交互和 Safari 启动，台账 G1–G5。 [实机总表](F:/UniXNU/work-bh547/HANDOFF-BH547.md:245) |
| `bt-runtime15` | 原生 UART 蓝牙扫描和设置页设备列表。 [实机记录](F:/UniXNU/work-bh547/HANDOFF-BH547.md:275) |
| `wifi-web66` | Wi-Fi 扫描和 Safari 联网。`bing77` 是采用该基线镜像加测试配置的实机记录。 [实机联网](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-bing77.txt:61845) |
| `platform-amp8-gpu3` | 八核、Edge 两簇、实际内存交接、正常 UFS 与 Wi-Fi DMA、180 次采样。 [实机核验](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-platform-amp8-gpu3/platform-check.json) |
| `dma-ufs-guard6` | UFS 热复位、DMA 隔离与复位后同块读取。 [专项核验](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-ufs-guard6/platform-check.json) |
| `dma-wifi-reset15` | 修正双缓冲映射后的 180 次整机采样、两块缓冲的拷贝和 DPU 确认翻页。界面动效与 Wi-Fi 热复位专项继续验收。 [整机实测与专项状态](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-wifi-reset15/platform-check.json) |

## CPU 和启动描述

- 启动核 MPIDR 为 `0`。次级核为 `0x100`、`0x200`、`0x300`、`0x400`、`0x500`、`0x10000` 和 `0x10100`。板级 DTS 启用全部八核，PSCI 1.0 使用 SMC。
- GICv3 distributor 为 `0x16000000+0x10000`，redistributor 为 `0x16080000+0x200000`，步长 `0x40000`。共享 DTSI 补入一个 redistributor 区域和 19.2 MHz ARM timer。定时器的 4 个 PPI 索引为 `13/14/11/10`，均为低电平触发。
- ArmCpu 使用虚拟定时器。FDT 的 `soc` 绝对地址经生成器转换为 ADT `arm-io` 相对地址。以 `dtc`、`fdtget`、ADT 生成及每核递增的 XNU 定时器和 IPI 计数核对。 [原厂 GIC 数据](F:/UniXNU/xuanyuan/work/v38-resume/xuanyuan-a830-inputs/runtime.dts:8279) · [原厂 timer 数据](F:/UniXNU/xuanyuan/work/v38-resume/xuanyuan-a830-inputs/runtime.dts:8426) · [原基线 XNU 计数](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-bing77.txt:8137)

Android 的 CPU 调频接口确认 CPU 0–5 属于最高 3.5328 GHz 的频域，CPU 6–7 属于最高 4.32 GHz 的频域，与原厂 `cpu-map`、缓存和容量信息一致。`dma-translate2` 的设备 ESP 含全部八个 affinity，八个节点均缺少 `cluster-type`。 [官方簇配置](https://unixnu.com/zh/porting/platform#能效簇与性能簇) · [原厂 CPU 图](F:/UniXNU/xuanyuan/work/v38-resume/xuanyuan-a830-inputs/runtime.dts:228) · [实机 ESP](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-translate2/esp-readback.img)

`platform-amp1` 的预链接与 ESP 校验通过。实际打包 ADT 含六个 E 核和两个 P 核。对应内核启用 Edge 调度，前台工作有性能簇初始偏好。候选保留 UFS 与 Wi-Fi 的 DMA 翻译，启动参数未选择复位或保护页探针。E/P 处理器集初始化和簇间工作分配待实机检查。 [内核补丁](F:/UniXNU/work-bh547/platform/xuanyuan-cpu-amp.patch) · [镜像清单](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-platform-amp1/platform-build.json)

`platform-amp1` 于 16:19 临时启动。实机日志确认 Edge 识别两个簇，六个 E 核、两个 P 核。八核的定时器和 IPI 计数均增长。UFS 使用翻译后的 IOVA 启动，Wi-Fi QMI 就绪后取得 49 个 2.4 GHz 和 30 个 5 GHz BSS，蓝牙 UART 完成扫描。第 88 个采样是最后一次写入常规日志。独立 panic 块在其后记录了 IOPMrootDomain 注册通知时的释放后内存修改。Android ADB 在 204.62 秒后重连，`rescue` 恢复哈希一致。早期计数点在非启动处理器集创建之前，打印的 `psets=1` 只覆盖这个阶段。`platform-amp2` 把计数点移至创建结束。该版 ESP 中的 UI 计数代码在 BSD 编译阶段被条件编译裁掉。新版由内核的 Recount 提供只读数据，现有 UI 回放日志负责记录 SpringBoard 和设置的 E/P CPU 时间。 [簇初始化](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-platform-amp1.txt:17) · [八核计数](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-platform-amp1.txt:17564) · [独立 panic 栈](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-platform-amp1/panic-backtrace.txt) · [计数补丁](F:/UniXNU/work-bh547/platform/xuanyuan-cpu-amp.patch)

`platform-amp3` 实机初始化两个 Edge 处理器集，六个 E 核、两个 P 核。八核定时器和 IPI 均增长，180 个采样无 panic 或 trap，独立 panic 块未刷新。界面回放期间，SpringBoard 的 E/P 时间分别为 8,085,045 和 368,878,117 个计数，P 簇占 97.9%。设置进程分别为 719,025 和 227,743,366 个计数，P 簇占 99.7%。本轮双频扫描和蓝牙扫描通过。全项校验缺少 Wi-Fi 开启总线主控前两条 stream 的记录，更新的诊断会稍后从硬件重读两条 stream，并记录初始接管时 BME 为 0 的事实。Android 返回后已恢复并读回核对 `rescue`。 [Edge 处理器集](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-platform-amp3.txt:17) · [UI 回放日志](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-platform-amp3.txt:45205) · [恢复校验](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-platform-amp3/rescue-restore.txt)

板级常规构建现在直接编译当前 DTS，并按板级补丁序列启用 Edge。次核启动前回写复位交接、启动参数和页表指针，CPU MMU 初始化时验证 16 位 ASID 支持。主机生成的 DTB 与 `platform-amp4` 的硬件 DTB 哈希一致，普通 ADT 生成器读回八个 MPIDR、六 E 两 P 和 19.2 MHz 定时器。重打包 `platform-amp4` 和历史 `dma-wifi-reset6` 后核对了实际 ESP 内核、ADT 及启动参数，FAT 文件时间随打包时间变化。 [板级 DTS](F:/UniXNU/xuanyuan/work/ipados-27.0.1-24A446/board/dts/xuanyuan.dts:61) · [正式补丁序列](F:/UniXNU/xuanyuan/work/ipados-27.0.1-24A446/board/patches/xnu-12377/series:10) · [核验的镜像](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-platform-amp4/platform-build.json)

`platform-amp3` 的设备 ESP 内核与清单哈希一致。反汇编 `_pmap_bootstrap` 确认，它读取 `ID_AA64MMFR0_EL1` 审核 16 位 ASID，并在进入后续内存初始化前拒绝其他 ASID 宽度。该内核在手机上完成了 180 个采样。 [设备 ESP](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-platform-amp3/esp-readback.img) · [实机日志头](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-platform-amp3.txt:1)

主机用 `build-native.sh` 和明确指定的 `reset6` 存储归档链接了 arm64e 原生 XNU。实际 Mach-O 含 Edge 调度表、位于 `__KLDDATA` 的处理器集数组和四个 UFS 日志入口，未解析符号为零。本次运行使用 `--skip-prelink`。构建记录保存了 XNU 源码版本和归档、内核、DTB 的哈希。 [原生链接记录](F:/UniXNU/xuanyuan/work/ipados-27.0.1-24A446/native-board-platform-amp.log:1) · [板级流程](F:/UniXNU/xuanyuan/work/ipados-27.0.1-24A446/build-native.sh:19)

板级默认归档步骤从当前源码编译 UFS、APPS SMMU 与 `ArmSmmu4K`，使用同一 XNU 目标的编译记录。内核链接由 defconfig 指定归档。用 `build-native.sh` 生成了零未解析符号的 arm64e Mach-O，并从机器码确认 `bsd_init` 在 `vfsinit` 后调用存储启动入口。重复编译得到相同的归档 SHA-256，归档变化会触发重新链接。 [板级归档配置](F:/UniXNU/xuanyuan/work/ipados-27.0.1-24A446/board/board.toml:18) · [主机构建记录](F:/UniXNU/xuanyuan/work/ipados-27.0.1-24A446/native-board-platform-storage.log:1)

修正三处诊断代码的 `kprintf` 声明后，用 `build-prelink.sh` 生成了 RELEASE-LTO 参考内核。严格预链接对该轮参考内核重新匹配，报告四个未解析引用均来自 `com.apple.security.Image4`，未生成可加载的 fileset。归档阶段失败时，构建脚本会保留历史报告，并只导出本轮新写入的失败报告。 [RELEASE 编译修订](F:/UniXNU/xuanyuan/work/ipados-27.0.1-24A446/board/patches/xnu-12377/xuanyuan-boot-log-release-kprintf.patch) · [预链接日志](F:/UniXNU/xuanyuan/work/ipados-27.0.1-24A446/native-board-platform-prelink.log:1) · [本轮失败报告](F:/UniXNU/xuanyuan/work/ipados-27.0.1-24A446/prelink-platform-storage.failed.json:174)

## RAM 归属

从 `safari2` 实机 ESP 读回的 UEFI 图与 `wifi-web66` 使用相同的 `boot.img`。它显示 DarwinBoot 已在 `0x8c0004000` 分配 8 GiB `EfiLoaderCode`。原 ADT `/chosen/dram-base` 与 `/chosen/dram-size` 仍写着 `0x80000000`，和运行时分配脱节。另外，Wi-Fi 驱动固定使用的低位 128 MiB 仍落在 `EfiConventionalMemory` 中。 [历史实机读回](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-safari2/esp-readback.img) · [板级 DTS](F:/UniXNU/xuanyuan/work/ipados-27.0.1-24A446/board/dts/xuanyuan.dts:21)

| 区间（末端不含） | 所有者和用途 |
| --- | --- |
| `0x89e00000–0xa3500000` | 固件 PIL 保留区。包含 GPU 微码和 ADSP 等外设固件。 |
| `0xa7000000–0xa8000000` | UEFI 的固件卷、栈、运行时信息与早期分配。FD 基址为 `0xa7100000`，固定长度 3 MiB。 |
| `0xe3800000–0xeb800000` | 固件保留的 Peach PCIe DMA 区。CPU 以 copyback 映射，当前 Wi-Fi 将其中 120 MiB 通过 APPS SMMU 翻译。 |
| `0xfc800000–0xff300000` | 显示保留区。单缓冲 GPU 送屏写入 GOP 起始地址 `0xfc800000`。双缓冲翻页还使用 `0xfda00000`。 |
| `0x8c0000000–0xc00000000` | 板级 DTS 和 ADT 描述的连续高位 DRAM，共 13 GiB。原厂 FDT 中相邻的两段分别为 5 GiB 和 8 GiB。 |
| `0x8c0004000–0xac0004000` | `platform1` 实机记录的 DarwinBoot 8 GiB 分配。分配器从高位 DRAM 选取范围并匹配 kernel 对齐。内核、ADT、trust cache、GPU addon 和 Data 种子从这一窗口交接。 |

候选的附加 boot FDT 沿用已验证的 bootloader 输入。板级 `hardware.dtb` 生成 XNU 的三个内存属性，并在 ESP 的 ADT 中仅更新这三个字段。`platform1` 沿用 `wifi-web66` 的 XNU、trust cache、GPU addon、易失 Data 种子和启动参数。实机分配的末端比该镜像所写的 DRAM 末端高 16 KiB。`platform2` 依据同轮 UEFI 图把 `dram-size` 改为 13 GiB，`darwinboot-memory-size` 仍为 8 GiB。两版都由 DarwinBoot 用运行时选定的地址和大小填写 XNU boot args。 [原厂高位内存](F:/UniXNU/xuanyuan/work/v38-resume/xuanyuan-a830-inputs/runtime.dts:26) · [platform1 校验清单](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-platform1/platform-build.json) · [打包入口](F:/UniXNU/work-bh547/platform/pack-platform.py)

## DMA 归属与采样

| 设备 | 当前地址和归属 | 实机验证口径 |
| --- | --- | --- |
| UFS | APPS SMMU `0x15000000`，SID `0x60`。翻译使用 bank 81、32 位 IOVA、36 位物理输出和 4 KiB 页。实机将 `0xeb7c0000` 映射至 XNU 分配的 `0x8c49d6000`，共 248 KiB。存储驱动持有请求队列并显式同步 D-cache。 | 读出 `OS` 和 `SystemOS` 根清单，核对实际 context、IOVA 和物理缓冲。 |
| Peach PCIe0 | APPS SMMU 的 SID `0x1400/0x1401`。Wi-Fi 持有 bank 82 和两条 stream，以 32 位 IOVA、36 位物理输出和 4 KiB 页将 `0xe3c00000` 映射至保留缓冲 `0xe3800000`，共 120 MiB。驱动按缓冲方向清理或失效 D-cache。 | 核对两个 slot、Wi-Fi bank、全局状态和故障位，获得 2.4 GHz 和 5 GHz 的空口结果。 |
| Adreno 830 / GMU | 独立 GPU SMMU `0x03da0000`。GPU 和 LPAC 的 SID `0/1` 走 slot 0/3、bank 0、ASID 1。GMU 的 SID `5` 走 slot 1、bank 2、ASID 3。32 位 IOVA、36 位物理输出，使用 4 KiB 页映射 XNU 分配的内存。GPU 客户地址窗口为 2 GiB，GPU 内核缓冲和 GMU 固件区的 CPU 映射采用 write-combining。 | 核对 GPU 硬件 fence 追平提交，检查 SMMU 和 GMU 故障计数。 |
| 显示 | APPS SMMU 的非安全 SID `0x800/0x802` 走 slot 2、bank 2。当前 GOP 扫描从保留区的 32 位直接地址 `0xfc800000` 开始，CPU 映射禁用缓存。独立实测曾将 32 位 IOVA 映射到 4 GiB 以上的物理页。 | 从 UEFI 图核对保留缓冲。按启动配置核对实际翻页或 GPU 送屏完成计数。历史非恒等映射验证了高位 IOSurface 的 24 帧硬件扫描。 |
| S3910 触控 | 触控驱动持有 APPS SMMU bank 5、GPI SID `0xb6` 和 GENI SID `0xa3` 的租约。32 位 IOVA `0x10000000–0x10004fff` 以五个 4 KiB 页映射到低于 36 位上限的动态物理缓冲，覆盖收发环、事件环和收发数据。提交前清理 CPU 写入的缓冲，完成后失效事件及接收页的 D-cache。 | S3910 收包经 GPI 传输，核对硬件完成及零错误读取计数。实体触摸和复位恢复另有实机口径。 |
| Ganges 蓝牙 | 当前 BH547 的 GENI UART 日志为 `dma=0`。固件下载和 LE 扫描可从当前镜像观察。 | 拿到控制器固件和 LE 报告，外部 USB 的 DMA 不纳入这轮设备测试。 |

11 月 18 日的触控实机日志读回 bank 5 的译表，记录物理缓冲起点 `0x9341bc000`、根表 `0x93422c000` 及五个有效映射页。GPI 随后产生两条硬件完成事件和一次中断。设备读回的 `platform-amp5` 内核及待测的 `platform-amp7` 内核均通过 SHA-256 核对，实际 S3910 收包机器码里的两个调用都指向这条 GPI 传输路径。 [实机译表](F:/UniXNU/xuanyuan/logs/20261118-195927-usb/console.raw:3145) · [完成事件](F:/UniXNU/xuanyuan/logs/20261118-195927-usb/console.raw:5878) · [设备读回的 ESP](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-platform-amp5/esp-readback.img)

`platform-amp5` 同次启动先由 UFS bank 81 读出两个根卷。触控在 Wi-Fi bank 82 两条路由读回前完成 5,467 次轮询，随后升至 9,140 次，最终达到 20,083 次且错误计数为零。末尾 GPU 硬件 fence 达到 5,382，和待完成目标一致，SMMU、GMU 和挂起计数均为零。本轮触控日志未记录动态物理地址及 ASID，触摸帧和 HID 报告计数均为零。 [UFS 和根卷](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-platform-amp5.txt:53) · [早期触控](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-platform-amp5.txt:25090) · [Wi-Fi 路由](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-platform-amp5.txt:39965) · [末次触控](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-platform-amp5.txt:89705) · [末次 GPU fence](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-platform-amp5.txt:91416)

Wi-Fi 的 `FSR=0x400` 对应 SMMUv2 `FORMAT` 字段。读取脚本用 `0xc00001fe` 判断上下文故障，并单独检查全局状态和采样 bank。历史 `bing77` 的 `0x400` 因此不计作故障。 [SMMU 驱动的格式和故障判断](https://raw.githubusercontent.com/torvalds/linux/master/drivers/iommu/arm/arm-smmu/arm-smmu.c) · [GPU 和 GMU 实机路由](F:/UniXNU/xuanyuan/outputs/GPU-2026-11-12-v117-SMMU-GMU-FENCE.md) · [历史显示 DMA 验收](F:/UniXNU/xuanyuan/outputs/DISPLAY-DMA-2026-11-18.md)

## 验证入口

主机检查覆盖 DTS、实际 ADT、原有启动包的 FD/FDT 身份、ESP 内容读回，以及 DarwinBoot 窗口、排除表、加载器输入和 APPS SMMU 租约测试。板级组件解析选中 `ArmDTPlatform`、`ArmCpu`、`DarwinBoot` 和 `XnuPrelink`。BH547 走现有 24A446 预链接路线，UFS 提供只读根卷，2 GiB packed Data 以易失模式启动。实机验收用已有的 `run-unattended.ps1` 产生 ESP 原始读回，随后用 `collect-display.ps1` 读回并解码该轮 XNU 日志。`check-run.py` 校对启动和恢复摘要、UEFI 保留区、连续 DRAM 和分配边界、逐核中断计数、UFS 根卷、GPU fence 和 Wi-Fi DMA。 [板级配置](F:/UniXNU/xuanyuan/work/ipados-27.0.1-24A446/board/board.toml) · [Data 配置](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-platform2/data-volatile.json) · [实机校验脚本](F:/UniXNU/work-bh547/platform/check-run.py)

等待 Android 返回时，ADB 短暂掉线会继续轮询。若临时启动在写出 `device-result.json` 前中断，可用原标签的 `-Recover` 在 Android 返回后恢复。恢复前会核对设备上运行的探针镜像，恢复后从设备读回原 `rescue` 的 SHA-256。临时启动与恢复在同一 Windows 会话内按设备序列号串行执行。 [临时启动](F:/UniXNU/work-bh547/Test-TemporaryBoot.ps1:76) · [恢复入口](F:/UniXNU/work-bh547/run-unattended.ps1:25)

ESP 读回先写入临时文件，核对 128 MiB 长度和设备分区的 SHA-256 后才保存为正式镜像。Android 超时且 ADB 已断开时，主机保留超时回执，等待设备重连后恢复。 [读回与恢复脚本](F:/UniXNU/xuanyuan/work/ipados-27.0.1-24A446/Test-RescueProbe.ps1:32)

## platform1 实机结果

2026 年 11 月 30 日 12:42 临时启动，12:49 回到 Android。实机 EFI 图显示 `0x8c0004000` 有 2,097,152 页 `EfiLoaderCode`。Peach DMA 区从旧图的 conventional memory 变为独立的 32,768 页 `EfiReservedMemoryType`，与 DTS 和 XNU DMA 发布地址一致。PIL 与 GOP 也保留在 `type=0`。 [固件内存图](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-platform1/uefi-memory-map.txt) · [恢复校验](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-platform1/rescue-restore.txt)

180 个采样期间无 panic 或 trap。八个核心的定时器与 IPI 都前进，UFS 读取两个根卷清单，GPU fence `5451/5451` 且采样无 SMMU 或 GMU fault。显示有 901 个翻页帧，S3910 完成 20,100 次空闲轮询读取且错误为 0，蓝牙收到 78 个 LE 报告，Wi-Fi 扫到 2.4 GHz 的 48 条和 5 GHz 的 20 条 BSS。Wi-Fi 两条 stream 使用现有旁路配置，APPS SMMU 全局状态与上下文实际故障位为 0。 [历史设备核验结果](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-platform1/platform-device-check.json) · [设备原始解码日志](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-platform1.txt)

这轮覆盖当前硬件的启动、固定区归属、现用 DMA 路径与完整重启恢复。Wi-Fi 用于空口扫描，持续联网沿用 `wifi-web66` 的历史验收。SMMU 硬件隔离、外设热复位与重绑需要独立证据。 [联网基线](F:/UniXNU/work-bh547/HANDOFF-BH547.md:394)

## SMMU context bank 接管检查

旧 UFS 接管代码先按候选空闲 bank 检查冲突，遇到固件留下的精确 SID 后改用该 SID 原来的 bank。这样会漏判另一条 stream 已占用最终 bank 的情况。新版检查整个 legacy stream 表，拒绝共用、掩码匹配和扩展 ID 格式，写入前复核目标 slot。新增 route 的发布失败会先撤回 route，再恢复原寄存器。撤回无法读回时保留资源，等硬件复位。 [接管修复](F:/UniXNU/work-bh547/platform/smmu-takeover.patch) · [主机故障注入测试](F:/UniXNU/work-bh547/platform/test-smmu-takeover.cpp)

上述保护已通过 clang 的 ASan/UBSan 和 24A446 存储归档构建。`platform2` 的 24A446 内核已重新链接，ESP 读回包含接管保护诊断字符串。与 `platform1` 比对，UEFI 启动镜像一致。trust cache、GPU addon、易失 Data 种子和 EFI 启动应用的哈希也一致。 [构建输入](F:/UniXNU/work-bh547/history/bh-547-ipad11-platform-dma-route1/platform-storage.sha256) · [platform2 镜像校验](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-platform2/platform-build.json)

共用 bank 与寄存器写入失败的分支已由主机故障注入覆盖。

## platform2 实机结果

2026 年 11 月 30 日 13:13 临时启动，13:20 回到 Android。设备 ESP 读回匹配包含接管保护的 XNU 内核。UEFI 图完整覆盖 `0x8c0000000–0xc00000000` 的 13 GiB 高位 DRAM，DarwinBoot 的 8 GiB 分配仍从 `0x8c0004000` 开始，末端位于该范围内。Peach 的 32,768 页、PIL 和 GOP 均为保留区。原 rescue 恢复后从设备读回校对 SHA-256。 [UEFI 内存图](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-platform2/uefi-memory-map.txt:132) · [恢复校验](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-platform2/rescue-restore.txt)

XNU 完成 180 个采样，无 panic 或 trap。八核定时器和 IPI 计数均增长。UFS 在 bank 1 读取 `OS` 和 `SystemOS` 根卷清单并进入 SpringBoard，GPU fence 完成 `5673/5673`，显示有 761 个翻页帧。Peach 使用 bank 82 的 slot 125/126，固件就绪后采到 32 条 WMI 收包记录，采样中的全局状态与真实上下文故障位均为 0。 [设备核验结果](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-platform2/platform-device-check.json) · [WMI 收包记录](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-platform2.txt:33052)

本轮自动化未识别到设置页，记录 `settled Settings view unavailable`。未下发 `WMI_START_SCAN`，因此双频扫描在 `platform2` 尚无结果，整机冒烟检查保留该失败项。`platform1` 有同一固件和同一保留区的双频扫描实测。UFS 与 Wi-Fi 仍使用恒等地址旁路，外设 DMA 硬件隔离、热复位与重绑待各路径有独立实测。 [设置页记录](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-platform2.txt:69327) · [platform1 双频记录](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-platform1.txt:74416)

## UFS 和 Wi‑Fi 的 DMA 翻译

`BH547_TRANSLATED_DMA=1` 候选沿用 `ArmSmmu4K` 的页表、寄存器读回和 stream 操作。UFS 的 SID `0x60` 经过 bank 81，设备使用 `0xeb7c0000` 起 248 KiB 的 IOVA，指向已有的 XNU DMA 缓冲。Peach PCIe 的 `0x1400/0x1401` 一起使用 bank 82，`0xe3c00000` 起的 120 MiB IOVA 映射到 `0xe3800000`。两路在允许硬件执行 DMA 之前读回上下文与页表。带翻译的候选出现配置失败时会保留资源并停止对应路径。 [板级接入](F:/UniXNU/work-bh547/src/AppsSmmuDmaPort.cpp) · [主机回归](F:/UniXNU/work-bh547/platform/test-apps-smmu-dma.cpp)

UFS 绑定现在用实时 boot args 校验整段缓冲，要求它位于 DarwinBoot 已加载的内存头部，且与 Wi-Fi 缓冲和 SMMU 页表的低位保留区分离。`platform-amp3` 的实机 Mach-O 符号、UEFI 图和运行日志相互吻合，同轮 UFS 缓冲为 `0x8c49d6000–0x8c4a14000`，位于内核映像结束地址 `0x8c5c1c000` 之前。保护页故障恢复先核对并清除硬件故障，再重新使能中断。任何一步失败都会保留软件故障标记并拒绝重新绑定。源码变更通过内存边界和六种中断恢复条件的主机测试。 [运行时检查](F:/UniXNU/work-bh547/src/AppsSmmuDmaPort.cpp:190) · [故障恢复](F:/UniXNU/work-bh547/src/AppsSmmuDmaPort.cpp:309) · [历史设备日志](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-platform-amp3.txt:53) · [实机 UEFI 图](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-platform-amp3/uefi-memory-map.txt:135)

两个页表池放在 UEFI 已保留的 128 MiB 区间尾部，均排除在实际 DMA 访问范围之外。保护页位于 `0xeb7ff000`，属于同一固件保留区。`xdr=15` 候选先执行 UFS 只读与 Wi-Fi 扫描，再用两路设备发出的真实 DMA 验证保护页。各路记录故障 SID、FAR、访问方向，再阻断 stream、同步 TLB、执行设备热复位和独立的重绑检查。UFS 复位后比较同一 4 KiB 块的 SHA-256，Wi-Fi 复位后重启 MHI 并重新扫描。 [UFS 路径](F:/UniXNU/work-bh547/src/DadaUfs.cpp) · [Wi‑Fi 路径](F:/UniXNU/work-bh547/history/wifi-warm-reset.inc)

`dma-isolation1` 于 2026 年 11 月 30 日 14:05 开始，14:12 恢复 Android。翻译候选进入 SpringBoard，读出 `OS` 和 `SystemOS` 的根卷清单，完成 180 个采样，无 panic 或 trap。Wi-Fi 遇到仍由触控线程占用的 APPS SMMU 配置锁，报 `rc=10` 后停止。原 `rescue` 已从设备读回确认恢复。新候选将触控的配置锁限制在寄存器配置阶段，已启用的 stream、bank、ASID 和表缓冲留给触控使用。 [第一轮 UFS 日志](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-dma-isolation1.txt:53) · [Wi‑Fi 停止位置](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-dma-isolation1.txt:32993) · [恢复校验](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-isolation1/rescue-restore.txt) · [触控配置锁修订](F:/UniXNU/work-bh547/platform/apps-smmu-touch-lease.patch)

`dma-warm2` 于 14:28 临时启动，46.96 秒后 ADB 重连。设备读回的 ESP 有 DarwinBoot 检查点和本轮内存图，8 GiB 加载窗口与 128 MiB DMA 保留区均可核对。启动前后的 XYLOG 头哈希一致。本轮缺少可归属的 XNU 日志，保护页拦截、热复位和重绑均未验收。Android 已启动完成，恢复后的 `rescue` 从设备读回且 SHA-256 与原镜像一致。 [启动结果](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-warm2/device-result.json) · [设备 ESP 读回](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-warm2/esp-readback.img) · [XYLOG 读回指纹](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-warm2/xylog-after-header.sha256) · [恢复校验](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-warm2/rescue-restore.txt)

`dma-translate2` 的启动镜像、内核、ADT、trust cache、GPU addon、易失 Data 种子和 EFI 应用与 `dma-warm2` 哈希一致。启动参数关闭保护页与热复位探针。14:35 临时启动后，UFS 在 bank 81 用 `0xeb7c0000` IOVA 读出两个根卷。Wi-Fi 的两个 SID 在总线主控开启前绑定到 bank 82，使用 `0xe3c00000` IOVA。BHI/BHIe 下载后设备进入 MHI Mission Mode。S3910 持续读取，120 秒时累计 7,329 次，错误为 0。 [构建清单](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-translate2/platform-build.json) · [UFS 映射和读盘](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-dma-translate2.txt:51) · [Wi-Fi 路由](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-dma-translate2.txt:32955) · [MHI 固件启动](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-dma-translate2.txt:33461)

`dma-translate2` 记录到第 74 个采样和一次 XNU panic。已有 Wi-Fi 证据覆盖固件 DMA，QMI 就绪、WMI 收包和双频扫描仍待验证。177.36 秒后 Android ADB 重连，原 `rescue` 已恢复并从设备读回核对 SHA-256。 [本轮日志头](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-dma-translate2.txt:1) · [本轮启动结果](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-translate2/device-result.json) · [恢复校验](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-translate2/rescue-restore.txt)

panic 的 CPU 数据异常落在 `wifiPlatFree` 读取分配头的指令，调用经过 QMI 事务 ID 分配。进一步比对实际内核指令和结构布局后确认，旧版 MHI 预加载回调误把 PCI 的 ath12k 对象当成旧 MHI 封装对象，写坏了 QMI 事务表指针。修订把标志放在 MHI 控制器自身，主机 ASan/UBSan 覆盖了两个控制器分别预加载及同一控制器重新初始化。IDR 也保留了表指针与容量的一致性检查，其扩表、复用和释放已通过主机检查。 [panic 栈与取证说明](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-translate2/panic-backtrace.txt) · [MHI 修订](F:/UniXNU/work-bh547/history/stage-wifi-warm-reset.py:14) · [IDR 补丁](F:/UniXNU/work-bh547/platform/ath12k-idr-growth.patch)

按单个设备选择探针时，验收脚本根据实机 ESP 中的 `xdr` 参数检查选择的路径。`xdr=1` 选择 UFS 复位，`xdr=2` 选择 Wi-Fi 复位。分别加 4 或 8 可连同该路保护页一起验证。保护页证据须包含相同 bank 的翻译故障、所属 SID、访问方向和保护页内的 FAR。整机冒烟检查仍要求无 panic 与双频扫描。 [验收脚本](F:/UniXNU/work-bh547/platform/check-run.py)

整机检查因其他外设缺少证据失败时，脚本在 JSON 中报告本轮选中的复位探针、最近的驱动事件和缺失的证据。探针结果需要当前镜像、ESP、XYLOG 指纹、180 个无异常采样以及对应 DMA 映射和复位阶段。用 `dma-wifi-reset4` 和 `dma-wifi-reset5` 的原始采样验证，输出分别保留了链路重训超时和初次 DMA 准备 `rc=12`，两轮整机验收仍失败。 [单项结果检查](F:/UniXNU/work-bh547/platform/check-run.py:288) · [Wi-Fi 链路超时](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-dma-wifi-reset4.txt:36728) · [Wi-Fi DMA 准备失败](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-dma-wifi-reset5.txt:32917)

`dma-wifi-reset1` 的参数为 `xdr=2`，构建含 IDR 扩表修订。该历史候选的 MHI 预加载回调仍有上述缺陷。 [构建记录](F:/UniXNU/work-bh547/history/bh-547-ipad11-dma-qmi-route1/rebuild.log) · [镜像清单](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-wifi-reset1/platform-build.json)

`dma-ufs-reset1` 的参数为 `xdr=1`。UFS 接管前和复位后均检查 MCQ 模式。停车前核对 HCE、传输与任务管理两条队列及门铃。复位后的 DME_LINKSTARTUP 会等待 HCE 初始化，清除并检查旧完成位。只有明确返回错误的已完成命令才可重试。主机 ASan/UBSan 覆盖了 MCQ 拒绝、队列残留、旧完成位、命令超时和重试成功。已完成 24A446 构建和实际 ESP 内容校验。该历史候选也含旧的 MHI 预加载回调。 [UFS 源码](F:/UniXNU/work-bh547/src/DadaUfs.cpp:1084) · [构建记录](F:/UniXNU/work-bh547/history/bh-547-ipad11-dma-ufs-reset-route1/prelink-network.log) · [镜像清单](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-ufs-reset1/platform-build.json)

`dma-wifi-reset2` 和 `dma-ufs-reset2` 使用同一修正内核。对两个 ESP 核对启动参数、内核和 ADT 的 SHA-256，并用预链接符号比对 MHI 回调的机器码，确认它直接访问 MHI 控制器。两个候选分别测试独立复位路径。日志收集核对同次启动前后的 XYLOG 头与解码文件哈希。 [Wi-Fi 镜像清单](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-wifi-reset2/platform-build.json) · [UFS 镜像清单](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-ufs-reset2/platform-build.json) · [日志收集](F:/UniXNU/work-bh547/collect-display.ps1:22)

`dma-wifi-reset2` 于 15:53 临时启动。新日志记录同一轮 UFS bank 81 读出两个根卷，Peach 用 IOVA 完成固件加载、QMI 就绪和 WMI 扫描，收到 44 个 2.4 GHz 与 24 个 5 GHz BSS。MHI 随后进入 RESET，bank 82 成功停用。PERST#、重绑和复扫均无成功记录。整轮达到 180 个采样，panic 和 trap 均为 0。全项检查缺少蓝牙扫描证据。Android ADB 在 388.58 秒后重连，原 `rescue` 恢复后读回哈希一致。 [UFS 翻译](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-dma-wifi-reset2.txt:51) · [QMI 就绪](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-dma-wifi-reset2.txt:33640) · [双频扫描与停用](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-dma-wifi-reset2.txt:36778) · [恢复校验](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-wifi-reset2/rescue-restore.txt)

`dma-ufs-reset2` 于 16:01 临时启动，47.17 秒后 Android ADB 重连。设备 ESP 读回包含本轮 DarwinBoot 检查点和内存分配图，XYLOG 头与启动前相同。UFS 复位阶段、复位后的同块读取和保护页均无本轮实机证据。原 `rescue` 恢复后读回哈希一致。 [启动结果](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-ufs-reset2/device-result.json) · [XYLOG 头指纹](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-ufs-reset2/xylog-after-header.sha256) · [恢复校验](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-ufs-reset2/rescue-restore.txt)

`dma-wifi-reset3` 增加 PERST# 引脚、LTSSM 禁用与重开、链路稳定和端点配置读回的分阶段日志。`dma-ufs-reset3` 在验证根布局后进入 UFS 复位，并使用 `linux` 分区已有的 32 MiB 诊断区内第 8190 块记录检查点。记录写入前校验窗口范围，读回时对比本轮启动前后的块哈希。两版通过完整的主机构建及 ESP 核对。 [Wi-Fi 路径](F:/UniXNU/work-bh547/history/wifi-warm-reset.inc:86) · [UFS 检查点](F:/UniXNU/work-bh547/src/DadaUfs.cpp:1650) · [日志读回](F:/UniXNU/work-bh547/collect-display.ps1:22)

`dma-wifi-reset3` 于 16:24 临时启动，复位前扫描到 51 个 2.4 GHz、29 个 5 GHz BSS。MHI 进入 RESET，bank 82 停用成功。GPIO 低电平写入读回通过，LTSSM 已关闭，DBI 链路状态未报告降下，试验解除 GPIO 复位后停止。第 85 个采样之后回到 Android。独立的超时记录沿 `triald` 的 `madvise` 进入 pmap，关抢占约 43.21 ms，阈值为 15 ms。Android ADB 在 198.14 秒后重连，原 `rescue` 校验一致。新版会先在 LTSSM 仍运行时观察物理降链，再关闭训练并解除复位。 [Wi-Fi 停点](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-dma-wifi-reset3.txt:36596) · [超时栈](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-wifi-reset3/panic-backtrace.txt) · [恢复校验](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-wifi-reset3/rescue-restore.txt)

`dma-ufs-reset3` 于 16:29 临时启动。新检查点证实 XNU 已用当前 UFS 读出并验证根卷布局，随后进入复位试验。第二个检查点及常规 XYLOG 缺失，尚无法确认停在队列关停、GPIO 复位或链路启动哪一步。Android ADB 在 47.03 秒后重连，原 `rescue` 校验一致。新版在常规设备复位路径保留 HCE 与固件配置，停掉两条队列后才切换 SMMU。 [UFS 实机检查点](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-ufs-reset3/ufs-reset-checkpoint.json) · [恢复校验](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-ufs-reset3/rescue-restore.txt)

`dma-wifi-reset4` 和 `dma-ufs-reset4` 的新版路径通过主机 ASan/UBSan、预链接和实际 ESP 核对。实机读回需要分别覆盖 Wi-Fi 的复扫和 UFS 的同块比对。 [Wi-Fi 镜像清单](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-wifi-reset4/platform-build.json) · [UFS 镜像清单](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-ufs-reset4/platform-build.json)

`dma-ufs-reset4` 于 16:45 临时启动，47.05 秒后重新连上 Android ADB。新检查点再次确认根卷布局，XYLOG 与独立 panic 槽均未刷新。保留 HCE 的设备复位尚无完成证据，恢复的 `rescue` 读回一致。新版分阶段记录复位前的 4 KiB 读取和 GPIO215 读回，并按 XNU 实际页大小对齐 GPIO 映射。 [实机检查点](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-ufs-reset4/ufs-reset-checkpoint.json) · [恢复校验](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-ufs-reset4/rescue-restore.txt)

`dma-wifi-reset4` 于 16:47 临时启动，复位前扫到 51 个 2.4 GHz 与 28 个 5 GHz BSS，bank 82 停用成功。链路通过 GPIO 复位后的降链检查，未能重训到 L0，最终 LTSSM 为 `0x05`（Pre-Detect Quiet）。180 个采样均已写入，常规日志和持久 panic 槽均无本轮 panic，Android ADB 于 388.41 秒重连，原 `rescue` 读回一致。新版改走 PCIe 下游总线热复位，要求端点配置返回复位值且链路稳定，再重绑和复扫。 [实机停点](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-dma-wifi-reset4.txt:36728) · [恢复校验](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-wifi-reset4/rescue-restore.txt) · [内核 PCI 复位参考](https://raw.githubusercontent.com/torvalds/linux/master/drivers/pci/pci.c)

`dma-ufs-reset5` 和 `dma-wifi-reset5` 已完成预链接、镜像哈希和实际 ESP 内容校验。UFS 的检查点区分根卷布局、只读 4 KiB 基线、GPIO215 读回和复位完成。Wi-Fi 的主机模拟覆盖桥配置校验、复位位读回和链路重训，验收脚本要求重训及端点复位完成后才接受重绑和复扫。 [UFS 镜像清单](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-ufs-reset5/platform-build.json) · [Wi-Fi 镜像清单](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-wifi-reset5/platform-build.json)

`dma-ufs-reset5` 的第 4 阶段记录确认复位前已通过翻译映射读出 4 KiB。GPIO215 读回前后之间没有新检查点，46.48 秒后 Android ADB 重连，`rescue` 恢复并读回复核。随后核对发现 GPIO215 的 UFS 输出偏移 `0xe3000` 是相对于 SM8750 的 GPIO 寄存器窗口 `0x0f100000`。候选误从原厂 Sun TLMM 整段资源的起点 `0x0f000000` 计算地址。已把地址改为 `0x0f1e3000`，实机需重新核验该读回和后续设备复位。 [实机检查点](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-ufs-reset5/ufs-reset-checkpoint.json) · [SM8750 寄存器窗口](https://linux.googlesource.com/linux/kernel/git/torvalds/linux/%2B/refs/heads/master/arch/arm64/boot/dts/qcom/sm8750.dtsi#3912) · [GPIO215 定义](https://raw.githubusercontent.com/torvalds/linux/master/drivers/pinctrl/qcom/pinctrl-sm8750.c)

`dma-wifi-reset5` 在 PCIe 初次训练后识别端点和 BAR，进入 DMA 准备时返回 `rc=12`。这个分支可能来自 SMMU 寄存器映射或预留缓冲区的 CPU 映射，原日志未区分。后续的下游热复位尚未运行。180 个采样无 panic 或 trap，Android ADB 在 388.56 秒后重连，原 `rescue` 已读回校验。新实现复用 UFS 已保留的 SMMU 寄存器映射，并在启动早期准备 Wi-Fi 缓冲区的 CPU 映射，仍由 PCIe 在确认 BME 清零后绑定实际 DMA 路由。 [实机停止位置](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-dma-wifi-reset5.txt:32917) · [恢复校验](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-wifi-reset5/rescue-restore.txt)

原厂 Android 只读枚举显示 PCIe 桥为 `0000:00:00.0` (`17cb:011c`)，Peach 为 `0000:01:00.0` (`17cb:110e`)，链路属性均为 5.0 GT/s ×1。Peach 的 `reset_method` 当前只列出 `bus`。采样时桥为 `active`，端点为 `suspended`，桥的三个原始配置字返回全 1。本次确认的是原厂启用的复位方式，UniXNU 的下游总线复位、重训和重绑仍须实机核验。 [Linux PCI 属性说明](https://raw.githubusercontent.com/torvalds/linux/master/Documentation/ABI/testing/sysfs-bus-pci) · [UniXNU 总线复位代码](F:/UniXNU/work-bh547/history/wifi-warm-reset.inc:115)

`dma-ufs-reset6` 和 `dma-wifi-reset6` 完成主机构建和 ESP 核对。UFS 镜像包含修正后的 GPIO215 地址和原检查点槽，Wi-Fi 镜像包含早期映射、分区域失败诊断和下游总线热复位。`platform-amp4` 同时保留 UI 簇计数与 Wi-Fi 接管后的 stream 读回诊断，供整机复测。 [UFS 镜像](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-ufs-reset6/platform-build.json) · [Wi-Fi 镜像](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-wifi-reset6/platform-build.json) · [平台镜像](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-platform-amp4/platform-build.json)

从原 ESP 拆出的两个实际内核中，`NativeUfs::startRoot` 的 GPIO215 常量由 `0x0f0e3000` 改为 `0x0f1e3000`。复位验收会逐项核对停用和重绑的 bank，以及 Wi-Fi 两次扫描的实际条目数。停用期间原 ASID 可能被其他驱动占用，验收以成功重绑记录的 ASID 核对后续映射。已采集持久 panic 块指纹的运行须同时核对启动前后指纹。 [GPIO 映射](F:/UniXNU/work-bh547/src/DadaUfs.cpp:1192) · [验收脚本](F:/UniXNU/work-bh547/platform/check-run.py)

主机模拟确认，保护页翻译故障在 bank 停用和 TLB 同步后仍保留，确认清除该故障后才能重绑。两路保护页试验已独立打包为 `dma-ufs-guard1` 和 `dma-wifi-guard1`，实际 ESP 分别选择 `xdr=5` 和 `xdr=10`，两者的启动 FD、内核、ADT 和预留区一致。保护页故障中断和复位恢复仍须在实机读回确认。 [SMMU 主机测试](F:/UniXNU/work-bh547/platform/test-apps-smmu-dma.cpp:140) · [UFS 镜像](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-ufs-guard1/platform-build.json) · [Wi-Fi 镜像](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-wifi-guard1/platform-build.json)

从原厂 Android 只读核对 APPS SMMU 的 `interrupts` 属性。设备与归档设备树编码后的 1,356 字节 SHA-256 均为 `876e56832eaec89f1e2ef8ef77e199f73ffb171fd6b2e969de5a5616eef9d1e5`。按 SMMUv2 绑定，首项为全局中断，后续按 context bank 索引。UFS bank 81 和 Wi-Fi bank 82 分别对应 GIC INTID 451 和 444，均为高电平触发，与驱动配置一致。 [原厂设备树](F:/UniXNU/xuanyuan/work/v38-resume/xuanyuan-a830-inputs/runtime.dts:25069) · [驱动配置](F:/UniXNU/work-bh547/src/AppsSmmuDmaPort.cpp:37) · [SMMUv2 设备树绑定](https://raw.githubusercontent.com/torvalds/linux/master/Documentation/devicetree/bindings/iommu/arm,smmu.yaml)

`dma-wifi-guard2` 更新了 Wi-Fi 保护页试验。MHI 回到 RESET 后先检查是否处于 BHI 可用的主引导阶段，随后在总线主控关闭时核对完成状态和 4 KiB 测试缓冲区地址。启用总线主控并读回确认后才使用新的非零序号发起请求，最终检查匹配的 SMMU 故障。ASan/UBSan 主机测试覆盖七种情形，实际 ESP 已核对内核、启动开关 `xdr=10` 和诊断字符串。此版本尚无实机保护页结果。 [保护页代码](F:/UniXNU/work-bh547/history/wifi-warm-reset.inc:51) · [MHI BHI 参考](https://github.com/torvalds/linux/blob/458c6079fc1d41d564c37679c8ace02cd83ee817/drivers/bus/mhi/host/boot.c#L238-L275) · [镜像清单](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-wifi-guard2/platform-build.json)

`dma-ufs-reset6` 临时启动后刷新第 5 阶段检查点。UFS 已读出 4 KiB 基线，GPIO215 寄存器读回为释放状态。常规 XYLOG 头和持久 panic 块均未刷新，缺少队列停机、物理复位和复位后读盘证据。Android ADB 在 34.18 秒后重连，原 `rescue` 读回一致。 [检查点](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-ufs-reset6/ufs-reset-checkpoint.json) · [启动结果](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-ufs-reset6/device-result.json) · [恢复校验](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-ufs-reset6/rescue-restore.txt)

`dma-wifi-reset6` 确认早期映射和非等址 DMA，复位前完成 84 条 BSS 的扫描且覆盖 2.4 GHz 与 5 GHz。两个 SID 接入 bank 82 时总线主控处于关闭状态。bank 82 随后停用，PCIe 下游总线复位期间 LTSSM 为 `0x1f`，释放后停在 `0x05`，链路未恢复。180 个采样未记录新 panic 或 trap，整机检查也缺蓝牙 UART 扫描。Android ADB 在 397.24 秒后重连，原 `rescue` 读回一致。 [双 SID 读回](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-dma-wifi-reset6.txt:36275) · [总线复位停点](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-dma-wifi-reset6.txt:36784) · [整机检查](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-wifi-reset6/platform-check.json) · [恢复校验](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-wifi-reset6/rescue-restore.txt)

`reset6` 中的 UFS 验收使用了指针大小进行摘要比较。修订后比较完整 SHA-256，并在成功日志写入 `sha256_bytes=32`。验收器要求该记录按顺序跟在 SMMU 重绑后。实际函数的 ASan/UBSan 主机测试覆盖全部 32 个摘要位置和读取重试，板级 arm64e 原生链接通过。该修订尚未上机。 [摘要比较](F:/UniXNU/work-bh547/src/DadaUfs.cpp:1274) · [证据检查](F:/UniXNU/work-bh547/platform/check-run.py:250)

`platform-amp4` 在同一轮实机启动验证 13 GiB 高位 DRAM、8 GiB DarwinBoot 窗口、八核定时器和 IPI、两个 Edge 处理器集，以及 UFS 非等址 DMA 读取两个根卷。SpringBoard 和设置进程在界面回放中的 P 核占比分别为 97.72% 和 99.45%。本轮 180 个采样无新 panic 或 trap。Wi-Fi 在 DMA 准备时报 `rc=12`，且缺少蓝牙 UART 扫描。Android ADB 在 388.06 秒后重连，原 `rescue` 已独立读回校验。 [实测数据](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-platform-amp4/platform-observations.json) · [早期 DMA 停点](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-platform-amp4.txt:32588) · [恢复校验](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-platform-amp4/rescue-restore.txt)

`platform-amp5`、`dma-ufs-reset7` 和 `dma-wifi-reset7` 已通过主机构建和实际 ESP 核对，共用同一 Edge 内核、硬件 DTB 和六 E 两 P 的 ADT。整机版使用 `reset6` 实机通过的早期 Wi-Fi DMA 映射。UFS 版在拉低 `RESET_N` 前先验证队列重新开启和 SMMU 重绑，两个新检查点沿用原 4 KiB 槽。Wi-Fi 版在释放总线复位后读回 PARF 和 PHY，只有确认训练位被清除且未处于 flush 模式时才重新使能训练。XNU 函数的 ASan/UBSan 主机测试验证了队列暂停、重绑、摘要错误和八种 SBR 情况。常规 arm64e 原生链接通过，严格预链接仍有四个 Image4 引用。 [镜像与构建校验](F:/UniXNU/work-bh547/platform/dma-reset7-host.json) · [UFS 分阶段操作](F:/UniXNU/work-bh547/src/DadaUfs.cpp:3110) · [Wi-Fi 复位代码](F:/UniXNU/work-bh547/history/wifi-warm-reset.inc:115) · [小米公开的原厂 PCIe 源码](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/5a76b8c9010a39420632a20f32fe1bc30498aca0/drivers/pci/controller/pci-msm.c)

`platform-amp5` 实测八核、Edge、两路非等址 DMA、双频 Wi-Fi 与蓝牙 UART 同轮工作。双频首次扫描为 51 个 2.4 GHz 与 30 个 5 GHz BSS，蓝牙收到 40 条 LE 报告。原始 XYLOG 缺 QMI `FW_READY` 和 HTC credits，仍保留 WMI 接收、请求成功和扫描完成的记录。新版在驱动真实收到两个启动事件后保存它们的结果，扫描完成时重新输出，MHI 每次启动前清空旧结果。 [整机检查](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-platform-amp5/platform-check.json) · [扫描完成](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-platform-amp5.txt:36306) · [启动日志处理](F:/UniXNU/work-bh547/history/stage-wifi-warm-reset.py:32)

`dma-ufs-reset7` 的第 7 阶段检查点确认队列重启、SMMU 停用与重绑后均能读回相同的 4 KiB。最终 `RESET_N` 与链路恢复缺少当前实机证据。新版在原槽写入第 8 阶段，确认 GPIO215 保持高位时可写可读，再停用 HCE、执行设备复位并重新初始化控制器和链路。 [第 7 阶段](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-ufs-reset7/ufs-reset-checkpoint.json) · [控制器复位](F:/UniXNU/work-bh547/src/DadaUfs.cpp:1228) · [小米 UFS 参考](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/xuanyuan-v-oss/drivers/ufs/core/ufshcd.c)

`dma-wifi-reset7` 复位前扫到 70 个 BSS，停用 bank 82 后进入下游总线复位。PARF LTSSM 从 `0x111` 经 `0x105` 进入 `0x905`，延迟置位的 bit 11 表明控制器进入 flush。`PARF_STATUS=0xb00` 包含排空完成位。新版只有在停用 DMA、确认排空结束并读回 flush 位已清除后才恢复训练，主机八种测试均通过。两路热复位及保护页仍需实机验收。 [寄存器日志](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-dma-wifi-reset7.txt:36305) · [排空处理](F:/UniXNU/work-bh547/history/wifi-warm-reset.inc:122) · [小米 PCIe 参考](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/5a76b8c9010a39420632a20f32fe1bc30498aca0/drivers/pci/controller/pci-msm.c)

板级记录已补齐镜像组装、诊断，以及现有九个条目的验收字段。官方 `porting-record.py` 全板检查仍报告缺少 `audio`、`display`、`gpu`、`input`、`network` 和 `power`。现有条目的格式、组件及证据路径已单独核对。 [板级记录](F:/UniXNU/xuanyuan/work/ipados-27.0.1-24A446/board/porting.toml) · [官方记录格式](https://unixnu.com/porting/records)

主机验收直接从归档的原始 XYLOG 复核 UFS 4 KiB 诊断块，并与启动前指纹及采集器输出比对。用 `reset6` 与 `reset7` 重验分别保留第 5 和第 7 阶段停点，完整日志仍须刷新才可通过整机验收。Wi-Fi 验收另保存 PARF 排空、flush 清除读回和最终 PHY 状态，`reset7` 的结果再次证实排空后留在 `0x905`。 [UFS 停点校验](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-ufs-reset7/platform-check.json) · [Wi-Fi 寄存器校验](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-wifi-reset7/platform-check.json)

`dma-ufs-guard2` 和 `dma-wifi-guard3` 已使用 `dma-wifi-reset8` 的内核和 ADT 重新打包，实际 ESP 的启动参数分别为 `xdr=5` 和 `xdr=10`。两路保护页拦截和复位恢复仍待实机验收。 [镜像校验清单](F:/UniXNU/work-bh547/platform/dma-reset8-host.json)

验收直接比较实机 ESP 的 `/chosen` 内存字段、板级 DTB 和构建清单，并检查 UEFI 描述符是否重叠、汇总页数是否一致，以及 `0xa7100000` 起的 3 MiB 固件卷是否全由 `EfiBootServicesData` 覆盖。九份归档实机内存图通过格式、范围和固件卷检查。`platform-amp5` 与两份 `reset7` 的报告也已核对 13 GiB DRAM 和其中的 8 GiB DarwinBoot 窗口。 [验收脚本](F:/UniXNU/work-bh547/platform/check-run.py:93) · [实机回放报告](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-platform-amp5/platform-check.json)

对 `reset8` 原生内核、24A446 kernelcache 和 RELEASE-LTO 参考逐一核对 SHA-256 后，严格预链接重现 39 个组件中四个 Image4 引用未解析，未写出 Mach-O。对应原生内核的监控导出查询返回空值，监控调用进入 panic。当前严格路径仍需要可用的 24A446 监控后端。 [严格重放记录](F:/UniXNU/work-bh547/platform/dma-reset8-host.json) · [监控后端证据](F:/UniXNU/xuanyuan/work/ipados-27.0.1-24A446/sm8750-boot/storage/prelink-runs/image4-backend-audit/monitor-backend.json)

热复位中止时会将该设备已接管的 stream 切到 FAULT 并读回。仍在使用的上下文、页表和缓冲区继续保留，域进入不可重绑状态。已停用的域会再次检查路由。UFS 首次接管及重试均在确认请求队列停止后清零 DMA 缓冲。ASan/UBSan 主机模拟覆盖了重绑后失败、已停用读回、路由被改写、配置锁忙、全局故障和 UFS 队列停止失败。 [路由停用](F:/UniXNU/work-bh547/src/AppsSmmuDma.h) · [板级接入](F:/UniXNU/work-bh547/src/AppsSmmuDmaPort.cpp) · [模型测试](F:/UniXNU/work-bh547/platform/test-apps-smmu-dma.cpp)

更新后的 UFS 归档与 Wi‑Fi worker 通过原生 arm64e 链接，未定义符号为零。反汇编确认两条 UFS 中止路径和 Wi‑Fi worker 都调用本轮的 SMMU 停用逻辑。 [原生链接与调用点](F:/UniXNU/work-bh547/history/bh-547-ipad11-dma-containment-host1/native-link.log)

该组镜像以 `amp-dma-base5` 为基线，同一内核打包为 `platform-amp7`、`dma-ufs-reset9`、`dma-wifi-reset9`、`dma-ufs-guard3` 和 `dma-wifi-guard4`。实机启动参数分别选择默认模式和 `xdr=1/2/5/10`。从五份实际 ESP 解出内核，核对了 Wi‑Fi worker、Wi‑Fi 封装及两条 UFS 分支的指令和跳转目标。设备树沿用已校验版本的 `/chosen`、E/P 簇及外设配置。 [镜像清单](F:/UniXNU/work-bh547/platform/dma-containment-host.json) · [基础镜像构建记录](F:/UniXNU/work-bh547/history/bh-547-ipad11-dma-containment-route1/pack.log)

`platform-amp7` 于 2026 年 12 月 1 日通过整机实测。Edge 建立两个处理器集，八核定时器与 IPI 均递增。回放期间，SpringBoard 和设置进程的 P 簇 CPU 时间占比分别为 97.45% 和 99.00%。实机 ESP 确认 13 GiB DRAM、其中的 8 GiB DarwinBoot 窗口、固定保留区和固件卷归属。UFS 经 bank 81 读出两个根卷，Wi-Fi 经 bank 82 收到 QMI 就绪和 2 个 HTC credits，扫描见 52 个 2.4 GHz 及 23 个 5 GHz BSS。蓝牙 UART 收到 26 条 LE 报告，S3910 零错误轮询 20,074 次，GPU 硬件 fence 达到 7,021。整个 180 个采样无新 panic 或 trap，回到 Android 后原 `rescue` 已恢复并核验。 [整机验收](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-platform-amp7/platform-check.json) · [Wi-Fi 启动回执](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-platform-amp7.txt:36320) · [恢复读回](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-platform-amp7/rescue-restore.txt)

`dma-ufs-reset9` 实机完成停队、HCE 停用、bank 81 停用、GPIO215 复位及第一次 UIC 链路启动。原始 4 KiB 诊断块记录了新写入的 phase 2，只有复位后重新绑定、初始化队列并通过同一 4 KiB 块的完整 SHA-256 比对后才会写入。两个根卷随后继续从 UFS 读取。首个整机采样出现在约 174 秒，比 `platform-amp7` 晚约 152 秒，本轮共 85 个采样，panic 与 trap 均为零。原 `rescue` 已恢复并读回核对。 [原始块验收](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-ufs-reset9/platform-check.json) · [复位日志](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-dma-ufs-reset9.txt:59) · [复位后根卷读取](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-dma-ufs-reset9.txt:819)

`dma-wifi-reset9` 在复位前返回 67 个 BSS。bank 82 停用后，PARF 确认为 flush 已排空，LTSSM 从 `0x905` 变为 `0x105`。原路径再次写入了相同的启用状态。DBI 调试寄存器持续返回全 1，端点未进入重绑和复扫，驱动成功停用该设备的 DMA 路由。整机完成了 180 个采样，显示翻页未进入活动状态。原 `rescue` 已恢复并读回核验。Wi-Fi 保护页验收等复位通过后进行。 [链路停点](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-dma-wifi-reset9.txt:35889) · [实机报告](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-wifi-reset9/platform-check.json)

`dma-ufs-guard3` 捕获 bank 81、SID `0x60` 对 `0xeb7ff000` 的写入翻译故障，故障状态为 `0x402`，全局故障为零，测试缓冲保持完整。GPIO215 复位后，同一故障在 UIC 链路启动前被重新核对。新写入的 phase 2 证实复位后重绑及同块完整 SHA-256 比对通过，两个根卷继续读盘。整机仍只完成 85 个采样。原 `rescue` 已恢复并读回核验。 [故障和恢复日志](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-dma-ufs-guard3.txt:55) · [独立验收](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-ufs-guard3/platform-check.json)

采集和验收现在共用工作区内的 XYLOG 解码器。验收从 32 MiB 原始归档复核日志头与持久 panic 槽，再按同轮的保留槽重建文本并校对 SHA‑256。五份归档实机日志逐字节重现，旧启动归档、截断、修改文本及采样块或 panic 槽的用例均被拒绝。`reset7` 的 UFS 仍记录第 7 阶段检查点，Wi‑Fi 回放记录 PARF LTSSM 停在 `0x905`。 [解码器](F:/UniXNU/work-bh472/decode_xylog.py) · [验收逻辑](F:/UniXNU/work-bh547/platform/check-run.py) · [Wi‑Fi 回放报告](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-wifi-reset7/platform-check.json)

热复位验收从最近一次 `before-reset` 开始核对完整顺序。实机 ESP 中含新版诊断的内核需要提供 UFS 停队、HCE 停用、链路启动和同块完整摘要，或 Wi‑Fi SBR 恢复、端点确认及重绑后的新 WMI 扫描。 [复位验收](F:/UniXNU/work-bh547/platform/check-run.py:352)

保护页验收分别记录拦截和复位恢复。UFS 需要命令返回错误且测试缓冲保持完整。支持相关日志的 Wi-Fi 内核需要读到 BHI 请求已发出、序号非零且传输无成功状态。恢复还需在硬件复位后、SMMU 重绑前重新核对同一次故障的 SID 和地址。主机回放已覆盖完整顺序、缺失或不匹配的读回以及未发出请求的情况。 [保护页验收](F:/UniXNU/work-bh547/platform/check-run.py:410)

修订版在 UFS 热复位前读出 UniPro 档位、通道数、终端设置和速率系列。设备初始化后如读数有变化，会按原工作值发起功耗模式切换，等待硬件确认并再次读取。Wi-Fi 在清除 flush 后先关闭链路训练，读回确认后再启用。ASan/UBSan 主机模拟覆盖了正常恢复、寄存器状态停滞和失败分支。四个新版 ESP 的内核调用点、ADT、启动参数及保留文件已校验。 [UFS 实现](F:/UniXNU/work-bh547/src/DadaUfs.cpp:1166) · [Wi-Fi 实现](F:/UniXNU/work-bh547/history/wifi-warm-reset.inc:191) · [Linux UFS 参考](https://raw.githubusercontent.com/torvalds/linux/master/drivers/ufs/core/ufshcd.c) · [候选镜像清单](F:/UniXNU/work-bh547/platform/dma-link-recovery-host.json)

`dma-ufs-reset10` 在主机等待 420 秒时超时。手机重连后已保存实机 ESP，恢复原 `rescue` 并从设备读回核对。独立 4 KiB 诊断块写入了新的 phase 2，两个根卷在此后持续读盘。该轮第 180 次采样出现在约 380 秒，随后继续到 640 次，环形日志只保留第 129 至 640 次。原始日志和独立 panic 槽均无本轮 panic 或 trap。实机内核在时钟入口缺少最终打包镜像已有的看门狗跳转，构建入口已改为对这组 UFS/Wi-Fi 复位镜像保留 180 次采样。 [启动回执](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-ufs-reset10/device-result.json) · [恢复后验证](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-ufs-reset10/ufs-recovery-evidence.json) · [恢复读回](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-ufs-reset10/rescue-restore.txt)

`dma-wifi-reset11`、`dma-ufs-guard5` 和 `dma-wifi-guard6` 从最终打包 ESP 取内核，沿用已经核对的 CPU、ADT 和内存配置。主机从 ESP 内核指令核对了 180 次采样上限、时钟入口的看门狗跳转和 360 秒的计时常量。 [构建入口](F:/UniXNU/work-bh547/history/reproduce-route4.sh:101) · [候选与核验清单](F:/UniXNU/work-bh547/platform/dma-bounded-host.json)

`dma-wifi-reset11` 复位前扫描到 80 个 BSS。bank 82 停用后，PARF 确认已排空，训练使能由 `0x105` 降为 `0x05` 再恢复为 `0x105`。LTSSM 未离开 `0x05`，Wi-Fi 保持停用，未完成重绑和复扫。手机写满 180 次采样并回到 Android，原 `rescue` 已恢复并读回核对。 [链路日志](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-dma-wifi-reset11.txt:36438) · [实机验收](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-wifi-reset11/platform-check.json) · [恢复读回](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-wifi-reset11/rescue-restore.txt)

用户在 `dma-wifi-reset11` 报告界面严重卡顿。该轮 `fb-gpu=0`，最后一个呈现样本为 GPU 0 次、CPU 1,053 次。两块缓冲区各 15 次早期拷贝的中位数分别为 313.975 ms 和 1.045 ms。`platform-amp7` 的同一批统计分别为 314.963 ms 和 1.070 ms。硬件渲染 fence 仍完成，触摸操作期间 S3910 上报 74 个 HID 报告。历史 `disp-fbgpu1` 采用单缓冲，GPU 拷贝完成 15,071 次。`platform-amp8-gpu1` 沿用最新平台内核，配置改为 `fb-gpu=1` 和 `xfence=1`，后者保留 CPU 回退的生产者等待。 [双缓冲慢帧](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-dma-wifi-reset11.txt:12764) · [触控日志](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-dma-wifi-reset11.txt:90242) · [CPU 呈现日志](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-dma-wifi-reset11.txt:92463) · [历史 GPU 送屏](F:/UniXNU/work-bh491/xylog-bh-547-disp-fbgpu1.txt:91076) · [对照镜像校验](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-platform-amp8-gpu1/platform-build.json)

`platform-amp8-gpu1` 实机 GPU 送屏最后记录 5,182 次交接和 5,181 次完成，CPU 拷贝为零。第 76 个采样之后回到 Android，实机 panic 槽已更新。XNU 在 `xuanyuan_wifi_publish_net` 分配 `IOService` 时发现已释放的内存被修改，实际改写者仍待定位。未完成本轮交互和整机稳定性验收。原 `rescue` 已恢复并从设备读回。源码已让启用 `xfence` 的 GPU 路径在交接前等待生产者 fence，在拷贝完成后才退休帧。 [GPU 完成计数](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-platform-amp8-gpu1.txt:36470) · [独立 panic 栈](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-platform-amp8-gpu1/panic-backtrace.txt) · [恢复读回](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-platform-amp8-gpu1/rescue-restore.txt) · [显示源码接入](F:/UniXNU/work-bh547/patch-gop-pageflip.py:59)

`platform-amp8-gpu2` 实机完成 180 次采样，无新 panic 或 trap。GPU 送屏交接与完成均为 4,092 次，CPU 拷贝为零，渲染 fence 最后为 13,157/13,157。用户实测触摸明显顺畅，仍觉得比之前慢。S3910 上报了 1,550 个物理 HID 报告，实际截屏为「显示与亮度」。晚段未观察到新帧交接，自动回放未找到主屏幕设置图标，未取得重复界面负载的簇调度数据。八核定时器与 IPI 均前进，UFS 和 Wi-Fi 的翻译 DMA 继续工作，Wi-Fi 双频扫描到 48/28 个 BSS，蓝牙 UART 得到 71 个 LE 报告。原 `rescue` 已恢复并从设备核对。 [实机核验](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-platform-amp8-gpu2/platform-check.json) · [截图](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-platform-amp8-gpu2/scanout.png) · [回放停点](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-platform-amp8-gpu2.txt:43037) · [恢复读回](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-platform-amp8-gpu2/rescue-restore.txt)

后续显示候选将单缓冲呈现的生产者 fence 轮询改为 1 ms。主机测试覆盖了原 fence 到达、GPU generation 变化和等待超时。Wi-Fi 热复位候选根据 Sun 驱动的链路掉线恢复顺序，在排空并暂停训练后对 PCIe0 的两条 link-down 复位线执行断言、读回和逆序释放。主机测试覆盖复位读回失败、训练未停止和排空超时。 [显示同步](F:/UniXNU/work-bh547/gop-pageflip.inc:34) · [PCIe 恢复](F:/UniXNU/work-bh547/history/wifi-warm-reset.inc:151) · [原厂 PCIe 恢复流程](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/5a76b8c9010a39420632a20f32fe1bc30498aca0/drivers/pci/controller/pci-msm.c#L6634) · [Sun GCC 复位表](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/5a76b8c9010a39420632a20f32fe1bc30498aca0/drivers/clk/qcom/gcc-sun.c#L3602)

`platform-amp8-gpu3`、`dma-ufs-guard6`、`dma-wifi-reset12` 和 `dma-wifi-guard7` 已从最终打包 ESP 取内核并通过主机校验。四版采用单缓冲 GPU 送屏。从实际内核指令核对了定时器的 1 ms 参数、180 次采样与 360 秒看门狗。候选对应的 `xdr` 模式为默认、5、2 和 10。 [候选镜像清单](F:/UniXNU/work-bh547/platform/gpu-paced-host.json)

`platform-amp8-gpu3` 实机通过整机平台核验，完成 180 次采样，无新 panic 或 trap。GPU 送屏完成 9,758 次，CPU 呈现拷贝为零，渲染 fence 为 24,420/24,420。界面完成 18 轮压力回放，记录 113 次成功输入和 8 张截图。后续的稳定设置页识别未完成。两版交互负载不同，在五个共有的 600-vsync 区间内，3 ms 与 1 ms 版分别约每 60 个 vsync 完成 50.58 与 50.64 次送屏。尚未观察到帧率提升。八核计数、双路翻译 DMA、Wi-Fi 双频及蓝牙 UART 扫描均同轮通过。Android 返回后原 `rescue` 已恢复并从设备读回校验。 [整机核验](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-platform-amp8-gpu3/platform-check.json) · [18 轮回放日志](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-platform-amp8-gpu3.txt:66881) · [实机截屏](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-platform-amp8-gpu3/scanout.png)

`dma-ufs-guard6` 通过热复位与保护页专项。bank 81 在复位前后记录同一次测试 DMA 故障，测试缓冲保持完整。独立 phase 2 检查点确认重新绑定后通过同一 4 KiB 块的完整 SHA-256 比较。后续 `OS` 与 `SystemOS` 都从 UFS 读盘并验证数据。整轮 180 次采样，无新 panic 或 trap。整机报告仍缺少重复界面回放的簇调度证据。Android 返回后原 `rescue` 已恢复并读回核验。 [UFS 实机验收](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-ufs-guard6/platform-check.json) · [复位与拦截日志](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-dma-ufs-guard6.txt:43) · [复位后根卷读盘](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-dma-ufs-guard6.txt:3011)

复核 `dma-ufs-guard6` 的设备读回内核，热复位成功路径先读回复位后的链路属性，与原配置一致后才读取 4 KiB 比较块。原配置的 RX 和 TX 均为 HS-G5、双通道、启用端接，模式为 `0x11`。同轮新写入的 phase 2 检查点绑定了这条成功路径和后续根卷读盘。 [设备 ESP](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-ufs-guard6/esp-readback.img) · [复位前链路档位](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-dma-ufs-guard6.txt:51)

`dma-wifi-reset12` 复位前扫描到 68 个 BSS。Sun PCIe0 的两条恢复复位线读回 `1/1` 和 `0/0`，链路恢复到 L0，端点标识读回 `0x110e17cb`。配置空间的内存解码和总线主控均关闭，BAR0 保留 `0x40400004`。旧端点检查要求 BAR 清零，随后隔离 bank 82。新版端点检查要求内存解码位在复位后从开启变为关闭，接受清零或保留的 BAR。地址和 MSI 配置读回通过、SMMU 重绑后才恢复中断和总线主控。主机检查覆盖保留地址、地址清零、不匹配、MSI 读回失败和重绑失败。实机记录 180 次采样，原 `rescue` 已从设备读回核验。 [链路恢复实测](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-dma-wifi-reset12.txt:35933) · [专项验收](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-wifi-reset12/platform-check.json) · [配置空间恢复](F:/UniXNU/work-bh547/history/wifi-warm-reset.inc:259)

`dma-wifi-reset13` 和 `dma-wifi-guard8` 已从最终 ESP 读回核对。两版共用带端点配置校验的内核，分别用 `xdr=2` 和 `xdr=10` 启动，沿用 `platform-amp8-gpu3` 的 ADT、UEFI、GPU 组件和易失 Data 种子。 [镜像校验](F:/UniXNU/work-bh547/platform/dma-wifi-endpoint-host.json)

`dma-wifi-reset13` 复位前扫到 70 个 BSS。PCIe 已重训，端点命令值从 `0x100002` 变为 `0x100000`，原 BAR 保留。bank 82 重绑返回成功。随后 BHI 加载固件返回 `-5`，MHI 启动返回 `-110`，驱动隔离 Wi-Fi，没有获得复扫结果。手机完成 180 次采样，回到 Android 后原 `rescue` 读回一致。 [端点与重绑](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-dma-wifi-reset13.txt:35458) · [BHI 加载停点](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-dma-wifi-reset13.txt:35478) · [专项结果](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-wifi-reset13/platform-check.json)

`dma-wifi-reset14` 在端点 DMA 停用期间恢复 PCIe 根端口的内存解码、总线主控和 Peach 的 BDF 到 SID 路由，再重绑 APPS SMMU。主机检查覆盖寄存器保留、状态丢失、不可读和写回失败，并核对实际 ESP 中的采样上限和 GOP 双缓冲属性。该版沿用 `flip1` 的 UEFI、ADT、GPU 插件、信任缓存和 Data 种子。 [恢复代码](F:/UniXNU/work-bh547/history/wifi-warm-reset.inc:121) · [镜像清单](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-wifi-reset14/platform-build.json) · [Qualcomm PCIe 路由参考](https://raw.githubusercontent.com/torvalds/linux/master/drivers/pci/controller/dwc/pcie-qcom.c)

`reset14` 实机读出根端口命令 `0x100006 → 0x100000 → 0x100006`，Peach 的 SID 表项 `0x1000100 → 0x5145e9a → 0x1000100`。恢复后 bank 82 重绑成功，BHI 完成下载，MHI 进入运行态，QMI 报告 `FW_READY`，HTC 发放 2 个传输信用。复扫超时，复位后的记录未见 `WMI_START_SCAN`。两块 GOP 缓冲的拷贝中位数均约 1.09 ms，DPU 确认至少 4,200 次翻页。第 82 次采样后回到 Android，独立 panic 块未变化，本轮未取得新截图。原 `rescue` 已从设备读回核对。 [实机路由](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-dma-wifi-reset14.txt:35939) · [实机固件就绪](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-dma-wifi-reset14.txt:36487) · [实机核验](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-wifi-reset14/platform-check.json)

`dma-wifi-reset15` 和 `dma-wifi-guard9` 使用同一内核。复位前后各建一个内核控制会话，取回当前 generation 后发出扫描，要求 WMI 提交和新增扫描结果。驱动释放探针会话后才注册供常规用户态使用的 Wi-Fi 控制端点。带消毒器的主机测试覆盖正常完成、请求拒绝、会话冲突、回复超时和仅存旧扫描缓存。实际 ESP 分别包含 `xdr=2` 和 `xdr=10`。 [会话代码](F:/UniXNU/work-bh547/history/wifi-warm-reset.inc:19) · [复位镜像](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-wifi-reset15/platform-build.json) · [保护页镜像](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-wifi-guard9/platform-build.json)

`reset15` 实机完成 180 次采样，panic 和 trap 计数为 0，独立 panic 块未变化。八核计数、两簇界面负载、UFS 根卷、蓝牙扫描与 GPU fence 同轮通过。双缓冲的两块拷贝中位数分别为 1.068 和 1.072 ms，原始翻页计数达到 9,600。设备日志在第二次 MHI 运行态后记录了 WMI 新扫描，第二次扫描有 75 个 BSS，随后常规 supplicant 接入会话 3。原始日志没有完整保留热复位阶段读回，专项验收暂未通过。Android 已完成启动，`rescue` 按 SHA-256 查验恢复。 [第二次 MHI 与 QMI 就绪](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-dma-wifi-reset15.txt:35497) · [复扫结果](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-dma-wifi-reset15.txt:38165) · [双缓冲翻页](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-dma-wifi-reset15.txt:88284) · [整机核验](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-wifi-reset15/platform-check.json)

`reset15` 的原始 XYLOG 在相邻采样中从 `KMSG #1538` 跳至 `#1597`。实际构建已经按已写消息移动游标，未读消息仍可能在启动集中输出时被 64 条的内存队列覆盖。新诊断版将内存队列扩到 256 条，保留现有磁盘格式。 [日志采样改动](F:/UniXNU/work-bh547/history/reproduce-route4.sh:123) · [实机序号断点](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-dma-wifi-reset15.txt:35012)

`dma-wifi-guard10` 记录了保护页试验的完整失败路径。正常扫描返回 81 个 BSS，BHI 探针的寄存器读回及总线主控关闭通过，完成状态为 `3`。APPS SMMU 未留下可核验的保护页故障。驱动停用 bank 82 的路由，复位和复扫阶段未运行。独立 panic 块未变化，180 次采样完成，Android 返回后原 `rescue` 读回通过。 [保护页试验日志](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-dma-wifi-guard10.txt:38917) · [专项结果](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-dma-wifi-guard10/platform-check.json)

## Safari 联网版的显示对照

`wifi-web66` 用于 `bing74`、`bing76` 和 `bing77` 的 Safari 联网实测。三轮的启动镜像哈希一致，`bing77` 日志记录路径、DNS 和导航完成，截图显示必应页面正文。该轮已保留实机 ESP 摘要和日志。打包内容以其 `wifi-web66` 基线核对，联网测试在 GPU addon 中另加 Wi-Fi 测试配置。 [联网回执](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-bing77.txt:61845) · [实机网页](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-bing77/ui-verify-bing-page.png) · [测试配置入口](F:/UniXNU/work-bh547/history/stage-wifi-test-key.py:87)

| 运行 | 送屏路径 | 实机证据 |
| --- | --- | --- |
| `bing77` | `xflip=2` 双缓冲 CPU 拷贝，复制后等待 DPU 翻页 | 每块各 14 次早期样本。备用和原始缓冲的拷贝中位数为 0.806 ms、1.144 ms。 |
| `platform1` | 沿用 `wifi-web66` 的内核、启动参数和 GPU addon | 每块各 15 次样本。备用和原始缓冲为 1.142 ms、330.579 ms。性能退化已在 Edge 和两路 DMA 翻译启用前出现。 |
| `platform-amp8-gpu3` | `fb-gpu=1 xfence=1`，GPU 拷贝到固定 GOP 缓冲 | GPU 完成 9,758 次送屏，CPU 拷贝为零。现有路径以 GPU 完成作为帧退休回执。 |

两版的 `NativeAdrenoMetal`、Turnip、768 MiB GPU 池和 60 Hz 配置一致。旧版 ADT 将 `0xfc800000` 算入低位 DRAM，`platform1` 改用高位 DRAM 后，XNU 将请求 `VM_WIMG_IO` 的原始 GOP 缓冲从合并写入分支切到强顺序 Device 映射。备用映射一直请求 write-combine。两份固件的实机 UEFI 内存图对 GOP 保留区报告相同的类型和属性。已加入板级修订，使启动和运行期对固件预留的 `0xfc800000–0xff300000` 使用一致的 Device-GRE 属性。 [旧版拷贝计时](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-bing77.txt:12968) · [退化首轮](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-platform1.txt:13032) · [退化首轮内存图](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-platform1/uefi-memory-map.txt) · [映射修订](F:/UniXNU/work-bh547/platform/gop-memory-attributes.patch) · [Arm 内存别名说明](https://developer.arm.com/-/media/Arm%20Developer%20Community/PDF/Learn%20the%20Architecture/Armv8-A%20memory%20model%20guide.pdf#page=26)

`platform-amp8-flip1` 保留高位 DRAM、非等址 DMA 和双缓冲。实际 ESP 核对了早期映射和运行期 pmap 对 GOP 的范围及属性。实机每块各采得 14 次 18,432,000 字节拷贝，原始缓冲中位数 1.212 ms，备用缓冲 1.224 ms，所有样本最多 1.351 ms。DPU 至少确认 3,600 次翻页，用户确认滑动手感接近旧版。XNU 在 `_nstat_sock_locus_alloc_locked` 创建 UDP socket 时检测到释放后内存被修改，调用路径与此前 `bing59` 一致。该轮结束于第 79 个采样，整机稳定性验收仍未通过。Android 已启动完成，原 `rescue` 从设备读回一致。 [实机计时与验收](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-platform-amp8-flip1/platform-check.json) · [实机翻页](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-platform-amp8-flip1.txt:37480) · [panic 栈](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-platform-amp8-flip1/panic-backtrace.txt) · [恢复校验](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-platform-amp8-flip1/rescue-restore.txt)

`guard10` 双缓冲拷贝约 1.13 ms，DPU 至少确认 10,800 次翻页。最后一条定期 GPU 采样为完成 `15063`、提交 `15064`。随后呈现路径从同一渲染环读到 `15386` 已完成，覆盖该次在途提交。新版核验接受具有这个时序关系的实机读回。用户反馈压力回放和桌面壁纸仍有卡顿，拷贝和累计翻页计数只覆盖已完成工作的总量。 [在途采样](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-dma-wifi-guard10.txt:91527) · [后续硬件完成](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-dma-wifi-guard10.txt:95339)

帧节奏诊断模式在返回桌面、连续滑动设置和完整压力回放期间分别记录实际 DPU 确认间隔、翻页等待及生产者 fence 等待。截图在计时窗口外取得。两个模式分别用 3 ms 和 1 ms 轮询这些等待，均保留生产者 fence 与硬件翻页核验。 [翻页代码](F:/UniXNU/work-bh547/gop-pageflip.inc) · [回放脚本](F:/UniXNU/work-bh547/settings-ui-replay.inc:421)

`display-cadence-3ms` 和 `display-cadence-1ms` 用同一 kernel、UEFI、ADT、GPU 插件和 Data 种子。实际 ESP 的启动参数只将 `xflip=3` 改为 `xflip=4`，两轮均在常规 DMA 路径运行。桌面窗口从返回手势开始，独立的设置窗口包含 12 次交替滑动，压力窗口沿用 18 轮回放。 [3 ms 镜像清单](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-display-cadence-3ms/platform-build.json) · [1 ms 镜像清单](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-display-cadence-1ms/platform-build.json)

| 实机回放 | 3 ms 轮询，间隔超 50 ms / 最长间隔 | 1 ms 轮询，间隔超 50 ms / 最长间隔 |
| --- | --- | --- |
| 返回桌面 | 9/285 · 139.3 ms | 7/297 · 143.4 ms |
| 连续滑动设置 | 13/104 · 141.5 ms | 6/105 · 148.7 ms |
| 压力回放 | 329/2459（13.4%）· 215.1 ms | 250/2607（9.6%）· 258.6 ms |

两轮都完成 12 次连续滑动、18 轮压力回放和 180 次采样。panic 与 trap 计数为 0，原 `rescue` 均经 Android 读回核对。最长单帧 DPU 等待为 13.1 和 12.1 ms，最长连续滑动生产者 fence 等待为 52.4 和 40.8 ms。两块 GOP 缓冲拷贝的中位数为 1.10–1.27 ms。1 ms 轮通过平台采样核验，最长帧间隔仍需继续定位。3 ms 轮在末条定期 fence 采样仍有一次未确认完成的提交。 [3 ms 实测](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-display-cadence-3ms/platform-check.json) · [1 ms 实测](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-display-cadence-1ms/platform-check.json)

1 ms 轮的生产者等待计数至少为 46,800 次。原定时器每次醒来都重新检查 swap、IOSurface 和显示参数，再查询目标 fence。新候选在待发帧仍是已验证队首时直接查询同一个 fence，确认完成后恢复拷贝与翻页。主机检查验证队首变更、GPU generation 变更、超时以及轮询期间出现新提交的处理。 [等待计数](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-display-cadence-1ms.txt:92283) · [生产者等待代码](F:/UniXNU/work-bh547/gop-pageflip.inc:54)

`display-fence-wait1` 已从实际 ESP 核对内核、`xflip=5` 及 GOP 映射。该模式仍以 1 ms 查询，保留原 fence generation 和 DPU 硬件翻页确认。实机验收用压力窗口的 `poll-only` 计数确认进入新路径，并比较三种场景的长间隔与最长停顿。 [候选镜像清单](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-display-fence-wait1/platform-build.json)

| 实机回放 | 1 ms 原轮询，间隔超 50 ms / 最长间隔 | 1 ms 直接轮询，间隔超 50 ms / 最长间隔 |
| --- | --- | --- |
| 返回桌面 | 7/297（2.4%）· 143.4 ms | 10/308（3.2%）· 115.9 ms |
| 连续滑动设置 | 6/105（5.7%）· 148.7 ms | 8/111（7.2%）· 134.0 ms |
| 压力回放 | 250/2607（9.6%）· 258.6 ms | 223/2640（8.4%）· 231.9 ms |

`display-fence-wait1` 完成 12 次连续滑动和 18 轮压力回放，压力窗口记录 10,030 次直接 fence 查询。两块 GOP 缓冲拷贝中位数为 1.143 和 1.176 ms，DPU 记录 10,751 次翻页，最长单次翻页确认等待为 13.6 ms。三种窗口最长间隔缩短，桌面和连续滑动中超过 50 ms 的间隔占比上升，流畅度仍未验收。当前计时按窗口汇总，无法将最长间隔配对到对应帧的各阶段。180 次采样无 panic 或 trap，独立 panic 块未变化，Android 回来后原 `rescue` 从设备读回一致。 [实机验收](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-display-fence-wait1/platform-check.json) · [压力窗口原始日志](F:/UniXNU/work-bh491/xylog-bh-547-ipad11-display-fence-wait1.txt:70656) · [恢复读回](F:/UniXNU/work-bh547/boot-full-image4-bh-547-ipad11-display-fence-wait1/rescue-restore.txt)
