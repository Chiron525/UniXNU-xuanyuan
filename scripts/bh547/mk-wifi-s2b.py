#!/usr/bin/env python3
from pathlib import Path

src = Path('/mnt/f/UniXNU/work-bh547/01-rebuild-wifi-s2a.sh').read_text()

old_cand = (
    'UFS_CAND=/root/work/xuanyuan-24A446/tmp/bh547-ufs-wifi/libXuanyuanStorage.a '
    'A830_THERMAL_LOOP=1 bash "$M/01-rebuild-with-cand.sh"'
)
new_cand = (
    'UFS_CAND=/root/work/xuanyuan-24A446/tmp/bh547-ufs-wifi/libXuanyuanStorage.a '
    'EXTRA_LATE_ARCHIVE=/root/work/xuanyuan-24A446/tmp/bh547-ath12k/libAth12kWifi.a '
    'A830_THERMAL_LOOP=1 bash "$M/01-rebuild-with-cand.sh"'
)
assert src.count(old_cand) == 1
dst = src.replace(old_cand, new_cand, 1)
assert dst.count('echo "WIFI-S2A REBUILD COMPLETE"') == 1
dst = dst.replace('echo "WIFI-S2A REBUILD COMPLETE"', 'echo "WIFI-S2B REBUILD COMPLETE"', 1)

# 1. Declare C ABI structs and functions from Ath12kWifi/include/nw_abi.h
ext_anchor = 'extern "C" int xuanyuan_wifi_vfs_read(const char *path, uint8_t **data_out, uint32_t *size_out) __attribute__((weak_import));\n'
assert dst.count(ext_anchor) == 1

abi_decls = r'''
#include "/root/work/xuanyuan-24A446/tmp/bh547-ath12k/Ath12kWifi/include/nw_control.h"
struct nw_lx_platform {
    uint64_t (*now_ms)(void);
    void (*sleep_ms)(unsigned int ms);
    void (*poll)(void);
    void (*log)(int level, const char *line);
    void (*halt)(void);
    void *(*alloc)(size_t n);
    void (*free)(void *p);
    void *(*dma_alloc)(size_t n, uint64_t *bus);
    void (*dma_free)(size_t n, void *p, uint64_t bus);
    uint64_t (*dma_map)(void *p, size_t n, int dir);
    void (*dma_sync)(uint64_t bus, size_t n, int dir);
    int (*fw_get)(const char *name, const uint8_t **data, size_t *size);
    uint64_t (*now_ns)(void);
    uint64_t (*boottime_ns)(void);
    void (*busy_delay_us)(unsigned int us);
    void (*preempt_disable)(void);
    void (*preempt_enable)(void);
};
struct nw_board {
    void *bar;
    size_t bar_len;
    uint16_t device_id, msi_cap;
    int irq_base;
    int (*cfg_read)(int off, int size, uint32_t *v);
    int (*cfg_write)(int off, int size, uint32_t v);
    int (*msi_target)(uint32_t *lo, uint32_t *hi, uint32_t *data);
    void *(*map_phys)(uint64_t pa, size_t n);
    unsigned diagnostics;
};
struct nw_wifi_stats { uint32_t stage, scans, frames, beacons, bss_seen; int last_err; };
struct nw_bss_info {
    uint8_t bssid[6]; uint8_t ssid_len; uint8_t ssid[32];
    uint32_t freq_mhz; int8_t signal_dbm; uint16_t caps, beacon_int; uint32_t age_ms;
    uint16_t ie_len; uint8_t ie[384];
};
typedef int (*nw_packet_reader)(void *context, size_t offset, void *destination, size_t length);
extern "C" {
struct nw_control_transport {
    void *context;
    int (*send)(void *context, uint64_t session, const void *bytes, size_t length);
    void (*wake)(void *context);
};
void nw_wifi_set_platform(const struct nw_lx_platform *p);
int nw_wifi_control_transport_set(const struct nw_control_transport *transport);
int nw_wifi_control_attach(uint64_t *session);
int nw_wifi_control_receive(uint64_t session, size_t length, int (*reader)(void *, void *, size_t), void *context);
int nwk_nw_control_put(struct nw_control_builder *, unsigned, const void *, size_t);
int nw_wifi_start(const struct nw_lx_platform *p, const struct nw_board *b);
int nw_wifi_step(void);
size_t nw_wifi_diag_read(unsigned packet, size_t offset, uint8_t *out, size_t capacity);
void nw_wifi_irq_mode(int delivered);
int nw_wifi_scan(const uint8_t *ssid, size_t len);
int nw_wifi_bss_count(void);
int nw_wifi_bss_get(int i, struct nw_bss_info *out);
int xuanyuan_wifi_publish_net(void) __attribute__((weak_import));
extern struct nw_wifi_stats nw_wifi_stats;
extern volatile uint64_t nw_wifi_where[4];
}
'''
dst = dst.replace(ext_anchor, ext_anchor + abi_decls, 1)

# 2. Add va() method to WifiMmio
va_anchor = '    bool ok() const { return map_ != nullptr; }\n'
assert dst.count(va_anchor) == 1
dst = dst.replace(
    va_anchor,
    '    bool ok() const { return map_ != nullptr; }\n'
    '    void *va() const { return map_ ? reinterpret_cast<void *>(map_->getVirtualAddress()) : nullptr; }\n',
    1,
)

# 3. Add Arena, Firmware cache, lx_platform, nw_board helpers right above xuanyuan_wifi_s1_worker
worker_anchor = 'static void xuanyuan_wifi_s1_worker(void *, wait_result_t) {\n'
assert dst.count(worker_anchor) == 1

s2b_helpers = r'''
static constexpr unsigned kWifiArenaBlocks = 16384u;
struct WifiArena {
    struct Block { uint32_t off, size; bool used; };
    uint8_t *va = nullptr;
    uint64_t iova = 0;
    size_t bytes = 0;
    Block *blocks = nullptr;
    unsigned count = 0;
    size_t used = 0, peak = 0;
    unsigned failures = 0;
};
static WifiArena gWifiArena;
static WifiMmio *gWifiDrv2 = nullptr;
static WifiMmio *gWifiTlmm = nullptr;
static WifiMmio *gWifiDbi = nullptr;
static WifiMmio *gWifiParf = nullptr;
static WifiMmio *gWifiMhi = nullptr;
struct WifiOlRail { const char *name; uint32_t addr, minMv, maxMv, votedMv; };
static WifiOlRail gWifiOlRails[4] = {
    {"smpf5", 0u,  952u, 1000u,  952u},
    {"smpd4", 0u,  952u, 1036u,  952u},
    {"smpg3", 0u, 1900u, 2000u, 1900u},
    {"smpi7", 0u, 1340u, 1340u, 1340u},
};
static WifiMmio *gWifiConf = nullptr;
static uint32_t gWifiPcieCap = 0, gWifiMsiCap = 0;
static uint32_t gWifiMsiSinkIova = 0;
struct WifiRasDes {
    uint32_t at = 0;
    uint32_t on = 0;
    uint32_t start[11] = {};
};
static const uint16_t kWifiRasCodes[11] = {
    0x0701u, 0x0700u, 0x0707u, 0x0706u,
    0x070cu, 0x070bu, 0x0712u, 0x0711u,
    0x0303u, 0x0304u, 0x0305u,
};
static WifiRasDes *gWifiRasRc = nullptr, *gWifiRasEp = nullptr;

static uint32_t wifiRasFind(WifiMmio *mmio) {
    if (!mmio || !mmio->ok()) return 0u;
    if ((mmio->rd(0u) & 0xffffu) != 0x17cbu) return 0u;
    uint32_t at = 0x100u;
    for (unsigned guard = 0u; at >= 0x100u && at + 0x10u <= 0x1000u && !(at & 3u) && guard < 48u; ++guard) {
        const uint32_t h = mmio->rd(at);
        if (h == 0u || h == 0xffffffffu) return 0u;
        if ((h & 0xffffu) == 0x000bu) {
            const uint32_t v = mmio->rd(at + 4u);
            if ((v & 0xffffu) == 2u && ((v >> 16) & 0xfu) == 4u) return at;
        }
        at = (h >> 20) & 0xffcu;
    }
    return 0u;
}

static void wifiRasArm(WifiMmio *mmio, WifiRasDes &r) {
    r = {};
    r.at = wifiRasFind(mmio);
    if (!r.at) return;
    for (unsigned i = 0u; i < 11u; ++i) {
        const uint32_t sel = uint32_t(kWifiRasCodes[i]) << 16;
        mmio->wr(r.at + 0x08u, sel | (3u << 2));
        if (mmio->rd(r.at + 0x08u) & (1u << 7)) r.on |= (1u << i);
        r.start[i] = mmio->rd(r.at + 0x0cu);
    }
}

static void wifiRasLog(const char *tag, WifiMmio *mmio, const WifiRasDes *r) {
    if (!mmio || !mmio->ok() || !r || !r->at) return;
    uint32_t d[11] = {};
    for (unsigned i = 0u; i < 11u; ++i) {
        if (!((r->on >> i) & 1u)) continue;
        const uint32_t sel = uint32_t(kWifiRasCodes[i]) << 16;
        mmio->wr(r->at + 0x08u, sel);
        d[i] = mmio->rd(r->at + 0x0cu) - r->start[i];
    }
    kprintf("XGPU XWIFI %s on=%x tx=%u/%u/%u/%u rx=%u/%u/%u/%u err=%u/%u/%u\n",
        tag, r->on, d[0], d[1], d[2], d[3], d[4], d[5], d[6], d[7], d[8], d[9], d[10]);
}
static constexpr unsigned kMaxWifiProbeChannels = 512u;
static uint32_t gWifiProbeChannels[kMaxWifiProbeChannels];
static volatile int gWifiProbeChannelCount = -1;
static volatile int gWifiScanResult = -1;
static volatile uint32_t gWifiAthLogs = 0;
static uint64_t gWifiStartMs = 0;
static volatile uint64_t gWifiCtrlGen = 0;

static void wifiLogDiagChunk(unsigned &packet, size_t &offset) {
    uint8_t bytes[48];
    size_t count = nw_wifi_diag_read(packet, offset, bytes, sizeof(bytes));
    if (!count && offset) {
        ++packet;
        offset = 0;
        count = nw_wifi_diag_read(packet, offset, bytes, sizeof(bytes));
    }
    if (!count) return;
    static constexpr char hex[] = "0123456789abcdef";
    char line[2u * sizeof(bytes) + 1u];
    for (size_t i = 0; i < count; ++i) {
        line[2u * i] = hex[bytes[i] >> 4];
        line[2u * i + 1u] = hex[bytes[i] & 0x0fu];
    }
    line[2u * count] = '\0';
    kprintf("XGPU XWIFI FW_DIAG packet=%u offset=%zu bytes=%s\n", packet, offset, line);
    offset += count;
}

static int wifiReadProbeChannels(const struct nw_control_view &view) {
    size_t length = 0;
    const auto *bytes = static_cast<const uint8_t *>(
        nw_control_get(&view, NW_CONTROL_ATTR_CHANNELS, &length));
    constexpr size_t kChannelRecordBytes = 4u * sizeof(uint32_t);
    // The wire format carries cfg80211 flags, including DISABLED and NO_20MHZ.
    constexpr uint32_t kExcludedFlags = (1u << 0) | (1u << 11);
    if (!bytes || length % kChannelRecordBytes != 0u ||
        length / kChannelRecordBytes > kMaxWifiProbeChannels) return 0;

    unsigned count = 0;
    // Scan 5 GHz first, then 2.4 GHz, retaining the driver's order within each group.
    for (unsigned group = 0; group < 2u; ++group) {
        for (size_t offset = 0; offset < length; offset += kChannelRecordBytes) {
            uint32_t frequency, flags;
            memcpy(&frequency, bytes + offset, sizeof(frequency));
            memcpy(&flags, bytes + offset + sizeof(frequency), sizeof(flags));
            if (frequency == 0u || (flags & kExcludedFlags)) continue;
            if ((frequency >= 5000u) != (group == 0u)) continue;
            gWifiProbeChannels[count++] = frequency;
        }
    }
    return int(count);
}

static int wifiCtrlReader(void *ctx, void *dst, size_t len) {
    memcpy(dst, ctx, len);
    return 0;
}

static uint32_t wifiNextCtrlSequence() {
    static uint32_t sequence;
    uint32_t next = __atomic_add_fetch(&sequence, 1u, __ATOMIC_RELAXED);
    if (!next)
        next = __atomic_add_fetch(&sequence, 1u, __ATOMIC_RELAXED);
    return next;
}

static void wifiForwardScanRequest(const struct nw_control_view &event) {
    size_t ssidLength = 0;
    const void *ssid = nw_control_get(&event, NW_CONTROL_ATTR_SSID, &ssidLength);
    size_t frequencyBytes = 0;
    const void *frequencies = nw_control_get(&event, NW_CONTROL_ATTR_SCAN_FREQUENCIES,
                                             &frequencyBytes);
    // Peach enables the scan RX rings and listens for beacons when no
    // SSID attribute is present. Keep directed requests as active scans.
    uint8_t scanSsid[33] = {};
    if (ssidLength >= sizeof(scanSsid) || frequencyBytes % sizeof(uint32_t)) {
        kprintf("XGPU XWIFI IF_SCAN_SUBMIT rc=%d ssid-bytes=%zu channel-bytes=%zu\n",
            int(NW_CONTROL_INVALID), ssidLength, frequencyBytes);
        return;
    }
    scanSsid[0] = static_cast<uint8_t>(ssidLength);
    if (ssidLength)
        memcpy(scanSsid + 1, ssid, ssidLength);

    uint8_t message[512];
    struct nw_control_builder builder = {};
    const auto &header = event.header;
    int rc = nw_control_begin(&builder, message, sizeof(message), NW_CONTROL_REQUEST,
        NW_CONTROL_SCAN, wifiNextCtrlSequence(), header.session, header.generation, NW_CONTROL_OK);
    if (!rc && ssidLength)
        rc = nwk_nw_control_put(&builder, NW_CONTROL_ATTR_SCAN_SSIDS, scanSsid, sizeof(scanSsid));
    if (!rc && frequencyBytes)
        rc = nwk_nw_control_put(&builder, NW_CONTROL_ATTR_SCAN_FREQUENCIES, frequencies, frequencyBytes);
    if (!rc)
        rc = nw_wifi_control_receive(header.session, builder.length, wifiCtrlReader, message);
    kprintf("XGPU XWIFI IF_SCAN_SUBMIT rc=%d channels=%zu directed=%u\n",
        rc, frequencyBytes / sizeof(uint32_t), unsigned(ssidLength != 0));
}

static int wifiCtrlSend(void *, uint64_t, const void *bytes, size_t length) {
    struct nw_control_view view = {};
    if (nw_control_decode(bytes, length, &view) != 0) return 0;
    const struct nw_control_header &hdr = view.header;
    if (hdr.kind == NW_CONTROL_REPLY && hdr.operation == NW_CONTROL_INFO) {
        kprintf("XGPU XWIFI CTRL_INFO status=%d gen=%llu\n", hdr.status, (unsigned long long)hdr.generation);
        if (hdr.status == NW_CONTROL_OK && hdr.generation != 0ull)
            __atomic_store_n(&gWifiCtrlGen, hdr.generation, __ATOMIC_RELEASE);
    } else if (hdr.kind == NW_CONTROL_REPLY && hdr.operation == NW_CONTROL_GET_CHANNELS) {
        const int count = hdr.status == NW_CONTROL_OK ? wifiReadProbeChannels(view) : 0;
        kprintf("XGPU XWIFI CTRL_CHANNELS status=%d allowed=%d\n", hdr.status, count);
        __atomic_store_n(&gWifiProbeChannelCount, count, __ATOMIC_RELEASE);
    } else if (hdr.kind == NW_CONTROL_REPLY && hdr.operation == NW_CONTROL_SCAN) {
        kprintf("XGPU XWIFI CTRL_SCAN_REP status=%d gen=%llu\n", hdr.status, (unsigned long long)hdr.generation);
        if (hdr.status != NW_CONTROL_OK)
            __atomic_store_n(&gWifiScanResult, hdr.status, __ATOMIC_RELEASE);
    } else if (hdr.kind == NW_CONTROL_EVENT && hdr.operation == NW_CONTROL_SCAN_REQUEST) {
        // Queue the command back to cfg80211 while the event's attributes are valid.
        wifiForwardScanRequest(view);
    } else if (hdr.kind == NW_CONTROL_EVENT && hdr.operation == NW_CONTROL_SCAN_DONE) {
        __atomic_store_n(&gWifiScanResult, hdr.status, __ATOMIC_RELEASE);
        kprintf("XGPU XWIFI CTRL_SCAN_DONE status=%d\n", hdr.status);
    }
    return 0;
}

static void wifiCtrlWake(void *) {}

static int wifiSendCtrlReq(uint16_t op, uint64_t session, uint64_t gen,
                           uint32_t frequency = 0u) {
    uint8_t msg[NW_CONTROL_HEADER_SIZE + 8u];
    struct nw_control_builder builder = {};
    int rc = nw_control_begin(&builder, msg, sizeof(msg), NW_CONTROL_REQUEST,
                              op, wifiNextCtrlSequence(), session, gen, NW_CONTROL_OK);
    // One channel per passive request keeps the firmware from choosing a dual-radio scan.
    if (rc == 0 && op == NW_CONTROL_SCAN)
        rc = nw_control_put_u32(&builder, NW_CONTROL_ATTR_SCAN_FREQUENCIES, frequency);
    if (rc != 0) return rc;
    return nw_wifi_control_receive(session, builder.length, wifiCtrlReader, msg);
}

static unsigned wifiScanBand(uint32_t freqMHz) {
    if (freqMHz >= 2400u && freqMHz < 2500u) return 0u;
    if (freqMHz >= 4900u && freqMHz < 5925u) return 1u;
    if (freqMHz >= 5925u && freqMHz <= 7125u) return 2u;
    return 3u;
}

static int wifiLogScanBss() {
    const int count = nw_wifi_bss_count();
    kprintf("XGPU XWIFI SCAN_DONE scans=%u count=%d bss_seen=%u err=%d\n",
        nw_wifi_stats.scans, count, nw_wifi_stats.bss_seen, nw_wifi_stats.last_err);
    constexpr unsigned kBssLogsPerBand = 8u;
    constexpr const char *kBandLabels[] = {"2.4GHz", "5GHz", "6GHz", "other"};
    struct ScanBand {
        unsigned count;
        uint32_t peakFreq;
        int peakSignal;
    } bands[sizeof(kBandLabels) / sizeof(kBandLabels[0])] = {};
    for (int i = 0; i < count; ++i) {
        struct nw_bss_info bss = {};
        if (nw_wifi_bss_get(i, &bss) != 0) continue;
        ScanBand &band = bands[wifiScanBand(bss.freq_mhz)];
        ++band.count;
        if (band.count == 1u || bss.signal_dbm > band.peakSignal) {
            band.peakFreq = bss.freq_mhz;
            band.peakSignal = bss.signal_dbm;
        }
        if (band.count > kBssLogsPerBand) continue;
        char ssid[33];
        const unsigned length = bss.ssid_len < sizeof(bss.ssid) ? bss.ssid_len : sizeof(bss.ssid);
        memcpy(ssid, bss.ssid, length);
        ssid[length] = '\0';
        kprintf("XGPU XWIFI BSS #%d bssid=%02x:%02x:%02x:%02x:%02x:%02x freq=%u rssi=%d caps=%04x ssid=%s\n",
            i, bss.bssid[0], bss.bssid[1], bss.bssid[2], bss.bssid[3], bss.bssid[4], bss.bssid[5],
            bss.freq_mhz, int(bss.signal_dbm), bss.caps, ssid);
    }
    kprintf("XGPU XWIFI BSS_BANDS 2G=%u 5G=%u 6G=%u other=%u\n",
        bands[0].count, bands[1].count, bands[2].count, bands[3].count);
    for (unsigned i = 0; i < sizeof(kBandLabels) / sizeof(kBandLabels[0]); ++i) {
        const ScanBand &band = bands[i];
        if (band.count == 0u) continue;
        kprintf("XGPU XWIFI BSS_BAND_PEAK band=%s freq=%u rssi=%d\n",
            kBandLabels[i], band.peakFreq, band.peakSignal);
    }
    return count;
}

static uint64_t wifiNowNs(void) {
    uint64_t ns = 0;
    absolutetime_to_nanoseconds(mach_absolute_time(), &ns);
    return ns;
}
static uint64_t wifiNowMs(void) { return wifiNowNs() / 1000000ull; }
static void wifiSleepMs(unsigned int ms) { IOSleep(ms); }
static void wifiBusyDelayUs(unsigned int us) { IODelay(us); }
static void wifiPlatPoll(void) {}
static void wifiPlatHalt(void) {
    kprintf("XGPU XWIFI HALT called (staying alive)\n");
    IOSleep(1000);
}

static bool wifiHasSubstr(const char *s, const char *sub) {
    if (!s || !sub || !*sub) return false;
    for (; *s; ++s) {
        const char *a = s, *b = sub;
        while (*a && *b && *a == *b) { ++a; ++b; }
        if (!*b) return true;
    }
    return false;
}

static void wifiOlCpr(const char *line) {
    if (!line) return;
    const char *at = nullptr;
    for (const char *p = line; *p; ++p) {
        if (!strncmp(p, "ol cpr: ", 8)) { at = p + 8; break; }
    }
    if (!at) return;
    char pin[32];
    size_t n = 0;
    while (at[n] && at[n] != ' ' && n < sizeof(pin) - 1u) { pin[n] = at[n]; ++n; }
    pin[n] = '\0';
    const char *w = nullptr;
    for (const char *p = at + n; *p; ++p) {
        if (!strncmp(p, " wake ", 6)) { w = p + 6; break; }
    }
    if (!w) return;
    uint32_t mv = 0u;
    while (*w >= '0' && *w <= '9') { mv = mv * 10u + uint32_t(*w - '0'); ++w; }
    if (mv > 5000u) mv /= 1000u;
    if (mv == 0u) return;

    const char *railName = nullptr;
    if (!strcmp(pin, "VDDD_AON_0P9") || !strcmp(pin, "VDDA_RFA_0P9") ||
        !strcmp(pin, "VDDD_WLCX_0P9") || !strcmp(pin, "VDDD_BTCX_0P9") ||
        !strcmp(pin, "VDDD_BTCMX_0P9")) {
        railName = "smpf5";
    } else if (!strcmp(pin, "VDDD_WLMX_0P9")) {
        railName = "smpd4";
    } else if (!strcmp(pin, "VDDA_RFA_1P9")) {
        railName = "smpg3";
    } else if (!strcmp(pin, "VDDA_RFA_1P3") || !strcmp(pin, "VDDA_PCIE_1P2") ||
               !strcmp(pin, "VDDA_PCIE_0P9")) {
        railName = "smpi7";
    }
    if (!railName) return;

    for (auto &ol : gWifiOlRails) {
        if (strcmp(ol.name, railName) != 0) continue;
        const uint32_t cprMv = (((mv + 3u) & ~3u) + 14u + 3u) & ~3u;
        const uint32_t want = cprMv > ol.maxMv ? ol.maxMv : cprMv;
        if (want > ol.minMv && want > ol.votedMv && gWifiDrv2 && ol.addr) {
            const Sm8750RpmhIo io = {gWifiDrv2, WifiMmio::ioRead, WifiMmio::ioWrite, WifiMmio::ioDelay};
            const Sm8750RpmhCmd cmds[3] = {{ol.addr + 0u, want}, {ol.addr + 8u, 7u}, {ol.addr + 4u, 1u}};
            Sm8750RpmhResult res = {};
            const int wrc = Sm8750RpmhWriteActive(&io, cmds, 3u, 7u, &res);
            if (wrc == Sm8750RpmhOk) ol.votedMv = want;
            kprintf("XGPU XWIFI OLCPR pin=%s rail=%s want=%u rc=%d\n", pin, ol.name, want, wrc);
        }
        break;
    }
}

static void wifiLogLink(const char *tag) {
    const uint32_t lnk = gWifiDbi ? gWifiDbi->rd(0x80u) : 0xffffffffu;
    const uint32_t ltssm = gWifiDbi ? (gWifiDbi->rd(0x728u) & 0x3fu) : 0xffffffffu;
    const uint32_t dbg1 = gWifiDbi ? gWifiDbi->rd(0x72cu) : 0xffffffffu;
    const uint32_t epLnk = (gWifiConf && gWifiPcieCap) ? gWifiConf->rd(gWifiPcieCap + 0x10u) : 0xffffffffu;
    kprintf("XGPU XWIFI LINK_CHK tag=%s lnk=%x ltssm=%x dbg1=%x ep_lnk=%x\n",
        tag ? tag : "?", lnk, ltssm, dbg1, epLnk);
}

static void wifiLogMhiBar(const char *tag) {
    if (!gWifiMhi || !gWifiMhi->ok()) return;
    kprintf("XGPU XWIFI MHI_BAR tag=%s status=%08x ctrl=%08x ee=%08x bhi_sta=%08x bhi_err=%08x\n",
        tag ? tag : "?",
        gWifiMhi->rd(0x48u), gWifiMhi->rd(0x38u),
        gWifiMhi->rd(0x128u), gWifiMhi->rd(0x12cu), gWifiMhi->rd(0x130u));
}

static void wifiSolDump(void) {
    static bool solDone = false;
    if (solDone) return;
    solDone = true;
    wifiLogLink("stuck");
    wifiLogMhiBar("stuck");
    if (gWifiParf && gWifiDbi) {
        kprintf("XGPU XWIFI RC_STAT_STUCK pm=%08x/%08x ltssm=%x/%x rp_dev=%08x rp_lnk=%08x aer=%08x/%08x\n",
            gWifiParf->rd(0x20u), gWifiParf->rd(0x24u),
            gWifiDbi->rd(0x728u) & 0x3fu, gWifiDbi->rd(0x72cu),
            gWifiDbi->rd(0x78u), gWifiDbi->rd(0x80u),
            gWifiDbi->rd(0x104u), gWifiDbi->rd(0x110u));
    }
    if (gWifiMhi && gWifiMhi->ok()) {
        const uint32_t wk = gWifiMhi->rd(0x3004u);
        const uint32_t win0 = gWifiMhi->rd(0x3278u);
        const uint32_t ec = gWifiMhi->rd(0x130u);
        const uint32_t d1 = gWifiMhi->rd(0x134u);
        const uint32_t d2 = gWifiMhi->rd(0x138u);
        const uint32_t d3 = gWifiMhi->rd(0x13cu);
        gWifiMhi->wr(0x3278u, 0x4000003fu);
        const uint32_t win1 = gWifiMhi->rd(0x3278u);
        const uint32_t pwr = gWifiMhi->rd(0x80000u + 0x2cu);
        const uint32_t warm = gWifiMhi->rd(0x80000u + 0x504u);
        const uint32_t rstSh = gWifiMhi->rd(0x80000u + 0x608u);
        const uint32_t rst = gWifiMhi->rd(0x80000u + 0x60cu);
        gWifiMhi->wr(0x3278u, win0);
        kprintf("XGPU XWIFI WLAON_STUCK wk=%08x win=%08x/%08x ec=%08x dbg=%08x/%08x/%08x pwr=%08x warm=%08x rst=%08x/%08x\n",
            wk, win0, win1, ec, d1, d2, d3, pwr, warm, rstSh, rst);
    }
    if (gWifiTlmm) {
        static const uint32_t pins[] = {16u, 18u, 19u, 202u, 203u, 148u, 149u, 150u, 151u};
        for (size_t i = 0; i < sizeof(pins) / sizeof(pins[0]); ++i) {
            const uint32_t p = pins[i];
            kprintf("XGPU XWIFI PIN p=%u cfg=%x io=%x\n",
                p, gWifiTlmm->rd(0x1000u * p), gWifiTlmm->rd(0x1000u * p + 4u));
        }
        wifiTlmmPin(*gWifiTlmm, 202u, 1u | (1u << 6) | (1u << 9), 1);
        uint32_t devSol = 0u, waitMs = 0u;
        for (unsigned i = 0u; i < 30u; ++i) {
            IOSleep(100);
            waitMs = (i + 1u) * 100u;
            devSol = gWifiTlmm->rd(0x1000u * 203u + 4u) & 1u;
            if (devSol) break;
        }
        kprintf("XGPU XWIFI SOL host_cfg=%x host_io=%x dev_sol=%u ms=%u\n",
            gWifiTlmm->rd(0x1000u * 202u), gWifiTlmm->rd(0x1000u * 202u + 4u), devSol, waitMs);
    }
    IOSleep(5000);
    unsigned shown = 0u;
    const size_t limit = (gWifiArena.va && gWifiArena.peak <= gWifiArena.bytes) ? gWifiArena.peak : 0u;
    if (gWifiArena.va && limit > 0u) {
        static const char *const keys[] = {"ssert", ".c:", "FATAL", "atal ", "PANIC", "panic", "xception"};
        size_t start = 0u, run = 0u;
        for (size_t at = 0u; at < limit && shown < 40u; ++at) {
            const uint8_t ch = gWifiArena.va[at];
            if (ch >= 0x20u && ch < 0x7fu) {
                if (run++ == 0u) start = at;
                continue;
            }
            if (run >= 12u) {
                char txt[160];
                const size_t len = run < (sizeof(txt) - 1u) ? run : (sizeof(txt) - 1u);
                memcpy(txt, gWifiArena.va + start, len);
                txt[len] = '\0';
                for (size_t k = 0u; k < sizeof(keys) / sizeof(keys[0]); ++k) {
                    if (wifiHasSubstr(txt, keys[k])) {
                        kprintf("XGPU XWIFI RDDM +%zx: %.150s\n", start, txt);
                        ++shown;
                        break;
                    }
                }
            }
            run = 0u;
        }
    }
    kprintf("XGPU XWIFI RDDM_DONE shown=%u peak=%zu\n", shown, gWifiArena.peak);
    gWifiDrv2 = nullptr;
    gWifiDbi = nullptr;
    gWifiParf = nullptr;
    gWifiConf = nullptr;
    gWifiMhi = nullptr;
    gWifiTlmm = nullptr;
    gWifiRasRc = nullptr;
    gWifiRasEp = nullptr;
    for (;;) {
        IOSleep(60000);
    }
}

static void wifiPlatLog(int level, const char *line) {
    if (!line) return;
    static uint32_t systemErrorLogs = 0;
    if (wifiHasSubstr(line, "System error detected") &&
        __atomic_fetch_add(&systemErrorLogs, 1u, __ATOMIC_RELAXED) >= 4u) {
        return;
    }
    wifiOlCpr(line);
    if (wifiHasSubstr(line, "Disabling freq") ||
        wifiHasSubstr(line, "target_reg ") ||
        wifiHasSubstr(line, "bdf download req") ||
        wifiHasSubstr(line, "qrtr: data from") ||
        wifiHasSubstr(line, "ext irq:") ||
        wifiHasSubstr(line, "rx ce pipe ") ||
        wifiHasSubstr(line, "WMI chan scan list chan[") ||
        wifiHasSubstr(line, "mac channel [")) {
        return;
    }
    const bool imp = (level <= 4) ||
        wifiHasSubstr(line, "ol cpr:") || wifiHasSubstr(line, "htc:") ||
        wifiHasSubstr(line, "core:") || wifiHasSubstr(line, "mac:") ||
        wifiHasSubstr(line, "qmi") || wifiHasSubstr(line, "QMI") ||
        wifiHasSubstr(line, "qdss") || wifiHasSubstr(line, "ready") ||
        wifiHasSubstr(line, "READY") || wifiHasSubstr(line, "mhi") ||
        wifiHasSubstr(line, "MHI") || wifiHasSubstr(line, "htc") ||
        wifiHasSubstr(line, "wmi") || wifiHasSubstr(line, "WMI") ||
        wifiHasSubstr(line, "scan") || wifiHasSubstr(line, "stage") ||
        wifiHasSubstr(line, "bss") || wifiHasSubstr(line, "stuck") ||
        wifiHasSubstr(line, "rddm") || wifiHasSubstr(line, "RDDM") ||
        wifiHasSubstr(line, "board") || wifiHasSubstr(line, "error") ||
        wifiHasSubstr(line, "fail") || wifiHasSubstr(line, "warn") ||
        wifiHasSubstr(line, "assert") || wifiHasSubstr(line, "mac") ||
        wifiHasSubstr(line, "vdev") || wifiHasSubstr(line, "channel") ||
        wifiHasSubstr(line, "wifi:") || wifiHasSubstr(line, "pci") ||
        wifiHasSubstr(line, "calib");
    const uint32_t n = __atomic_fetch_add(const_cast<uint32_t *>(&gWifiAthLogs), 1u, __ATOMIC_RELAXED);
    const bool stationTx = wifiHasSubstr(line, "dp: Peach IPv4 ");
    static uint32_t gWifiDiagLogs = 0u;
    const bool peachDiag =
        wifiHasSubstr(line, "wifi: Peach ") ||
        wifiHasSubstr(line, "wifi: fw stats") ||
        wifiHasSubstr(line, "wifi: firmware statistics");
    const bool diagAllow = peachDiag &&
        (__atomic_fetch_add(&gWifiDiagLogs, 1u, __ATOMIC_RELAXED) < 360u);
    if (stationTx || diagAllow || (imp && n < 600u) || n < 250u) {
        const uint32_t dt = uint32_t(wifiNowMs() - gWifiStartMs);
        kprintf("XGPU XWIFI ATH[%d +%ums] %.180s\n", level, dt, line);
        if ((wifiHasSubstr(line, "wifi: Peach hw sample=1") ||
             wifiHasSubstr(line, "wifi: Peach hw sample=2") ||
             wifiHasSubstr(line, "wifi: Peach hw sample=4")) &&
            gWifiParf && gWifiDbi) {
            kprintf("XGPU XWIFI RC_STAT pm=%08x/%08x ltssm=%x/%x rp_dev=%08x rp_lnk=%08x sys=%08x mhi=%08x ns=%08x rp_aer=%08x/%08x\n",
                gWifiParf->rd(0x20u), gWifiParf->rd(0x24u),
                gWifiDbi->rd(0x728u) & 0x3fu, gWifiDbi->rd(0x72cu),
                gWifiDbi->rd(0x78u), gWifiDbi->rd(0x80u),
                gWifiParf->rd(0x00u), gWifiParf->rd(0x174u), gWifiParf->rd(0x3d4u),
                gWifiDbi->rd(0x104u), gWifiDbi->rd(0x110u));
            kprintf("XGPU XWIFI RC_STAT2 cmd=%08x mem=%08x pmem=%08x d0=%08x d1=%08x fc=%08x/%08x/%08x qsr=%08x rerr=%08x\n",
                gWifiDbi->rd(0x04u), gWifiDbi->rd(0x20u), gWifiDbi->rd(0x24u),
                gWifiDbi->rd(0x728u), gWifiDbi->rd(0x72cu),
                gWifiDbi->rd(0x730u), gWifiDbi->rd(0x734u), gWifiDbi->rd(0x738u),
                gWifiDbi->rd(0x73cu), gWifiDbi->rd(0x130u));
            kprintf("XGPU XWIFI RC_PARF2 pm1=%08x halt=%08x ints=%08x/%08x sid=%08x/%08x\n",
                gWifiParf->rd(0x28u), gWifiParf->rd(0x1a8u),
                gWifiParf->rd(0x220u), gWifiParf->rd(0x224u),
                gWifiParf->rd(0x2c00u), gWifiParf->rd(0x2054u));
            if (wifiHasSubstr(line, "wifi: Peach hw sample=1") ||
                wifiHasSubstr(line, "wifi: Peach hw sample=4")) {
                WifiMmio gcc(0x00100000ULL, 0x80000ULL);
                if (gcc.ok()) {
                    kprintf("XGPU XWIFI RC_GCC gdsc=%08x/%08x slv=%08x mstr=%08x cfg=%08x pipe=%08x anoc=%08x cnoc=%08x qtb=%08x q2a=%08x\n",
                        gcc.rd(0x6b004u), gcc.rd(0x6c000u),
                        gcc.rd(0x6b020u), gcc.rd(0x6b030u), gcc.rd(0x6b040u), gcc.rd(0x6b054u),
                        gcc.rd(0x10068u), gcc.rd(0x10058u), gcc.rd(0x1007cu), gcc.rd(0x6b01cu));
                }
            }
            wifiRasLog("RC_RAS", gWifiDbi, gWifiRasRc);
            wifiRasLog("EP_RAS", gWifiConf, gWifiRasEp);
            if (wifiHasSubstr(line, "wifi: Peach hw sample=4")) {
                uint32_t flt[8] = {};
                const int ok = (native_ufs_extra_fault != nullptr) ? native_ufs_extra_fault(flt) : 0;
                kprintf("XGPU XWIFI SMMU_FLT_S4 ok=%d gfsr=%x fsr=%x far=%08x%08x fsynr=%x bank=%u\n",
                    ok, flt[0], flt[1], flt[3], flt[2], flt[4], flt[6]);
            }
        }
    }
    if (wifiHasSubstr(line, "qmi: Peach CBC started")) {
        wifiLogLink("cbc_go");
    }
    if (wifiHasSubstr(line, "qmi: Peach CBC restarting MHI transport")) {
        wifiLogLink("cbc_off");
    }
    if (wifiHasSubstr(line, "qmi: Peach CBC power up rc=")) {
        wifiLogLink("cbc_up");
    }
    if (wifiHasSubstr(line, "Peach: keeping PCI ASPM disabled")) {
        wifiLogLink("alive");
    }
    if (wifiHasSubstr(line, "SYS_ERR written to MHICTRL")) {
        wifiSolDump();
    }
}

static void *wifiPlatAlloc(size_t n) {
    const size_t total = (n ? n : 1u) + 16u;
    uint8_t *raw = static_cast<uint8_t *>(IOMallocData(total));
    if (!raw) return nullptr;
    *reinterpret_cast<size_t *>(raw) = total;
    bzero(raw + 16u, n);
    return raw + 16u;
}
static void wifiPlatFree(void *p) {
    if (!p) return;
    uint8_t *raw = static_cast<uint8_t *>(p) - 16u;
    const size_t total = *reinterpret_cast<size_t *>(raw);
    IOFreeData(raw, total);
}

static inline void wifiDcacheClean(const void *va, size_t n) {
    if (!va || !n) return;
    uintptr_t p = reinterpret_cast<uintptr_t>(va) & ~uintptr_t(63u);
    const uintptr_t end = reinterpret_cast<uintptr_t>(va) + n;
    for (; p < end; p += 64u) {
        __asm__ volatile("dc cvac, %0" :: "r"(p) : "memory");
    }
    __asm__ volatile("dsb sy" ::: "memory");
}

static inline void wifiDcacheCleanInval(const void *va, size_t n) {
    if (!va || !n) return;
    uintptr_t p = reinterpret_cast<uintptr_t>(va) & ~uintptr_t(63u);
    const uintptr_t end = reinterpret_cast<uintptr_t>(va) + n;
    for (; p < end; p += 64u) {
        __asm__ volatile("dc civac, %0" :: "r"(p) : "memory");
    }
    __asm__ volatile("dsb sy" ::: "memory");
}

static volatile uint32_t gWifiArenaLock = 0u;
static inline void wifiArenaLock(void) {
    while (__atomic_exchange_n(&gWifiArenaLock, 1u, __ATOMIC_ACQUIRE) != 0u) {
        __asm__ volatile("yield" ::: "memory");
    }
}
static inline void wifiArenaUnlock(void) {
    __atomic_store_n(&gWifiArenaLock, 0u, __ATOMIC_RELEASE);
}

static bool wifiArenaInit(uint8_t *va, uint64_t iova, size_t bytes) {
    if (!va || !iova || bytes < (32u << 20)) return false;
    if (!gWifiArena.blocks) {
        gWifiArena.blocks = static_cast<WifiArena::Block *>(
            IOMallocData(kWifiArenaBlocks * sizeof(WifiArena::Block)));
    }
    if (!gWifiArena.blocks) return false;
    gWifiArena.va = va;
    gWifiArena.iova = iova;
    gWifiArena.bytes = bytes;
    gWifiArena.blocks[0] = {4096u, static_cast<uint32_t>(bytes - 4096u), false};
    gWifiArena.count = 1u;
    gWifiArena.used = gWifiArena.peak = 4096u;
    gWifiArena.failures = 0u;
    bzero(va, bytes);
    wifiDcacheClean(va, bytes);
    return true;
}

static void *wifiArenaAlloc(size_t n, uint64_t *bus) {
    if (!gWifiArena.va || !gWifiArena.blocks) return nullptr;
    n = (n + 63u) & ~size_t(63u);
    if (n >= 4096u) n = (n + 4095u) & ~size_t(4095u);
    uint32_t align = 64u;
    if (n >= 4096u) {
        align = 4096u;
        while (align < n && align < (32u << 20)) align <<= 1u;
    }
    wifiArenaLock();
    for (unsigned i = 0; i < gWifiArena.count; ++i) {
        WifiArena::Block &b = gWifiArena.blocks[i];
        if (b.used) continue;
        const uint32_t start = (b.off + align - 1u) & ~(align - 1u);
        const uint32_t pad = start - b.off;
        if (b.size < pad + n) continue;
        const bool tail = b.size > pad + n;
        const unsigned extra = (pad ? 1u : 0u) + (tail ? 1u : 0u);
        if (gWifiArena.count + extra > kWifiArenaBlocks) continue;
        const WifiArena::Block whole = b;
        if (extra) {
            memmove(&gWifiArena.blocks[i + extra], &gWifiArena.blocks[i],
                (gWifiArena.count - i) * sizeof(WifiArena::Block));
            gWifiArena.count += extra;
        }
        unsigned at = i;
        if (pad) { gWifiArena.blocks[at] = {whole.off, pad, false}; ++at; }
        gWifiArena.blocks[at] = {start, static_cast<uint32_t>(n), true};
        if (tail) gWifiArena.blocks[at + 1u] = {start + static_cast<uint32_t>(n), whole.size - pad - static_cast<uint32_t>(n), false};
        uint8_t *p = gWifiArena.va + start;
        gWifiArena.used += n;
        if (gWifiArena.used > gWifiArena.peak) gWifiArena.peak = gWifiArena.used;
        wifiArenaUnlock();
        bzero(p, n);
        wifiDcacheClean(p, n);
        if (bus) *bus = gWifiArena.iova + start;
        return p;
    }
    ++gWifiArena.failures;
    const size_t used = gWifiArena.used, peak = gWifiArena.peak;
    const unsigned count = gWifiArena.count, failures = gWifiArena.failures;
    wifiArenaUnlock();
    if (failures <= 8u) {
        kprintf("XGPU XWIFI DMA_FULL want=%zu used=%zu peak=%zu count=%u\n",
            n, used, peak, count);
    }
    return nullptr;
}

static void wifiArenaFree(size_t, void *p, uint64_t) {
    if (!p || !gWifiArena.va || static_cast<uint8_t *>(p) < gWifiArena.va ||
        static_cast<uint8_t *>(p) >= gWifiArena.va + gWifiArena.bytes) return;
    const uint32_t off = static_cast<uint32_t>(static_cast<uint8_t *>(p) - gWifiArena.va);
    wifiArenaLock();
    for (unsigned i = 0; i < gWifiArena.count; ++i) {
        if (gWifiArena.blocks[i].off != off || !gWifiArena.blocks[i].used) continue;
        gWifiArena.used -= gWifiArena.blocks[i].size;
        gWifiArena.blocks[i].used = false;
        if (i + 1u < gWifiArena.count && !gWifiArena.blocks[i + 1u].used) {
            gWifiArena.blocks[i].size += gWifiArena.blocks[i + 1u].size;
            memmove(&gWifiArena.blocks[i + 1u], &gWifiArena.blocks[i + 2u],
                (gWifiArena.count - i - 2u) * sizeof(WifiArena::Block));
            --gWifiArena.count;
        }
        if (i > 0u && !gWifiArena.blocks[i - 1u].used) {
            gWifiArena.blocks[i - 1u].size += gWifiArena.blocks[i].size;
            memmove(&gWifiArena.blocks[i], &gWifiArena.blocks[i + 1u],
                (gWifiArena.count - i - 1u) * sizeof(WifiArena::Block));
            --gWifiArena.count;
        }
        wifiArenaUnlock();
        return;
    }
    wifiArenaUnlock();
}

static uint64_t wifiDmaMap(void *p, size_t n, int dir) {
    if (!p || !gWifiArena.va) return 0ull;
    const uintptr_t pv = reinterpret_cast<uintptr_t>(p);
    const uintptr_t bv = reinterpret_cast<uintptr_t>(gWifiArena.va);
    if (pv < bv || pv + n > bv + gWifiArena.bytes) return 0ull;
    if (n > 0u) {
        if (dir == 2) wifiDcacheCleanInval(p, n);
        else wifiDcacheClean(p, n);
    }
    return gWifiArena.iova + uint64_t(pv - bv);
}

static void wifiDmaSync(uint64_t bus, size_t n, int dir) {
    if (gWifiArena.va && n > 0u && bus >= gWifiArena.iova &&
        (bus - gWifiArena.iova) + n <= gWifiArena.bytes) {
        const void *va = gWifiArena.va + (bus - gWifiArena.iova);
        if (dir == 1) wifiDcacheClean(va, n);
        else wifiDcacheCleanInval(va, n);
        return;
    }
    __asm__ volatile("dsb sy" ::: "memory");
}

struct WifiFwCacheSlot {
    char req[48];
    uint8_t *data;
    uint32_t size;
    bool tried;
    int err;
};
static WifiFwCacheSlot gWifiFwCache[16] = {};

static int wifiFwGet(const char *path, const uint8_t **data, size_t *size) {
    if (!path || !data || !size) return -1;
    const char *base = path;
    for (const char *c = path; *c; ++c) if (*c == '/') base = c + 1;
    const char *vfsPath = nullptr;
    if (!strcmp(base, "amss.bin") || !strcmp(base, "amss20.bin")) {
        vfsPath = "/private/var/ngpu/firmware/peach/amss20.bin";
    } else if (!strcmp(base, "m3.bin") || !strcmp(base, "phy_ucode20.elf")) {
        vfsPath = "/private/var/ngpu/firmware/peach/phy_ucode20.elf";
    } else if (!strcmp(base, "aux_ucode.bin") || !strcmp(base, "aux_ucode20.elf")) {
        vfsPath = "/private/var/ngpu/firmware/peach/aux_ucode20.elf";
    } else if (!strcmp(base, "bd_o1.elf") || !strcmp(base, "bdwlan.elf") ||
               !strcmp(base, "board-2.bin") || !strcmp(base, "board.bin") ||
               !strncmp(base, "bdwlan.", 7)) {
        vfsPath = "/private/var/ngpu/firmware/peach/bd_o1.elf";
    } else if (!strcmp(base, "qdss_trace_config.cfg") || !strcmp(base, "qdss_trace_config_v2.cfg")) {
        vfsPath = "/private/var/ngpu/firmware/peach/qdss_trace_config_v2.cfg";
    } else if (!strcmp(base, "regdb.bin")) {
        vfsPath = "/private/var/ngpu/firmware/peach/regdb.bin";
    } else if (!strcmp(base, "wlan_mac.bin")) {
        vfsPath = "/private/var/ngpu/firmware/peach/wlan_mac.bin";
    } else {
        kprintf("XGPU XWIFI FW_GET unknown=%s\n", base);
        return -1;
    }

    WifiFwCacheSlot *slot = nullptr;
    for (auto &s : gWifiFwCache) {
        if (s.tried && !strncmp(s.req, vfsPath, sizeof(s.req))) { slot = &s; break; }
    }
    if (!slot) {
        for (auto &s : gWifiFwCache) {
            if (!s.tried) {
                slot = &s;
                strlcpy(s.req, vfsPath, sizeof(s.req));
                s.tried = true;
                s.err = (xuanyuan_wifi_vfs_read != nullptr)
                    ? xuanyuan_wifi_vfs_read(vfsPath, &s.data, &s.size)
                    : -1;
                kprintf("XGPU XWIFI FW_GET req=%s -> %s err=%d size=%u\n",
                    base, vfsPath, s.err, s.size);
                break;
            }
        }
    }
    if (!slot || slot->err != 0 || !slot->data) return -1;
    *data = slot->data;
    *size = slot->size;
    return 0;
}

static int wifiCfgRead(int off, int size, uint32_t *v) {
    if (!gWifiConf || !v) return -1;
    uint32_t o = static_cast<uint32_t>(off);
    if (o & 0x80000000u) o = gWifiPcieCap + (o & 0x7fffffffu);
    if ((o & ~3u) + 4u > 0x1000u) return -1;
    const uint32_t w = gWifiConf->rd(o & ~3u);
    *v = (size == 4) ? w
        : (size == 2) ? ((w >> ((o & 2u) * 8u)) & 0xffffu)
        : ((w >> ((o & 3u) * 8u)) & 0xffu);
    return 0;
}
static int wifiCfgWrite(int off, int size, uint32_t v) {
    if (!gWifiConf) return -1;
    uint32_t o = static_cast<uint32_t>(off);
    if (o & 0x80000000u) o = gWifiPcieCap + (o & 0x7fffffffu);
    if ((o & ~3u) + 4u > 0x1000u) return -1;
    if (size == 4) {
        gWifiConf->wr(o & ~3u, v);
        return 0;
    }
    const unsigned shift = ((size == 2) ? (o & 2u) : (o & 3u)) * 8u;
    const uint32_t mask = (size == 2 ? 0xffffu : 0xffu) << shift;
    const uint32_t cur = gWifiConf->rd(o & ~3u);
    gWifiConf->wr(o & ~3u, (cur & ~mask) | ((v << shift) & mask));
    return 0;
}
static int wifiMsiTarget(uint32_t *lo, uint32_t *hi, uint32_t *data) {
    if (!gWifiMsiSinkIova) return -1;
    if (lo) *lo = gWifiMsiSinkIova;
    if (hi) *hi = 0u;
    if (data) *data = 0u;
    return 0;
}
'''
dst = dst.replace(worker_anchor, s2b_helpers + worker_anchor, 1)

# 4. Branch xwf == 3 vs xwf >= 4 right after DMA validation in xuanyuan_wifi_s1_worker
s2a_branch_anchor = (
    '        if (!dmaVa || dmaBytes < (16u << 20) || aTested == 0u || aFaults != 0u || aWrong != 0u) {\n'
    '            kprintf("XGPU XWIFI FAIL step=dma\\n");\n'
    '            goto done;\n'
    '        }\n'
)
assert dst.count(s2a_branch_anchor) == 1

s2b_branch_code = s2a_branch_anchor + r'''
        if (xwf >= 4u) {
            int addonSt4 = 0;
            for (unsigned w = 0; w < 30u; ++w) {
                addonSt4 = (&native_gpu_addon_stage != nullptr) ? native_gpu_addon_stage : 0;
                if (addonSt4 >= 1) break;
                IOSleep(500);
            }
            if (addonSt4 < 1) {
                kprintf("XGPU XWIFI FAIL step=addon-stage st=%d\n", addonSt4);
                goto done;
            }
            if (!wifiArenaInit(dmaVa, dmaIova, dmaBytes)) {
                kprintf("XGPU XWIFI FAIL step=arena-init\n");
                goto done;
            }
            {
                uint64_t par = 0ull;
                __asm__ volatile("at s1e1r, %1\n\tisb\n\tmrs %0, par_el1" : "=r"(par) : "r"(dmaVa) : "memory");
                kprintf("XGPU XWIFI DMA_PAR par=%016llx\n", (unsigned long long)par);
            }
            {
                const uint32_t wifiSlot = dmaSt & 0xffffu;
                const uint32_t wifiBank = (dmaSt >> 16) & 0xffu;
                if ((dmaSt & 0x80000000u) && wifiBank >= 2u && wifiBank < 128u && wifiSlot < 128u) {
                    WifiMmio smmu(0x15000000ULL, 0x100000ULL);
                    if (smmu.ok()) {
                        const uint32_t cbar = smmu.rd(0x1000u + 4u * wifiBank);
                        const uint32_t s2cr = smmu.rd(0xc00u + 4u * wifiSlot);
                        const uint32_t ufsCbar = smmu.rd(0x1000u + 4u * 1u);
                        kprintf("XGPU XWIFI SMMU_COH bank=%u slot=%u cbar=%x s2cr=%x ufs_cbar=%x\n",
                            wifiBank, wifiSlot, cbar, s2cr, ufsCbar);
                    }
                }
            }
            gWifiConf = &conf;
            gWifiMsiSinkIova = dmaIova;
            gWifiPcieCap = 0u;
            gWifiMsiCap = 0u;
            {
                uint32_t rpDev = 0xffffffffu, rpLnk = 0xffffffffu, rpL1ss = 0xffffffffu;
                uint32_t epDev = 0xffffffffu, epLnk = 0xffffffffu, epL1ss = 0xffffffffu;
                uint32_t cap = conf.rd(0x34u) & 0xffu;
                for (unsigned guard = 0; cap >= 0x40u && cap + 16u <= 0x1000u && guard < 48u; ++guard) {
                    const uint32_t w = conf.rd(cap);
                    const uint8_t id = uint8_t(w & 0xffu);
                    const uint8_t next = uint8_t((w >> 8) & 0xffu);
                    if (id == 0x10u) {
                        gWifiPcieCap = cap;
                        const uint32_t dev0 = conf.rd(cap + 0x08u);
                        conf.wr(cap + 0x08u, (dev0 & 0xffffu) & ~((1u << 4) | (1u << 11)));
                        epDev = conf.rd(cap + 0x08u);
                        const uint32_t lnk0 = conf.rd(cap + 0x10u);
                        conf.wr(cap + 0x10u, (lnk0 & 0xffffu) & ~(3u | (1u << 8)));
                        epLnk = conf.rd(cap + 0x10u);
                    } else if (id == 0x05u) {
                        gWifiMsiCap = cap;
                        const bool is64 = ((w >> 16) & 0x80u) != 0u;
                        conf.wr(cap + 4u, dmaIova);
                        if (is64) { conf.wr(cap + 8u, 0u); conf.wr(cap + 12u, 0u); }
                        else { conf.wr(cap + 8u, 0u); }
                        conf.wr(cap, (w & 0xffffu) | ((((w >> 16) & ~0x70u) | 0x20u | 1u) << 16));
                    }
                    cap = next;
                }
                for (uint32_t ecap = 0x100u, guard = 0u;
                     ecap >= 0x100u && ecap + 12u <= 0x1000u && guard < 32u; ++guard) {
                    const uint32_t hdr = conf.rd(ecap);
                    if (hdr == 0u || hdr == 0xffffffffu) break;
                    if ((hdr & 0xffffu) == 0x1eu) {
                        conf.wr(ecap + 8u, conf.rd(ecap + 8u) & ~0xfu);
                        epL1ss = conf.rd(ecap + 8u);
                        break;
                    }
                    ecap = (hdr >> 20) & 0xffcu;
                }
                uint32_t rpCap = dbi.rd(0x34u) & 0xffu;
                for (unsigned guard = 0; rpCap >= 0x40u && rpCap + 20u <= 0x1000u && guard < 48u; ++guard) {
                    const uint32_t w = dbi.rd(rpCap);
                    if ((w & 0xffu) == 0x10u) {
                        const uint32_t dev0 = dbi.rd(rpCap + 0x08u);
                        dbi.wr(rpCap + 0x08u, (dev0 & 0xffffu) & ~((1u << 4) | (1u << 11)));
                        rpDev = dbi.rd(rpCap + 0x08u);
                        const uint32_t lnk0 = dbi.rd(rpCap + 0x10u);
                        dbi.wr(rpCap + 0x10u, (lnk0 & 0xffffu) & ~(3u | (1u << 8)));
                        rpLnk = dbi.rd(rpCap + 0x10u);
                        break;
                    }
                    rpCap = (w >> 8) & 0xffu;
                }
                for (uint32_t ecap = 0x100u, guard = 0u;
                     ecap >= 0x100u && ecap + 12u <= 0x1000u && guard < 32u; ++guard) {
                    const uint32_t hdr = dbi.rd(ecap);
                    if (hdr == 0u || hdr == 0xffffffffu) break;
                    if ((hdr & 0xffffu) == 0x1eu) {
                        dbi.wr(ecap + 8u, dbi.rd(ecap + 8u) & ~0xfu);
                        rpL1ss = dbi.rd(ecap + 8u);
                        break;
                    }
                    ecap = (hdr >> 20) & 0xffcu;
                }
                kprintf("XGPU XWIFI PCIE_TUNING parf_pm=%08x rp_dev=%08x rp_lnk=%08x rp_l1ss=%08x ep_dev=%08x ep_lnk=%08x ep_l1ss=%08x ol=%u/%u/%u/%u\n",
                    parf.rd(0x20u), rpDev, rpLnk, rpL1ss, epDev, epLnk, epL1ss,
                    gWifiOlRails[0].votedMv, gWifiOlRails[1].votedMv, gWifiOlRails[2].votedMv, gWifiOlRails[3].votedMv);
                kprintf("XGPU XWIFI PARF_INIT sys=%08x->%08x mhi=%08x->%08x halt=%08x->%08x q2a=%08x->%08x ns=%08x->%08x rp_bar=%08x/%08x\n",
                    parfSys0, parf.rd(0x00u), parfMhi0, parf.rd(0x174u),
                    parfHalt0, parf.rd(0x1a8u), parfQ2a0, parf.rd(0x1acu),
                    parfNs0, parf.rd(0x3d4u), dbi.rd(0x10u), dbi.rd(0x14u));
                kprintf("XGPU XWIFI DBI_INIT plk=%08x lws=%08x msi=%08x misc1=%08x coh3=%08x ctl2=%08x\n",
                    dbi.rd(0x710u), dbi.rd(0x80cu), dbi.rd(0x820u), dbi.rd(0x8bcu), dbi.rd(0x8e8u), rpCtl2);
                static_assert(sizeof(WifiRasDes) == 52u, "ras des size");
            }
            WifiRasDes rasRc = {}, rasEp = {};
            wifiRasArm(&dbi, rasRc);
            wifiRasArm(&conf, rasEp);
            gWifiRasRc = &rasRc;
            gWifiRasEp = &rasEp;
            kprintf("XGPU XWIFI RAS_ARM rc=%x/%x ep=%x/%x\n",
                rasRc.at, rasRc.on, rasEp.at, rasEp.on);
            kprintf("XGPU XWIFI S2B_CAPS pcie=%x msi=%x bar=%p mapSz=%llx dma=%uMiB\n",
                gWifiPcieCap, gWifiMsiCap, mhi.va(), (unsigned long long)mapSz, dmaBytes >> 20);
            if (!gWifiPcieCap || !gWifiMsiCap || !mhi.va()) {
                kprintf("XGPU XWIFI FAIL step=caps\n");
                goto done;
            }
            wifiLogLink("caps");

            gWifiStartMs = wifiNowMs();
            static const struct nw_lx_platform plat = {
                wifiNowMs, wifiSleepMs, wifiPlatPoll, wifiPlatLog, wifiPlatHalt,
                wifiPlatAlloc, wifiPlatFree, wifiArenaAlloc, wifiArenaFree, wifiDmaMap, wifiDmaSync,
                wifiFwGet, wifiNowNs, wifiNowNs, wifiBusyDelayUs, nullptr, nullptr,
            };
            static struct nw_board board;
            board.bar = mhi.va();
            board.bar_len = size_t(mapSz);
            board.device_id = uint16_t((epId >> 16) & 0xffffu);
            board.msi_cap = uint16_t(gWifiMsiCap);
            board.irq_base = 1000;
            board.cfg_read = wifiCfgRead;
            board.cfg_write = wifiCfgWrite;
            board.msi_target = wifiMsiTarget;
            board.map_phys = nullptr;
            board.diagnostics = 0u;

            const bool systemInterface = xwf == 5u;
            if (systemInterface && !xuanyuan_wifi_publish_net) {
                kprintf("XGPU XWIFI IF unavailable\n");
                goto done;
            }
            static const struct nw_control_transport ctrlTransport = {
                nullptr, wifiCtrlSend, wifiCtrlWake,
            };
            // cfg80211 binds the transport during startup even without a private client.
            const int ctrlSetRc = nw_wifi_control_transport_set(&ctrlTransport);
            kprintf("XGPU XWIFI CTRL_SET rc=%d\n", ctrlSetRc);
            if (ctrlSetRc != NW_CONTROL_OK) goto done;
            gWifiMhi = &mhi;
            nw_wifi_set_platform(&plat);
            const int startRc = nw_wifi_start(&plat, &board);
            nw_wifi_irq_mode(0);
            kprintf("XGPU XWIFI START rc=%d stage=%u err=%d scans=%u bss=%u\n",
                startRc, nw_wifi_stats.stage, nw_wifi_stats.last_err,
                nw_wifi_stats.scans, nw_wifi_stats.bss_seen);
            wifiLogLink("start");
            wifiLogMhiBar("start");
            if (startRc != 0) {
                uint32_t flt[8] = {};
                const int ok = (native_ufs_extra_fault != nullptr) ? native_ufs_extra_fault(flt) : 0;
                kprintf("XGPU XWIFI START_FAIL rc=%d smmu ok=%d gfsr=%x fsr=%x far=%08x%08x fsynr=%x bank=%u\n",
                    startRc, ok, flt[0], flt[1], flt[3], flt[2], flt[4], flt[6]);
                goto done;
            }

            bool ctrlAttached = false;
            bool infoSent = false;
            bool channelsRequested = false;
            bool scanSweepFinished = false;
            bool scanInFlight = false;
            bool smmuLogged = false;
            bool publishAttempted = false;
            unsigned lastSystemScans = 0u;
            uint64_t ctrlSession = 0ull;
            int nextChannel = 0;
            int scansCompleted = 0;
            uint32_t scanFrequency = 0u;
            uint64_t scanDeadline = 0ull;
            uint64_t nextScanAt = 0ull;
            uint64_t nextStatMs = wifiNowMs() + 3000ull;
            uint64_t busySinceUs = 0ull;
            unsigned nextDiagPacket = 0u;
            size_t nextDiagOffset = 0u;
            uint64_t nextDiagAt = 0ull;
            for (unsigned iter = 0u;; ++iter) {
                const uint64_t t0 = wifiNowNs();
                const int busy = nw_wifi_step();
                const uint64_t t1 = wifiNowNs();
                if (!busy) {
                    busySinceUs = 0ull;
                    IOSleep(scanSweepFinished ? 20u : 2u);
                } else {
                    busySinceUs += (t1 - t0) / 1000ull;
                    if (busySinceUs >= 2000ull) {
                        busySinceUs = 0ull;
                        IOSleep(1);
                    }
                }
                const uint64_t nowMs = wifiNowMs();
                if (nowMs >= nextDiagAt) {
                    nextDiagAt = nowMs + 200u;
                    wifiLogDiagChunk(nextDiagPacket, nextDiagOffset);
                }
                if (nw_wifi_stats.stage >= 4u && !ctrlAttached) {
                    wifiLogLink("stage4");
                    wifiLogMhiBar("stage4");
                    const int arc = nw_wifi_control_attach(&ctrlSession);
                    ctrlAttached = (arc == 0);
                    kprintf("XGPU XWIFI CTRL_ATTACH rc=%d sess=%llu\n", arc, (unsigned long long)ctrlSession);
                    if (ctrlAttached && !infoSent) {
                        infoSent = true;
                        const int irc = wifiSendCtrlReq(NW_CONTROL_INFO, ctrlSession, 0ull);
                        kprintf("XGPU XWIFI CTRL_INFO_REQ rc=%d\n", irc);
                    }
                }
                const uint64_t curGen = __atomic_load_n(&gWifiCtrlGen, __ATOMIC_ACQUIRE);
                if (systemInterface && curGen != 0ull && !publishAttempted) {
                    publishAttempted = true;
                    const int publishRc = xuanyuan_wifi_publish_net();
                    kprintf("XGPU XWIFI IF_PUBLISH rc=%d\n", publishRc);
                }
                // The Settings interface submits scans through wifid. The
                // private diagnostic sweep is for the standalone probe modes.
                if (!systemInterface && curGen != 0ull && !channelsRequested && nowMs >= nextScanAt) {
                    const int rc = wifiSendCtrlReq(NW_CONTROL_GET_CHANNELS, ctrlSession, curGen);
                    kprintf("XGPU XWIFI CTRL_CHANNELS_REQ rc=%d\n", rc);
                    channelsRequested = (rc == 0);
                    nextScanAt = nowMs + 250u;
                }
                const int channelCount = __atomic_load_n(&gWifiProbeChannelCount, __ATOMIC_ACQUIRE);
                if (!systemInterface && !scanSweepFinished && channelCount >= 0) {
                    const int result = __atomic_exchange_n(&gWifiScanResult, -1, __ATOMIC_ACQ_REL);
                    if (scanInFlight && (result >= 0 || nowMs >= scanDeadline)) {
                        const int status = result >= 0 ? result : NW_CONTROL_TIMED_OUT;
                        kprintf("XGPU XWIFI SCAN_CHANNEL_DONE freq=%u status=%d\n", scanFrequency, status);
                        if (status == NW_CONTROL_OK) ++scansCompleted;
                        scanInFlight = false;
                        nextScanAt = nowMs + 250u;
                    }
                    if (!scanInFlight && nextChannel == channelCount) {
                        kprintf("XGPU XWIFI SCAN_SWEEP_DONE channels=%d completed=%d\n",
                            channelCount, scansCompleted);
                        wifiLogScanBss();
                        scanSweepFinished = true;
                    } else if (!scanInFlight && nowMs >= nextScanAt) {
                        scanFrequency = gWifiProbeChannels[nextChannel++];
                        const int rc = wifiSendCtrlReq(NW_CONTROL_SCAN, ctrlSession, curGen, scanFrequency);
                        kprintf("XGPU XWIFI SCAN_CHANNEL_REQ freq=%u rc=%d\n", scanFrequency, rc);
                        scanInFlight = (rc == 0);
                        scanDeadline = nowMs + 25000u;
                        nextScanAt = nowMs + 250u;
                    }
                }
                if (nowMs >= nextStatMs) {
                    nextStatMs = nowMs + 5000ull;
                    if (systemInterface && nw_wifi_stats.scans != lastSystemScans) {
                        lastSystemScans = nw_wifi_stats.scans;
                        wifiLogScanBss();
                    }
                    kprintf("XGPU XWIFI STAT t=%ums stage=%u scans=%u bss=%u err=%d dma=%zuK/%zuK fail=%u where=%llu/%llx/%llu\n",
                        uint32_t(nowMs - gWifiStartMs), nw_wifi_stats.stage, nw_wifi_stats.scans,
                        nw_wifi_stats.bss_seen, nw_wifi_stats.last_err,
                        gWifiArena.used >> 10, gWifiArena.peak >> 10, gWifiArena.failures,
                        (unsigned long long)nw_wifi_where[0], (unsigned long long)nw_wifi_where[1],
                        (unsigned long long)nw_wifi_where[2]);
                    if (!smmuLogged && (nw_wifi_stats.last_err != 0 || (nowMs - gWifiStartMs) >= 25000ull)) {
                        smmuLogged = true;
                        if (native_ufs_wifi_dma_observe && (native_ufs_extra_stream & 0x80000000u))
                            native_ufs_wifi_dma_observe();
                        uint32_t flt[8] = {};
                        const int ok = (native_ufs_extra_fault != nullptr) ? native_ufs_extra_fault(flt) : 0;
                        kprintf("XGPU XWIFI SMMU_FLT ok=%d gfsr=%x fsr=%x far=%08x%08x fsynr=%x sctlr=%x bank=%u\n",
                            ok, flt[0], flt[1], flt[3], flt[2], flt[4], flt[5], flt[6]);
                    }
                }
            }
            goto done;
        }
'''
dst = dst.replace(s2a_branch_anchor, s2b_branch_code, 1)

# 5. Wire gWifiDrv2 + gWifiOlRails[] initialization after CmdDb lookup, and clear at done:
vrms_anchor = (
    '    for (auto &r : vrms) {\n'
    '        r.rc = Sm8750CmdDbVrm(db, r.name, &r.addr);\n'
    '    }\n'
)
assert dst.count(vrms_anchor) == 1
dst = dst.replace(
    vrms_anchor,
    vrms_anchor +
    '    gWifiDrv2 = &drv2Win;\n'
    '    for (auto &ol : gWifiOlRails) {\n'
    '        ol.addr = 0u;\n'
    '        ol.votedMv = ol.minMv;\n'
    '        for (const auto &r : vrms) {\n'
    '            if (!strcmp(r.name, ol.name) && r.rc == Sm8750RpmhOk) ol.addr = r.addr;\n'
    '        }\n'
    '    }\n',
    1,
)

done_anchor = 'done:\n    kprintf("XGPU XWIFI S1 DONE\\n");\n'
assert dst.count(done_anchor) == 1
dst = dst.replace(
    done_anchor,
    'done:\n    gWifiDrv2 = nullptr;\n    gWifiDbi = nullptr;\n    gWifiParf = nullptr;\n    gWifiConf = nullptr;\n    gWifiMhi = nullptr;\n    gWifiTlmm = nullptr;\n    gWifiRasRc = nullptr;\n    gWifiRasEp = nullptr;\n    kprintf("XGPU XWIFI S1 DONE\\n");\n',
    1,
)

# Vote for the shared antenna switch's 1.8 V supply in the Stage 2B probe.
antenna_anchor = '    IOFree(db, sizeof(Sm8750CmdDb));\n    db = nullptr;\n'
assert dst.count(antenna_anchor) == 1
dst = dst.replace(
    antenna_anchor,
    '    uint32_t antennaVrm = 0u;\n'
    '    const int antennaLookup = xwf >= 4u ? Sm8750CmdDbVrm(db, "ldok6", &antennaVrm) : 0;\n'
    + antenna_anchor,
    1,
)
rpmh_log = '        kprintf("XGPU XWIFI RPMH vrm_fail=%d bcm_fail=%d\\n", vrmFail, bcmFail);\n'
assert dst.count(rpmh_log) == 1
dst = dst.replace(
    rpmh_log,
    rpmh_log +
    '        if (xwf >= 4u) {\n'
    '            int rc = antennaLookup;\n'
    '            if (rc == Sm8750RpmhOk && antennaVrm) {\n'
    '                const Sm8750RpmhCmd cmds[] = {\n'
    '                    {antennaVrm, 1800u}, {antennaVrm + 8u, 7u}, {antennaVrm + 4u, 1u},\n'
    '                };\n'
    '                Sm8750RpmhResult res = {};\n'
    '                rc = Sm8750RpmhWriteActive(&drv2Io, cmds, 3u, 7u, &res);\n'
    '            }\n'
    '            kprintf("XGPU XWIFI ANT_SHARE addr=%x mv=1800 rc=%d\\n", antennaVrm, rc);\n'
    '            for (const auto &r : vrms) {\n'
    '                if (r.isClk || r.mode != 0u || r.rc != Sm8750RpmhOk || !r.addr) continue;\n'
    '                uint32_t mv = r.mv;\n'
    '                for (auto &ol : gWifiOlRails) {\n'
    '                    if (!strcmp(ol.name, r.name)) { mv = ol.minMv; break; }\n'
    '                }\n'
    '                const Sm8750RpmhCmd buckCmds[3] = {{r.addr + 0u, mv}, {r.addr + 8u, 7u}, {r.addr + 4u, 1u}};\n'
    '                Sm8750RpmhResult mres = {};\n'
    '                const int mrc = Sm8750RpmhWriteActive(&drv2Io, buckCmds, 3u, 7u, &mres);\n'
    '                if (mrc != Sm8750RpmhOk) {\n'
    '                    for (auto &ol : gWifiOlRails) {\n'
    '                        if (!strcmp(ol.name, r.name)) { ol.votedMv = 0u; break; }\n'
    '                    }\n'
    '                }\n'
    '                kprintf("XGPU XWIFI BUCK_NPM name=%s mv=%u rc=%d\\n", r.name, mv, mrc);\n'
    '            }\n'
    '        }\n',
    1,
)

# Match the stock cnss-peach wiring for the AOP's WLAN power-domain controller.
rpmh_header = '#include "Sm8750Rpmh.h"'
assert dst.count(rpmh_header) == 2
dst = dst.replace(
    '''if '#include "Sm8750Rpmh.h"' not in probe_text:
    probe_text = probe_text.replace(inc_anchor, inc_anchor + '#include "Sm8750Rpmh.h"\\n', 1)
''',
    '''if '#include "Sm8750Rpmh.h"' not in probe_text:
    probe_text = probe_text.replace(inc_anchor, inc_anchor + '#include "Sm8750Rpmh.h"\\n#include "Sm8750AossQmp.h"\\n', 1)
''',
    1,
)
wifi_pdc_helper = r'''
static void wifiSetupRfPowerRequests(const WifiMmio &tlmm) {
    // xuanyuan stock device tree: cnss-peach qcom,pdc_init_table and qcom,qmp.
    static constexpr const char *messages[] = {
        "{class: wlan_pdc, ss: rf, res: s5f.m, enable: 1}",
        "{class: wlan_pdc, ss: rf, res: s5f.v, enable: 1}",
        "{class: wlan_pdc, ss: rf, res: s5f.v, upval: 952}",
        "{class: wlan_pdc, ss: rf, res: s5f.v, dwnval: 952}",
    };
    WifiMmio msgram(0x0c300000ULL, Sm8750AossQmpMsgramBytes);
    WifiMmio ipcc(0x00406000ULL, 0x1000ULL);
    if (!msgram.ok() || !ipcc.ok()) {
        kprintf("XGPU XWIFI WLAN_PDC map msg=%d ipcc=%d\n", msgram.ok(), ipcc.ok());
        return;
    }

    const Sm8750AossQmpIo qmpMsgram = {&msgram, WifiMmio::ioRead, WifiMmio::ioWrite, WifiMmio::ioDelay};
    const Sm8750AossQmpIo qmpIpcc = {&ipcc, WifiMmio::ioRead, WifiMmio::ioWrite, WifiMmio::ioDelay};
    Sm8750AossQmp qmp = {};
    Sm8750AossQmpInit(&qmp, &qmpMsgram, Sm8750AossQmpMsgramBytes, &qmpIpcc);
    int rc = Sm8750AossQmpOpen(&qmp);
    unsigned sent = 0;
    if (rc == Sm8750AossQmpOk) {
        for (const char *message : messages) {
            rc = Sm8750AossQmpSend(&qmp, message);
            if (rc != Sm8750AossQmpOk) break;
            ++sent;
        }
    }
    kprintf("XGPU XWIFI WLAN_PDC rc=%d sent=%u step=%u reg=%x value=%x\n",
        rc, sent, qmp.step, qmp.reg, qmp.value);
    if (rc != Sm8750AossQmpOk) return;

    static constexpr unsigned pins[] = {18u, 19u};
    for (unsigned pin : pins) {
        const uint32_t reg = 0x1000u * pin;
        const uint32_t cfg = tlmm.rd(reg);
        const uint32_t intr = tlmm.rd(reg + 8u);
        if (!(intr & (1u << 6))) {
            kprintf("XGPU XWIFI RF_REQ pin=%u no_pdc_line intr=%x\n", pin, intr);
            continue;
        }
        const uint32_t selectFunction = (cfg & ~((0xfu << 2) | (1u << 9) | (1u << 12))) | (1u << 2);
        wifiTlmmPin(tlmm, pin, selectFunction, -1);
        tlmm.wr(reg + 8u, intr | (1u << 7));
        kprintf("XGPU XWIFI RF_REQ pin=%u cfg=%x intr=%x\n", pin, tlmm.rd(reg), tlmm.rd(reg + 8u));
    }
}

'''
wifi_pdc_anchor = 'static void xuanyuan_wifi_s1_worker(void *, wait_result_t) {\n'
assert dst.count(wifi_pdc_anchor) == 1
dst = dst.replace(wifi_pdc_anchor, wifi_pdc_helper + wifi_pdc_anchor, 1)

# 6. Wire gWifiTlmm, coex_idle, noclkgate, and gWifiDbi
tlmm_anchor = '    if (xwf < 2u) goto done;\n\n    wifiTlmmPin(tlmm, 102u, 1u | (1u << 9), 0);\n'
assert dst.count(tlmm_anchor) == 1
dst = dst.replace(
    tlmm_anchor,
    '    if (xwf < 2u) goto done;\n'
    '    gWifiTlmm = &tlmm;\n'
    '    if (xwf >= 4u) wifiSetupRfPowerRequests(tlmm);\n\n'
    '    wifiTlmmPin(tlmm, 149u, 1u << 9, 1);\n'
    '    wifiTlmmPin(tlmm, 151u, 1u << 9, 1);\n'
    '    wifiTlmmPin(tlmm, 148u, 3u, -1);\n'
    '    wifiTlmmPin(tlmm, 150u, 3u, -1);\n'
    '    wifiTlmmPin(tlmm, 102u, 1u | (1u << 9), 0);\n',
    1,
)

noclk_anchor = '    gcc.wr(0x52000u, gcc.rd(0x52000u) | (1u << 11) | (1u << 12) | (1u << 19) | (1u << 22));\n'
assert dst.count(noclk_anchor) == 1
dst = dst.replace(
    noclk_anchor,
    '    gcc.wr(0x52000u, gcc.rd(0x52000u) | (1u << 11) | (1u << 12) | (1u << 19) | (1u << 20) | (1u << 22));\n'
    '    gcc.wr(0x10050u, gcc.rd(0x10050u) & ~2u);\n'
    '    gcc.wr(0x10068u, gcc.rd(0x10068u) & ~2u);\n'
    '    gcc.wr(0x6b018u, gcc.rd(0x6b018u) & ~2u);\n'
    '    gcc.wr(0x6b020u, gcc.rd(0x6b020u) & ~2u);\n'
    '    gcc.wr(0x6b030u, gcc.rd(0x6b030u) & ~2u);\n'
    '    gcc.wr(0x6b040u, gcc.rd(0x6b040u) & ~2u);\n'
    '    IODelay(50);\n'
    '    kprintf("XGPU XWIFI NOC_CG axicg=%x ahbcg=%x slv=%x mstr=%x cfg=%x anoc_ahb=%x\\n",\n'
    '        gcc.rd(0x10068u), gcc.rd(0x6b018u), gcc.rd(0x6b020u),\n'
    '        gcc.rd(0x6b030u), gcc.rd(0x6b040u), gcc.rd(0x10050u));\n',
    1,
)

dbi_anchor = '        if (!parf.ok() || !phy.ok() || !dbi.ok()) {\n            kprintf("XGPU XWIFI FAIL step=parf-phy-dbi-map\\n");\n            goto done;\n        }\n'
assert dst.count(dbi_anchor) == 1
dst = dst.replace(dbi_anchor, dbi_anchor + '        gWifiDbi = &dbi;\n        gWifiParf = &parf;\n', 1)
parf_pm_anchor = (
    '        parf.wr(0x00u, parf.rd(0x00u) & ~(1u << 29));\n'
    '        parf.wr(0x174u, parf.rd(0x174u) | (1u << 4));\n'
    '        parf.wr(0x20u, parf.rd(0x20u) & ~(1u << 5));\n'
    '        parf.wr(0x1a8u, parf.rd(0x1a8u) | (1u << 31));\n'
)
assert dst.count(parf_pm_anchor) == 1
dst = dst.replace(
    parf_pm_anchor,
    '        const uint32_t parfSys0 = parf.rd(0x00u);\n'
    '        const uint32_t parfMhi0 = parf.rd(0x174u);\n'
    '        const uint32_t parfHalt0 = parf.rd(0x1a8u);\n'
    '        const uint32_t parfQ2a0 = parf.rd(0x1acu);\n'
    '        const uint32_t parfNs0 = parf.rd(0x3d4u);\n'
    '        parf.wr(0x00u, parfSys0 & ~(1u << 29));\n'
    '        parf.wr(0x174u, parfMhi0 | (1u << 4));\n'
    '        parf.wr(0x20u, parf.rd(0x20u) & ~(1u << 5));\n'
    '        parf.wr(0x1a8u, parfHalt0 | (1u << 31));\n',
    1,
)
rp_bar_anchor = (
    '        const uint32_t rpId = dbi.rd(0x00u);\n'
    '        dbi.wr(0x18u, 0x00010100u);\n'
    '        dbi.wr(0x04u, dbi.rd(0x04u) | 6u);\n'
)
assert dst.count(rp_bar_anchor) == 1
dst = dst.replace(
    rp_bar_anchor,
    '        const uint32_t rpId = dbi.rd(0x00u);\n'
    '        dbi.wr(0x10u, 0u);\n'
    '        dbi.wr(0x14u, 0u);\n'
    '        dbi.wr(0x18u, 0x00010100u);\n'
    '        dbi.wr(0x30u, 0x0000ffffu);\n'
    '        dbi.wr(0x1cu, 0x000000f0u);\n'
    '        dbi.wr(0x30u, 0u);\n'
    '        dbi.wr(0x2cu, 0u);\n'
    '        dbi.wr(0x24u, 0x0000fff0u);\n'
    '        dbi.wr(0x28u, 0u);\n'
    '        dbi.wr(0x04u, dbi.rd(0x04u) | 6u);\n'
    '        uint32_t rpCtl2 = 0xffffffffu;\n'
    '        {\n'
    '            uint32_t rpCapPre = dbi.rd(0x34u) & 0xfcu;\n'
    '            for (unsigned guard = 0; rpCapPre >= 0x40u && rpCapPre < 0x100u && guard < 16u; ++guard) {\n'
    '                const uint32_t w = dbi.rd(rpCapPre);\n'
    '                if ((w & 0xffu) == 0x10u) {\n'
    '                    dbi.wr(rpCapPre + 0x30u, (dbi.rd(rpCapPre + 0x30u) & ~0xfu) | 2u);\n'
    '                    rpCtl2 = dbi.rd(rpCapPre + 0x30u);\n'
    '                    break;\n'
    '                }\n'
    '                rpCapPre = (w >> 8) & 0xfcu;\n'
    '            }\n'
    '        }\n',
    1,
)

# 7. Add the Settings interaction replay to the boot-arg-gated diagnostic thread.
replay_patch = r'''
def replace_probe(old, new):
    global probe_text
    assert probe_text.count(old) == 1, old
    probe_text = probe_text.replace(old, new, 1)

include_anchor = '#include "XuanyuanGpuInputs.h"\n'
replace_probe(include_anchor, include_anchor + '#include "TouchCommV1.h"\n')
replace_probe(
    'constexpr unsigned StackshotBlock = 4096;\n',
    'constexpr unsigned StackshotBlock = 4096;\n'
    'constexpr uint64_t StackshotFlags = STACKSHOT_KCDATA_FORMAT | STACKSHOT_THREAD_WAITINFO |\n'
    '    STACKSHOT_SAVE_LOADINFO | STACKSHOT_GET_DQ | STACKSHOT_TRYLOCK | STACKSHOT_NO_IO_STATS;\n',
)
replace_probe(
    '    const uint64_t flags = STACKSHOT_KCDATA_FORMAT | STACKSHOT_THREAD_WAITINFO |\n'
    '        STACKSHOT_SAVE_LOADINFO | STACKSHOT_GET_DQ | STACKSHOT_TRYLOCK | STACKSHOT_NO_IO_STATS;\n',
    '',
)
replace_probe('        flags, 0, 0, &bytes);\n', '        StackshotFlags, 0, 0, &bytes);\n')
replace_probe(
    'static_assert(sizeof(StackshotHeader) == StackshotBlock, "stackshot block layout");\n',
    'static_assert(sizeof(StackshotHeader) == StackshotBlock, "stackshot block layout");\n'
    '// The normal stackshot mode and Settings replay are mutually exclusive.\n'
    'alignas(StackshotBlock) StackshotHeader xy_stackshot_header;\n',
)
replace_probe(
    '    alignas(StackshotBlock) static StackshotHeader header;\n',
    '    auto &header = xy_stackshot_header;\n',
)
replace_probe(
    'int xy_stackshot_persist(StackshotHeader &header, const uint8_t *buffer, unsigned slot)\n',
    'int xy_stackshot_persist(StackshotHeader &header, const uint8_t *buffer, unsigned base)\n',
)
replace_probe('    const unsigned base = StackshotBase + slot * StackshotStride;\n', '')
replace_probe(
    '        persist = xy_stackshot_persist(header, buffer, phase);\n',
    '        persist = xy_stackshot_persist(header, buffer, StackshotBase + phase * StackshotStride);\n',
)
replace_probe(
    'static int xy_shot_write(unsigned slot)\n'
    '{\n'
    '    if (slot == 0 && xy_stackshot_mode()) return -7;\n'
    '    if (!native_ufs_log_write || !native_ufs_log_sync) return -1;\n'
    '    if (slot > 2u) return -6;\n',
    'static int xy_shot_write_at(unsigned scale, uint64_t headerBase)\n'
    '{\n'
    '    if (!native_ufs_log_write || !native_ufs_log_sync) return -1;\n',
)
replace_probe(
    '    static const unsigned scaleOf[3] = {1u, 2u, 4u};\n'
    '    static const uint64_t headerBaseOf[3] = {2048ull, 6548ull, 7679ull};\n'
    '    static const uint64_t pixelBaseOf[3] = {2049ull, 6549ull, 7680ull};\n'
    '    const unsigned scale = scaleOf[slot];\n'
    '    const uint64_t headerBase = headerBaseOf[slot];\n'
    '    const uint64_t pixelBase = pixelBaseOf[slot];\n',
    '    const uint64_t pixelBase = headerBase + 1u;\n',
)
replace_probe(
    '    const uint64_t pixelBlocks = hdr.bytes / 4096ull;\n'
    '    if (!native_ufs_log_write(headerBase, 1, &hdr)) return -4;\n',
    '    const uint64_t pixelBlocks = (hdr.bytes + 4095u) / 4096u;\n'
    '    const uint64_t pixelCount = hdr.bytes / sizeof(uint32_t);\n'
    '    // The rolling logger can already own the window. Each write also checks its bounds.\n'
    '    if (blocks && pixelBase + pixelBlocks > blocks) return -4;\n',
)
replace_probe(
    '                if (scale == 1u) {\n',
    '                if (index >= pixelCount) {\n'
    '                    value = 0u;\n'
    '                } else if (scale == 1u) {\n',
)
replace_probe(
    '    native_ufs_log_sync();\n'
    '    return 0;\n'
    '}\n\n'
    'extern "C" int xuanyuan_shot_quarter(void)\n',
    '    if (!native_ufs_log_sync() || !native_ufs_log_write(headerBase, 1, &hdr)) return -4;\n'
    '    return native_ufs_log_sync() ? 0 : -4;\n'
    '}\n\n'
    'static int xy_shot_write(unsigned slot)\n'
    '{\n'
    '    if (slot > 2u) return -6;\n'
    '    if (slot == 0 && xy_stackshot_mode()) return -7;\n'
    '    static constexpr unsigned scales[] = {1u, 2u, 4u};\n'
    '    static constexpr uint64_t block[] = {2048u, 6548u, 7679u};\n'
    '    return xy_shot_write_at(scales[slot], block[slot]);\n'
    '}\n\n'
    'extern "C" int xuanyuan_shot_quarter(void)\n',
)
replay_code = Path("/mnt/f/UniXNU/work-bh547/settings-ui-replay.inc").read_text()
replay_anchor = 'static void xy_diag_show(unsigned tick)\n'
replace_probe(replay_anchor, replay_code + '\n' + replay_anchor)
replace_probe(fix_call, fix_call + '        xy_ui_replay_tick(tick);\n')
'''
probe_write = (
    'probe_text = probe_text.replace(fix_call, fix_call + wifi_hook, 1)\n'
    'probe_path.write_text(probe_text, newline="\\n")\n'
)
assert dst.count(probe_write) == 1
dst = dst.replace(probe_write, replay_patch + '\n' + probe_write, 1)
dst = dst.replace(
    'probe_text = probe_text.replace(fix_call, fix_call + wifi_hook, 1)\n',
    'wifi_hook = ("        const bool earlyWifi = tick >= 5u && [] {\\n"\n'
    '    "            uint32_t mode = 0;\\n"\n'
    '    "            return PE_parse_boot_argn(\\"xwf\\", &mode, sizeof(mode)) && mode == 5u;\\n"\n'
    '    "        }();\\n" + wifi_hook.replace("if (tick == 8u)",\n'
    '    "if (earlyWifi || xy_ui_stress_finished || tick == 8u)", 1))\n'
    'replay_call = fix_call + "        xy_ui_replay_tick(tick);\\n"\n'
    'replace_probe(replay_call, replay_call + wifi_hook)\n',
    1,
)

# Restore edge-origin information on this board's own touchscreen event service.
edge_patch = r'''
python3 - "$BTN" "$M/s3910-edge-events.inc" <<'PY'
from pathlib import Path
import sys

source, include = map(Path, sys.argv[1:])
text = source.read_text()
imports = '#include <pexpert/pexpert.h>\n'
primed = '    bool touchPrimed = false;\n'
submit = '        uint8_t report[TOUCH_HID_REPORT_BYTES] = {};\n'
assert text.count(imports) == text.count(primed) == text.count(submit) == 1
text = text.replace(imports, imports + '\n' + include.read_text() + '\n', 1)
text = text.replace(primed, primed + '    bool touchEdgeInstallAttempted = false;\n', 1)
text = text.replace(submit, """        if (!__atomic_exchange_n(&touchEdgeInstallAttempted, true, __ATOMIC_ACQ_REL)) {
            installTouchEdges(eventDriver);
        }
""" + submit, 1)
source.write_text(text, newline='\n')
PY
'''
assert dst.count(new_cand) == 1
dst = dst.replace(new_cand, edge_patch + '\n' + new_cand, 1)

# Instrument fatal UI signals using the same build overlay.
lifecycle = r'''
XNU_SOURCE="${SYSCALLS%/bsd/dev/arm/systemcalls.c}"
KERN_EXIT="$XNU_SOURCE/bsd/kern/kern_exit.c"
KERN_SIG="$XNU_SOURCE/bsd/kern/kern_sig.c"
UI_BACKUP=$(mktemp -d /tmp/xuanyuan-ui-src.XXXXXXXX)
cp "$KERN_EXIT" "$KERN_SIG" "$UI_BACKUP/"
reset_ui_objects() {
    for name in kern_exit kern_sig; do
        rm -f "$OBJ_BSD/DEVELOPMENT/$name.o" "$OBJ_BSD/DEVELOPMENT/$name.o.json" "$OBJ_BSD/DEVELOPMENT/$name.d"
    done
}
restore_with_ui() {
    cp "$UI_BACKUP/kern_exit.c" "$KERN_EXIT"
    cp "$UI_BACKUP/kern_sig.c" "$KERN_SIG"
    cmp "$UI_BACKUP/kern_exit.c" "$KERN_EXIT"
    cmp "$UI_BACKUP/kern_sig.c" "$KERN_SIG"
    reset_ui_objects
    rm -f "$UI_BACKUP/kern_exit.c" "$UI_BACKUP/kern_sig.c"
    rmdir "$UI_BACKUP"
    restore_all
}
trap restore_with_ui EXIT
python3 -B "$M/patch-ui-lifecycle.py" "$KERN_EXIT" "$KERN_SIG" "$SYSCALLS"
reset_ui_objects
'''
restore_anchor = 'trap restore_all EXIT\n'
assert dst.count(restore_anchor) == 1
dst = dst.replace(restore_anchor, restore_anchor + lifecycle, 1)

pageflip = r'''
if [[ "${PAGE_FLIP_BUILD:-0}" == 1 ]]; then
    python3 -B "$M/patch-gop-pageflip.py" "$DISP" "$PROBE" "$XBL"
fi
'''
assert dst.count(new_cand) == 1
dst = dst.replace(new_cand, pageflip + '\n' + new_cand, 1)

assert dst.count(ext_anchor) == 1
dst = dst.replace(ext_anchor, ext_anchor + r'''extern "C" int native_ufs_wifi_dma_prepare(uint32_t command) __attribute__((weak_import));
extern "C" void native_ufs_wifi_dma_observe(void) __attribute__((weak_import));
extern "C" int native_ufs_wifi_dma_failed(void) __attribute__((weak_import));
''', 1)
bar_probe = '        conf.wr(0x10u, 0xffffffffu);\n'
assert dst.count(bar_probe) == 1
dst = dst.replace(bar_probe, r'''        const bool translatedDma = xwf >= 3u && native_ufs_wifi_dma_prepare != nullptr;
        if (translatedDma) {
            const uint32_t command = conf.rd(0x04u);
            if (command == 0xffffffffu) goto done;
            conf.wr(0x04u, (command & 0xffffu) & ~4u);
            if (conf.rd(0x04u) & 4u) {
                kprintf("XGPU XWIFI FAIL step=dma-bus-master-off\n");
                goto done;
            }
        }
''' + bar_probe, 1)
bus_master = '        conf.wr(0x04u, conf.rd(0x04u) | 6u);\n'
assert dst.count(bus_master) == 1
dst = dst.replace(bus_master, r'''        if (translatedDma) {
            const int rc = native_ufs_wifi_dma_prepare(conf.rd(0x04u));
            if (rc) {
                kprintf("XGPU XWIFI FAIL step=isolated-dma rc=%d\n", rc);
                goto done;
            }
            conf.wr(0x04u, (conf.rd(0x04u) & 0xffffu) | 6u);
            if ((conf.rd(0x04u) & 6u) != 6u) {
                kprintf("XGPU XWIFI FAIL step=dma-bus-master-on\n");
                goto done;
            }
        } else {
''' + bus_master + '        }\n', 1)
old_dma_gate = '        if (!dmaVa || dmaBytes < (16u << 20) || aTested == 0u || aFaults != 0u || aWrong != 0u) {\n'
assert dst.count(old_dma_gate) == 1
dst = dst.replace(old_dma_gate, r'''        const bool dmaReady = translatedDma ? (dmaSt & 0x80000000u) && dmaIova != dmaPa :
                              aTested != 0u && aFaults == 0u && aWrong == 0u;
        if (!dmaVa || dmaBytes < (16u << 20) || !dmaReady) {
''', 1)

wifi_loop = '            for (unsigned iter = 0u;; ++iter) {\n                const uint64_t t0 = wifiNowNs();\n'
assert dst.count(wifi_loop) == 1
dst = dst.replace(wifi_loop, r'''            if (translatedDma) {
                const int scanRc = nw_wifi_scan(nullptr, 0);
                kprintf("XGPU XWIFI DMA_SCAN rc=%d\n", scanRc);
            }
    for (unsigned iter = 0u;; ++iter) {
                if (translatedDma && native_ufs_wifi_dma_failed != nullptr && native_ufs_wifi_dma_failed()) {
                    const uint32_t command = conf.rd(0x04u);
                    conf.wr(0x04u, (command & 0xffffu) & ~4u);
                    uint32_t flt[8] = {};
                    const int ok = native_ufs_extra_fault(flt);
                    kprintf("XGPU XWIFI DMA_QUARANTINE bme=%u status=%d global=%x fsr=%x far=%08x%08x bank=%u\n",
                            !!(conf.rd(0x04u) & 4u), ok, flt[0], flt[1], flt[3], flt[2], flt[6]);
                    // Keep the MMIO and every DMA buffer owned after a fault.
                    for (;;) IOSleep(1000);
                }
                const uint64_t t0 = wifiNowNs();
''', 1)

out_path = Path('/mnt/f/UniXNU/work-bh547/01-rebuild-wifi-s2b.sh')
out_path.write_text(dst, newline='\n')
print("Wrote", out_path, "bytes=", len(dst))
