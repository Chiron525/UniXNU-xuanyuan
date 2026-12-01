// SPDX-License-Identifier: BSD-2-Clause-Patent
// Connect the Ganges controller to the system Bluetooth daemon over UART.SK.
namespace {

struct BtNativeWorker {
    unsigned powerRequest = 0;
};

static void btWakeNative(void *context)
{
    thread_wakeup(static_cast<event_t>(context));
}

static int btRequestNativePower(void *context, bool enable)
{
    auto &worker = *static_cast<BtNativeWorker *>(context);
    unsigned idle = 0;
    if (!__atomic_compare_exchange_n(&worker.powerRequest, &idle, enable ? 1u : 2u,
            false, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE))
        return EBUSY;
    btWakeNative(context);
    return 0;
}

static bool btPublishNative(const uint8_t (&address)[6])
{
    bool valid = false;
    for (uint8_t byte : address)
        valid |= byte != 0;
    if (!valid)
        return false;
    static unsigned registration = 0;
    unsigned empty = 0;
    if (!__atomic_compare_exchange_n(&registration, &empty, 1u, false,
            __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE))
        return empty == 2u;
    auto *chosen = IORegistryEntry::fromPath("IODeviceTree:/chosen");
    auto *node = IORegistryEntry::fromPath("IODeviceTree:/arm-io/bluetooth");
    auto *provider = IOService::getServiceRoot();
    auto *service = new IOService;
    auto *mac = OSData::withBytes(address, sizeof(address));
    bool published = false;
    if (chosen && node && provider && service && mac && service->init()) {
        auto *encoding = OSDynamicCast(OSData, node->getProperty("transport-encoding"));
        auto *speed = OSDynamicCast(OSData, node->getProperty("transport-speed"));
        service->setName("bluetooth");
        if (encoding && speed && service->setProperty("device_type", "bluetooth") &&
            service->setProperty("transport-encoding", encoding) &&
            service->setProperty("transport-speed", speed) &&
            service->setProperty("local-mac-address", mac) &&
            chosen->setProperty("mac-address-bluetooth0", mac) &&
            node->setProperty("local-mac-address", mac) &&
            service->attach(provider)) {
            service->registerService();
            published = true;
        }
    }
    OSSafeReleaseNULL(mac);
    OSSafeReleaseNULL(service);
    OSSafeReleaseNULL(node);
    OSSafeReleaseNULL(chosen);
    __atomic_store_n(&registration, published ? 2u : 0u, __ATOMIC_RELEASE);
    return published;
}

static void btReportNative(BtFifo &port, bool powered, int result)
{
    struct qbt_info info = {};
    qbt_get_info(port.controller, &info);
    qbt_transport_power_result(powered, result < 0 ? -result : result,
        info.firmware, info.baud);
    kprintf("XGPU XBT NATIVE power=%u rc=%d baud=%u\n", unsigned(powered), result, info.baud);
}

static int btStopNative(BtFifo &port, BtResetState &power)
{
    const int shutdown = qbt_shutdown(port.controller);
    const bool idle = btIdleEngine(port.uart);
    const bool restored = btRestoreReset(power);
    power = {};
    kprintf("XGPU XBT NATIVE_STOP shutdown=%d idle=%u restored=%u\n",
        shutdown, unsigned(idle), unsigned(restored));
    return idle && restored ? shutdown : -EIO;
}

static int btRunNative(const WifiMmio &uart, const WifiMmio &gcc,
    const WifiMmio &tlmm, BtResetState &power)
{
    BtFifo port{uart, gcc};
    int result = btCreateController(port);
    if (result)
        return result;
    uint8_t address[6] = {};
    btBoardAddress(address);
    BtNativeWorker worker;
    const qbt_transport_ops ops{&worker, btWakeNative, btRequestNativePower};
    result = qbt_transport_init(&ops);
    if (result) {
        qbt_destroy(port.controller);
        return -result;
    }

    result = btInitializeController(port, address);
    bool powered = result == 0;
    if (powered) {
        const int scan = btCheckDiscovery(port);
        qbt_set_service(port.controller, false);
        kprintf("XGPU XBT NATIVE initial-discovery=%d\n", scan);
    } else {
        btStopNative(port, power);
    }
    btReportNative(port, powered, result);
    bool published = powered && btPublishNative(address);
    kprintf("XGPU XBT NATIVE registry=%u\n", unsigned(published));

    bool serving = false;
    uint8_t tx[256];
    for (;;) {
        const unsigned request = __atomic_exchange_n(&worker.powerRequest, 0u, __ATOMIC_ACQ_REL);
        if (request != 0u) {
            const bool enable = request == 1u;
            result = 0;
            if (enable && !powered) {
                result = btPowerOn(tlmm, power) ? btInitializeController(port, address) : -EIO;
                powered = result == 0;
                if (!powered)
                    btStopNative(port, power);
            } else if (!enable && powered) {
                result = btStopNative(port, power);
                powered = serving = false;
            }
            btReportNative(port, powered, result);
            if (powered && !published)
                published = btPublishNative(address);
        }

        if (powered) {
            const bool active = qbt_transport_active();
            if (active != serving) {
                qbt_set_service(port.controller, active);
                serving = active;
                kprintf("XGPU XBT NATIVE channel=%u\n", unsigned(serving));
            }
            btFifoPump(&port);
            const size_t capacity = qbt_transmit_capacity(port.controller);
            const auto room = static_cast<uint32_t>(capacity < sizeof(tx) ? capacity : sizeof(tx));
            const uint32_t count = room ? qbt_transport_tx_take(tx, room) : 0;
            if (count && qbt_transmit(port.controller, tx, count))
                qbt_fail(port.controller, -EIO);
            qbt_step(port.controller);
            struct qbt_info status = {};
            qbt_get_info(port.controller, &status);
            if (status.state == 3) {
                btStopNative(port, power);
                powered = serving = false;
                btReportNative(port, false, status.error);
            }
        }

        uint64_t deadline = 0;
        clock_interval_to_deadline(powered ? 1u : 50u, kMillisecondScale, &deadline);
        if (assert_wait_deadline(static_cast<event_t>(&worker), THREAD_UNINT, deadline) == THREAD_WAITING)
            thread_block(THREAD_CONTINUE_NULL);
    }
}

} // namespace

#if defined(BH547_BT_RUNTIME)
extern "C" volatile int xuanyuan_bt_userland_stage, xuanyuan_bt_userland_error;

extern "C" bool xuanyuan_bt_publish_runtime_identity()
{
    kprintf("XGPU XBT RUNTIME stage=%d error=%d\n",
        xuanyuan_bt_userland_stage, xuanyuan_bt_userland_error);
    if (!btHasUartProperties())
        return false;
    uint8_t address[6] = {};
    btBoardAddress(address);
    return btPublishNative(address);
}
#endif
