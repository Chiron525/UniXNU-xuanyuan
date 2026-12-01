// SPDX-License-Identifier: BSD-2-Clause-Patent
// SM8750 QUP2 SE6 and the Ganges H4 controller on xuanyuan.
namespace {

constexpr uint32_t BtClockVote = 0x52010u;
constexpr uint32_t BtClockMask = 0x0fu | (1u << 10);
constexpr uint32_t BtClockRoot = 0x1e77cu;

constexpr uint32_t BtUartStatus = 0x040u;
constexpr uint32_t BtMasterCommand = 0x600u;
constexpr uint32_t BtMasterControl = 0x604u;
constexpr uint32_t BtMasterIrq = 0x610u;
constexpr uint32_t BtMasterClear = 0x618u;
constexpr uint32_t BtSlaveCommand = 0x630u;
constexpr uint32_t BtSlaveControl = 0x634u;
constexpr uint32_t BtSlaveIrq = 0x640u;
constexpr uint32_t BtSlaveClear = 0x648u;
constexpr uint32_t BtRxFifoStatus = 0x804u;
constexpr uint32_t BtStartCommand = 1u << 27;
constexpr uint32_t BtOperatingSpeed = 3200000u;

static bool btClockRate(const WifiMmio &gcc, unsigned m, unsigned n)
{
    // SM8750 gcc-sun, wrap2_s6. Source 6 is the 300 MHz GPLL0 even output.
    if (!wifiWaitClear(gcc, BtClockRoot, 1u, 1000u, 1u))
        return false;
    gcc.wr(BtClockRoot + 8u, m);
    gcc.wr(BtClockRoot + 12u, (~(n - m)) & 0xffffu);
    gcc.wr(BtClockRoot + 16u, (~n) & 0xffffu);
    const uint32_t cfg = (gcc.rd(BtClockRoot + 4u) & (1u << 20)) | (2u << 12) | (6u << 8) | 1u;
    gcc.wr(BtClockRoot + 4u, cfg);
    gcc.wr(BtClockRoot, gcc.rd(BtClockRoot) | 1u);
    return wifiWaitClear(gcc, BtClockRoot, 1u, 1000u, 1u);
}

static bool btIdleEngine(const WifiMmio &uart)
{
    constexpr uint32_t active = 0x1001u;
    const uint32_t status = uart.rd(BtUartStatus);
    if (status & 1u)
        uart.wr(BtMasterControl, 2u);
    if (status & 0x1000u)
        uart.wr(BtSlaveControl, 2u);
    if (!wifiWaitClear(uart, BtUartStatus, active, 1000u, 5u))
        return false;
    uart.wr(BtMasterClear, UINT32_MAX);
    uart.wr(BtSlaveClear, UINT32_MAX);
    return true;
}

static void btConfigureFifo(const WifiMmio &uart, unsigned divider)
{
    // GENI UART 8N1, four bytes packed per word, CTS/RFR flow control.
    constexpr uint32_t pack0 = (7u << 1) | (((8u << 5) | (7u << 1)) << 10);
    constexpr uint32_t pack1 = ((16u << 5) | (7u << 1)) |
        (((24u << 5) | (7u << 1) | 1u) << 10);
    // Disable external interrupt delivery while this worker polls the FIFOs.
    uart.wr(0xe18u, 0u);
    uart.wr(0xe1cu, 0u);
    uart.wr(0x28u, uart.rd(0x28u) | 0x7fu);
    uart.wr(0xe30u, uart.rd(0xe30u) | 0x0fu);
    uart.wr(0x24u, 0x7fu);
    uart.wr(0x20u, 1u);
    uart.wr(0x258u, uart.rd(0x258u) & ~1u);
    uart.wr(0x260u, pack0);
    uart.wr(0x264u, pack1);
    uart.wr(0x284u, pack0);
    uart.wr(0x288u, pack1);
    uart.wr(0x254u, 0u);
    uart.wr(0x810u, 2u);
    uart.wr(0x814u, 14u);
    uart.wr(0x22cu, 0u);
    uart.wr(0x25cu, 0u);
    uart.wr(0x280u, 0u);
    uart.wr(0x2a4u, 0u);
    uart.wr(0x2a8u, 0u);
    uart.wr(0x268u, 8u);
    uart.wr(0x28cu, 8u);
    uart.wr(0x26cu, 0u);
    uart.wr(0x294u, 160u);
    uart.wr(0x7cu, 0u);
    uart.wr(0x48u, (divider << 4) | 1u);
    uart.wr(0x4cu, (divider << 4) | 1u);
    uart.wr(BtSlaveCommand, BtStartCommand);
}

static int btResetChannel(const WifiMmio &core, const WifiMmio &config)
{
    const unsigned count = core.rd(4u) & 0x7ffu;
    if (core.rd(0u) != 0x70020000u || count == 0u || count > 1024u)
        return -1;
    // PM8550VE SID 5 GPIO3, 0x8800 + (3 - 1) * 0x100.
    for (unsigned apid = 0; apid < count; ++apid) {
        const unsigned ppid = (core.rd(0x2000u + apid * 4u) >> 8) & 0xfffu;
        if (ppid == 0x58au && (config.rd(apid * 4u) & 7u) == 0u)
            return int(apid);
    }
    return -1;
}

struct BtResetState {
    int apid = -1;
    uint8_t mode = 0, output = 0, enable = 0;
    bool changed = false;
};

static int btWriteResetRegister(const WifiMmio &channel, uint8_t reg, uint8_t value)
{
    constexpr int denied = 1 << 2;
    int result = 0;
    for (unsigned attempt = 0; attempt < 3u; ++attempt) {
        result = wifiSpmiWrite8(channel, reg, value);
        if (result == 0 && attempt == 0u)
            return 0;
        kprintf("XGPU XBT BT_EN_WRITE reg=%x rc=%d attempt=%u\n", reg, result, attempt + 1u);
        if (result == 0 || (result > 0 && (result & denied)))
            break;
        if (attempt + 1u < 3u)
            IOSleep(7);
    }
    return result;
}

static bool btRestoreReset(const BtResetState &saved)
{
    if (!saved.changed)
        return true;
    const WifiMmio channel(0x0c500000ull + uint64_t(saved.apid) * 0x1000u, 0x1000u);
    if (!channel.ok())
        return false;
    const int output = saved.output == 0x80u ? 0 : btWriteResetRegister(channel, 0x44u, saved.output);
    const int mode = saved.mode == 1u ? 0 : btWriteResetRegister(channel, 0x40u, saved.mode);
    const int enable = saved.enable == 0x80u ? 0 : btWriteResetRegister(channel, 0x46u, saved.enable);
    return output == 0 && mode == 0 && enable == 0;
}

static bool btReleaseReset(BtResetState &saved)
{
    const WifiMmio core(0x0c400000u, 0x3000u);
    const WifiMmio config(0x0c42d000u, 0x4000u);
    const WifiMmio observer(0x0c440000u, 0x8000u);
    if (!core.ok() || !config.ok() || !observer.ok())
        return false;
    const int apid = btResetChannel(core, config);
    if (apid < 0)
        return false;

    uint8_t type = 0;
    if (wifiSpmiRead8(observer, apid, 4u, &type) || type != 0x10u ||
        wifiSpmiRead8(observer, apid, 0x40u, &saved.mode) ||
        wifiSpmiRead8(observer, apid, 0x44u, &saved.output) ||
        wifiSpmiRead8(observer, apid, 0x46u, &saved.enable))
        return false;
    saved.apid = apid;
    const bool alreadyHigh = (saved.mode & 3u) == 1u &&
        (saved.output & 0x80u) && (saved.enable & 0x80u);
    kprintf("XGPU XBT BT_EN apid=%d mode=%x output=%x enable=%x warm=%u\n",
        apid, saved.mode, saved.output, saved.enable, unsigned(alreadyHigh));
    if (alreadyHigh)
        return true;

    const WifiMmio channel(0x0c500000ull + uint64_t(apid) * 0x1000u, 0x1000u);
    if (!channel.ok()) {
        kprintf("XGPU XBT BT_EN_WRITE map=0 apid=%d\n", apid);
        return false;
    }
    saved.changed = true;
    if (saved.mode != 1u && btWriteResetRegister(channel, 0x40u, 1u))
        return false;
    if (saved.output != 0x80u && btWriteResetRegister(channel, 0x44u, 0x80u))
        return false;
    if (saved.enable != 0x80u && btWriteResetRegister(channel, 0x46u, 0x80u))
        return false;

    uint8_t output = 0;
    const int readback = wifiSpmiRead8(observer, apid, 0x44u, &output);
    kprintf("XGPU XBT BT_EN_READBACK rc=%d output=%x\n", readback, output);
    return readback == 0 && output == 0x80u;
}

static bool btPowerOn(const WifiMmio &tlmm, BtResetState &power)
{
    if (!btReleaseReset(power))
        return false;
    wifiTlmmPin(tlmm, 24u, 4u, -1);
    wifiTlmmPin(tlmm, 25u, 5u, -1);
    wifiTlmmPin(tlmm, 26u, 7u, -1);
    wifiTlmmPin(tlmm, 27u, 4u, -1);
    IOSleep(200);
    return true;
}

#if defined(BH547_BT_NATIVE)
static int btRunNative(const WifiMmio &uart, const WifiMmio &gcc,
    const WifiMmio &tlmm, BtResetState &power);
#elif defined(BH547_BT_STACK)
static int btRunStack(const WifiMmio &uart, const WifiMmio &gcc);
#else
static bool btSendProbe(const WifiMmio &uart, const uint8_t *bytes, unsigned count)
{
    // The probe commands occupy at most two FIFO words.
    uart.wr(BtMasterClear, UINT32_MAX);
    uart.wr(0x270u, count);
    uart.wr(BtMasterCommand, BtStartCommand);
    for (unsigned offset = 0; offset < count; offset += 4u) {
        uint32_t word = 0;
        for (unsigned i = 0; i < 4u && i + offset < count; ++i)
            word |= uint32_t(bytes[offset + i]) << (8u * i);
        uart.wr(0x700u, word);
    }
    for (unsigned ms = 0; ms < 100u; ++ms) {
        if (uart.rd(BtMasterIrq) & 1u)
            return true;
        IOSleep(1);
    }
    return false;
}

static unsigned btReadProbe(const WifiMmio &uart, uint8_t (&event)[260], uint16_t opcode)
{
    unsigned used = 0, remaining = 0, received = 0;
    for (unsigned ms = 0; ms < 500u; ++ms) {
        const uint32_t status = uart.rd(BtRxFifoStatus);
        const unsigned words = status & 0x1ffffffu;
        if (words > 64u)
            return 0;
        for (unsigned i = 0; i < words; ++i) {
            const uint32_t word = uart.rd(0x780u);
            unsigned bytes = 4u;
            if (i + 1u == words && (status >> 31) && ((status >> 28) & 3u))
                bytes = (status >> 28) & 3u;
            for (unsigned j = 0; j < bytes; ++j) {
                const uint8_t byte = uint8_t(word >> (8u * j));
                ++received;
                if (!used && byte != 4u)
                    continue;
                event[used++] = byte;
                if (used == 3u)
                    remaining = unsigned(event[2]) + 3u;
                if (remaining && used == remaining) {
                    const bool complete = used >= 7u && event[1] == 0x0eu &&
                        (uint16_t(event[4]) | (uint16_t(event[5]) << 8)) == opcode;
                    if (complete)
                        return used;
                    used = remaining = 0;
                }
            }
        }
        if (uart.rd(BtSlaveIrq) & 1u) {
            uart.wr(BtSlaveClear, UINT32_MAX);
            uart.wr(BtSlaveCommand, BtStartCommand);
        }
        IOSleep(1);
    }
    kprintf("XGPU XBT UART wait-op=%x rx=%u state=%x m=%x s=%x fifo=%x\n",
        opcode, received, uart.rd(BtUartStatus), uart.rd(BtMasterIrq),
        uart.rd(BtSlaveIrq), uart.rd(BtRxFifoStatus));
    return 0;
}

static bool btTryIdentity(const WifiMmio &uart, const WifiMmio &gcc, unsigned baud)
{
    const bool bootRate = baud == 115200u;
    if (!btIdleEngine(uart) ||
        !btClockRate(gcc, bootRate ? 384u : 64u, bootRate ? 15625u : 375u))
        return false;

    btConfigureFifo(uart, bootRate ? 4u : 1u);
    IOSleep(20);
    if (!bootRate) {
        static constexpr uint8_t wake = 0xfdu;
        if (!btSendProbe(uart, &wake, 1u))
            return false;
        IOSleep(10);
    }

    static constexpr uint8_t request[] = {1, 0, 0xfc, 1, 0x19};
    uint8_t event[260] = {};
    if (!btSendProbe(uart, request, sizeof(request))) {
        kprintf("XGPU XBT UART tx-timeout baud=%u\n", baud);
        return false;
    }
    const unsigned length = btReadProbe(uart, event, 0xfc00u);
    if (length < 21u || event[6] != 0 || event[7] != 0x19u)
        return false;
    uint32_t product = 0, soc = 0;
    uint16_t rom = 0, patch = 0;
    memcpy(&product, event + 9, sizeof(product));
    memcpy(&patch, event + 13, sizeof(patch));
    memcpy(&rom, event + 15, sizeof(rom));
    memcpy(&soc, event + 17, sizeof(soc));
    kprintf("XGPU XBT ID baud=%u product=%x soc=%x rom=%x patch=%x\n",
        baud, product, soc, rom, patch);
    return product == 0x21u && soc != 0u && rom != 0u;
}
#endif

static void btUartProbeWorker(void *, wait_result_t)
{
    const WifiMmio gcc(0x00100000u, 0x80000u);
    const WifiMmio tlmm(0x0f100000u, 0x20000u);
    const WifiMmio uart(0x00898000u, 0x4000u);
    if (!gcc.ok() || !tlmm.ok() || !uart.ok()) {
        kprintf("XGPU XBT PROBE rc=-1 step=map\n");
        return;
    }

    gcc.wr(BtClockVote, gcc.rd(BtClockVote) | BtClockMask);
    if (!wifiWaitClear(gcc, 0x2329cu, 1u << 31, 1000u, 1u) ||
        !wifiWaitClear(gcc, 0x1e76cu, 1u << 31, 1000u, 1u)) {
        kprintf("XGPU XBT PROBE rc=-2 step=clock\n");
        return;
    }

    const uint32_t fw = uart.rd(0x68u);
    kprintf("XGPU XBT UART firmware=%x interface=%x dma=%x\n",
        fw, uart.rd(0x64u), uart.rd(0x258u));
    BtResetState power;
    if (((fw >> 8) & 0xffu) != 2u || (uart.rd(0x64u) & 1u) || !btPowerOn(tlmm, power)) {
        const bool restored = btRestoreReset(power);
        kprintf("XGPU XBT PROBE rc=-3 step=resources\n");
        kprintf("XGPU XBT RESET_RESTORE rc=%d\n", restored ? 0 : -1);
        return;
    }

#if defined(BH547_BT_NATIVE)
    const int result = btRunNative(uart, gcc, tlmm, power);
#elif defined(BH547_BT_STACK)
    const int result = btRunStack(uart, gcc);
#else
    const int result = btTryIdentity(uart, gcc, 115200u) ||
        btTryIdentity(uart, gcc, 3200000u) ? 0 : -4;
#endif
    const bool idle = btIdleEngine(uart);
    const bool restored = btRestoreReset(power);
    kprintf("XGPU XBT RESET_RESTORE rc=%d\n", restored ? 0 : -1);
    kprintf("XGPU XBT PROBE rc=%d step=complete uart-idle=%u\n", result, unsigned(idle));
}

static bool btHasUartProperties()
{
    auto *node = IORegistryEntry::fromPath("IODeviceTree:/arm-io/bluetooth");
    if (!node)
        return false;
    auto *speed = OSDynamicCast(OSData, node->getProperty("transport-speed"));
    auto *encoding = OSDynamicCast(OSData, node->getProperty("transport-encoding"));
    uint32_t baud = 0;
    uint32_t wire = 0;
    if (speed && speed->getLength() == sizeof(baud))
        memcpy(&baud, speed->getBytesNoCopy(), sizeof(baud));
    if (encoding && encoding->getLength() == sizeof(wire))
        memcpy(&wire, encoding->getBytesNoCopy(), sizeof(wire));
    node->release();
    return wire == 1u && baud == BtOperatingSpeed;
}

static void btStartUartProbe()
{
    if (!btHasUartProperties())
        return;
    thread_t thread = nullptr;
    const kern_return_t status = kernel_thread_start_priority(btUartProbeWorker, nullptr, 32, &thread);
    kprintf("XGPU XBT PROBE worker=%d\n", status);
    if (status == KERN_SUCCESS)
        thread_deallocate(thread);
}

} // namespace

#if defined(BH547_BT_RUNTIME)
extern "C" bool xuanyuan_bt_uart_present()
{
    return btHasUartProperties();
}
#endif
