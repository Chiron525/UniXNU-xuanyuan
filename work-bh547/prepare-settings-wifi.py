#!/usr/bin/env python3
"""Stage the shared Apple80211 station adapter for xuanyuan's native stack."""

import argparse
import os
from pathlib import Path
import shutil


def replace_once(text: str, old: str, new: str) -> str:
    if text.count(old) != 1:
        raise ValueError(f"Expected one station adapter anchor: {old.strip()}")
    return text.replace(old, new, 1)


def remove_section(text: str, start: str, end: str) -> str:
    lo = text.index(start)
    hi = text.index(end, lo)
    return text[:lo] + text[hi:]


def report_negotiated_phy(source: str) -> str:
    anchor = '// ---- what the module tells us ----\n'
    source = replace_once(source, anchor, r'''// Apple80211 PHY masks indexed by the ath12k station ABI.
constexpr uint32_t kPhyMask[] = { 0, 0x2, 0x4, 0x8, 0x10, 0x80, 0x100 };
static_assert(sizeof(nw_wifi_status) == 68 &&
              __builtin_offsetof(nw_wifi_status, phy_caps) == 47 &&
              __builtin_offsetof(nw_wifi_status, phy_mode) == 59 &&
              sizeof(kPhyMask) / sizeof(kPhyMask[0]) == NW_WIFI_PHY_11AX + 1,
              "station PHY ABI");

uint32_t active_phy(const nw_wifi_status &status) {
  return status.state == NW_STA_UP && status.phy_mode <= NW_WIFI_PHY_11AX
      ? kPhyMask[status.phy_mode] : 0;
}

''' + anchor)
    source = replace_once(source,
        '  case kPhyMode: w[0] = 1; w[1] = 0x1 | 0x2 | 0x4 | 0x8 | 0x10 | 0x20 | 0x40; w[2] = st.state == NW_STA_UP ? 0x8 : 0; return copy_out(rq, w, 12);',
        '''  case kPhyMode:
    w[0] = 1;
    w[1] = 0x1;  // automatic PHY selection
    for (unsigned mode = NW_WIFI_PHY_11A; mode <= NW_WIFI_PHY_11AX; ++mode)
      if (st.phy_caps & (1u << mode))
        w[1] |= kPhyMask[mode];
    w[2] = active_phy(st);
    return copy_out(rq, w, 12);''')
    return replace_once(source, '  post_link(result == NW_RES_OK);\n', r'''  if (result == NW_RES_OK)
    log(6, "wifi-net: associated PHY mask 0x%x, station caps 0x%x",
        active_phy(snapshot), static_cast<unsigned>(snapshot.phy_caps));
  post_link(result == NW_RES_OK);
''')


def publish_bsd_link(source: str) -> str:
    source = replace_once(source, '// link state for the network configuration:', r'''extern "C" int dlil_post_msg(ifnet_t, uint32_t, uint32_t,
    struct net_event_data *, uint32_t, boolean_t);
extern "C" int xuanyuan_wifi_vfs_read(const char *, uint8_t **, uint32_t *) __attribute__((weak_import));

// link state for the network configuration:''')
    source = replace_once(source, r'''  ifnet_set_flags(gIf, up ? IFF_RUNNING : 0, IFF_RUNNING);
  struct { struct net_event_data data; } payload; memset(&payload, 0, sizeof payload);
  payload.data.if_family = IFNET_FAMILY_ETHERNET; payload.data.if_unit = 0; snprintf(payload.data.if_name, sizeof payload.data.if_name, "en");
  struct kev_msg msg; memset(&msg, 0, sizeof msg);
  msg.vendor_code = KEV_VENDOR_APPLE; msg.kev_class = KEV_NETWORK_CLASS; msg.kev_subclass = KEV_DL_SUBCLASS; msg.event_code = up ? KEV_DL_LINK_ON : KEV_DL_LINK_OFF;
  msg.dv[0].data_length = sizeof payload; msg.dv[0].data_ptr = &payload;
  sheng_kev_post(&msg);
''', r'''  const int flagsError = ifnet_set_flags(gIf, up ? IFF_RUNNING : 0, IFF_RUNNING);
  const int linkError = dlil_post_msg(gIf, KEV_DL_SUBCLASS,
      up ? KEV_DL_LINK_ON : KEV_DL_LINK_OFF, nullptr, 0, false);
  log(6, "wifi-net: BSD link up=%u flags=0x%x set=%d post=%d",
      unsigned(up), unsigned(ifnet_flags(gIf)), flagsError, linkError);
''')
    source = replace_once(source, 'void trim_rx_spares(void *, wait_result_t) {\n', r'''void report_ipv4() {
  static unsigned samples;
  static uint64_t next;
  nw_wifi_status status{};
  nw_wifi_status_get(&status);
  if (!gIf || status.state != NW_STA_UP) {
    samples = 0;
    next = 0;
    return;
  }
  const uint64_t now = continuous_ms();
  if (samples >= 3 || now < next)
    return;
  ++samples;
  next = now + 7000;

  ifaddr_t *addresses = nullptr;
  unsigned count = 0;
  const int error = ifnet_get_address_list_family(gIf, &addresses, AF_INET);
  if (!error && addresses) {
    for (; addresses[count]; ++count) {}
  }
  if (addresses)
    ifnet_free_address_list(addresses);
  if (samples == 2 && xuanyuan_wifi_vfs_read) {
    uint8_t *report = nullptr;
    uint32_t size = 0;
    const int status = xuanyuan_wifi_vfs_read("/private/var/run/unixnu-wifi-ip", &report, &size);
    if (!status && size < 64 && report)
      log(6, "wifi-net: en0 config %.*s", int(size), reinterpret_cast<const char *>(report));
    else
      log(6, "wifi-net: en0 config report unavailable: %d", status);
    if (report)
      IOFreeData(report, size);
  }
  struct ifnet_stats_param stats{};
  ifnet_stat(gIf, &stats);
  log(6, "wifi-net: en0 IPv4 sample=%u addresses=%u rc=%d flags=0x%x rx=%llu tx=%llu",
      samples, count, error, unsigned(ifnet_flags(gIf)),
      static_cast<unsigned long long>(stats.packets_in),
      static_cast<unsigned long long>(stats.packets_out));
}

void trim_rx_spares(void *, wait_result_t) {
''')
    source = replace_once(source, '    age_rx_spares();\n', '    age_rx_spares();\n    report_ipv4();\n')
    source = replace_once(source,
        '      if (!sheng_wifi_scan_on_air(&gAir, link, now - gLinkUpMs, nw_wifi_bss_count() > 0, mhz, frequencies, now)) {',
        '''      // Keep the temporary web test on the AP channel. Peach may reset
      // its firmware when a background scan leaves an active link.
      if ((gWifiWebTest && link == ShengWifiLinkUp) ||
          !sheng_wifi_scan_on_air(&gAir, link, now - gLinkUpMs, nw_wifi_bss_count() > 0, mhz, frequencies, now)) {''')
    source = replace_once(source, 'bool gPublished;\n', 'bool gPublished;\nbool gWifiWebTest;\n')
    source = replace_once(source, '  memcpy(gMac, mac, 6);\n',
        '''  IORegistryEntry *chosen = IORegistryEntry::fromPath("IODeviceTree:/chosen");
  gWifiWebTest = chosen && chosen->getProperty("xuanyuan-boot-utc");
  OSSafeReleaseNULL(chosen);
  memcpy(gMac, mac, 6);
''')
    return source + r'''
extern "C" bool xuanyuan_wifi_ipv4_ready() {
  if (!gIf)
    return false;
  ifaddr_t *addresses = nullptr;
  if (ifnet_get_address_list_family(gIf, &addresses, AF_INET) || !addresses)
    return false;
  bool ready = false;
  for (unsigned i = 0; addresses[i]; ++i) {
    struct sockaddr_in address{};
    if (ifaddr_address(addresses[i], reinterpret_cast<struct sockaddr *>(&address), sizeof(address)))
      continue;
    const uint32_t host = ntohl(address.sin_addr.s_addr);
    if (host && !IN_LINKLOCAL(host)) {
      ready = true;
      break;
    }
  }
  ifnet_free_address_list(addresses);
  return ready;
}
'''


def adapt(source: str) -> str:
    source = replace_once(source, "#include <sys/systm.h>\n", "#include <sys/systm.h>\n#include <mach/kmod.h>\n")
    source = replace_once(source, 'extern "C" void native_wifi_logf(int level, const char *fmt, ...);\n',
                          '''extern "C" void kprintf(const char *, ...);
static void native_wifi_logf(int level, const char *fmt, ...) {
  char message[160];
  va_list args;
  va_start(args, fmt);
  vsnprintf(message, sizeof(message), fmt, args);
  va_end(args);
  kprintf("XGPU XWIFI IF level=%d %s\\n", level, message);
}
''')
    source = remove_section(source, 'extern "C" int sheng_wifi_file(', "\n#define SIOCSA80211")
    source = remove_section(source, 'extern "C" int boot_kthread_report(', "\nnamespace {")
    # The xuanyuan worker polls the firmware, so it does not need the other board's MSI wake hook.
    source = replace_once(source, "      if (!r) sheng_wifi_wake();\n      else {", "      if (r) {")
    source = source.replace("  sheng_wifi_wake();\n", "").replace(" sheng_wifi_wake();", "")
    source = source.replace("bool gKeepJoin;", "constexpr bool gKeepJoin = false;")
    source = replace_once(
        source,
        "  mbuf_pkthdr_setlen(m, length); mbuf_pkthdr_setrcvif(m, gIf);\n  mbuf_pkthdr_setheader(m, mbuf_data(m)); mbuf_adj(m, 14);",
        "  mbuf_pkthdr_setlen(m, length); mbuf_pkthdr_setrcvif(m, gIf);\n  bpf_tap_in(gIf, DLT_EN10MB, m, nullptr, 0);\n  mbuf_pkthdr_setheader(m, mbuf_data(m)); mbuf_adj(m, 14);",
    )
    source = replace_once(
        source,
        "    // A refused frame is counted (the traffic line shows the count); the first ones are also written out.\n    if (nw_wifi_tx_packet(m, length, mbuf_read, mbuf_release))",
        "    bpf_tap_out(gIf, DLT_EN10MB, m, nullptr, 0);\n    // A refused frame is counted (the traffic line shows the count); the first ones are also written out.\n    if (nw_wifi_tx_packet(m, length, mbuf_read, mbuf_release))",
    )

    # The real IONetworkingFamily already owns the generic stack and interface
    # classes. Publish the wireless-specific service alongside its BSD ifnet.
    source = remove_section(source, "class IONetworkInterface : public IOService", "// The system's network configuration")
    source = replace_once(source, "class IO80211Interface : public IONetworkInterface",
                          "class IO80211Interface : public IOService")
    source = replace_once(source, "OSDefineMetaClassAndStructors(IO80211Interface, IONetworkInterface);",
                          '''static const OSMetaClass *gNetIfSuper = nullptr;
OSDefineMetaClassWithInit(IO80211Interface, IOService, )
IO80211Interface::MetaClass::MetaClass()
    : OSMetaClass("IO80211Interface", gNetIfSuper ? gNetIfSuper : IO80211Interface::superClass, sizeof(IO80211Interface)) {}
OSDefineDefaultStructors(IO80211Interface, IOService)''')
    source = remove_section(source, "// The network configuration's interface namer", "\nnamespace {")
    source = remove_section(source, "  if (IONetworkStack *stack", "  IO80211Controller *controller")
    source = replace_once(source, '  if (OSData *mac = OSData::withBytes(gMac, 6)) { controller->setProperty("IOMACAddress", mac); mac->release(); }\n',
                          '''  if (OSData *mac = OSData::withBytes(gMac, 6)) {
    controller->setProperty("IOMACAddress", mac);
    controller->setProperty("local-mac-address", mac);
    wlan->setProperty("IOMACAddress", mac);
    wlan->setProperty("local-mac-address", mac);
    mac->release();
  }\n''')
    source = replace_once(source, '  controller = static_cast<IO80211Controller *>(publish(controller, platform, "ShengWLANController"));',
                          '  controller = static_cast<IO80211Controller *>(publish(controller, platform, "XuanyuanWLANController"));')
    source = replace_once(source, '  if (!publish(wlan, controller, "ShengWLAN")) log(3, "wifi-net: the interface service did not start"); else wlan->release();',
                          '''  IOService *interface = publish(wlan, controller, "XuanyuanWLAN");
  if (interface) {
    gPublished = true;
    interface->release();
  } else {
    log(3, "wifi-net: the interface service did not start");
    controller->terminate();
  }
  if (IOService *radio = new IOService) {
    if (radio->init()) {
      if (OSData *rmac = OSData::withBytes(gMac, 6)) {
        radio->setProperty("device_type", "wlan");
        radio->setProperty("local-mac-address", rmac);
        radio->setProperty("IOMACAddress", rmac);
        rmac->release();
      }
      if (IOService *r = publish(radio, platform, "wlan"))
        r->release();
    } else {
      radio->release();
    }
  }''')
    source = replace_once(source, "ifnet_t gIf;\n", "ifnet_t gIf;\nbool gPublished;\n")

    # wifid polls an unassociated interface repeatedly. Keep its normal result
    # while retaining the first request and explicit actions in the boot log.
    lo = source.index("    // every request with its answer,")
    hi = source.index("    return e;", lo)
    source = source[:lo] + '''    const int type = rq->req_type;
    bool first = false;
    if (type >= 0 && type < 256) {
      const uint32_t bit = 1u << (type % 32);
      first = !(__atomic_fetch_or(&gLogged[type / 32], bit, __ATOMIC_RELAXED) & bit);
    }
    const bool action = cmd == SIOCSA80211 &&
        (type == kPower || type == kScanReq || type == kScanReqMultiple || type == kAssociate || type == kDisassociate);
    if (first || action) {
      log(6, "wifi-net: %s type %d len %u val %d -> %d (len %u val %d)",
          cmd == SIOCSA80211 ? "set" : "get", type, len, val, e, rq->req_len, rq->req_val);
    }
''' + source[hi:]

    # Keep the existing receive-buffer maintenance. The donor's auto-join and
    # thread diagnostics depend on other board components.
    lo = source.index("// en0's IPv4 addresses and packet counts")
    hi = source.index('\nextern "C" unsigned sheng_wifi_rx_rows', lo)
    source = source[:lo] + '''void trim_rx_spares(void *, wait_result_t) {
  for (;;) {
    IOSleep(1000);
    age_rx_spares();
  }
}

}  // namespace
''' + source[hi:]
    lo = source.index('extern "C" unsigned sheng_wifi_rx_rows')
    hi = source.index("// Called once the module has a station interface", lo)
    source = source[:lo] + source[hi:]
    source = source.replace('extern "C" void sheng_wifi_net_start(', "static void start_station(")
    # There is no automatic connection to a configured AP. wifid owns joins.
    source = replace_once(source, "#if SHENG_WIFI_ETHERNET\n  if (gGrp) return;   // the ifnet comes later there\n#endif\n", "")
    mac_branch = source.index("#if SHENG_WIFI_ETHERNET", source.index("static void start_station("))
    start_else = source.index("#else", mac_branch)
    ending = source.index("\n#endif\n}", start_else)
    source = source[:mac_branch] + source[start_else + len("#else\n"):ending] + source[ending + len("\n#endif"):]
    lo = source.index("  // Unattended test credentials are used", source.index("static void start_station("))
    hi = source.index("  log(6, \"wifi-net: en0 is up", lo)
    source = source[:lo] + '''  if (!gPublished) {
    nw_wifi_set_events(nullptr);
    ifnet_detach(ifp);
    ifnet_release(ifp);
    gIf = nullptr;
    return;
  }
  thread_t trimmer = nullptr;
  if (kernel_thread_start(trim_rx_spares, nullptr, &trimmer) == KERN_SUCCESS)
    thread_deallocate(trimmer);
''' + source[hi:]
    source = replace_once(source, '''  log(6, "wifi-net: en0 is up, hardware address %02x:%02x:%02x:%02x:%02x:%02x, capabilities 0x%x", mac[0], mac[1], mac[2], mac[3], mac[4], mac[5],
      ifnet_capabilities_enabled(ifp));''',
                          '  log(6, "wifi-net: en0 is up, capabilities 0x%x", ifnet_capabilities_enabled(ifp));')
    if os.environ.get('BH547_PEACH_STATION_RX') == '1':
        source = publish_bsd_link(report_negotiated_phy(source))
    return source + '''
extern kmod_info_t g_kernel_kmod_info;
extern "C" void xuanyuan_wifi_net_init() __asm__("__GLOBAL__sub_I_WifiNet.cpp");

extern "C" int xuanyuan_wifi_publish_net() {
  nw_wifi_status status{};
  nw_wifi_status_get(&status);
  const uint8_t zero[6] = {};
  if ((status.mac[0] & 1u) || !memcmp(status.mac, zero, sizeof(zero)))
    return EADDRNOTAVAIL;
  if (const OSSymbol *sym = OSSymbol::withCStringNoCopy("IONetworkInterface")) {
    gNetIfSuper = OSMetaClass::getMetaClassWithName(sym);
    native_wifi_logf(6, "wifi-net: IONetworkInterface metaclass=%p", gNetIfSuper);
    sym->release();
  }
  void *load = OSMetaClass::preModLoad(g_kernel_kmod_info.name);
  if (!load)
    return EBUSY;
  xuanyuan_wifi_net_init();
  if (OSMetaClass::postModLoad(load))
    return EIO;
  start_station(status.mac);
  return gPublished ? 0 : ENODEV;
}
'''


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    data = adapt((args.reference / "WifiNet.cpp").read_text())
    (args.output / "WifiNet.cpp").write_text(data, newline="\n")
    for name in ("WifiScan.h", "WifiScanResult.h", "WifiScanPolicy.h"):
        shutil.copyfile(args.reference / name, args.output / name)


if __name__ == "__main__":
    main()
