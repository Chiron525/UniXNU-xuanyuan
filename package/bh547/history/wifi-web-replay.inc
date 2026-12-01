/* NETWORK_STATUS_ABI */
extern "C" bool xuanyuan_ui_test_type(const uint8_t *, size_t);
extern "C" void xuanyuan_ui_test_keyboard_close(void);
extern "C" bool xuanyuan_wifi_ipv4_ready();
extern "C" void clock_get_calendar_microtime(clock_sec_t *, clock_usec_t *);
extern "C" void xuanyuan_dump_safari_crashes(void) __attribute__((weak_import));

constexpr unsigned UiBingPageBlock = UiSafariShotBlock + UiEighthShotStride;
static_assert(UiBingPageBlock + UiEighthShotStride <= UiStackBase + 2u * UiStackStride,
    "The Bing screenshot must fit before the late Settings captures");

static bool xy_ui_joined_test_network()
{
    constexpr uint8_t ssid[] = {0xe6, 0xa0, 0x91, '2', '.', '4'};
    nw_wifi_status status = {};
    nw_wifi_status_get(&status);
    return status.state == NW_STA_UP && status.ssid_len == sizeof(ssid) &&
        !memcmp(status.ssid, ssid, sizeof(ssid)) && status.result == 0;
}

template <size_t N>
static bool xy_ui_read_wifi_test_report(const char *file, char (&message)[N])
{
    uint8_t *data = nullptr;
    uint32_t length = 0;
    if (!xuanyuan_wifi_vfs_read || xuanyuan_wifi_vfs_read(file, &data, &length))
        return false;
    const bool valid = data && length < sizeof(message);
    if (valid) {
        memcpy(message, data, length);
        message[length] = 0;
    }
    if (data)
        IOFreeData(data, length);
    return valid;
}

static bool xy_ui_wifi_path_ready(char (&report)[100])
{
    const bool haveReport = xy_ui_read_wifi_test_report("/private/var/run/unixnu-wifi-path", report);
    return haveReport && !strncmp(report, "ready=1 ", 8) && xuanyuan_wifi_ipv4_ready();
}

static unsigned xy_ui_test_ssid_row()
{
    const auto *pixels = xy_ui_scanout_pixels();
    if (!pixels)
        return 0;
    // The RF test SSID's 24A446 label, sampled from the actual Settings page.
    constexpr uint64_t label[] = {
        0x000000004010ull, 0x00e000f04790ull, 0x00f003b84790ull, 0x00d00309fc7cull,
        0x00d802084698ull, 0x00c803004698ull, 0x00cc01004bb8ull, 0x00c60180537cull,
        0x00c200c05354ull, 0x01ff00607316ull, 0x01ff00304310ull, 0x00c020184590ull,
        0x00c033f844d0ull, 0x000000004050ull, 0x000000007010ull,
    };
    const auto dark = [pixels](unsigned x, unsigned y) {
        const uint32_t p = pixels[y * 1440u + x];
        return ((p >> 16) & 255u) + ((p >> 8) & 255u) + (p & 255u) < 450u;
    };
    unsigned best = 37u, row = 0;
    for (unsigned y = 160; y < 3160; ++y) {
        for (unsigned x = 678; x <= 704; ++x) {
            if (!dark(x + 12, y + 6) && !dark(x + 16, y + 14))
                continue;
            unsigned errors = 0;
            for (unsigned j = 0; j < sizeof(label) / sizeof(label[0]) && errors < best; ++j) {
                for (unsigned i = 0; i < 44; ++i)
                    errors += dark(x + 2 * i, y + 2 * j) != bool(label[j] & (1ull << i));
            }
            if (errors < best) {
                best = errors;
                row = y + 14;
            }
        }
    }
    return row;
}

static unsigned xy_ui_wifi_password_field()
{
    const auto *pixels = xy_ui_scanout_pixels();
    if (!pixels)
        return 0;
    const auto red = [pixels](unsigned x, unsigned y) { return (pixels[y * 1440 + x] >> 16) & 255u; };
    // The dimmed sidebar stays in place while the modal moves with the keyboard.
    if (red(64, 1100) >= 195u || red(64, 1440) >= 195u)
        return 0;
    const auto modalBackground = [&red](unsigned x, unsigned y) {
        const unsigned value = red(x, y);
        return value >= 223u && value <= 249u;
    };
    for (unsigned y = 1216; y < 1680; y += 4) {
        if (red(680, y) < 250u || red(830, y) < 250u || red(1048, y) < 250u ||
            !modalBackground(216, y) || !modalBackground(1192, y))
            continue;
        unsigned end = y + 4u;
        while (end < 1728u && red(830, end) >= 250u && red(1048, end) >= 250u)
            end += 4u;
        if (end - y >= 64u && end - y <= 116u)
            return (y + end) / 2u;
        y = end;
    }
    return 0;
}

struct UiWifiTestKey {
    uint8_t *bytes = nullptr;
    uint32_t length = 0;

    ~UiWifiTestKey() { clear(); }
    bool read()
    {
        if (!xuanyuan_wifi_vfs_read || xuanyuan_wifi_vfs_read("/private/var/ngpu/etc/wifi/ui-test-key",
            &bytes, &length) || length < 8 || length > 63)
            return false;
        for (uint32_t i = 0; i < length; ++i) {
            if (bytes[i] < '0' || bytes[i] > '9')
                return false;
        }
        return true;
    }
    void clear()
    {
        if (!bytes)
            return;
        volatile uint8_t *secret = bytes;
        for (uint32_t i = 0; i < length; ++i)
            secret[i] = 0;
        IOFreeData(bytes, length);
        bytes = nullptr;
        length = 0;
    }
};

extern "C" bool xuanyuan_ui_wifi_web_enabled()
{
    UiWifiTestKey key;
    return key.read();
}

static unsigned xy_ui_wifi_web_cycle_limit()
{
    // Allow time for association, address assignment, and navigation in the temporary boot.
    return xuanyuan_ui_wifi_web_enabled() ? 6u : 18u;
}

static bool xy_ui_run_wifi_web()
{
    UiWifiTestKey key;
    if (!key.read())
        return false;
    unsigned target = xy_ui_test_ssid_row();
    for (unsigned attempt = 0; !target && attempt != 3; ++attempt) {
        xy_ui_touch("test-find-wifi-row", 1044, 2710, 1530);
        IOSleep(1300);
        target = xy_ui_test_ssid_row();
    }
    if (!target || !xy_ui_touch("test-select-wifi-ssid", 795, target, target)) {
        kprintf("XGPU XUI WIFI_WEB target-row unavailable\n");
        return true;
    }
    unsigned fieldY = 0;
    for (unsigned attempt = 0; !fieldY && attempt < 48; ++attempt) {
        IOSleep(250);
        fieldY = xy_ui_wifi_password_field();
    }
    xy_ui_capture(10, fieldY ? "test-wifi-password-prompt" : "test-wifi-join-stalled");
    if (fieldY)
        fieldY = xy_ui_wifi_password_field();
    if (!fieldY || !xy_ui_touch("test-focus-wifi-password", 610, fieldY, fieldY)) {
        kprintf("XGPU XUI WIFI_WEB password field unavailable\n");
        return true;
    }
    IOSleep(1200);
    const bool entered = xuanyuan_ui_test_type(key.bytes, key.length);
    key.clear();
    kprintf("XGPU XUI WIFI_WEB password-entry=%u\n", unsigned(entered));
    if (!entered)
        return true;
    IOSleep(800);
    nw_wifi_status status = {};
    nw_wifi_status_get(&status);
    if (status.state < NW_STA_AUTH) {
        const unsigned currentFieldY = xy_ui_wifi_password_field();
        if (currentFieldY)
            xy_ui_touch("test-wifi-join-button", 1276, currentFieldY - 600u, currentFieldY - 600u);
    }

    for (unsigned attempt = 0; !xy_ui_joined_test_network() && attempt != 32; ++attempt)
        IOSleep(1000);
    const bool connected = xy_ui_joined_test_network();
    kprintf("XGPU XUI WIFI_WEB connected=%u\n", unsigned(connected));
    if (!connected)
        return true;
    char path[100] = {};
    // Wait through the system DHCP retries while the target network remains selected.
    for (unsigned attempt = 0; attempt < 60 && xy_ui_joined_test_network() &&
         !xy_ui_wifi_path_ready(path); ++attempt)
        IOSleep(750);
    // Preserve the address and path evidence even if the OS cannot route yet.
    const bool ready = xy_ui_joined_test_network() && xy_ui_wifi_path_ready(path);
    kprintf("XGPU XUI WIFI_WEB path-ready=%u %s\n", unsigned(ready), path);
    char diag[220] = {};
    if (xy_ui_read_wifi_test_report("/private/var/run/unixnu-wifi-path-diag", diag) && diag[0])
        kprintf("XGPU XUI WIFI_WEB path-diag %s\n", diag);
    xy_ui_capture(11, "verify-wifi-connected");
    if (!ready)
        return true;
    if (!xy_ui_touch("test-home-for-safari", 720, 3198, 1980))
        return true;
    xy_ui_verify_safari();
    if (!xy_ui_joined_test_network() || !xy_ui_touch("verify-bing-address", 720, 111, 111))
        return true;
    IOSleep(900);
    clock_sec_t utc = 0;
    clock_usec_t micros = 0;
    clock_get_calendar_microtime(&utc, &micros);
    char resolver[100] = {};
    xy_ui_read_wifi_test_report("/private/var/run/unixnu-wifi-dns", resolver);
    kprintf("XGPU XUI WIFI_WEB browser UTC=%llu %s\n",
        static_cast<unsigned long long>(utc), resolver);
    constexpr char url[] = "https://cn.bing.com/";
    const bool submitted = xuanyuan_ui_test_type(reinterpret_cast<const uint8_t *>(url), sizeof(url) - 1);
    kprintf("XGPU XUI WIFI_WEB bing-navigation=%u\n", unsigned(submitted));
    if (submitted) {
        IOSleep(50);
        xuanyuan_ui_test_keyboard_close();
        IOSleep(12500);
        xy_ui_capture_at(8u, UiBingPageBlock, "verify-bing-page");
        kprintf("XGPU XUI WIFI_WEB connected-after-bing=%u\n", unsigned(xy_ui_joined_test_network()));
        if (xuanyuan_dump_safari_crashes)
            xuanyuan_dump_safari_crashes();
    }
    return true;
}
