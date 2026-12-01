    // The firmware reserves [0xfc800000, 0xff300000) for the splash scanout.
    // Both frame addresses were read by the dual-VIG route in the xds trials.
    static constexpr uint32_t FlipAddress[] = {0xfc800000u, 0xfda00000u};
    static constexpr uint32_t FlipWidth = 1440u, FlipHeight = 3200u;
    static constexpr uint32_t FlipStride = FlipWidth * sizeof(uint32_t);
    static constexpr uint32_t FlipBytes = FlipStride * FlipHeight;
    static constexpr unsigned FlipPipes[] = {0x5000u, 0x7000u};
    static constexpr unsigned FlipCtl = 0x16000u, FlipIntf = 0x36000u;
    static constexpr unsigned FlipFlush = FlipCtl + 0x18u;
    static constexpr unsigned FlipFrame = FlipIntf + 0xacu;
    static constexpr uint32_t FlipMask = (1u << 17) | 3u;
    static_assert(FlipAddress[0] + FlipBytes <= FlipAddress[1]);
    static_assert(FlipAddress[1] + FlipBytes <= 0xff300000u);

    IOMemoryMap *flipRegisters = nullptr;
    IOMemoryMap *flipSpare = nullptr;
    volatile uint32_t *flipMmio = nullptr;
    bool flipTried = false, flipActive = false, flipLost = false;
    unsigned flipFront = 0, flipCount = 0, flipStage = 0;
    uint32_t flipRoute[13] = {};
    uint64_t flipMapAddress = 0, flipMapLength = 0, nextMapAttempt = 0;
    unsigned flipMapAttempts = 0, flipMapResult = 0;
    struct FlipRequest {
        const OriginalLegacySwapRequest *swap;
        uint64_t bytes, began;
        uint32_t frame;
        unsigned slot;
        bool blank, triggered;
    } pendingFlip = {};

    const OriginalLegacySwapRequest *producerRequest = nullptr;
    uint64_t producerBegan = 0;
    uint32_t producerTarget = 0, producerGeneration = 0;
    bool producerCaptured = false, producerFenceEnabled = false;
    unsigned producerWaits = 0;
    unsigned flipPollMs = 3u, cadencePhase = 0;
    bool cadenceEnabled = false, pollProducerDirectly = false;
    struct FlipCadence {
        uint64_t began = 0, previous = 0;
        uint64_t maxGapUs = 0, maxLatchUs = 0, maxFenceUs = 0;
        unsigned frames = 0, gapsOver25 = 0, gapsOver34 = 0, gapsOver50 = 0;
        unsigned fencesOver8 = 0, fencePolls = 0;
    } cadence;

    void deferPresentation(unsigned delayMs)
    {
        __atomic_store_n(&deferredKickPending, true, __ATOMIC_RELEASE);
        deferredKickTimer->setTimeoutMS(delayMs);
    }

    // Returns false while a timer is armed, or after discarding a stale
    // submission. The previous completed frame remains on screen.
    bool waitForProducer(const OriginalLegacySwapRequest *request, bool consume = true)
    {
        if (!producerFenceEnabled)
            return true;

        uint32_t fence[3] = {};
        const int state = xuanyuan_a830_present_fences(fence);
        if (producerRequest != request) {
            producerRequest = request;
            producerBegan = mach_absolute_time();
            producerGeneration = fence[2];
            producerTarget = 0;
            producerCaptured = false;
        }
        if (state == 1 && fence[2] == producerGeneration) {
            if (!producerCaptured) {
                producerTarget = fence[0];
                producerCaptured = true;
            }
            if (int32_t(fence[1] - producerTarget) >= 0) {
                if (!consume)
                    return true;
                if (cadencePhase) {
                    uint64_t elapsed = 0;
                    absolutetime_to_nanoseconds(mach_absolute_time() - producerBegan, &elapsed);
                    const uint64_t usec = elapsed / 1000u;
                    if (usec > cadence.maxFenceUs)
                        cadence.maxFenceUs = usec;
                    cadence.fencesOver8 += usec > 8000u;
                }
                producerRequest = nullptr;
                return true;
            }
        }
        uint64_t ns = 0;
        absolutetime_to_nanoseconds(mach_absolute_time() - producerBegan, &ns);
        if (state < 0 || fence[2] != producerGeneration || ns >= 250000000u) {
            kprintf("XGPU XFENCE drop state=%d seq=%u/%u gen=%u/%u ms=%llu\n",
                state, producerTarget, fence[1], producerGeneration, fence[2],
                static_cast<unsigned long long>(ns / 1000000u));
            producerRequest = nullptr;
            transferred = true;
            native_legacy_transfer_observed(kIOReturnNotReady, request, 0);
            finishTransfer(request);
            return false;
        }
        if (++producerWaits <= 6u || producerWaits % 1200u == 0u)
            kprintf("XGPU XFENCE wait n=%u target=%u issued=%u done=%u\n",
                producerWaits, producerTarget, fence[0], fence[1]);
        deferPresentation(flipActive ? flipPollMs : 1u);
        return false;
    }

    bool pollPendingProducer()
    {
        if (!pollProducerDirectly || !producerRequest)
            return true;
        const OriginalLegacySwapRequest *current = pendingSwapRequest();
        if (current != producerRequest) {
            // The producer has moved on to a newer frame.  Discard the stale
            // tracking state and start polling the new request immediately
            // instead of letting drainValidatedSwaps enter waitForProducer
            // cold.  This avoids paying an extra full GPU-render-cycle penalty
            // on every frame boundary during home-screen and scroll animations.
            producerRequest = nullptr;
            if (!current || !isValidated(current))
                return true;
            // Begin tracking the new request and poll it right now.  If its
            // fence is not ready yet we defer via deferPresentation and the
            // timer loop continues at flipPollMs cadence.
            if (cadencePhase)
                ++cadence.fencePolls;
            return waitForProducer(current, false);
        }
        if (!isValidated(producerRequest)) {
            producerRequest = nullptr;
            return true;
        }
        if (cadencePhase)
            ++cadence.fencePolls;
        // Keep the same target and generation for the copy path to consume.
        return waitForProducer(producerRequest, false);
    }

    uint32_t readFlip(unsigned offset) const
    {
        return flipMmio[offset / sizeof(uint32_t)];
    }

    void writeFlip(unsigned offset, uint32_t value)
    {
        flipMmio[offset / sizeof(uint32_t)] = value;
        __asm__ volatile("dsb sy" ::: "memory");
    }

    bool flipRouteMatches() const
    {
        constexpr uint32_t half = (FlipHeight << 16) | (FlipWidth / 2u);
        if (readFlip(0x1000u) != 0xc0000000u || readFlip(FlipCtl + 0xf4u) != 2u ||
            readFlip(FlipCtl + 0xfcu) != 0x30000u || readFlip(FlipFlush) != 0u ||
            readFlip(FlipIntf) != 0u || readFlip(FlipIntf + 4u) != 0x00800000u ||
            readFlip(FlipFrame) == UINT32_MAX)
            return false;

        for (unsigned i = 0; i < 2u; ++i) {
            const unsigned pipe = FlipPipes[i];
            const unsigned x = i * FlipWidth / 2u;
            if (readFlip(pipe) != half || readFlip(pipe + 8u) != x ||
                readFlip(pipe + 0xcu) != half || readFlip(pipe + 0x10u) != x ||
                readFlip(pipe + 0x14u) != FlipAddress[0] ||
                readFlip(pipe + 0x24u) != FlipStride ||
                readFlip(pipe + 0x30u) != 0x000237ffu)
                return false;
        }
        return true;
    }

    void startPageFlip()
    {
        if (flipTried || mach_absolute_time() < nextMapAttempt)
            return;
        flipTried = true;
        unsigned fenceMode = 0;
        unsigned enabled = 0;
        PE_parse_boot_argn("xfence", &fenceMode, sizeof(fenceMode));
        PE_parse_boot_argn("xflip", &enabled, sizeof(enabled));
        const bool flipEnabled = enabled >= 1u && enabled <= 5u;
        producerFenceEnabled = xuanyuan_a830_present_fences && deferredKickTimer &&
            (fenceMode == 1u || (flipEnabled && enabled >= 2u));
        if (!flipEnabled)
            return;
        cadenceEnabled = enabled >= 3u;
        flipPollMs = enabled >= 4u ? 1u : 3u;
        pollProducerDirectly = enabled == 5u;
        flipStage = 1;
        // CPU copies with an IOWorkLoop timer can wait for the hardware latch.
        // Mapped physical pages belong to the board's firmware splash region.
        PE_Video mode = {};
        if (!deferredKickTimer || directOn || PE_current_console(&mode) ||
            mode.v_baseAddr != FlipAddress[0] || bootMapping->getPhysicalAddress() != FlipAddress[0] ||
            mode.v_rowBytes != FlipStride || mode.v_width != FlipWidth || mode.v_height != FlipHeight ||
            mode.v_depth != 32 || mode.v_rotate) {
            kprintf("XGPU XFLIP disabled mode\n");
            return;
        }
        flipStage = 2;

        auto *registers = IODeviceMemory::withRange(0x0ae00000u, 0x38000u);
        flipRegisters = registers ? registers->map(kIOMapAnywhere | kIOMapInhibitCache) : nullptr;
        OSSafeReleaseNULL(registers);
        flipMmio = flipRegisters ? reinterpret_cast<volatile uint32_t *>(flipRegisters->getVirtualAddress()) : nullptr;
        auto check = [](void *context) -> bool {
            auto *self = static_cast<NativeLegacyDisplay *>(context);
            self->flipStage = 3;
            const unsigned offsets[] = {0x1000u, FlipCtl + 0xf4u, FlipCtl + 0xfcu, FlipFlush,
                FlipIntf, FlipIntf + 4u, FlipPipes[0] + 0x14u, FlipPipes[1] + 0x14u,
                FlipPipes[0] + 0x24u, FlipPipes[1] + 0x24u, FlipPipes[0] + 0x30u,
                FlipPipes[1] + 0x30u, FlipFrame};
            for (unsigned i = 0; i < sizeof(offsets) / sizeof(offsets[0]); ++i)
                self->flipRoute[i] = self->readFlip(offsets[i]);
            if (!self->flipRouteMatches()) {
                kprintf("XGPU XFLIP disabled route ver=%x ctl=%x/%x intf=%x/%x addr=%x/%x stride=%x/%x\n",
                    self->readFlip(0x1000u), self->readFlip(FlipCtl + 0xf4u), self->readFlip(FlipCtl + 0xfcu),
                    self->readFlip(FlipIntf), self->readFlip(FlipIntf + 4u),
                    self->readFlip(FlipPipes[0] + 0x14u), self->readFlip(FlipPipes[1] + 0x14u),
                    self->readFlip(FlipPipes[0] + 0x24u), self->readFlip(FlipPipes[1] + 0x24u));
                return false;
            }
            return true;
        };
        if (!flipMmio || !xuanyuan_dpu_with_clock(check, this)) {
            kprintf("XGPU XFLIP disabled mapping or clock\n");
            OSSafeReleaseNULL(flipRegisters);
            flipMmio = nullptr;
            return;
        }
        flipStage = 4;

        ++flipMapAttempts;
        auto *spare = IODeviceMemory::withRange(FlipAddress[1], FlipBytes);
        flipMapResult = spare ? 1u : 0u;
        if (spare) {
            const IOOptionBits modes[] = {kIOMapWriteCombineCache, kIOMapInhibitCache};
            for (unsigned i = 0; i < sizeof(modes) / sizeof(modes[0]); ++i) {
                flipSpare = spare->map(kIOMapAnywhere | modes[i]);
                if (!flipSpare)
                    continue;
                flipMapResult |= 2u << i;
                flipMapAddress = flipSpare->getPhysicalAddress();
                flipMapLength = flipSpare->getLength();
                if (flipSpare->getVirtualAddress() && flipMapLength == FlipBytes && flipMapAddress == FlipAddress[1])
                    break;
                OSSafeReleaseNULL(flipSpare);
            }
            spare->release();
        }
        if (!flipSpare) {
            kprintf("XGPU XFLIP disabled buffer try=%u result=%u pa=%llx size=%llu\n", flipMapAttempts, flipMapResult,
                static_cast<unsigned long long>(flipMapAddress), static_cast<unsigned long long>(flipMapLength));
            OSSafeReleaseNULL(flipRegisters);
            flipMmio = nullptr;
            if (flipMapAttempts < 3u) {
                clock_interval_to_deadline(1000, kMillisecondScale, &nextMapAttempt);
                flipTried = false;
            }
            return;
        }
        flipActive = true;
        flipStage = 5;
        kprintf("XGPU XFLIP enabled stride=%u alt=%x\n", FlipStride, FlipAddress[1]);
    }

    bool latchPageFlipClocked(unsigned slot)
    {
        const uint32_t first = readFlip(FlipFrame);
        if (first == UINT32_MAX)
            return false;
        const uint32_t address = FlipAddress[slot];
        for (unsigned pipe : FlipPipes)
            writeFlip(pipe + 0x14u, address);
        writeFlip(FlipFlush, FlipMask);
        for (unsigned waited = 0; waited < 45u; ++waited) {
            const uint32_t frame = readFlip(FlipFrame);
            const uint32_t pending = readFlip(FlipFlush);
            if (frame != first && frame != UINT32_MAX && pending == 0u &&
                readFlip(FlipPipes[0] + 0x14u) == address && readFlip(FlipPipes[1] + 0x14u) == address) {
                flipFront = slot;
                IOMemoryMap *front = slot == 0u ? bootMapping : flipSpare;
                __atomic_store_n(&xyVisibleGop, static_cast<uintptr_t>(front->getVirtualAddress()), __ATOMIC_RELEASE);
                if (++flipCount <= 8u || flipCount % 600u == 0u)
                    kprintf("XGPU XFLIP latched n=%u slot=%u frame=%u/%u wait-ms=%u\n",
                        flipCount, slot, first, frame, waited);
                return true;
            }
            // The inherited command-mode route may need a one-shot trigger.
            if (waited == 23u && pending == FlipMask)
                writeFlip(FlipCtl + 0x1cu, 1u);
            IOSleep(1);
        }
        kprintf("XGPU XFLIP timeout slot=%u flush=%x frame=%u/%u\n",
            slot, readFlip(FlipFlush), first, readFlip(FlipFrame));
        return false;
    }

    bool latchPageFlip(unsigned slot)
    {
        struct Flip {
            NativeLegacyDisplay *display;
            unsigned slot;
        } context = {this, slot};
        return xuanyuan_dpu_with_clock([](void *opaque) -> bool {
            auto &flip = *static_cast<Flip *>(opaque);
            return flip.display->latchPageFlipClocked(flip.slot);
        }, &context);
    }

    void finishPresentation(const OriginalLegacySwapRequest *request, uint64_t bytes, bool blank, bool shown)
    {
        if (shown)
            xyNoteDisplayBlank(blank);
        native_legacy_transfer_observed(shown ? kIOReturnSuccess : kIOReturnIOError, request, shown ? bytes : 0);
        finishTransfer(request);
    }

    void abandonPageFlip()
    {
        // Restore a confirmed front buffer before allowing another write.
        flipLost = !latchPageFlip(0);
        flipActive = false;
        flipStage = 6;
        kprintf("XGPU XFLIP fallback restored=%u\n", !flipLost);
    }

    void queuePageFlip(const OriginalLegacySwapRequest *request, uint64_t bytes, bool blank)
    {
        if (!flipActive) {
            finishPresentation(request, bytes, blank, true);
            return;
        }
        pendingFlip = {request, bytes, mach_absolute_time(), 0u, 1u - flipFront, blank, false};
        const auto submit = [](void *opaque) -> bool {
            auto *self = static_cast<NativeLegacyDisplay *>(opaque);
            auto &flip = self->pendingFlip;
            flip.frame = self->readFlip(FlipFrame);
            if (flip.frame == UINT32_MAX || self->readFlip(FlipFlush))
                return false;
            for (unsigned pipe : FlipPipes)
                self->writeFlip(pipe + 0x14u, FlipAddress[flip.slot]);
            self->writeFlip(FlipFlush, FlipMask);
            return true;
        };
        if (xuanyuan_dpu_with_clock(submit, this)) {
            deferPresentation(flipPollMs);
            return;
        }
        pendingFlip = {};
        abandonPageFlip();
        finishPresentation(request, bytes, blank, false);
    }

    void pollPageFlip()
    {
        uint64_t elapsed = 0;
        absolutetime_to_nanoseconds(mach_absolute_time() - pendingFlip.began, &elapsed);
        struct Check {
            NativeLegacyDisplay *display;
            uint64_t elapsed;
            uint32_t frame;
        } check = {this, elapsed, 0};
        const bool latched = xuanyuan_dpu_with_clock([](void *opaque) -> bool {
            auto &check = *static_cast<Check *>(opaque);
            auto *self = check.display;
            auto &flip = self->pendingFlip;
            check.frame = self->readFlip(FlipFrame);
            const uint32_t flush = self->readFlip(FlipFlush);
            const uint32_t address = FlipAddress[flip.slot];
            if (!flush && check.frame != flip.frame && check.frame != UINT32_MAX &&
                self->readFlip(FlipPipes[0] + 0x14u) == address && self->readFlip(FlipPipes[1] + 0x14u) == address)
                return true;
            if (!flip.triggered && check.elapsed >= 24000000u && flush == FlipMask) {
                self->writeFlip(FlipCtl + 0x1cu, 1u);
                flip.triggered = true;
            }
            return false;
        }, &check);
        if (!latched && elapsed < 60000000u) {
            deferPresentation(flipPollMs);
            return;
        }
        const FlipRequest flip = pendingFlip;
        pendingFlip = {};
        if (latched) {
            flipFront = flip.slot;
            IOMemoryMap *front = flipFront == 0u ? bootMapping : flipSpare;
            __atomic_store_n(&xyVisibleGop, static_cast<uintptr_t>(front->getVirtualAddress()), __ATOMIC_RELEASE);
            if (cadencePhase) {
                const uint64_t now = mach_absolute_time();
                if (cadence.previous) {
                    uint64_t gap = 0;
                    absolutetime_to_nanoseconds(now - cadence.previous, &gap);
                    const uint64_t usec = gap / 1000u;
                    if (usec > cadence.maxGapUs)
                        cadence.maxGapUs = usec;
                    cadence.gapsOver25 += usec > 25000u;
                    cadence.gapsOver34 += usec > 34000u;
                    cadence.gapsOver50 += usec > 50000u;
                }
                cadence.previous = now;
                ++cadence.frames;
                if (elapsed / 1000u > cadence.maxLatchUs)
                    cadence.maxLatchUs = elapsed / 1000u;
            }
            if (++flipCount <= 8u || flipCount % 600u == 0u)
                kprintf("XGPU XFLIP latched n=%u slot=%u frame=%u/%u us=%llu\n",
                    flipCount, flipFront, flip.frame, check.frame, static_cast<unsigned long long>(elapsed / 1000u));
        } else {
            kprintf("XGPU XFLIP timeout slot=%u frame=%u/%u\n", flip.slot, flip.frame, check.frame);
            abandonPageFlip();
        }
        finishPresentation(flip.swap, flip.bytes, flip.blank, latched);
    }

    void stopPageFlip()
    {
        if (flipMmio && (pendingFlip.swap || flipFront != 0u || flipLost) && !latchPageFlip(0u))
            kprintf("XGPU XFLIP stop restore unconfirmed\n");
        pendingFlip = {};
        __atomic_store_n(&xyVisibleGop, uintptr_t{0}, __ATOMIC_RELEASE);
        flipMmio = nullptr;
        flipActive = false;
        cadencePhase = 0;
        producerRequest = nullptr;
        OSSafeReleaseNULL(flipSpare);
        OSSafeReleaseNULL(flipRegisters);
    }
