# bh-547 DHCP 卡点交接本（2026-11-28 23:07，基于 `bh-547-ipad11-wifi-web-route37`/`bing39`）

> 本交接本聚焦**当前唯一卡点**：设置页 Wi-Fi 能扫描、关联、拿到 DHCP Offer，但始终拿不到最终 IP。
> 背景、历史轮次、亮度/蓝牙/Safari 的进度见同目录 `HANDOFF-BH547.md` 第 9 节；构建/上机命令见 `CODEX-HANDOFF.md` 第 4 节。
> 本文档只覆盖本轮（11-28 22:30~23:07，`bing37`~`bing39`/`wifi-web35`~`wifi-web37`）新增的排查结论，**尚未改动任何代码，仅是日志分析**。

---

## 0. 一句话结论

**DHCP Request 的指数退避重传（1s→2s→4s）完全正常，不是卡点。** 真正的问题是：Wi-Fi 建联、DHCP Offer 到手后，**TCL0 发送完成环（WBM release ring）在消费完第一批（64个）描述符后就再也不前进了**——后续所有 Request/重传包都能成功提交到硬件描述符环，但从未被标记"硬件已处理"，因此也从未真正发到空口上，路由器自然收不到任何 Request。

---

## 1. 关键证据（来自 `xylog-bh-547-ipad11-bing39.txt`）

### 1.1 完整时间线（ATH 相对时间，Wi-Fi 子系统启动后经过的 ms）

| 事件 | 时间 | 备注 |
|---|---|---|
| Discover 发出（xid `89092a6d`） | ~+111.7s | 正常 |
| Offer 收到（192.168.0.107，租期7200s，路由器/DNS=192.168.0.1） | ~+112.0s | 正常，选项完整 |
| 第1批 TX 采样 | — | `Peach queues sample=1 ring=0 submit=64/64 complete=64/64` ← **全部消费完成** |
| Request #1 发出 | +113.564s | — |
| Request #2 发出 | +114.566s | 间隔 **1.0s** |
| Request #3 发出 | +116.571s | 间隔 **2.0s** |
| Request #4 发出 | +120.570s | 间隔 **4.0s**（标准指数退避，符合预期）|
| 第2批 TX 采样 | — | `sample=2 ring=0 submit=120/88 complete=80/80` ← host 已提交到120，硬件只认到88，complete卡在80 |
| 第3批 TX 采样（7秒后） | +126.627s | `sample=3 ring=0 submit=144/88 complete=80/80` ← **submit又涨到144，但complete 7秒内一步没动** |
| 放弃，发新 Discover（新 xid `89092a6e`） | +127.628s | 一直到本轮结束（+180s）反复发 Discover，均无 Offer |

**结论**：从 Offer 那批之后，硬件侧完成环（device_tail/complete）**彻底停止前进**。4 次 Request 包全部成功提交（desc 65544/65545/65548/65549 依次入队），但没有一个被标记完成——所以没有一个真正发射出去。

### 1.2 更早两轮（`bing37`/`bing38`，用的是换成 TCL0 单队列之前/过渡期的构建）同样现象，换了个载体

```
ring=0（小流量，如管理帧）submit=16/16  complete=16/16   ← 能完整收尾
ring=2（DHCP走的分流队列）submit=48→104→128  complete=0/0 ← 从第一个包开始就完全没有任何完成事件
```

说明"完成环不前进"这个问题在换成强制走 TCL0（见 `history/stage-peach-station-rx.py` 里 `ring_selector = peach && STATION ? 0 : ...` 的改动）之前就已经存在，只是载体从 ring2 换成了 ring0；TCL0 只是让**第一批**小流量能正常完成，突发/连续提交之后一样会卡死。

---

## 2. 已排除的方向（之前 20+ 轮一直在试，可以不用再碰）

- **RX DMA 对齐方式**：`skb_pull`→`skb_reserve`、128字节对齐等（见 `history/stage-peach-station-rx.py` 里 `align_rx_refill_buffers`）—— 这些改的是**接收**路径，本次卡点在**发送完成通知**，方向不对。
- **DHCP/bootp 重传节奏**：已核实是标准 Apple IPConfiguration 的 1s→2s→4s 退避，4次失败后重新发起整套 DORA，完全正常，**不需要改动、不需要调参**。
- **TCL0 vs TCL2 选择**：TCL0 确实比 TCL2 好（TCL2 下一个包都完成不了），但 TCL0 也只是把"卡死前能处理的量"从 0 提高到 64，问题本质没解决。

---

## 3. 当前假设（未验证，需要下一步确认）

### 3.1 怀疑点：`ath12k_hif_irq_enable()` 全局只调用一次

在 `patch_ath12k_peach.py`（约第 242-266 行、930-947 行）和 `history/stage-peach-station-rx.py` 里确认：

- Peach 补丁把原本该在 `dp.c`/`core.c`/`mac.c` 三处各自调用的 `ath12k_hif_irq_enable(ab)` **统一推迟、只保留一次**，在第一个 station peer 建立时才打开。
- `ATH12K_FLAG_EXT_IRQ_ENABLED` 这个标志位在所有 Peach 补丁里**只被读取**（`mac.c` 的 `peach_scan_configure_rx()` 用来判断扫描阶段 RX 环要不要配置），**从未被 Peach 代码主动设置/清除**——完全依赖上游标准 `ath12k_pci_ext_irq_enable()`/`napi_schedule()` 默认实现。
- 全项目搜索 `napi`、`tasklet`、`ext_irq`、`ce_tasklet`、`msi`，**没有任何 Peach 专属的中断重新武装（re-arm）补丁**——这条链路和上游标准 ath12k 代码完全一致，没有定制。

**假设**：中断只被使能一次之后，在"突发提交一小批包"场景下，UniXNU 对中断控制器的模拟（可能是边沿触发 vs 电平触发语义不一致，或者 MSI 模拟有缺陷）导致第一批处理完后 `napi_schedule()`/CE tasklet 没有被再次调度，所以硬件即使处理了描述符也没有机会通知主机驱动去消费完成环。

**重要限制**：真正的 `ath12k_pci_ext_irq_enable()`、CE tasklet、NAPI poll 实现在 WSL 内部私有磁盘（`/root/work/xuanyuan-24A446/...`），**不在 `F:\` 盘上**，当前环境读不到这些源码，也没有可用的 shell/WSL 执行通道，所以这个假设**没有被代码级验证**，只是从现象+补丁清单反推。

### 3.2 排除中断假设的简单实验（建议最先做）

在 `history/stage-peach-station-rx.py` 里已经加了一个 7 秒一次的只读采样 `peach_station_queue_report()`（见该文件的 `stage_station_queue_reports`）。建议在它旁边加一段**不依赖中断、直接调用 CE service 函数强制排空 completion ring** 的诊断代码：

- 如果强制轮询后 `complete` 立刻跳到等于 `submit` → 证明是**中断/NAPI 没有被重新武装**，硬件其实已经处理好了，只是没通知到。
- 如果强制轮询后 `complete` 仍然不动 → 说明是**硬件/固件侧真死锁**，需要往 WMI 层或 Peach 固件本身查（比如 CE3/WMI credit 耗尽、或者是信用管理和 TCL 完成环之间的死锁）。

这个实验能把排查范围一下缩小一半，建议作为下一步的第一件事。

---

## 4. 下一步建议（按优先级）

1. **（最优先，范围小）** 做上面 3.2 的强制排空实验，区分"中断丢失"还是"硬件真死锁"。改动点在 `history/stage-peach-station-rx.py` 的 `stage_station_queue_reports()`，照着已有的 `peach_station_queue_report()` 加一段强制调用 CE/HAL 层的 reap 函数（不要清空计数器，先打日志确认效果）。
2. 如果确认是中断丢失：去 WSL 里找 `ath12k_pci_ext_irq_enable()`、`ath12k_pci_ce_tasklet()`、以及 UniXNU 对中断控制器/MSI 的模拟代码（可能在内核的 PCIe root complex 模拟或者 `mk-wifi-s1.py` 里 MSI cap 读取附近），确认边沿触发语义是否正确传递。
3. 如果确认是硬件/固件侧死锁：重点看 WMI credit 管理（`htc.c` 里 `total_transmit_credits` 被 Peach 补丁强行封顶为 1，见 `patch_ath12k_peach.py` 的 `htc.c credit cap 1`）——**这个封顶为1的设定本身可能就是本次卡死的根因**：如果只有1个信用，host在"突发提交多个包"时很可能违反了信用协议（提交超过当前可用信用数的包），固件可能因此停止处理后续描述符而不是报错。建议第一步先验证：把 `total_transmit_credits` 封顶从 1 临时放宽（比如改成实际值或封顶到4~8），看卡死阈值是否和信用数相关。这比重新武装中断的改动风险更低、也更直接命中"突发提交后卡死"的现象。
4. 若 3 验证有效但信用数不能随便改（可能有历史原因封顶为1，需要去 `HANDOFF-WIFI-S2B.md`/`HANDOFF-BH547.md` 核实当初为什么要封顶），再回头看中断重新武装。

---

## 5. 涉及文件清单（供接手者直接定位）

| 文件 | 相关内容 |
|---|---|
| `history/stage-peach-station-rx.py` | TCL0 单队列选择逻辑（`ring_selector`）、station RX ring 配置、`peach_station_queue_report()` 诊断采样（本交接本依据的日志就来自这里） |
| `patch_ath12k_peach.py` | `ath12k_hif_irq_enable()` 推迟到一次性调用（约242-266、930-947行）；`htc.c` 信用封顶为1（关键嫌疑点，见第4节第3条）；mac.c 里 pre_pmf/post_pmf CE3 寄存器诊断 |
| `mk-wifi-s2b.py` | Wi-Fi 控制通道 attach/scan 请求发送逻辑 |
| `F:\UniXNU\work-bh491\xylog-bh-547-ipad11-bing39.txt` | 本交接本证据来源的完整设备日志（搜索 `Peach queues`、`dhcp out`、`dhcp in` 可复现上面的时间线） |
| `F:\UniXNU\work-bh491\xylog-bh-547-ipad11-bing37.txt` / `bing38.txt` | TCL2 时代的对比日志（submit增长但complete=0/0） |

---

## 6. 环境与铁律提醒（照抄自 `CODEX-HANDOFF.md`，接手者务必遵守）

- 上机脚本只能用 **PowerShell 7（`pwsh`）**，不能用 `powershell.exe`。
- WSL 调 `.sh` 脚本前必须 `tr -d '\r'` 去掉回车符。
- 每一轮用**新的唯一 tag**，不覆盖、不删除任何已有的 `boot-full-image4-*` 目录、日志和 xylog。
- 修改任何已有脚本/补丁前，先复制到 `history\<文件名>.<YYYYMMDD-HHMM>`。
- **rescue 校验失败，或 adb 找不到手机：立即停下汇报，绝不手动刷写分区。**
- 不允许靠关掉已经能用的功能来通过检查（本次发现的信用封顶改动如果验证有效，要确认没有引入新的 panic/trap 或已有功能回退）。

---

*本交接本由 AWS Quick 根据当晚（11-28 22:30~23:07）日志分析生成，未执行任何构建/上机操作，所有结论均可在 `xylog-bh-547-ipad11-bing39.txt` 中按 KMSG 编号复核。*
