// Enabled by xy-ui on the unattended UI test image.
extern "C" bool xuanyuan_touch_hid_ready(void);
extern "C" bool xuanyuan_touch_hid_submit(const touch_v1_frame *);
extern "C" void xuanyuan_touch_edge_status(void);
extern "C" bool native_legacy_cadence_phase(unsigned) __attribute__((weak_import));

constexpr unsigned UiShotBase = 2048u;
constexpr unsigned UiShotStride = 283u;
constexpr unsigned UiStackBase = 4096u;
constexpr unsigned UiStackCapacity = 2u * 1024u * 1024u;
constexpr unsigned UiStackStride = 1u + UiStackCapacity / StackshotBlock;
constexpr unsigned UiLateShotBase = 5133u;
constexpr unsigned UiScrollShotBlock = UiStackBase + UiStackStride;
constexpr unsigned UiHalfShotBlock = 6548u;
constexpr unsigned UiBrightnessShotBase = 7679u + UiShotStride;
constexpr unsigned UiEighthShotStride = 1u + (180u * 400u * sizeof(uint32_t) + 4095u) / 4096u;
static_assert(UiShotBase + 7u * UiShotStride <= UiStackBase, "UI captures overlap stackshots");
static_assert(UiStackBase + 2u * UiStackStride < UiLateShotBase, "UI stackshots overlap the panic record");
static_assert(UiLateShotBase + 5u * UiShotStride <= UiHalfShotBlock, "Late UI captures overlap the half-resolution screenshot");
static_assert(UiScrollShotBlock + UiShotStride <= UiStackBase + 2u * UiStackStride,
    "The scrolling screenshot must fit in the second stackshot slot");
static_assert(UiBrightnessShotBase + 2u * UiEighthShotStride <= 8192u,
    "Brightness screenshots must fit after the post-swipe screenshot");

static void xy_ui_identity()
{
    auto *root = IORegistryEntry::fromPath("IODeviceTree:/");
    auto *chosen = IORegistryEntry::fromPath("IODeviceTree:/chosen");
    auto *buttons = IORegistryEntry::fromPath("IODeviceTree:/buttons");
    auto *model = root ? OSDynamicCast(OSData, root->getProperty("model")) : nullptr;
    auto *board = chosen ? OSDynamicCast(OSData, chosen->getProperty("board-id")) : nullptr;
    auto *type = buttons ? OSDynamicCast(OSData, buttons->getProperty("home-button-type")) : nullptr;
    uint32_t boardId = 0, homeType = 0;
    if (board && board->getLength() == sizeof(boardId))
        memcpy(&boardId, board->getBytesNoCopy(), sizeof(boardId));
    if (type && type->getLength() == sizeof(homeType))
        memcpy(&homeType, type->getBytesNoCopy(), sizeof(homeType));
    kprintf("XGPU XUI MODEL %.*s board-id=%u home-button-type=%u\n",
        model ? int(model->getLength()) : 0,
        model ? static_cast<const char *>(model->getBytesNoCopy()) : "",
        boardId, homeType);
    OSSafeReleaseNULL(buttons);
    OSSafeReleaseNULL(chosen);
    OSSafeReleaseNULL(root);
}

static const volatile uint32_t *xy_ui_scanout_pixels()
{
    const auto *pixels = (const volatile uint32_t *)(uintptr_t)native_legacy_gop_virtual;
    if (native_legacy_gop_width != 1440u || native_legacy_gop_height != 3200u)
        return nullptr;
    return pixels;
}

static bool xy_ui_settings_icon(unsigned &x, unsigned &y)
{
    const auto *pixels = xy_ui_scanout_pixels();
    if (!pixels)
        return false;
    unsigned left = 940u, right = 0, top = 520u, bottom = 0, count = 0;
    // The icon is below the lock screen's date and occupies a two-dimensional area.
    for (unsigned row = 248u; row <= 448u; row += 4u) {
        for (unsigned col = 776u; col <= 924u; col += 4u) {
            const uint32_t rgb = pixels[row * 1440u + col];
            const int r = (rgb >> 16) & 255;
            const int g = (rgb >> 8) & 255;
            const int b = rgb & 255;
            if (r < 182 || g < 182 || b < 182 || r - g > 12 || g - r > 12 ||
                r - b > 12 || b - r > 12)
                continue;
            if (col < left) left = col;
            if (col > right) right = col;
            if (row < top) top = row;
            if (row > bottom) bottom = row;
            ++count;
        }
    }
    if (count < 100u || right - left < 64u || bottom - top < 60u || bottom - top > 185u)
        return false;
    x = (left + right) / 2u;
    y = (top + bottom) / 2u;
    return true;
}

static bool xy_ui_settings_visible()
{
    const auto *pixels = xy_ui_scanout_pixels();
    if (!pixels)
        return false;
    const auto light = [](uint32_t rgb) {
        const unsigned r = rgb >> 16 & 255u, g = rgb >> 8 & 255u, b = rgb & 255u;
        return r >= 210u && r <= g && g <= b && b - r <= 28u;
    };
    unsigned lightRows = 0;
    for (unsigned y = 720u; y <= 2720u; y += 200u) {
        // The test fixture opens the two-pane Settings interface in light mode.
        const uint32_t sidebar = pixels[y * 1440u + 8u];
        const uint32_t pane = pixels[y * 1440u + 1400u];
        lightRows += light(sidebar) && light(pane);
    }
    return lightRows >= 9u;
}

static bool xy_ui_touch(const char *name, unsigned x, unsigned y0, unsigned y1,
                        unsigned initialHoldMs = 0, unsigned moveDelayMs = 20)
{
    if (!xuanyuan_touch_hid_ready()) return false;
    constexpr unsigned finger = 7;
    touch_v1_frame frame = {};
    frame.objects = frame.contacts = 1;
    frame.active_mask = 1u << finger;
    auto &contact = frame.contact[finger];
    contact.active = contact.classification = 1;
    contact.x = x;
    const unsigned moves = y0 == y1 ? 0u : 16u;
    const unsigned stepDelayMs = moves ? moveDelayMs : 65u;
    unsigned reports = 0;
    for (unsigned step = 0; step <= moves; ++step) {
        contact.y = moves ? (y0 * (moves - step) + y1 * step) / moves : y0;
        if (!xuanyuan_touch_hid_submit(&frame)) break;
        ++reports;
        IOSleep(step == 0u && initialHoldMs ? initialHoldMs : stepDelayMs);
    }
    const touch_v1_frame empty = {};
    const bool released = xuanyuan_touch_hid_submit(&empty);
    const bool ok = reports == moves + 1u && released;
    kprintf("XGPU XUI INPUT %s x=%u y=%u-%u reports=%u released=%u ok=%u\n",
        name, x, y0, y1, reports, released, ok);
    return ok;
}

static void xy_ui_capture_at(unsigned scale, unsigned block, const char *name)
{
    const int rc = xy_shot_write_at(scale, block);
    kprintf("XGPU XUI SHOT %s block=%u rc=%d\n", name, block, rc);
}

static void xy_ui_capture(unsigned index, const char *name)
{
    // Use the otherwise idle full-frame slot for quarter-size captures.
    const unsigned block = index < 7u ? UiShotBase + index * UiShotStride
                                      : UiLateShotBase + (index - 7u) * UiShotStride;
    xy_ui_capture_at(4u, block, name);
}

static void xy_ui_stackshot(unsigned index, const char *name, uint64_t run)
{
    const unsigned block = UiStackBase + index * UiStackStride;
    constexpr unsigned captureCapacity = 2u * StackshotCapacity;
    auto *buffer = static_cast<uint8_t *>(IOMallocData(captureCapacity));
    if (!buffer) {
        kprintf("XGPU XUI STACK %s alloc failed\n", name);
        return;
    }
    constexpr int pid = -1;
    auto &header = xy_stackshot_header;
    bzero(&header, sizeof(header));
    memcpy(header.magic, "XSTACK01", sizeof(header.magic));
    header.run = run;
    header.tick = mach_absolute_time();
    header.pid = static_cast<uint32_t>(pid);
    header.phase = index;
    strlcpy(header.name, name, sizeof(header.name));
    unsigned bytes = 0;
    const auto status = stack_snapshot_from_kernel(pid, buffer, captureCapacity, StackshotFlags,
        0, 0, &bytes);
    int persist = -5;
    if (status == KERN_SUCCESS && bytes >= 16u && bytes <= UiStackCapacity) {
        header.bytes = bytes;
        persist = xy_stackshot_persist(header, buffer, block);
    }
    kprintf("XGPU XUI STACK %s block=%u status=%d bytes=%u persist=%d\n",
        name, block, status, bytes, persist);
    IOFreeData(buffer, captureCapacity);
}

extern "C" unsigned xuanyuan_ui_backboard_abort_pid;

static void xy_ui_metal_failure()
{
    const unsigned pid = __atomic_load_n(&xuanyuan_ui_backboard_abort_pid, __ATOMIC_ACQUIRE);
    if (!pid || !xuanyuan_wifi_vfs_read)
        return;
    char path[116];
    snprintf(path, sizeof(path), "/private/var/tmp/NativeAdrenoMetal.trace/pipelines-%u.log", pid);
    uint8_t *data = nullptr;
    uint32_t size = 0;
    const int result = xuanyuan_wifi_vfs_read(path, &data, &size);
    kprintf("XGPU XUI JOURNAL pid=%u rc=%d size=%u\n", pid, result, size);
    if (result || !data)
        return;
    const auto *begin = reinterpret_cast<const char *>(data);
    const char *end = begin + size;
    for (unsigned lines = 0; end > begin && lines < 7u;) {
        if (end[-1] == '\n')
            --end;
        const char *line = end;
        while (line > begin && line[-1] != '\n')
            --line;
        if (line != end && (line[0] == 'R' || line[0] == 'C')) {
            for (const char *part = line; part < end;) {
                const int chars = static_cast<int>(end - part > 150 ? 150 : end - part);
                kprintf("XGPU XUI PIPE pid=%u row=%u part=%u %.*s\n",
                    pid, lines, static_cast<unsigned>(part - line), chars, part);
                part += chars;
            }
            ++lines;
        }
        end = line;
    }
    IOFreeData(data, size);
}

static constexpr unsigned UiContentSampleRows = 63u;

static void xy_ui_sample_settings_content(uint64_t (&rows)[UiContentSampleRows])
{
    const auto *pixels = xy_ui_scanout_pixels();
    if (!pixels)
        return;
    // Sample the right pane below the clock and clear of the sidebar.
    for (unsigned row = 0; row < UiContentSampleRows; ++row) {
        const unsigned y = 440u + row * 40u;
        uint64_t hash = 14695981039346656037ull;
        for (unsigned x = 640u; x <= 1320u; x += 12u) {
            hash ^= pixels[y * 1440u + x] & 0xf8f8f8u;
            hash *= 1099511628211ull;
        }
        rows[row] = hash;
    }
}

static unsigned xy_ui_changed_rows(const uint64_t (&before)[UiContentSampleRows],
    const uint64_t (&after)[UiContentSampleRows])
{
    unsigned changed = 0;
    for (unsigned row = 0; row < UiContentSampleRows; ++row)
        changed += before[row] != after[row];
    return changed;
}

extern "C" bool xuanyuan_xbl_hw_test(int, uint16_t *, uint32_t *, uint32_t *, uint32_t *);

static void xy_ui_brightness_state(const char *phase)
{
    uint16_t level = 0;
    uint32_t step = 0, detail0 = 0, detail1 = 0;
    const bool read = xuanyuan_xbl_hw_test(-1, &level, &step, &detail0, &detail1);
    kprintf("XGPU XUI BRIGHTNESS %s req=%u applied=%u err=%u read=%u dbv=%u step=%u d0=%x d1=%x\n",
        phase, xuanyuan_bl_diag[3], xuanyuan_bl_diag[2], xuanyuan_bl_diag[5],
        unsigned(read), level, step, detail0, detail1);
}

static bool xy_ui_select_settings_item(const char *name, unsigned x, unsigned y)
{
    uint64_t before[UiContentSampleRows] = {};
    uint64_t after[UiContentSampleRows] = {};
    xy_ui_sample_settings_content(before);
    // A short sequence of near-stationary reports resembles a physical tap.
    // Keep the movement below the threshold for a scrolling gesture.
    const bool input = xy_ui_touch(name, x, y, y + 2u, 90, 12);
    IOSleep(2400);
    xy_ui_sample_settings_content(after);
    const unsigned changed = xy_ui_changed_rows(before, after);
    kprintf("XGPU XUI MENU %s input=%u changed-rows=%u total=%u\n",
        name, unsigned(input), changed, UiContentSampleRows);
    return input && changed >= 5u;
}

static unsigned xy_ui_wifi_row()
{
    const auto *pixels = xy_ui_scanout_pixels();
    if (!pixels)
        return 0;

    // The Search and Siri banner may shift the sidebar by 156 pixels. Find
    // the Airplane Mode switch, with the Wi-Fi row directly below it.
    const auto grayTrack = [](uint32_t rgb) {
        const unsigned r = rgb >> 16 & 255u;
        const unsigned b = rgb & 255u;
        return r >= 110u && r <= 180u && b >= r && b - r <= 30u;
    };
    unsigned first = 0, last = 0;
    for (unsigned y = 550u; y <= 830u; y += 2u) {
        const auto *row = pixels + y * 1440u;
        const bool whiteKnob = (row[404u] & 0xf0f0f0u) == 0xf0f0f0u;
        if (!whiteKnob || !grayTrack(row[456u]) || !grayTrack(row[472u]))
            continue;
        if (!first)
            first = y;
        last = y;
    }
    if (!first || last - first < 30u || last - first > 65u)
        return 0;
    return (first + last) / 2u + 116u;
}

static void xy_ui_verify_bluetooth()
{
    auto *radio = IORegistryEntry::fromPath("IODeviceTree:/arm-io/bluetooth");
    const bool ready = radio && radio->getProperty("local-mac-address");
    OSSafeReleaseNULL(radio);
    const unsigned wifiY = ready ? xy_ui_wifi_row() : 0u;
    if (!wifiY || !xy_ui_select_settings_item("verify-bluetooth-page", 176u, wifiY + 104u))
        return;

    // The device list and its toggle appear below the blue Bluetooth header.
    const auto *pixels = xy_ui_scanout_pixels();
    if (pixels) {
        unsigned blue = 0;
        for (unsigned y = 276u; y < 372u; y += 8u) {
            for (unsigned x = 640u; x < 736u; x += 8u) {
                const uint32_t rgb = pixels[y * 1440u + x];
                blue += (rgb & 255u) >= 200u && ((rgb >> 16) & 255u) < 90u;
            }
        }
        if (blue >= 36u) {
            for (unsigned y = 560u; y < 950u; y += 2u) {
                const auto *row = pixels + y * 1440u;
                const unsigned r = (row[1332u] >> 16) & 255u;
                const unsigned b = row[1332u] & 255u;
                if ((row[1274u] & 0xf0f0f0u) == 0xf0f0f0u && r >= 110u &&
                    r <= 180u && b >= r && b - r <= 30u) {
                    xy_ui_touch("verify-bluetooth-on", 1300u, y + 12u, y + 12u);
                    break;
                }
            }
        }
    }
    IOSleep(7000);
    xy_ui_capture_at(4u, UiStackBase, "verify-bluetooth-settings");
}

static void xy_ui_verify_control_brightness(bool captureControl)
{
    xy_ui_touch("verify-home", 720, 3198, 1980);
    IOSleep(1600);
    xy_ui_touch("verify-control", 1380, 2, 1250);
    IOSleep(1600);
    if (xy_ui_settings_visible()) {
        xy_ui_touch("verify-control-retry", 1380, 2, 1490, 45, 28);
        IOSleep(1750);
    }
    if (captureControl)
        xy_ui_capture(10, "verify-control");
    if (xy_ui_touch("verify-brightness-favorites", 1392, 696, 696)) {
        IOSleep(1000);
        xy_ui_brightness_state("before");
        xy_ui_touch("verify-brightness-up", 1120, 768, 532, 160, 35);
        IOSleep(1200);
        xy_ui_brightness_state("high");
        xy_ui_capture_at(8u, UiBrightnessShotBase, "verify-brightness-high");
        xy_ui_touch("verify-brightness-down", 1120, 532, 756, 160, 35);
        IOSleep(1200);
        xy_ui_brightness_state("low");
        xy_ui_capture_at(8u, UiBrightnessShotBase + UiEighthShotStride, "verify-brightness-low");
    }
    xy_ui_touch("verify-dismiss-control", 720, 3198, 1980);
}

static void xy_ui_capture_settled(unsigned settingsX, unsigned settingsY)
{
    for (unsigned attempt = 0; attempt < 2u && !xy_ui_settings_visible(); ++attempt) {
        if (attempt != 0) {
            xy_ui_touch("verify-return-home", 720, 3198, 1980);
            IOSleep(1200);
        }
        if (!xy_ui_touch("verify-settings", settingsX, settingsY, settingsY))
            break;
        IOSleep(3500);
    }
    if (!xy_ui_settings_visible()) {
        kprintf("XGPU XUI settled Settings view unavailable\n");
        return;
    }
    xy_ui_touch("verify-settings-top", 960, 960, 2790);
    IOSleep(1400);
    xy_ui_capture(8, "verify-settings");
    uint64_t before[UiContentSampleRows] = {};
    uint64_t scrolled[UiContentSampleRows] = {};
    uint64_t returned[UiContentSampleRows] = {};
    const uint64_t scrollRun = mach_absolute_time();
    xy_ui_sample_settings_content(before);
    const bool up = xy_ui_touch("verify-settings-scroll-up", 960, 2780, 900);
    IOSleep(1450);
    xy_ui_sample_settings_content(scrolled);
    xy_ui_capture_at(4u, UiScrollShotBlock, "verify-settings-scrolled");
    const bool down = xy_ui_touch("verify-settings-scroll-down", 960, 900, 2880);
    IOSleep(2450);
    xy_ui_sample_settings_content(returned);
    const unsigned upRows = xy_ui_changed_rows(before, scrolled);
    const unsigned downRows = xy_ui_changed_rows(scrolled, returned);
    kprintf("XGPU XUI SCROLL input=%u/%u changed-rows=%u/%u total=%u\n",
        unsigned(up), unsigned(down), upRows, downRows, UiContentSampleRows);
    if (!up || !down || upRows < 5u || downRows < 5u)
        xy_ui_stackshot(0, "settings-scroll", scrollRun);
    const bool about = xy_ui_select_settings_item("verify-about", 756, 784);
    xy_ui_capture(9, "verify-about");
    if (about)
        xy_ui_select_settings_item("verify-about-back", 616, 108);
    for (unsigned attempt = 0; attempt < 3u; ++attempt) {
        const unsigned wifiY = xy_ui_wifi_row();
        kprintf("XGPU XUI WIFI_ROW attempt=%u y=%u\n", attempt, wifiY);
        if (wifiY && xy_ui_select_settings_item("verify-wifi-page", 176, wifiY))
            break;
        IOSleep(350);
    }
    IOSleep(12000);
    // Keep the Wi-Fi pane in the half-resolution readback slot.
    xy_ui_capture_at(2u, UiHalfShotBlock, "verify-wifi-settings");
    if (up && down && upRows >= 5u && downRows >= 5u)
        xy_ui_verify_bluetooth();
    xy_ui_verify_control_brightness(true);
    IOSleep(950);
    xy_ui_touch("verify-notifications", 540, 2, 1470);
    IOSleep(1600);
    xy_ui_capture(11, "verify-notifications");
    xy_ui_touch("verify-dismiss-notifications", 720, 3198, 1980);
}

static void xy_ui_stress(unsigned settingsX, unsigned settingsY)
{
    if (!xy_ui_touch("warm-settings", settingsX, settingsY, settingsY))
        return;
    IOSleep(9000);
    xy_ui_capture(1, "warm-settings");
    const bool measureCadence = native_legacy_cadence_phase && native_legacy_cadence_phase(1u);
    xy_ui_touch("warm-home", 720, 3198, 1980);
    IOSleep(measureCadence ? 8000 : 700);
    if (measureCadence)
        native_legacy_cadence_phase(0u);
    xy_ui_capture(2, "warm-home");
    if (measureCadence) {
        if (xy_ui_touch("cadence-open-settings", settingsX, settingsY, settingsY)) {
            IOSleep(1000);
            if (xy_ui_settings_visible() && native_legacy_cadence_phase(3u)) {
                unsigned swipes = 0;
                for (; swipes < 12u; ++swipes) {
                    const bool up = (swipes % 2u) == 0;
                    if (!xy_ui_touch("cadence-scroll", 960, up ? 2500u : 900u, up ? 900u : 2500u, 0u, 12u))
                        break;
                    IOSleep(30);
                }
                native_legacy_cadence_phase(0u);
                kprintf("XGPU XCADENCE scroll-swipes=%u\n", swipes);
            }
            xy_ui_touch("cadence-scroll-home", 720, 3198, 1980);
            IOSleep(700);
        }
        native_legacy_cadence_phase(2u);
    }

    unsigned cycle = 0;
    for (; cycle < 18u; ++cycle) {
        kprintf("XGPU XUI BURST cycle=%u tick=%llu\n", cycle,
            static_cast<unsigned long long>(mach_absolute_time()));
        const bool settings = xy_ui_touch("fast-settings", settingsX, settingsY, settingsY);
        IOSleep(480);
        if (!measureCadence && cycle == 0u)
            xy_ui_capture(3, "fast-settings");
        const bool home = xy_ui_touch("fast-home", 720, 3198, 1980);
        IOSleep(400);
        const bool controlCenter = xy_ui_touch("control-center", 1380, 2, 1250);
        IOSleep(420);
        if (!measureCadence && cycle == 0u)
            xy_ui_capture(4, "control-center");
        const bool dismissControl = xy_ui_touch("dismiss-control", 720, 3198, 1980);
        IOSleep(330);
        const bool notifications = xy_ui_touch("notifications", 540, 2, 1470);
        IOSleep(350);
        if (!measureCadence && cycle == 0u)
            xy_ui_capture(6, "notifications");
        const bool dismissNotifications = xy_ui_touch("dismiss-notifications", 720, 3198, 1980);
        IOSleep(450);
        if (!settings || !home || !controlCenter || !dismissControl || !notifications || !dismissNotifications) {
            kprintf("XGPU XUI BURST input failed cycle=%u\n", cycle);
            break;
        }
        if (!measureCadence && cycle == 5u)
            xy_ui_capture(7, "home-during-stress");
    }
    if (measureCadence)
        native_legacy_cadence_phase(0u);
    IOSleep(1500);
    xy_ui_capture(5, "stress-home");
    xy_ui_metal_failure();
    xuanyuan_touch_edge_status();
    kprintf("XGPU XUI BURST done cycles=%u tick=%llu\n", cycle,
        static_cast<unsigned long long>(mach_absolute_time()));
    if (cycle == 18u && !__atomic_load_n(&xuanyuan_ui_backboard_abort_pid, __ATOMIC_ACQUIRE))
        xy_ui_capture_settled(settingsX, settingsY);
}

static bool xy_ui_stress_finished;

static void xy_ui_replay_tick(unsigned tick)
{
    unsigned enabled = 0, fullShot = 0;
    if (!PE_parse_boot_argn("xy-ui", &enabled, sizeof(enabled)) || (enabled != 1u && enabled != 2u) ||
        xy_stackshot_mode() || PE_parse_boot_argn("xy-shot", &fullShot, sizeof(fullShot)))
        return;

    static bool ran;
    if (ran || tick < 7u || tick > 13u) return;
    unsigned x = 0, y = 0;
    if (!xy_ui_settings_icon(x, y)) {
        if (enabled == 2u && xy_ui_touch("verify-unlock", 720, 3198, 1610))
            IOSleep(2000);
        if (!xy_ui_settings_icon(x, y)) {
            kprintf("XGPU XUI Settings icon not visible tick=%u\n", tick);
            return;
        }
    }
    ran = true;
    const uint64_t run = mach_absolute_time();
    xy_ui_identity();
    kprintf("XGPU XUI Settings icon verified x=%u y=%u\n", x, y);
    xuanyuan_touch_edge_status();
    xy_ui_capture(0, "home-before");
    if (enabled == 2u) {
        xy_ui_stress(x, y);
        xy_ui_stress_finished = true;
        return;
    }
    if (!xy_ui_touch("open-settings", x, y, y))
        return;

    IOSleep(12000);
    // General can restore its previous scroll position. Start at the top.
    xy_ui_touch("settings-top", 960, 960, 2790);
    IOSleep(1800);
    xy_ui_capture(1, "settings-open");

    // General extends below the viewport. The sidebar fits without scrolling.
    xy_ui_touch("scroll-up", 960, 2790, 960);
    IOSleep(1600);
    xy_ui_capture(2, "settings-after-up");
    xy_ui_touch("scroll-down", 960, 960, 2790);
    IOSleep(1600);
    xy_ui_capture(3, "settings-after-down");

    xy_ui_touch("about", 920, 784, 784);
    IOSleep(2200);
    xy_ui_capture(7, "about-first");
    xy_ui_stackshot(0, "about-first", run);
    IOSleep(12000);
    xy_ui_capture(8, "about-settled");
    xy_ui_stackshot(1, "about-settled", run);

    xy_ui_capture(9, "about-before-swipe");
    xy_ui_touch("home-swipe", 720, 3198, 2030);
    IOSleep(90);
    xy_ui_capture(4, "home-swipe-start");
    IOSleep(360);
    xy_ui_capture(6, "home-gesture");
    IOSleep(4500);
    xy_ui_capture(5, "home-after");
    xuanyuan_touch_edge_status();
}
