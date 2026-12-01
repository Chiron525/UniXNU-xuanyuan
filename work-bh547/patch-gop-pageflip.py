#!/usr/bin/env python3
"""Wire the board's reserved GOP buffers into the CPU presentation path."""

from pathlib import Path
import sys


def replace(text, old, new, count=1):
    if text.count(old) != count:
        raise ValueError(f"Expected {count} occurrences of {old!r}, found {text.count(old)}")
    return text.replace(old, new)


def patch_display(text):
    global_anchor = "static volatile uintptr_t xyDisplayObject;\n"
    text = replace(text, global_anchor, global_anchor + r'''static uintptr_t xyVisibleGop;
extern "C" bool xuanyuan_dpu_with_clock(bool (*)(void *), void *);
extern "C" int xuanyuan_a830_present_fences(uint32_t *) __attribute__((weak_import));
''')
    member_anchor = "    static constexpr uint32_t kVig[2]="
    members = Path(__file__).with_name("gop-pageflip.inc").read_text()
    text = replace(text, member_anchor, members + "\n" + member_anchor)

    stop_anchor = "        if(fenceTimer){fenceTimer->cancelTimeout();if(IOWorkLoop *loop=getWorkLoop())loop->removeEventSource(fenceTimer);"
    text = replace(text, stop_anchor, "        stopPageFlip();\n" + stop_anchor)
    text = replace(text, "    void free() override {stopVsync();",
                   "    void free() override {stopPageFlip();stopVsync();")
    cancel = "        native_legacy_swap_timeouts=native_legacy_swap_timeouts+1;\n"
    text = replace(text, cancel, cancel + r'''        producerRequest = nullptr;
        if (pendingFlip.swap) {
            pendingFlip = {};
            abandonPageFlip();
        }
''')
    timer = "        display->drainValidatedSwaps();\n"
    text = replace(text, timer, r'''        if (display->pendingFlip.swap)
            display->pollPageFlip();
        else if (display->pollPendingProducer())
            display->drainValidatedSwaps();
''')

    begin = text.index("    void kickOnce() {")
    end = text.index("    // The GPU client reported its copy", begin)
    body = text[begin:end]
    anchor = "        // This bounded first-frame transfer"
    body = replace(body, anchor, r'''        startPageFlip();
        if (flipLost)
            return;
        IOMemoryMap *target = flipActive && flipFront == 0u ? flipSpare : bootMapping;
''' + anchor)
    body = replace(body,
                   "reinterpret_cast<volatile void *>(bootMapping->getVirtualAddress()),",
                   "reinterpret_cast<volatile void *>(target->getVirtualAddress()),", 5)
    body = replace(body,
                   "reinterpret_cast<const void *>(bootMapping->getVirtualAddress()),",
                   "reinterpret_cast<const void *>(target->getVirtualAddress()),", 2)
    for next_arg, count in [("blank.v_rowBytes", 1), ("video.v_rowBytes", 6)]:
        old = f"bootMapping->getLength(),{next_arg}"
        body = replace(body, old, f"target->getLength(),{next_arg}", count)
    body = replace(body,
                   "        if(!gpuBypass && native_legacy_gpu_offer(",
                   "        if (!waitForProducer(request)) return;\n"
                   "        if(!flipActive && !gpuBypass && native_legacy_gpu_offer(")
    body = replace(body, "if(early==1 && retireSwap(request,true))",
                   "if(early==1 && !producerFenceEnabled && retireSwap(request,true))")
    body = replace(body, "if(!diffOff && shadow && shadowBytes>=need)",
                   "if(!flipActive && !diffOff && shadow && shadowBytes>=need)")
    body = replace(body, "if(!diffOff && !shadow && need<=(64ull<<20))",
                   "if(!flipActive && !diffOff && !shadow && need<=(64ull<<20))")
    body = replace(body, "            xyNoteDisplayBlank(true);\n", "")
    for indent, blank, size in [(12, "true", "blankLength"), (12, "false", "length"), (8, "false", "length")]:
        margin = " " * indent
        old = f"\n{margin}native_legacy_transfer_observed(kIOReturnSuccess,request,{size});\n{margin}finishTransfer(request);"
        if blank == "false":
            old = f"\n{margin}xyNoteDisplayBlank(false);" + old
        body = replace(body, old, f"\n{margin}queuePageFlip(request, {size}, {blank});")
    text = text[:begin] + body + text[end:]

    public_anchor = "    // Called by the GPU client's completion (any thread)"
    text = replace(text, public_anchor, r'''    IOReturn samplePresentedFrame(uint32_t *output, unsigned scale)
    {
        struct Capture {
            NativeLegacyDisplay *display;
            uint32_t *pixels;
            unsigned scale;
        } capture = {this, output, scale};
        IOWorkLoop *loop = getWorkLoop();
        if (!loop)
            return kIOReturnNotReady;
        auto sample = [](OSObject *, void *context, void *, void *, void *) -> IOReturn {
            auto &args = *static_cast<Capture *>(context);
            auto *display = args.display;
            IOMemoryMap *front = display->flipFront == 0u ? display->bootMapping : display->flipSpare;
            if (!front || display->flipLost || front->getLength() < FlipBytes)
                return kIOReturnNotReady;
            const auto *pixels = reinterpret_cast<const volatile uint32_t *>(front->getVirtualAddress());
            const unsigned step = args.scale;
            uint32_t *out = args.pixels;
            for (unsigned y = 0; y < FlipHeight; y += step)
                for (unsigned x = 0; x < FlipWidth; x += step)
                    *out++ = pixels[y * FlipWidth + x];
            return kIOReturnSuccess;
        };
        return loop->runAction(sample, this, &capture);
    }

    void printPresentationState()
    {
        auto report = [](OSObject *owner, void *, void *, void *, void *) -> IOReturn {
            auto *d = static_cast<NativeLegacyDisplay *>(owner);
            const auto &r = d->flipRoute;
            kprintf("XGPU XFLIP state=%u active=%u lost=%u front=%u frames=%u fence=%u waits=%u timer=%u\n",
                d->flipStage, d->flipActive, d->flipLost, d->flipFront, d->flipCount,
                d->producerFenceEnabled, d->producerWaits, d->deferredKickTimer != nullptr);
            kprintf("XGPU XFLIP route ver=%x ctl=%x/%x flush=%x intf=%x/%x addr=%x/%x stride=%x/%x fmt=%x/%x frame=%u\n",
                r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7], r[8], r[9], r[10], r[11], r[12]);
            kprintf("XGPU XFLIP buffer tries=%u result=%u pa=%llx length=%llu\n",
                d->flipMapAttempts, d->flipMapResult, static_cast<unsigned long long>(d->flipMapAddress),
                static_cast<unsigned long long>(d->flipMapLength));
            return kIOReturnSuccess;
        };
        if (IOWorkLoop *loop = getWorkLoop())
            loop->runAction(report, this);
    }

    bool setCadencePhase(unsigned phase)
    {
        auto change = [](OSObject *owner, void *argument, void *, void *, void *) -> IOReturn {
            auto *display = static_cast<NativeLegacyDisplay *>(owner);
            if (!display->cadenceEnabled || !display->flipActive)
                return kIOReturnNotReady;
            const auto next = *static_cast<unsigned *>(argument);
            const uint64_t now = mach_absolute_time();
            const auto &stats = display->cadence;
            if (display->cadencePhase) {
                uint64_t elapsed = 0;
                absolutetime_to_nanoseconds(now - stats.began, &elapsed);
                static const char *const phaseNames[] = {nullptr, "home", "stress", "scroll"};
                kprintf("XGPU XCADENCE phase=%s poll-ms=%u window-us=%llu flips=%u gt25=%u gt34=%u gt50=%u max-gap-us=%llu latch-max-us=%llu fence-max-us=%llu fence-gt8=%u poll-only=%u\n",
                        phaseNames[display->cadencePhase], display->flipPollMs,
                        static_cast<unsigned long long>(elapsed / 1000u), stats.frames,
                        stats.gapsOver25, stats.gapsOver34, stats.gapsOver50,
                        static_cast<unsigned long long>(stats.maxGapUs), static_cast<unsigned long long>(stats.maxLatchUs),
                        static_cast<unsigned long long>(stats.maxFenceUs), stats.fencesOver8, stats.fencePolls);
            }
            display->cadence = {};
            display->cadence.began = now;
            display->cadencePhase = next;
            return kIOReturnSuccess;
        };
        IOWorkLoop *loop = getWorkLoop();
        return loop && phase <= 3u && loop->runAction(change, this, &phase) == kIOReturnSuccess;
    }

''' + public_anchor)

    return text + r'''
extern "C" uintptr_t native_legacy_visible_gop(void)
{
    return __atomic_load_n(&xyVisibleGop, __ATOMIC_ACQUIRE);
}

extern "C" bool native_legacy_sample_presented(uint32_t *pixels, unsigned scale)
{
    if (!xyDisplayObject || !pixels ||
        (scale != 1u && scale != 2u && scale != 4u && scale != 8u))
        return false;
    auto *display = reinterpret_cast<NativeLegacyDisplay *>(xyDisplayObject);
    return display->samplePresentedFrame(pixels, scale) == kIOReturnSuccess;
}

extern "C" void native_legacy_print_presentation_state()
{
    if (xyDisplayObject)
        reinterpret_cast<NativeLegacyDisplay *>(xyDisplayObject)->printPresentationState();
}

extern "C" bool native_legacy_cadence_phase(unsigned phase)
{
    auto *display = reinterpret_cast<NativeLegacyDisplay *>(xyDisplayObject);
    return display && display->setCadencePhase(phase);
}
'''


def patch_probe(text):
    anchor = 'extern "C" volatile uint64_t native_legacy_gop_virtual, native_legacy_gop_bytes;\n'
    text = replace(text, anchor, anchor + r'''extern "C" uintptr_t native_legacy_visible_gop(void);
extern "C" bool native_legacy_sample_presented(uint32_t *, unsigned);
extern "C" void native_legacy_print_presentation_state();

static uintptr_t xy_visible_gop()
{
    const uintptr_t visible = native_legacy_visible_gop();
    return visible ? visible : native_legacy_gop_virtual;
}
''')
    text = replace(text, "const uint64_t va = native_legacy_gop_virtual;",
                   "const uint64_t va = xy_visible_gop();", 4)
    text = replace(text, "(const volatile uint32_t *)(uintptr_t)native_legacy_gop_virtual;",
                   "(const volatile uint32_t *)xy_visible_gop();")
    state_anchor = "    if (enabled == 2u) {\n        xy_ui_stress(x, y);"
    text = replace(text, state_anchor, r'''    if (enabled == 2u) {
        unsigned flip = 0, fence = 0;
        const bool gotFlip = PE_parse_boot_argn("xflip", &flip, sizeof(flip));
        const bool gotFence = PE_parse_boot_argn("xfence", &fence, sizeof(fence));
        kprintf("XGPU XFLIP args flip=%u/%u fence=%u/%u\n", gotFlip, flip, gotFence, fence);
        native_legacy_print_presentation_state();
        xy_ui_stress(x, y);
        native_legacy_print_presentation_state();''')
    shot_source = ("    static uint32_t bounce[8u * 1024u];\n"
                   "    const volatile uint32_t *src = (const volatile uint32_t *)(uintptr_t)va;\n")
    text = replace(text, shot_source,
                   r'''    struct FrameCopy {
        uint32_t *pixels;
        size_t bytes;
        ~FrameCopy() { if (pixels) IOFreeData(pixels, bytes); }
    } frame = {static_cast<uint32_t *>(IOMallocData(hdr.bytes)), static_cast<size_t>(hdr.bytes)};
    if (!frame.pixels || !native_legacy_sample_presented(frame.pixels, scale))
        return -8;

    static uint32_t bounce[8u * 1024u];
''')
    original = r'''                uint32_t value;
                if (index >= pixelCount) {
                    value = 0u;
                } else if (scale == 1u) {
                    value = src[index];
                } else {
                    const uint64_t row = index / (uint64_t)hdr.width;
                    const uint64_t column = index % (uint64_t)hdr.width;
                    value = src[(row * (uint64_t)scale) * (uint64_t)width + column * (uint64_t)scale];
                }
                bounce[b * 1024u + k] = value;
'''
    return replace(text, original,
                   "                bounce[b * 1024u + k] = index < pixelCount ? frame.pixels[index] : 0u;\n")


def patch_backlight(text):
    text = replace(text, '#include <libkern/c++/OSDictionary.h>\n',
                   '#include <libkern/c++/OSDictionary.h>\n#include <libkern/c++/OSCollectionIterator.h>\n')
    # The brightness DSI command window must accept either latched splash buffer.
    text = replace(text, r'''    return dpu.read(flush) == 0 && dpu.read(vig0 + sourceAddress) == bootFb &&
        dpu.read(vig1 + sourceAddress) == bootFb;''',
                   r'''    const uint32_t front = dpu.read(vig0 + sourceAddress);
    return dpu.read(flush) == 0 && (front == bootFb || front == 0xfda00000u) &&
        dpu.read(vig1 + sourceAddress) == front;''')
    text = text.replace("scanoutAtBootFb", "scanoutAtSplashBuffer")

    # begin() must poll for DPU flush idle and DSI pattern idle instead of failing
    # immediately: a concurrent page-flip holds the CTL flush register non-zero for
    # up to one vsync interval (~16 ms at 60 Hz).  We wait up to ~50 ms (3 frames)
    # while still holding PanelLockGuard so no new flip can be queued.
    # The UINT32_MAX sentinel (unmapped register) still fails immediately.
    text = replace(text,
                   r'''    bool begin() {
        if (savedTe == UINT32_MAX || savedRefresh == UINT32_MAX || !scanoutAtSplashBuffer(dpu) ||
            host.read(pattern) != 0)
            return false;''',
                   r'''    bool begin() {
        if (savedTe == UINT32_MAX || savedRefresh == UINT32_MAX)
            return false;
        // Poll up to ~50 ms for the DPU CTL flush to drain and the DSI pattern
        // register to clear.  A concurrent page-flip holds flush non-zero for up
        // to one vsync; pattern != 0 means a DSI DMA is in progress.  Both must
        // settle before we pause auto-refresh and start a command window.
        const uint64_t pollDeadline = timeUs() + 50000u;
        while (true) {
            const uint32_t activePattern = host.read(pattern);
            if (activePattern == UINT32_MAX)
                return false;
            if (activePattern == 0u && scanoutAtSplashBuffer(dpu))
                break;
            if (timeUs() >= pollDeadline)
                return false;
            IOSleep(1);
        }''')

    # Raise the retry cap: 3 retries x 32 ms = 96 ms is too short when a flip
    # coincides with every attempt.  16 retries = ~512 ms covers many flip cycles.
    text = replace(text,
                   "            if (self->failures < 3u && self->timer)",
                   "            if (self->failures < 16u && self->timer)")

    text = replace(text, r'''        if (!hasChange)
            return kIOReturnSuccess;''', r'''        if (!hasChange) {
            static unsigned ignored = 0;
            const unsigned count = __atomic_add_fetch(&ignored, 1u, __ATOMIC_RELAXED);
            if (count <= 8u || (count % 32u) == 0u) {
                if (auto *keys = OSCollectionIterator::withCollection(dictionary)) {
                    for (unsigned i = 0; i < 4; ++i) {
                        auto *key = OSDynamicCast(OSSymbol, keys->getNextObject());
                        if (!key)
                            break;
                        auto *value = OSDynamicCast(OSNumber, dictionary->getObject(key));
                        kprintf("XGPU XBL SET ignored=%u key=%s numeric=%u value=0x%x\n",
                            count, key->getCStringNoCopy(), value != nullptr,
                            value ? value->unsigned32BitValue() : 0u);
                    }
                    keys->release();
                }
            }
            return kIOReturnSuccess;
        }''')

    return text + r'''
extern "C" bool xuanyuan_dpu_with_clock(bool (*action)(void *), void *context)
{
    if (!action)
        return false;
    PanelLockGuard guard;
    if (!guard.lock || !g_mmio.initOnce())
        return false;
    DesktopAhbVote vote(g_mmio);
    return vote.acquire() && action(context);
}
'''


if __name__ == "__main__":
    display, probe, backlight = map(Path, sys.argv[1:])
    patched_display = patch_display(display.read_text())
    patched_probe = patch_probe(probe.read_text())
    patched_backlight = patch_backlight(backlight.read_text())
    display.write_text(patched_display, newline="\n")
    probe.write_text(patched_probe, newline="\n")
    backlight.write_text(patched_backlight, newline="\n")
