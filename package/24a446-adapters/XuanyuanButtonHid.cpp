// SPDX-License-Identifier: BSD-2-Clause-Patent
// Physical power and volume keys for iPadOS (boot arg xpk=1).
//
// The board reaches the PON key only through SPMI, and nothing in this kernel turns that into an IOHID event, so a
// short press needs a HID event to wake the display. This file publishes one Consumer Control device and
// reports debounced power and volume states from the PON and PM8550 GPIO.
//
// Registration mirrors XuanyuanTouchHid.cpp, because IOHIDDevice lives in the prelinked IOHIDFamily kext and is not
// linkable from this kernel:
//   * the subclass is compiled against the audited 21H461 ABI in OriginalHidDeviceABI.h
//     (scripts/xuanyuan_hid_abi.py), and scripts/build-native-legacy-display.py checks the compiled vtable slot by
//     slot before binding the original IOHIDDevice/IOHIDEventDriver targets;
//   * this file's static initializer is kept out of the boot path (make_late) and invoked explicitly, inside a
//     preModLoad/postModLoad window, the first time the device is wanted;
//   * the IOHIDInterface -> IOHIDEventDriver binding is waited for before the first report is sent.
//
// Boot args:
//   xpk=1                 poll PON, log every raw change, publish the HID device and report presses
//   xvup=0                disable the PM8550 GPIO6 reader
//   xpk-poll-ms=N         poll period (default 20, clamped to 5..1000)
//   xtl=N emit one synthetic press N seconds after the lock screen is confirmed, so the wake path
//                         can be exercised without a human at the device; it prints what it did and how far the
//                         swap counter moved. Real PON presses keep working in the same boot.
#include "OriginalHidDeviceABI.h"

#include <IOKit/IOBufferMemoryDescriptor.h>
#include <IOKit/IOCatalogue.h>
#include <IOKit/IOLib.h>
#include <IOKit/IOWorkLoop.h>
#include <libkern/c++/OSArray.h>
#include <libkern/c++/OSBoolean.h>
#include <libkern/c++/OSDictionary.h>
#include <libkern/c++/OSIterator.h>
#include <libkern/c++/OSNumber.h>
#include <libkern/c++/OSString.h>
#include <libkern/c++/OSSymbol.h>
#include <libkern/c++/OSUnserialize.h>
#include <mach/kmod.h>
#include <pexpert/pexpert.h>

extern "C" kmod_info_t g_kernel_kmod_info;

extern "C" void xuanyuanButtonHidStaticInit() __asm__("__GLOBAL__sub_I_XuanyuanButtonHid.cpp");

extern "C" int xuanyuan_pmic_pon_read(unsigned *status);
extern "C" int xuanyuan_pmic_volume_up_read(unsigned *raw);
extern "C" void xuanyuan_powerkey_lock_seen(void);

extern volatile uint32_t native_legacy_swap_accepted_count;

namespace {

constexpr char product[] = "Xuanyuan Power Button";
constexpr char transport[] = "PMIC";

// Consumer Control with three one-bit usages: Power, Volume Increment, Volume Decrement. One byte per report, no
// report ID: bit 0 = Power, bit 1 = Volume Increment, bit 2 = Volume Decrement, five constant pad bits.
const uint8_t powerDescriptor[] = {
    0x05, 0x0C,        // Usage Page (Consumer)
    0x09, 0x01,        // Usage (Consumer Control)
    0xA1, 0x01,        // Collection (Application)
    0x15, 0x00,        //   Logical Minimum (0)
    0x25, 0x01,        //   Logical Maximum (1)
    0x75, 0x01,        //   Report Size (1)
    0x95, 0x03,        //   Report Count (3)
    0x09, 0x30,        //   Usage (Power)
    0x09, 0xE9,        //   Usage (Volume Increment)
    0x09, 0xEA,        //   Usage (Volume Decrement)
    0x81, 0x02,        //   Input (Data, Variable, Absolute)
    0x95, 0x05,        //   Report Count (5)
    0x81, 0x03,        //   Input (Constant, Variable, Absolute)
    0xC0,              // End Collection
};
constexpr uint8_t keyPower = 0x01, keyVolumeUp = 0x02, keyVolumeDown = 0x04;

// Same shape as the digitizer personality: a scoped IOHIDEventDriver binding for this product only.
constexpr char personalityXml[] =
    "<array><dict>"
    "<key>IOClass</key><string>IOHIDEventDriver</string>"
    "<key>IOProviderClass</key><string>IOHIDInterface</string>"
    "<key>CFBundleIdentifier</key><string>com.apple.iokit.IOHIDFamily</string>"
    "<key>HIDDefaultBehavior</key><string></string>"
    "<key>Transport</key><string>PMIC</string>"
    "<key>IOPropertyMatch</key><dict>"
    "<key>Product</key><string>Xuanyuan Power Button</string></dict>"
    "<key>DeviceUsagePairs</key><array><dict>"
    "<key>DeviceUsagePage</key><integer>12</integer>"
    "<key>DeviceUsage</key><integer>1</integer></dict></array>"
    "<key>PrimaryUsagePage</key><integer>12</integer>"
    "<key>PrimaryUsage</key><integer>1</integer>"
    "<key>Built-In</key><true/>"
    "</dict></array>";

const OSMetaClass *lookupClass(const char *name)
{
    const OSSymbol *symbol = OSSymbol::withCString(name);
    if (!symbol)
        return nullptr;
    const OSMetaClass *meta = OSMetaClass::getMetaClassWithName(symbol);
    symbol->release();
    return meta;
}

IOService *copyChildService(IORegistryEntry *parent, const char *className)
{
    auto *children = parent->getChildIterator(gIOServicePlane);
    if (!children)
        return nullptr;
    IOService *found = nullptr;
    while (auto *object = children->getNextObject()) {
        auto *child = OSDynamicCast(IOService, object);
        if (child && child->metaCast(className) && !child->isInactive()) {
            child->retain();
            found = child;
            break;
        }
    }
    children->release();
    return found;
}

unsigned bootArg(const char *name)
{
    unsigned value = 0;
    return PE_parse_boot_argn(name, &value, sizeof(value)) ? value : 0;
}

bool volumeUpEnabled()
{
    unsigned requested = 0;
    return !PE_parse_boot_argn("xvup", &requested, sizeof(requested)) || requested != 0;
}

unsigned pollPeriodMs()
{
    unsigned period = bootArg("xpk-poll-ms");
    if (!period)
        return 20;
    if (period < 5)
        return 5;
    if (period > 1000)
        return 1000;
    return period;
}

} // namespace

class XuanyuanButtonHid : public IOHIDDevice {
    OSDeclareDefaultStructors(XuanyuanButtonHid)

    IOWorkLoop *workLoop = nullptr;
    OSDictionary *matching = nullptr;
    IOService *eventDriver = nullptr;
    unsigned reports = 0;
    unsigned rejected = 0;

public:
    IOReturn emit(uint8_t mask)
    {
        if (!eventDriver || eventDriver->isInactive() || isInactive())
            return kIOReturnNotReady;
        uint8_t report[1] = {mask};
        auto *buffer = IOBufferMemoryDescriptor::withBytes(report, sizeof(report), kIODirectionNone);
        if (!buffer)
            return kIOReturnNoMemory;
        const IOReturn status = handleReport(buffer, kIOHIDReportTypeInput, 0);
        buffer->release();
        if (status == kIOReturnSuccess)
            ++reports;
        else
            ++rejected;
        return status;
    }

    unsigned reportCount() const { return reports; }
    unsigned rejectedCount() const { return rejected; }
    bool bound() const { return eventDriver && !eventDriver->isInactive(); }

    bool installMatching()
    {
        OSObject *object = OSUnserializeXML(personalityXml);
        auto *array = OSDynamicCast(OSArray, object);
        auto *entry = array ? OSDynamicCast(OSDictionary, array->getObject(0)) : nullptr;
        if (entry && gIOCatalogue && gIOCatalogue->addDrivers(array, false)) {
            entry->retain();
            matching = entry;
        }
        OSSafeReleaseNULL(object);
        return matching != nullptr;
    }

    bool removeMatching()
    {
        if (!matching)
            return true;
        const bool removed = gIOCatalogue && gIOCatalogue->removeDrivers(matching, false);
        OSSafeReleaseNULL(matching);
        return removed;
    }

    bool start(IOService *provider) override
    {
        workLoop = IOWorkLoop::workLoop();
        return workLoop && setProperty("HIDDefaultBehavior", true) && setProperty("Built-In", true) &&
            IOHIDDevice::start(provider);
    }

    void free() override
    {
        OSSafeReleaseNULL(eventDriver);
        OSSafeReleaseNULL(matching);
        OSSafeReleaseNULL(workLoop);
        IOHIDDevice::free();
    }

    IOWorkLoop *getWorkLoop() const override { return workLoop; }
    OSString *newTransportString() const override { return OSString::withCString(transport); }
    OSString *newProductString() const override { return OSString::withCString(product); }

    IOReturn newReportDescriptor(IOMemoryDescriptor **out) const override
    {
        if (!out)
            return kIOReturnBadArgument;
        *out = IOBufferMemoryDescriptor::withBytes(powerDescriptor, sizeof(powerDescriptor), kIODirectionNone);
        return *out ? kIOReturnSuccess : kIOReturnNoMemory;
    }

    bool waitForBinding()
    {
        bool seenInterface = false;
        for (unsigned attempt = 0; attempt < 60 && !isInactive(); ++attempt) {
            auto *interface = copyChildService(this, "IOHIDInterface");
            if (interface) {
                seenInterface = true;
                auto *driver = copyChildService(interface, "IOHIDEventDriver");
                interface->release();
                if (driver) {
                    eventDriver = driver;
                    break;
                }
            }
            IOSleep(50);
        }
        kprintf("XPOWERHID BIND interface=%u bound=%u driver-id=%llu\n", seenInterface, bound() ? 1u : 0u,
            eventDriver ? (unsigned long long)eventDriver->getRegistryEntryID() : 0ULL);
        return bound();
    }

    void close()
    {
        OSSafeReleaseNULL(eventDriver);
        const bool removed = removeMatching();
        const bool terminating = terminate(kIOServiceRequired);
        kprintf("XPOWERHID CLOSE reports=%u rejected=%u personality-removed=%u terminate=%u\n",
            reports, rejected, removed, terminating);
        release();
    }
};

OSDefineMetaClassAndStructors(XuanyuanButtonHid, IOHIDDevice)

static XuanyuanButtonHid *g_button;
static volatile unsigned g_lockSeen;

extern "C" bool xuanyuan_powerkey_probe_tap(void)
{
    if (!g_button || !g_button->bound())
        return false;
    const IOReturn down = g_button->emit(keyPower);
    IOSleep(85);
    const IOReturn up = g_button->emit(0);
    kprintf("XPN KEY down=%08x up=%08x\n", down, up);
    return down == kIOReturnSuccess && up == kIOReturnSuccess;
}


// The lock observer in XuanyuanGopProbe.cpp calls this once the lock screen is confirmed.
extern "C" void xuanyuan_powerkey_lock_seen(void)
{
    __atomic_store_n(&g_lockSeen, 1u, __ATOMIC_RELEASE);
}

// One poll loop owns the PON read. It logs every distinct raw status byte, debounces the pressed bit three samples
// deep, and mirrors state changes onto the HID device when it bound. A read error does not stop the loop.
static void xuanyuan_powerkey_worker(void *argument __unused, wait_result_t result __unused)
{
    thread_set_thread_name(current_thread(), "xuanyuan-powerkey");
    const unsigned period = pollPeriodMs();
    const bool readVolumeUp = volumeUpEnabled();
    uint8_t last = 0, candidate = 0;
    // A key that already reads as held before it has been seen released is not believed: the reference PMIC button
    // driver makes the same call, and it keeps a held-at-boot key from becoming a phantom press for the session.
    bool live = false;
    unsigned same = 0, reads = 0, errors = 0, changes = 0;
    int lastRaw = -1;
    for (;;) {
        IOSleep(period);
        unsigned raw = 0;
        if (xuanyuan_pmic_pon_read(&raw)) {
            if (!errors++)
                kprintf("XPOWERKEY READ-ERROR period-ms=%u\n", period);
            continue;
        }
        ++reads;
        if ((int)raw != lastRaw) {
            lastRaw = (int)raw;
            kprintf("XPOWERKEY raw=%02x pressed=%u reads=%u\n", raw, (raw & 0x80) ? 1u : 0u, reads);
        }
        // One status byte carries two keys: bit 7 KPDPWR (power) and bit 6 RESIN (volume down, the
        // qcom,pmk8350-resin node with linux,code = 0x72).  Volume up is the PM8550 pad read below.
        uint8_t mask = 0;
        if (raw & 0x80)
            mask |= keyPower;
        if (raw & 0x40)
            mask |= keyVolumeDown;
        unsigned padRaw = 1;
        int padResult = -2;
        if (readVolumeUp) {
            padResult = xuanyuan_pmic_volume_up_read(&padRaw);
            // Preserve the last reported state during a failed read.
            if (padResult == 0 ? !(padRaw & 1) : (last & keyVolumeUp))
                mask |= keyVolumeUp;
        }
        if (!live) {
            if (!mask) {
                live = true;
                last = 0;
                kprintf("XPOWERKEY LIVE released-once reads=%u volume-up-pad=%d\n", reads, padResult);
            }
            continue;
        }
        if (mask == last) {
            same = 0;
            continue;
        }
        if (mask != candidate) {
            candidate = mask;
            same = 0;
        }
        if (++same < 3)
            continue;
        same = 0;
        const uint8_t previous = last;
        last = mask;
        ++changes;
        const IOReturn status = g_button ? g_button->emit(mask) : kIOReturnNotAttached;
        kprintf("XPOWERKEY mask=%02x changes=%u reads=%u errors=%u status=%x reports=%u bound=%u\n",
            mask, changes, reads, errors, status,
            g_button ? g_button->reportCount() : 0u, g_button && g_button->bound() ? 1u : 0u);
        if ((mask ^ previous) & keyVolumeUp)
            kprintf("XVOLUME up=%u pad-rt=%02x reads=%u\n", (mask & keyVolumeUp) ? 1u : 0u, padRaw, reads);
        if ((mask ^ previous) & keyVolumeDown)
            kprintf("XVOLUME down=%u pon-raw=%02x reads=%u\n", (mask & keyVolumeDown) ? 1u : 0u, raw & 0xffu, reads);
    }
}

// Unattended wake test: after the lock screen is confirmed, wait the requested delay and send one short press.
// Nothing else in the boot touches the button, so the swap counter and the panel answer the question directly.
static void xuanyuan_powerkey_test_worker(void *argument __unused, wait_result_t result __unused)
{
    thread_set_thread_name(current_thread(), "xuanyuan-powerkey-test");
    const unsigned delay = bootArg("xtl");
    if (!delay || delay > 600) {
        kprintf("XPOWERTEST disabled\n");
        (void)thread_terminate(current_thread());
        return;
    }
    // Wait for the display client to be drawing rather than for the lock-screen signature: the signature depends on
    // the wallpaper and the clock, and the boot that needed this test did not match it.
    constexpr unsigned swapGate = 100;
    unsigned observed = 0;
    for (unsigned attempt = 0; attempt < 1800; ++attempt) {
        observed = native_legacy_swap_accepted_count;
        if (observed >= swapGate)
            break;
        IOSleep(100);
    }
    if (observed < swapGate) {
        kprintf("XPOWERTEST skipped=display-quiet swaps=%u\n", observed);
        (void)thread_terminate(current_thread());
        return;
    }
    kprintf("XPOWERTEST READY swaps=%u delay-s=%u\n", observed, delay);
    IOSleep(delay * 1000);
    const unsigned swapsBefore = native_legacy_swap_accepted_count;
    const IOReturn down = g_button ? g_button->emit(keyPower) : kIOReturnNotAttached;
    kprintf("XPOWERTEST PRESS status=%x swaps=%u bound=%u\n", down, swapsBefore,
        g_button && g_button->bound() ? 1u : 0u);
    IOSleep(3250);
    const IOReturn up = g_button ? g_button->emit(0) : kIOReturnNotAttached;
    kprintf("XPOWERTEST RELEASE status=%x reports=%u\n", up, g_button ? g_button->reportCount() : 0u);
    // Report what the display did within a few seconds of the press.
    for (unsigned second = 1; second <= 10; ++second) {
        IOSleep(500);
        kprintf("XPOWERTEST WATCH second=%u swaps=%u grew=%u\n", second,
            native_legacy_swap_accepted_count,
            native_legacy_swap_accepted_count != swapsBefore ? 1u : 0u);
    }
    kprintf("XPOWERTEST RESULT swaps-before=%u swaps-after=%u reports=%u rejected=%u\n", swapsBefore,
        native_legacy_swap_accepted_count, g_button ? g_button->reportCount() : 0u,
        g_button ? g_button->rejectedCount() : 0u);
    (void)thread_terminate(current_thread());
}

extern "C" void xuanyuan_powerkey_start(void)
{
    static bool attempted = false;
    unsigned enabled = 0;
    if (attempted)
        return;
    if (!PE_parse_boot_argn("xpk", &enabled, sizeof(enabled)) || enabled < 1)
        return;
    attempted = true;

    const bool family = lookupClass("IOHIDDevice") == &IOHIDDevice::gMetaClass;
    const bool events = lookupClass("IOHIDEventDriver") != nullptr;
    IOService *provider = IOService::getResourceService();
    kprintf("XPOWERHID PREP family=%u events=%u provider=%u poll-ms=%u test-after-lock=%u\n",
        family, events, provider != nullptr, pollPeriodMs(), bootArg("xtl"));

    // Never enter an OSMetaClass registration window for a subclass of a prelinked kext class before that kext
    // family exists: v319 did and the boot thread stalled inside OSMetaClass (log 20261115-214156-usb, family=0).
    const bool registrable = family && events && provider && !provider->isInactive();
    if (registrable && !lookupClass("XuanyuanButtonHid")) {
        void *load = OSMetaClass::preModLoad(g_kernel_kmod_info.name);
        if (!load) {
            kprintf("XPOWERHID PUBLISH meta=0 started=0 pre-load=0\n");
        } else {
            xuanyuanButtonHidStaticInit();
            const OSReturn status = OSMetaClass::postModLoad(load);
            if (status)
                kprintf("XPOWERHID PUBLISH meta=0 started=0 post-load=%x\n", status);
        }
    }
    const bool meta = registrable && lookupClass("XuanyuanButtonHid") == &XuanyuanButtonHid::gMetaClass;
    if (!meta) {
        kprintf("XPOWERHID PUBLISH meta=%u started=0 family=%u events=%u provider=%u registrable=%u\n", meta,
            family, events, provider != nullptr, registrable);
    } else {
        auto *device = new XuanyuanButtonHid;
        const bool initialized = device && device->init();
        const bool attached = initialized && device->installMatching() && device->attach(provider);
        const bool started = attached && device->start(provider);
        kprintf("XPOWERHID PUBLISH meta=1 initialized=%u attached=%u started=%u device-id=%llu\n",
            initialized, attached, started, started ? (unsigned long long)device->getRegistryEntryID() : 0ULL);
        if (started) {
            device->registerService();
            g_button = device;
            if (!device->waitForBinding())
                kprintf("XPOWERHID UNBOUND continuing log-only\n");
        } else if (device) {
            if (attached)
                device->detach(provider);
            device->removeMatching();
            device->release();
        }
    }

    // The poller runs whether or not the HID half came up: the PON read is the part that must be measured.
    thread_t worker = THREAD_NULL;
    if (kernel_thread_start(xuanyuan_powerkey_worker, nullptr, &worker) == KERN_SUCCESS) {
        kprintf("XPOWERKEY thread started period=%ums\n", pollPeriodMs());
        thread_deallocate(worker);
    } else {
        kprintf("XPOWERKEY thread start failed\n");
    }
    if (bootArg("xtl") && kernel_thread_start(xuanyuan_powerkey_test_worker, nullptr, &worker) ==
            KERN_SUCCESS)
        thread_deallocate(worker);
}
