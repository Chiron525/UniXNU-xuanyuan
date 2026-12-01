# UniXNU (`xuanyuan` / SM8750 / iPadOS 27.0.1)

在小米 15 Ultra（`xuanyuan`，Qualcomm SM8750，ADT 伪装型号 `iPad17,2`）上运行原生 XNU（`xnu-12377`）与 iPadOS 27.0.1（`24A446`）的实验工程与进度管理仓库。

## 当前基线

- **已验证稳定基线**：`bh-547-ipad11-wifi-web66`（2026-11-30，见 [PROJECT-STATUS.md](PROJECT-STATUS.md) 与 [work-bh547/HANDOFF-BH547.md](work-bh547/HANDOFF-BH547.md)）
- **核心已打通能力**：
  - 原生 UEFI/UFS 启动、`AGXAccelerator` / `NativeAdrenoGpu` 渲染与多轮保活
  - 显示帧缓冲、早启触摸（`S3910`）与背光亮度控制（控制中心滑块实机写回与读回）
  - 原生 UART 蓝牙（`BTFW.GANGES`，`LE_SCAN rc=0`，设置页设备发现）
  - Qualcomm Peach Wi-Fi（`17cb:110e` / `qcc2072 hw1.0`）：2.4 GHz + 5 GHz 双频扫描、`802.11ax` WPA2 关联、DHCP DORA、全双工零停滞收发
  - Safari（`MobileSafari.app`）联网浏览与网页完整渲染（`https://cn.bing.com/`）

## 仓库目录规范

```text
F:\UniXNU\
├── .gitignore                          # 白名单策略：只跟踪项目文档与源码脚本
├── .gitattributes                      # *.sh 保留 LF，*.png 按二进制跟踪
├── README.md                           # 工程总览与仓库规范
├── PROJECT-STATUS.md                   # 当前里程碑状态看板、验收证据与待办事项
├── docs/
│   └── milestones/bh547-wifi-safari/   # 精选 UI 验收截图证据
└── work-bh547/                         # 当前活跃阶段源码、构建/打包/诊断脚本与交接文档
    ├── src/                            # 核心驱动源码（含 nw_pci.c 等）
    ├── platform/                       # 平台启动与硬件接口源码
    └── history/                        # 按轮次沉淀的脚本、补丁与交接文档
```

## Git 与 GitHub Desktop 使用约定

1. **大文件与环境隔离**：根目录采用白名单式 `.gitignore`，`WSL/`、IPSW/Android 工具目录 `xuanyuan/`、历史归档工作目录 `work-bh4xx/work-bh5xx`、`boot-full-image4-*`、固件目录 `peach-fw/`、镜像/日志/目标文件（`.img`、`.bin`、`.log`、`.elf`、`.a`、`.o`、`.orig`）以及时间戳备份文件均不入库。
2. **敏感信息零入库**：禁止将 Wi-Fi 测试密码、凭据或 `/dev/shm` 临时暂存文件写入文档或提交历史（实测测试统一通过 `stdin` 管道注入并校验清理）。
3. **Rescue 基线不可破坏**：每次实机验证后必须校验原救援镜像已恢复至 SHA-256 `d0293243c9b2b56b802208b6ff545e7effd5f874cff42f8ff33094e6de165a6c` 且 ADB 在线（`d4b6c0e7`）。
