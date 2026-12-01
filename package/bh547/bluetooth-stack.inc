// SPDX-License-Identifier: BSD-2-Clause-Patent
#include "/root/work/xuanyuan-24A446/tmp/settings-qca-bluetooth/include/qbt.h"
#if defined(BH547_BT_NATIVE)
#include "/root/work/xuanyuan-24A446/tmp/settings-qca-bluetooth/include/qbt_transport.h"
#endif

extern "C" int qbt_command(struct qbt *, uint16_t, const void *, unsigned,
    uint8_t, uint8_t *, size_t *);

namespace {

struct BtFifo {
    const WifiMmio &uart;
    const WifiMmio &gcc;
    struct qbt *controller = nullptr;
    uint8_t pending[4] = {};
    unsigned sent = 0, held = 0;
    unsigned txWords = 0;
    bool scan = false;
    unsigned advertisementEvents = 0, reports = 0;
};

static void *btFifoAllocate(void *, size_t bytes)
{
    return IOMallocZeroData(bytes);
}

static void btFifoFree(void *, void *ptr, size_t bytes)
{
    IOFreeData(ptr, bytes);
}

static uint64_t btFifoNow(void *)
{
    uint64_t ns = 0;
    absolutetime_to_nanoseconds(mach_absolute_time(), &ns);
    return ns;
}

static size_t btFifoWrite(void *opaque, const uint8_t *data, size_t bytes)
{
    auto &port = *static_cast<BtFifo *>(opaque);
    const auto &uart = port.uart;
    if (uart.rd(BtUartStatus) & 1u)
        return 0;

    const size_t capacity = 4u * port.txWords;
    const unsigned count = unsigned(bytes < capacity ? bytes : capacity);
    if (count == 0)
        return 0;
    uart.wr(BtMasterClear, UINT32_MAX);
    uart.wr(0x270u, count);
    uart.wr(BtMasterCommand, BtStartCommand);
    for (unsigned offset = 0; offset < count; offset += 4u) {
        uint32_t word = 0;
        for (unsigned i = 0; i < 4u && i + offset < count; ++i)
            word |= uint32_t(data[offset + i]) << (8u * i);
        uart.wr(0x700u, word);
    }
    return count;
}

static bool btFifoDrained(void *opaque)
{
    const auto &uart = static_cast<const BtFifo *>(opaque)->uart;
    return !(uart.rd(BtUartStatus) & 1u) && !(uart.rd(0x800u) & 0x0fffffffu);
}

static int btFifoSpeed(void *opaque, uint32_t baud)
{
    auto &port = *static_cast<BtFifo *>(opaque);
    if (baud != 115200u && baud != 3200000u)
        return -EINVAL;
    const bool bootRate = baud == 115200u;
    if (!btIdleEngine(port.uart) ||
        !btClockRate(port.gcc, bootRate ? 384u : 64u, bootRate ? 15625u : 375u))
        return -EIO;
    port.held = port.sent = 0u;
    btConfigureFifo(port.uart, bootRate ? 4u : 1u);
    return 0;
}

static int btFifoFlow(void *opaque, bool enabled)
{
    const auto &uart = static_cast<const BtFifo *>(opaque)->uart;
    const uint32_t config = uart.rd(0x25cu);
    uart.wr(0x25cu, enabled ? config & ~2u : config | 2u);
    return 0;
}

static int btFifoClock(void *, bool enabled)
{
    // Keep the receive clock voted until GPIO RX wake ownership is present.
    return enabled ? 0 : -EBUSY;
}

static void btFifoPump(void *opaque)
{
    auto &port = *static_cast<BtFifo *>(opaque);
    auto consume = [&port] {
        port.sent += unsigned(qbt_receive(port.controller,
            port.pending + port.sent, port.held - port.sent));
        return port.sent == port.held;
    };
    if (!consume())
        return;

    const auto &uart = port.uart;
    const uint32_t status = uart.rd(BtRxFifoStatus);
    const unsigned words = status & 0x1ffffffu;
    if (words > 64u)
        return;
    for (unsigned i = 0; i < words; ++i) {
        const uint32_t word = uart.rd(0x780u);
        memcpy(port.pending, &word, sizeof(word));
        unsigned count = 4u;
        const unsigned last = (status >> 28) & 3u;
        if (i + 1u == words && (status >> 31) && last)
            count = last;
        port.sent = 0;
        port.held = count;
        if (!consume())
            return;
    }
    if (uart.rd(BtSlaveIrq) & 1u) {
        uart.wr(BtSlaveClear, UINT32_MAX);
        uart.wr(BtSlaveCommand, BtStartCommand);
    }
}

static void btFifoWait(void *, uint64_t deadline)
{
    const uint64_t now = btFifoNow(nullptr);
    if (now >= deadline)
        return;
    if (deadline - now >= 1000000ull)
        IOSleep(1);
    else
        IODelay(unsigned((deadline - now) / 1000ull));
}

static size_t btFifoReceive(void *opaque, const uint8_t *packet, size_t size)
{
    auto &port = *static_cast<BtFifo *>(opaque);
#if defined(BH547_BT_NATIVE)
    if (!port.scan)
        return qbt_transport_receive(packet, static_cast<uint32_t>(size));
#endif
    if (port.scan && size >= 5u && packet[0] == 4u && packet[1] == 0x3eu &&
        packet[3] == 2u && size == size_t(packet[2]) + 3u) {
        unsigned reports = 0;
        size_t at = 5;
        for (; reports < packet[4] && at + 10u <= size; ++reports) {
            const size_t next = at + 10u + packet[at + 8u];
            if (next > size)
                break;
            at = next;
        }
        if (reports == packet[4] && at == size) {
            ++port.advertisementEvents;
            port.reports += reports;
        }
    }
    return size;
}

static bool btFirmwareName(const char *name)
{
    if (!strcmp(name, "gngbtfw20.mbn") || !strcmp(name, "gngbtnv20.bin"))
        return true;
    if (strlen(name) != 13u || strncmp(name, "gngbtnv20.b", 11u))
        return false;
    for (unsigned i = 11; i < 13; ++i) {
        const char ch = name[i];
        if (!((ch >= '0' && ch <= '9') || (ch >= 'a' && ch <= 'f')))
            return false;
    }
    return true;
}

static int btFifoFirmware(void *, const char *file, const uint8_t **data, size_t *bytes)
{
    if (!xuanyuan_wifi_vfs_read || strncmp(file, "qca/", 4u) || !btFirmwareName(file + 4))
        return -ENOENT;
    char path[96];
    snprintf(path, sizeof(path), "/private/var/ngpu/firmware/bluetooth/%s", file + 4);
    uint8_t *content = nullptr;
    uint32_t length = 0;
    const int status = xuanyuan_wifi_vfs_read(path, &content, &length);
    if (status || !content || !length)
        return status ? (status < 0 ? status : -status) : -ENOENT;
    *data = content;
    *bytes = length;
    return 0;
}

static void btFifoFirmwareFree(void *, const uint8_t *content, size_t length)
{
    IOFreeData(const_cast<uint8_t *>(content), length);
}

static void btFifoLog(void *, int level, const char *message)
{
    if (level <= 6)
        kprintf("XGPU XBT HCI %s\n", message);
}

static int btDiscoveryCommand(struct qbt *controller, uint16_t opcode,
    const uint8_t *data, unsigned count)
{
    uint8_t reply[32];
    size_t size = sizeof(reply);
    const int result = qbt_command(controller, opcode, data, count, 0, reply, &size);
    if (result)
        return result;
    return size && reply[0] == 0 ? 0 : -EIO;
}

static int btCheckDiscovery(BtFifo &port)
{
    static constexpr uint8_t eventMask[] = {0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0x3f};
    static constexpr uint8_t scanParameters[] = {0, 0x30, 0, 0x30, 0, 0, 0};
    static constexpr uint8_t scanOn[] = {1, 1};
    static constexpr uint8_t scanOff[] = {0, 0};
    int result = btDiscoveryCommand(port.controller, 0x0c01u, eventMask, sizeof(eventMask));
    if (!result)
        result = btDiscoveryCommand(port.controller, 0x200bu, scanParameters, sizeof(scanParameters));
    if (result)
        return result;

    port.scan = true;
    qbt_set_service(port.controller, true);
    result = btDiscoveryCommand(port.controller, 0x200cu, scanOn, sizeof(scanOn));
    if (result) {
        port.scan = false;
        return result;
    }
    const uint64_t end = btFifoNow(nullptr) + 6500000000ull;
    while (btFifoNow(nullptr) < end) {
        btFifoPump(&port);
        qbt_step(port.controller);
        btFifoWait(&port, end);
    }
    result = btDiscoveryCommand(port.controller, 0x200cu, scanOff, sizeof(scanOff));
    port.scan = false;
    kprintf("XGPU XBT LE_SCAN rc=%d events=%u reports=%u\n",
        result, port.advertisementEvents, port.reports);
    return result;
}

static int btCreateController(BtFifo &port)
{
    port.txWords = (port.uart.rd(0xe24u) >> 16) & 0x3fu;
    if (port.txWords < 2u || port.txWords > 64u)
        return -ENXIO;

    const struct qbt_platform ops = {
        &port, btFifoAllocate, btFifoFree, btFifoNow, btFifoWrite, btFifoDrained,
        btFifoSpeed, btFifoFlow, btFifoClock, btFifoPump, btFifoWait, btFifoReceive,
        btFifoFirmware, btFifoFirmwareFree, btFifoLog,
    };
    port.controller = qbt_create(&ops);
    return port.controller ? 0 : -ENOMEM;
}

static void btBoardAddress(uint8_t (&address)[6])
{
    // A fixed board seed gives the locally administered address a stable identity.
    uint64_t seed = 0x63d59c852be73815ull;
    auto *chosen = IORegistryEntry::fromPath("IODeviceTree:/chosen");
    auto *id = chosen ? OSDynamicCast(OSData, chosen->getProperty("unique-chip-id")) : nullptr;
    if (!id || id->getLength() < 8u || id->getLength() > 32u)
        id = chosen ? OSDynamicCast(OSData, chosen->getProperty("mac-address-wifi0")) : nullptr;
    if (id && id->getLength() >= 6u && id->getLength() <= 32u) {
        const auto *bytes = static_cast<const uint8_t *>(id->getBytesNoCopy());
        bool nonzero = false;
        for (unsigned i = 0; i < id->getLength(); ++i) {
            nonzero |= bytes[i] != 0;
            seed = (seed ^ bytes[i]) * 1099511628211ull;
        }
        if (nonzero) {
            memcpy(address, &seed, sizeof(address));
            address[0] = (address[0] & 0xfcu) | 2u;
        }
    }
    OSSafeReleaseNULL(chosen);
}

static int btInitializeController(BtFifo &port, const uint8_t (&address)[6])
{
    const int serial = btFifoSpeed(&port, 115200u);
    if (serial)
        return serial;
    const int result = qbt_boot(port.controller, BtOperatingSpeed, address);
    struct qbt_info info = {};
    qbt_get_info(port.controller, &info);
    struct qbt_stats stats = {};
    qbt_get_stats(port.controller, &stats);
    kprintf("XGPU XBT STACK rc=%d baud=%u product=%x soc=%x rom=%x patch=%x fw=%s tx=%llu rx=%llu\n",
        result, info.baud, info.product, info.soc, info.rom, info.patch, info.firmware,
        static_cast<unsigned long long>(stats.tx_bytes),
        static_cast<unsigned long long>(stats.rx_bytes));
    if (result) {
        const auto &uart = port.uart;
        kprintf("XGPU XBT FIFO state=%x tx=%x rx=%x m=%x s=%x\n",
            uart.rd(BtUartStatus), uart.rd(0x800u), uart.rd(BtRxFifoStatus),
            uart.rd(BtMasterIrq), uart.rd(BtSlaveIrq));
    }
    return result;
}

#if !defined(BH547_BT_NATIVE)
static int btRunStack(const WifiMmio &uart, const WifiMmio &gcc)
{
    BtFifo port{uart, gcc};
    int result = btCreateController(port);
    if (result)
        return result;

    uint8_t address[6] = {};
    btBoardAddress(address);
    result = btInitializeController(port, address);
    if (result == 0) {
        result = btCheckDiscovery(port);
        const int stop = qbt_shutdown(port.controller);
        kprintf("XGPU XBT SHUTDOWN rc=%d\n", stop);
    }
    qbt_destroy(port.controller);
    return result;
}
#endif

} // namespace
