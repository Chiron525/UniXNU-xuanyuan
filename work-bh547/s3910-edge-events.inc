// SPDX-License-Identifier: BSD-2-Clause-Patent
// Edge event semantics and retained 24A446 ABI from UniXNU ShengHidInput.
#include "TouchHidEdge.h"
#include <ptrauth.h>

namespace {

#if __has_feature(ptrauth_calls)
// IOHIDFamily 2238.120.5 in the pinned 24A446 kernelcache.
constexpr unsigned DriverDispatchSlot = 198u;
constexpr uint16_t VtableDiscriminator = 0xcda1;
constexpr uint16_t DriverSlotDiscriminators[] = {
    0x3771, 0x56b7, 0xbaa2, 0x3607, 0x2e4a, 0x3a87, 0x89a9, 0xfffc, 0xfc74, 0x5635, 0xbe60, 0x32e5,
    0x9209, 0x4a6a, 0xedc5, 0x5c68, 0x6a10, 0x7a2a, 0xaf75, 0x137e, 0x0655, 0x43aa, 0x12e9, 0x4578,
    0x4275, 0xff53, 0x1814, 0x122e, 0x13f6, 0x1d35, 0xacb1, 0x7eb0, 0x1262, 0x82eb, 0x164e, 0x37a5,
    0xb659, 0x6c51, 0xa20f, 0xb3b6, 0x6bcb, 0x5a20, 0x5062, 0x00d7, 0x7c85, 0x8a26, 0x3539, 0x688b,
    0x1e60, 0x1955, 0x0689, 0xc256, 0xa383, 0xf021, 0x1f0a, 0xb4bb, 0x8ffc, 0xb5b9, 0x8764, 0x5d96,
    0x80d9, 0x0c9c, 0x5d0a, 0xcbcc, 0x617d, 0x848a, 0x2312, 0x3540, 0xc257, 0x3025, 0x9fc2, 0x5038,
    0xc666, 0x6cc3, 0x550c, 0xa19a, 0xa51b, 0x4577, 0x573c, 0x1a4e, 0x6c3d, 0xb049, 0xc4b2, 0xc90d,
    0x7d59, 0x4897, 0x3c68, 0xb085, 0x4529, 0x639f, 0xccfb, 0x55eb, 0xe933, 0xaec3, 0x5ec5, 0x5219,
    0xc6b2, 0x8a43, 0x4a20, 0xd9f2, 0x981a, 0xa27f, 0xc4f9, 0x6b87, 0x60a1, 0x7e78, 0x36aa, 0x86ef,
    0x9be9, 0x7318, 0x93b7, 0x638e, 0x61a6, 0x9175, 0x136b, 0xdb58, 0x4a31, 0x0988, 0x5393, 0xabe0,
    0x0ad9, 0x6c99, 0xd52d, 0xe213, 0x308f, 0xd78d, 0x3a1d, 0xa390, 0x240b, 0x1b89, 0x8d3c, 0x2652,
    0x7f14, 0x0759, 0x63c4, 0x800f, 0x9cc2, 0x02ac, 0x785f, 0xcc6b, 0x82cd, 0x808e, 0x37ce, 0xa4c7,
    0xe8de, 0xa343, 0x4bc0, 0xf8a6, 0xac7f, 0x7974, 0xea1b, 0x4b35, 0x9eb4, 0x595a, 0x5b2b, 0x699e,
    0x2b52, 0xf40e, 0x0ddb, 0x0f88, 0x8700, 0x36c3, 0x058e, 0xf16e, 0x3a71, 0xda1e, 0x10b6, 0x8654,
    0x96c3, 0x4cb5, 0x19b8, 0x6518, 0x5717, 0xd2bf, 0x09fa, 0xad91, 0xd335, 0x4902, 0xae57, 0xaad9,
    0x5299, 0xe604, 0x8660, 0x0189, 0xc3de, 0x41f6, 0x5c1e, 0xb54e, 0xef25, 0x4bdd, 0xefa8, 0x9835,
    0xae71, 0x67cf, 0xa85e, 0x7b4f, 0x4abb, 0xc0d0, 0x1134, 0x7eca, 0xf128, 0xc748, 0xa49a, 0xde1d,
    0x90ba, 0xea29, 0xce88, 0xc62d, 0x0078, 0x0dce, 0x454b, 0xc58b, 0xe23b, 0x2684, 0xcca1, 0xfe11,
    0x69fc, 0xaaca, 0x6518, 0x7547,
};
constexpr unsigned DriverSlots = sizeof(DriverSlotDiscriminators) / sizeof(DriverSlotDiscriminators[0]);
static_assert(DriverSlots == 220u && DriverSlotDiscriminators[DriverDispatchSlot] == 0x1134);

using HIDDispatch = void (*)(IOService *, OSObject *, IOOptionBits);
HIDDispatch originalTouchDispatch;
uint32_t edgeContacts;
uint32_t edgeBegins;
uint32_t edgeEnds;
int edgeInstallStatus;

constexpr unsigned DigitizerEvent = 11u;
constexpr uint32_t DigitizerX = 0xb0000u;
constexpr uint32_t DigitizerY = 0xb0001u;
constexpr uint32_t DigitizerIndex = 0xb0005u;
constexpr uint32_t DigitizerMask = 0xb0007u;
constexpr uint32_t DigitizerTouch = 0xb0009u;
constexpr uint32_t TouchChanged = 2u;
constexpr uint32_t FromEdgeTip = 0x800u;

static void **checkedVtable(void *object)
{
    return static_cast<void **>(ptrauth_auth_data(*static_cast<void **>(object),
        ptrauth_key_process_independent_data, ptrauth_blend_discriminator(object, VtableDiscriminator)));
}

template <class Result, class... Arguments>
static Result touchEventCall(OSObject *event, unsigned slot, uint16_t discriminator, Arguments... args)
{
    void **entry = checkedVtable(event) + slot;
    const auto function = ptrauth_auth_and_resign(*entry, ptrauth_key_function_pointer,
        ptrauth_blend_discriminator(entry, discriminator), ptrauth_key_function_pointer, 0);
    return reinterpret_cast<Result (*)(OSObject *, Arguments...)>(function)(event, args...);
}

static bool isTouchEvent(OSObject *event)
{
    return event && event->metaCast("IOHIDEvent") &&
        touchEventCall<uint32_t>(event, 18u, 0x8758, IOOptionBits{0}) == DigitizerEvent;
}

static int32_t touchEventInt(OSObject *event, uint32_t field)
{
    return touchEventCall<int32_t>(event, 23u, 0x02c5, field, IOOptionBits{0});
}

static void markTouchEventEdge(OSObject *event, uint32_t mask)
{
    if ((mask & FromEdgeTip) == 0)
        touchEventCall<void>(event, 24u, 0x130e, DigitizerMask,
            static_cast<int32_t>(mask | FromEdgeTip), IOOptionBits{0});
}

static bool trackEdgeContact(OSObject *event)
{
    if (!isTouchEvent(event))
        return false;
    const auto index = static_cast<unsigned>(touchEventInt(event, DigitizerIndex));
    if (index >= TOUCH_EDGE_CONTACTS)
        return false;
    const auto mask = static_cast<uint32_t>(touchEventInt(event, DigitizerMask));
    const bool changed = (mask & TouchChanged) != 0;
    const bool down = touchEventInt(event, DigitizerTouch) != 0;
    const int32_t x = touchEventCall<int32_t>(event, 25u, 0xf637, DigitizerX, IOOptionBits{0});
    const int32_t y = touchEventCall<int32_t>(event, 25u, 0xf637, DigitizerY, IOOptionBits{0});
    const bool edge = touch_hid_edge(&edgeContacts, index, changed, down, x, y,
        TOUCH_EDGE_BORDER_PX * TOUCH_EDGE_COORD_MAX / (TOUCH_HID_X_MAX + 1),
        TOUCH_EDGE_BORDER_PX * TOUCH_EDGE_COORD_MAX / (TOUCH_HID_Y_MAX + 1));
    if (edge) {
        markTouchEventEdge(event, mask);
        if (changed) {
            __atomic_add_fetch(down ? &edgeBegins : &edgeEnds, 1u, __ATOMIC_RELAXED);
            kprintf("XHID EDGE %s id=%u mask=%x\n", down ? "down" : "up", index, mask | FromEdgeTip);
        }
    }
    return edge;
}

static void dispatchTouchWithEdges(IOService *service, OSObject *event, IOOptionBits options)
{
    if (isTouchEvent(event)) {
        // The retained IOHIDEvent stores the digitizer collection's children here.
        auto *children = *reinterpret_cast<OSObject *const *>(reinterpret_cast<const uint8_t *>(event) + 24);
        auto *array = OSDynamicCast(OSArray, children);
        if (!children) {
            trackEdgeContact(event);
        } else if (array && array->getCount() <= TOUCH_EDGE_CONTACTS + 1u) {
            bool edge = false;
            for (unsigned i = 0; i < array->getCount(); ++i)
                edge |= trackEdgeContact(array->getObject(i));
            if (edge)
                markTouchEventEdge(event, static_cast<uint32_t>(touchEventInt(event, DigitizerMask)));
        }
    }
    originalTouchDispatch(service, event, options);
}

static void installTouchEdges(IOService *driver)
{
    if (originalTouchDispatch || !driver || driver->isInactive())
        return;
    const auto *meta = driver->getMetaClass();
    const char *name = meta ? meta->getClassName() : nullptr;
    if (!name || strcmp(name, "IOHIDEventDriver")) {
        __atomic_store_n(&edgeInstallStatus, -1, __ATOMIC_RELAXED);
        kprintf("XHID EDGE install=0 class=%s\n", name ? name : "unknown");
        return;
    }

    void **source = checkedVtable(driver);
    if (source[-2] || source[-1]) {
        __atomic_store_n(&edgeInstallStatus, -2, __ATOMIC_RELAXED);
        return;
    }

    // The owned digitizer's driver and its table live for this boot.
    constexpr size_t bytes = (DriverSlots + 2u) * sizeof(void *);
    auto **storage = static_cast<void **>(IOMallocData(bytes));
    if (!storage) {
        __atomic_store_n(&edgeInstallStatus, -3, __ATOMIC_RELAXED);
        return;
    }
    storage[0] = storage[1] = nullptr;
    void **copy = storage + 2;
    HIDDispatch forward = nullptr;
    for (unsigned i = 0; i < DriverSlots; ++i) {
        void *entry = source[i];
        const auto oldContext = ptrauth_blend_discriminator(source + i, DriverSlotDiscriminators[i]);
        const auto context = ptrauth_blend_discriminator(copy + i, DriverSlotDiscriminators[i]);
        if (!entry || ptrauth_sign_unauthenticated(ptrauth_strip(entry, ptrauth_key_function_pointer),
                ptrauth_key_function_pointer, oldContext) != entry) {
            IOFreeData(storage, bytes);
            __atomic_store_n(&edgeInstallStatus, -100 - int(i), __ATOMIC_RELAXED);
            kprintf("XHID EDGE install=0 slot=%u\n", i);
            return;
        }
        if (i == DriverDispatchSlot) {
            forward = reinterpret_cast<HIDDispatch>(ptrauth_auth_and_resign(entry,
                ptrauth_key_function_pointer, oldContext, ptrauth_key_function_pointer, 0));
            copy[i] = ptrauth_auth_and_resign(reinterpret_cast<void *>(&dispatchTouchWithEdges),
                ptrauth_key_function_pointer, 0, ptrauth_key_function_pointer, context);
        } else {
            copy[i] = ptrauth_auth_and_resign(entry, ptrauth_key_function_pointer, oldContext,
                ptrauth_key_function_pointer, context);
        }
    }
    originalTouchDispatch = forward;
    auto *value = ptrauth_sign_unauthenticated(static_cast<void *>(copy),
        ptrauth_key_process_independent_data, ptrauth_blend_discriminator(driver, VtableDiscriminator));
    __atomic_store_n(reinterpret_cast<void **>(driver), value, __ATOMIC_RELEASE);
    __atomic_store_n(&edgeInstallStatus, 1, __ATOMIC_RELAXED);
    kprintf("XHID EDGE install=1 slots=%u\n", DriverSlots);
}

#else
static void installTouchEdges(IOService *)
{
    kprintf("XHID EDGE install=0 arm64e-required\n");
}
#endif

}

extern "C" void xuanyuan_touch_edge_status(void)
{
#if __has_feature(ptrauth_calls)
    kprintf("XGPU XUI EDGE state=%d down=%u up=%u\n",
        __atomic_load_n(&edgeInstallStatus, __ATOMIC_RELAXED),
        __atomic_load_n(&edgeBegins, __ATOMIC_RELAXED),
        __atomic_load_n(&edgeEnds, __ATOMIC_RELAXED));
#else
    kprintf("XGPU XUI EDGE state=-4 down=0 up=0\n");
#endif
}
