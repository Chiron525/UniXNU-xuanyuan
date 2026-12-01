#!/usr/bin/env python3
"""Stage a credential-gated Settings and Safari replay in a private build."""

from pathlib import Path
import runpy
import sys


HERE = Path(__file__).resolve().parent
replace_once = runpy.run_path(str(HERE / 'stage-wifi-association.py'))['replace_once']

KEYBOARD_DESCRIPTOR = r'''
constexpr char keyboardProduct[] = "Xuanyuan UI Test Keyboard";
constexpr char keyboardTransport[] = "USB";
constexpr uint8_t keyboardDescriptor[] = {
    0x05, 0x01, 0x09, 0x06, 0xa1, 0x01,  // Generic Desktop, Keyboard.
    0x05, 0x07, 0x19, 0xe0, 0x29, 0xe7,
    0x15, 0x00, 0x25, 0x01, 0x75, 0x01, 0x95, 0x08, 0x81, 0x02,
    0x75, 0x08, 0x95, 0x01, 0x81, 0x03,  // Reserved byte.
    0x19, 0x00, 0x29, 0x65, 0x15, 0x00, 0x25, 0x65,
    0x75, 0x08, 0x95, 0x06, 0x81, 0x00,  // Six-key input array.
    0xc0,
};
constexpr char keyboardPersonalityXml[] =
    "<array><dict>"
    "<key>IOClass</key><string>IOHIDEventDriver</string>"
    "<key>IOProviderClass</key><string>IOHIDInterface</string>"
    "<key>CFBundleIdentifier</key><string>com.apple.iokit.IOHIDFamily</string>"
    "<key>HIDDefaultBehavior</key><string></string>"
    "<key>Transport</key><string>USB</string>"
    "<key>IOPropertyMatch</key><dict>"
    "<key>Product</key><string>Xuanyuan UI Test Keyboard</string></dict>"
    "<key>DeviceUsagePairs</key><array><dict>"
    "<key>DeviceUsagePage</key><integer>1</integer>"
    "<key>DeviceUsage</key><integer>6</integer></dict></array>"
    "<key>PrimaryUsagePage</key><integer>1</integer>"
    "<key>PrimaryUsage</key><integer>6</integer>"
    "</dict></array>";
'''

KEYBOARD_METHOD = r'''
    bool submitKeyboardReport(uint8_t usage, uint8_t modifiers)
    {
        if (!keyboardFixture || !bound())
            return false;
        const uint8_t report[8] = {modifiers, 0, usage};
        auto *buffer = IOBufferMemoryDescriptor::withBytes(report, sizeof(report), kIODirectionNone);
        if (!buffer)
            return false;
        const IOReturn status = handleReport(buffer, kIOHIDReportTypeInput, 0);
        buffer->release();
        return status == kIOReturnSuccess;
    }
'''

KEYBOARD_FIXTURE = r'''
extern "C" bool xuanyuan_ui_test_type(const uint8_t *text, size_t length)
{
    // This test types digits and an HTTPS URL into the focused system field.
    if (!text || !length || length > 63)
        return false;
    for (size_t i = 0; i < length; ++i) {
        const uint8_t c = text[i];
        if (!(c >= 'a' && c <= 'z') && !(c >= '0' && c <= '9') && c != ':' && c != '.' && c != '/')
            return false;
    }
    auto *keyboard = xuanyuan_touch_digitizer_open(true);
    if (!keyboard)
        return false;
    if (!keyboard->bound()) {
        if (!keyboard->waitForBinding())
            return false;
        IOSleep(350);
    }
    for (size_t i = 0; i <= length; ++i) {
        const uint8_t c = i == length ? '\n' : text[i];
        uint8_t usage = 0x28;
        if (c >= 'a' && c <= 'z') usage = 0x04 + c - 'a';
        if (c >= '1' && c <= '9') usage = 0x1e + c - '1';
        if (c == '0') usage = 0x27;
        if (c == ':') usage = 0x33;
        if (c == '.') usage = 0x37;
        if (c == '/') usage = 0x38;
        if (!keyboard->submitKeyboardReport(usage, c == ':' ? 2 : 0))
            return false;
        IOSleep(30);
        if (!keyboard->submitKeyboardReport(0, 0))
            return false;
        IOSleep(20);
    }
    return true;
}

extern "C" void xuanyuan_ui_test_keyboard_close(void)
{
    if (!g_keyboard)
        return;
    auto *keyboard = g_keyboard;
    g_keyboard = nullptr;
    keyboard->close();
}
'''


def stage_keyboard(source):
    source = replace_once(source, 'const OSMetaClass *lookupClass(', KEYBOARD_DESCRIPTOR + '\nconst OSMetaClass *lookupClass(')
    source = replace_once(source, '    bool swipeFixture = false;', '    bool swipeFixture = false;\n    bool keyboardFixture = false;')
    source = replace_once(source, '    void useSwipeDescriptor() { swipeFixture = true; }',
        '    void useSwipeDescriptor() { swipeFixture = true; }\n    void useKeyboardDescriptor() { keyboardFixture = true; }\n' + KEYBOARD_METHOD)
    source = replace_once(source, 'OSUnserializeXML(swipeFixture ? swipePersonalityXml : personalityXml)',
        'OSUnserializeXML(keyboardFixture ? keyboardPersonalityXml : (swipeFixture ? swipePersonalityXml : personalityXml))')
    source = replace_once(source, 'OSString::withCString(swipeFixture ? swipeTransport : transport)',
        'OSString::withCString(keyboardFixture ? keyboardTransport : (swipeFixture ? swipeTransport : transport))')
    source = replace_once(source, 'OSString::withCString(swipeFixture ? swipeProduct : product)',
        'OSString::withCString(keyboardFixture ? keyboardProduct : (swipeFixture ? swipeProduct : product))')
    source = replace_once(source, '        *out = swipeFixture',
        '        if (keyboardFixture) {\n'
        '            *out = IOBufferMemoryDescriptor::withBytes(keyboardDescriptor, sizeof(keyboardDescriptor), kIODirectionNone);\n'
        '            return *out ? kIOReturnSuccess : kIOReturnNoMemory;\n'
        '        }\n'
        '        *out = swipeFixture')
    source = replace_once(source, 'static XuanyuanButtonHid *xuanyuan_touch_digitizer_open(void)\n{\n    if (g_touch_digitizer)\n        return g_touch_digitizer;',
        'static XuanyuanButtonHid *g_keyboard;\n\nstatic XuanyuanButtonHid *xuanyuan_touch_digitizer_open(bool keyboard = false)\n{\n'
        '    auto *&cached = keyboard ? g_keyboard : g_touch_digitizer;\n'
        '    if (cached)\n        return cached;')
    source = replace_once(source, '    if (initialized)\n        device->useSwipeDescriptor();',
        '    if (initialized) {\n        if (keyboard) device->useKeyboardDescriptor();\n        else device->useSwipeDescriptor();\n    }')
    return replace_once(source, '    g_touch_digitizer = device;\n    return g_touch_digitizer;\n}',
        '    cached = device;\n    return cached;\n}\n' + KEYBOARD_FIXTURE)


def stage_replay(source, abi):
    status = next(line for line in abi.splitlines() if line.startswith('struct nw_wifi_status {'))
    states = next(line for line in abi.splitlines() if line.startswith('enum { NW_STA_OFF'))
    replay = (HERE / 'wifi-web-replay.inc').read_text().replace('/* NETWORK_STATUS_ABI */',
        status + '\n' + states + '\nextern "C" void nw_wifi_status_get(struct nw_wifi_status *);')
    source = replace_once(source, 'static bool xy_ui_stress_finished;', replay + '\nstatic bool xy_ui_stress_finished;')
    source = replace_once(source, 'static void xy_ui_capture_settled(',
        'static bool xy_ui_run_wifi_web();\n'
        'static unsigned xy_ui_wifi_web_cycle_limit();\n\n'
        'static void xy_ui_capture_settled(')
    no_icon = '            kprintf("XGPU XUI Settings icon not visible tick=%u\\n", tick);\n'
    source = replace_once(source, no_icon,
        '            if (tick == 13u)\n                xy_ui_capture(0, "test-home-unrecognized");\n' + no_icon)
    source = replace_once(source, '    unsigned cycle = 0;\n    for (; cycle < 18u; ++cycle) {',
        '    const unsigned cycleLimit = xy_ui_wifi_web_cycle_limit();\n'
        '    unsigned cycle = 0;\n    for (; cycle < cycleLimit; ++cycle) {')
    source = replace_once(source, '    if (cycle == 18u &&',
        '    if (cycle == cycleLimit &&')
    capture = '    xy_ui_capture_at(2u, UiHalfShotBlock, "verify-wifi-settings");\n'
    return replace_once(source, capture, capture + '''    if (xy_ui_run_wifi_web()) {
        // Even a failed join must exercise the late Control Center slider.
        xy_ui_verify_control_brightness(false);
        unsigned homeX = 0, homeY = 0;
        if (xy_ui_settings_icon(homeX, homeY) &&
            xy_ui_touch("verify-post-web-settings", homeX, homeY, homeY)) {
            IOSleep(2500);
            xy_ui_verify_bluetooth();
        }
        return;
    }
''')


def stage_preflight(source):
    source = replace_once(source, 'int nw_wifi_step(void);\n', 'int nw_wifi_step(void);\n'
        'int nw_wifi_scan_frequencies(const uint8_t *, size_t, const uint32_t *, size_t);\n'
        'bool xuanyuan_ui_wifi_web_enabled(void);\n')
    state = '            bool publishAttempted = false;\n'
    source = replace_once(source, state, state + '''            unsigned preflightChannel = 0;
            uint64_t preflightAt = 12500u;
''')
    anchor = '                // The Settings interface submits scans through wifid. The\n'
    preflight = r'''
                constexpr uint32_t preflightFrequencies[] = {2412u, 5180u};
                constexpr unsigned preflightCount = sizeof preflightFrequencies / sizeof *preflightFrequencies;
                const uint64_t sinceWifiStart = nowMs - gWifiStartMs;
                if (systemInterface && publishAttempted && preflightChannel < preflightCount &&
                    sinceWifiStart >= preflightAt) {
                    if (!preflightChannel && (nw_wifi_stats.scans || !xuanyuan_ui_wifi_web_enabled())) {
                        preflightChannel = preflightCount;
                    } else {
                        const uint32_t frequency = preflightFrequencies[preflightChannel++];
                        const int result = nw_wifi_scan_frequencies(nullptr, 0, &frequency, 1);
                        kprintf("XGPU XUI WIFI_WEB preflight-scan freq=%u rc=%d\n", frequency, result);
                        preflightAt = sinceWifiStart + 1400u;
                    }
                }
'''
    return replace_once(source, anchor, preflight.lstrip('\n') + anchor)


def stage_calendar(path):
    source = path.read_text()
    include = '#include <IOKit/IOPlatformExpert.h>\n'
    source = replace_once(source, include, include + '#include <pexpert/device_tree.h>\n')
    anchor = '\tPEGetUTCTimeOfDay(&secs, &microsecs);\n\tclock_get_system_microtime(&sys, &microsys);'
    source = replace_once(source, anchor, r'''	PEGetUTCTimeOfDay(&secs, &microsecs);
	clock_get_system_microtime(&sys, &microsys);

	/* The temporary boot runner supplies UTC when the board RTC is stale. */
	DTEntry chosen;
	const void *epoch;
	unsigned int epoch_size;
	uint64_t host_utc = 0;
	if (SecureDTLookupEntry(NULL, "/chosen", &chosen) == kSuccess &&
	    SecureDTGetProperty(chosen, "xuanyuan-boot-utc", &epoch, &epoch_size) == kSuccess &&
	    epoch_size == sizeof(host_utc)) {
		memcpy(&host_utc, epoch, sizeof(host_utc));
	}
	if (host_utc >= 1735689600ULL && host_utc < 4102444800ULL) {
		clock_sec_t previous = secs;
		secs = host_utc + sys;
		microsecs = microsys;
		printf("XGPU XRTC boot UTC source=host old=%llu new=%llu\n",
		    (unsigned long long)previous, (unsigned long long)secs);
	}''')
    path.write_text(source, newline='\n')


def main():
    action = sys.argv[1]
    if action == 'keyboard':
        source = Path(sys.argv[2])
        source.write_text(stage_keyboard(source.read_text()), newline='\n')
    elif action == 'replay':
        source, abi = map(Path, sys.argv[2:])
        source.write_text(stage_replay(source.read_text(), abi.read_text()), newline='\n')
    elif action == 'preflight':
        source = Path(sys.argv[2])
        source.write_text(stage_preflight(source.read_text()), newline='\n')
    elif action == 'calendar':
        stage_calendar(Path(sys.argv[2]))
    else:
        raise ValueError('Expected keyboard, replay, preflight, or calendar staging')


if __name__ == '__main__':
    main()
