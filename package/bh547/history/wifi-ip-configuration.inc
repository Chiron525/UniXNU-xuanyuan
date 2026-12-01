/* SystemConfiguration entry points used by the board's native en0 adapter.
 * The iOS SDK library exports these declarations for system clients.
 */
#include <CoreFoundation/CoreFoundation.h>
#include <dispatch/dispatch.h>
#include <fcntl.h>
#include <netdb.h>
#include <stdio.h>
#include <unistd.h>

typedef const struct __SCPreferences *SCPreferencesRef;
typedef const struct __SCDynamicStore *SCDynamicStoreRef;
typedef const struct __SCNetworkInterface *SCNetworkInterfaceRef;
typedef const struct __SCNetworkSet *SCNetworkSetRef;
typedef const struct __SCNetworkService *SCNetworkServiceRef;
typedef const struct __SCNetworkProtocol *SCNetworkProtocolRef;

extern SCPreferencesRef SCPreferencesCreate(CFAllocatorRef, CFStringRef, CFStringRef);
extern Boolean SCPreferencesLock(SCPreferencesRef, Boolean);
extern Boolean SCPreferencesUnlock(SCPreferencesRef);
extern CFPropertyListRef SCPreferencesGetValue(SCPreferencesRef, CFStringRef);
extern Boolean SCPreferencesCommitChanges(SCPreferencesRef);
extern Boolean SCPreferencesApplyChanges(SCPreferencesRef);
extern SCNetworkInterfaceRef _SCNetworkInterfaceCreateWithBSDName(CFAllocatorRef, CFStringRef, UInt32);
extern CFStringRef SCNetworkInterfaceGetBSDName(SCNetworkInterfaceRef);
extern CFStringRef SCNetworkInterfaceGetInterfaceType(SCNetworkInterfaceRef);
extern SCNetworkSetRef SCNetworkSetCopyCurrent(SCPreferencesRef);
extern SCNetworkSetRef _SCNetworkSetCreateDefault(SCPreferencesRef);
extern CFArrayRef SCNetworkServiceCopyAll(SCPreferencesRef);
extern SCNetworkInterfaceRef SCNetworkServiceGetInterface(SCNetworkServiceRef);
extern SCNetworkServiceRef SCNetworkServiceCreate(SCPreferencesRef, SCNetworkInterfaceRef);
extern Boolean SCNetworkServiceEstablishDefaultConfiguration(SCNetworkServiceRef);
extern SCNetworkProtocolRef SCNetworkServiceCopyProtocol(SCNetworkServiceRef, CFStringRef);
extern Boolean SCNetworkSetAddService(SCNetworkSetRef, SCNetworkServiceRef);
extern Boolean SCNetworkSetSetCurrent(SCNetworkSetRef);
extern CFArrayRef SCNetworkSetGetServiceOrder(SCNetworkSetRef);
extern Boolean SCNetworkSetSetServiceOrder(SCNetworkSetRef, CFArrayRef);
extern CFStringRef SCNetworkServiceGetServiceID(SCNetworkServiceRef);
extern Boolean SCNetworkServiceSetEnabled(SCNetworkServiceRef, Boolean);
extern Boolean SCNetworkServiceAddProtocolType(SCNetworkServiceRef, CFStringRef);
extern Boolean SCNetworkProtocolSetConfiguration(SCNetworkProtocolRef, CFDictionaryRef);
extern int SCError(void);
extern CFPropertyListRef SCDynamicStoreCopyValue(SCDynamicStoreRef, CFStringRef);
extern CFArrayRef SCDynamicStoreCopyKeyList(SCDynamicStoreRef, CFStringRef);

static dispatch_queue_t wifi_ip_queue;
static dispatch_once_t wifi_ip_once;
static bool wifi_ip_ready;
static char wifi_service_id[64];

static const char *configure_wifi_ip(int *status)
{
  const CFStringRef name = CFSTR("en0");
  const char *step = "preferences";
  SCPreferencesRef prefs = SCPreferencesCreate(NULL, CFSTR("UniXNU Wi-Fi"), NULL);
  SCNetworkInterfaceRef interface = NULL;
  SCNetworkSetRef set = NULL;
  SCNetworkServiceRef service = NULL;
  SCNetworkProtocolRef ipv4 = NULL;
  SCNetworkProtocolRef dns = NULL;
  CFMutableArrayRef newOrder = NULL;
  Boolean locked = prefs && SCPreferencesLock(prefs, false);
  bool created = false;
  bool dirty = false;
  if (!locked)
    goto done;

  CFArrayRef services = SCNetworkServiceCopyAll(prefs);
  if (services) {
    for (CFIndex i = 0; i < CFArrayGetCount(services); ++i) {
      SCNetworkServiceRef candidate = CFArrayGetValueAtIndex(services, i);
      SCNetworkInterfaceRef existing = SCNetworkServiceGetInterface(candidate);
      CFStringRef bsd = existing ? SCNetworkInterfaceGetBSDName(existing) : NULL;
      if (bsd && CFEqual(bsd, name)) {
        service = (SCNetworkServiceRef)CFRetain(candidate);
        break;
      }
    }
    CFRelease(services);
  }

  step = "set";
  set = SCNetworkSetCopyCurrent(prefs);
  if (!set && !SCPreferencesGetValue(prefs, CFSTR("CurrentSet"))) {
    set = _SCNetworkSetCreateDefault(prefs);
    if (set) {
      if (!SCNetworkSetSetCurrent(set))
        goto done;
      dirty = true;
    }
  }
  if (!set)
    goto done;

  if (!service) {
    step = "interface";
    interface = _SCNetworkInterfaceCreateWithBSDName(NULL, name, 0);
    CFStringRef type = interface ? SCNetworkInterfaceGetInterfaceType(interface) : NULL;
    if (!type || !CFEqual(type, CFSTR("IEEE80211")))
      goto done;

    step = "service";
    service = SCNetworkServiceCreate(prefs, interface);
    if (!service || !SCNetworkServiceEstablishDefaultConfiguration(service))
      goto done;

    // The native client owns address selection, renewal, DNS, and routes.
    step = "dhcp";
    ipv4 = SCNetworkServiceCopyProtocol(service, CFSTR("IPv4"));
    const void *keys[] = {CFSTR("ConfigMethod")};
    const void *values[] = {CFSTR("DHCP")};
    CFDictionaryRef options = CFDictionaryCreate(NULL, keys, values, 1,
        &kCFTypeDictionaryKeyCallBacks, &kCFTypeDictionaryValueCallBacks);
    Boolean configured = ipv4 && options && SCNetworkProtocolSetConfiguration(ipv4, options);
    if (options)
      CFRelease(options);
    if (!configured || !SCNetworkSetAddService(set, service))
      goto done;
    created = true;
    dirty = true;
  }

  step = "enable";
  if (!SCNetworkServiceSetEnabled(service, true))
    goto done;
  if (created)
    dirty = true;

  step = "dns";
  dns = SCNetworkServiceCopyProtocol(service, CFSTR("DNS"));
  if (!dns) {
    if (!SCNetworkServiceAddProtocolType(service, CFSTR("DNS")))
      goto done;
    dirty = true;
  }

  step = "order";
  CFStringRef sid = SCNetworkServiceGetServiceID(service);
  if (!sid)
    goto done;
  CFStringGetCString(sid, wifi_service_id, sizeof(wifi_service_id), kCFStringEncodingUTF8);

  CFArrayRef order = SCNetworkSetGetServiceOrder(set);
  bool hasSid = false;
  if (order) {
    for (CFIndex i = 0; i < CFArrayGetCount(order); ++i) {
      CFTypeRef entry = CFArrayGetValueAtIndex(order, i);
      if (entry && CFGetTypeID(entry) == CFStringGetTypeID() && CFEqual(entry, sid)) {
        hasSid = true;
        break;
      }
    }
  }
  if (created || !hasSid) {
    CFIndex existingCount = order ? CFArrayGetCount(order) : 0;
    newOrder = CFArrayCreateMutable(NULL, existingCount + 1, &kCFTypeArrayCallBacks);
    if (!newOrder)
      goto done;
    CFArrayAppendValue(newOrder, sid);
    if (order) {
      for (CFIndex i = 0; i < existingCount; ++i) {
        CFTypeRef entry = CFArrayGetValueAtIndex(order, i);
        if (entry && CFGetTypeID(entry) == CFStringGetTypeID() && !CFEqual(entry, sid))
          CFArrayAppendValue(newOrder, entry);
      }
    }
    if (!SCNetworkSetSetServiceOrder(set, newOrder))
      goto done;
    dirty = true;
  }

  if (dirty) {
    step = "apply";
    if (!SCPreferencesCommitChanges(prefs) || !SCPreferencesApplyChanges(prefs))
      goto done;
  }

  step = created ? "created" : "existing";
  *status = 0;

done:
  if (*status) {
    const int error = SCError();
    *status = error ? error : -1;
  }
  if (newOrder)
    CFRelease(newOrder);
  if (dns)
    CFRelease(dns);
  if (ipv4)
    CFRelease(ipv4);
  if (service)
    CFRelease(service);
  if (set)
    CFRelease(set);
  if (interface)
    CFRelease(interface);
  if (locked)
    SCPreferencesUnlock(prefs);
  if (prefs)
    CFRelease(prefs);
  return step;
}

static void write_wifi_report(const char *path, const char *record)
{
  const int fd = open(path, O_WRONLY | O_CREAT | O_TRUNC | O_NOFOLLOW, 0600);
  if (fd >= 0) {
    (void)write(fd, record, strlen(record));
    close(fd);
  }
}

static CFTypeRef wifi_dict_value(CFPropertyListRef dict, CFStringRef key)
{
  if (!dict || CFGetTypeID(dict) != CFDictionaryGetTypeID())
    return NULL;
  return CFDictionaryGetValue(dict, key);
}

static void write_path_diag(const char *sid)
{
  int su = -1, st = -1, se = 0;
  char fallback_sid[64] = "";
  CFArrayRef keys = SCDynamicStoreCopyKeyList(NULL, CFSTR("(Setup|State):/Network/.*"));
  if (!keys) {
    se = SCError();
  } else {
    su = 0;
    st = 0;
    CFIndex n = CFArrayGetCount(keys);
    for (CFIndex i = 0; i < n; ++i) {
      CFStringRef k = CFArrayGetValueAtIndex(keys, i);
      if (!k || CFGetTypeID(k) != CFStringGetTypeID())
        continue;
      if (CFStringHasPrefix(k, CFSTR("Setup:")))
        ++su;
      else if (CFStringHasPrefix(k, CFSTR("State:")))
        ++st;
      if (!sid[0] && !fallback_sid[0] &&
          CFStringHasPrefix(k, CFSTR("State:/Network/Service/")) &&
          CFStringHasSuffix(k, CFSTR("/IPv4"))) {
        char buf[128];
        if (CFStringGetCString(k, buf, sizeof(buf), kCFStringEncodingUTF8)) {
          const char *p = buf + strlen("State:/Network/Service/");
          const char *slash = strchr(p, '/');
          if (slash && (size_t)(slash - p) < sizeof(fallback_sid)) {
            memcpy(fallback_sid, p, (size_t)(slash - p));
            fallback_sid[slash - p] = 0;
          }
        }
      }
    }
    CFRelease(keys);
  }

  const char *target = (sid && sid[0]) ? sid : fallback_sid;

  int so = -1;
  CFPropertyListRef sg4 = SCDynamicStoreCopyValue(NULL, CFSTR("Setup:/Network/Global/IPv4"));
  if (sg4) {
    CFArrayRef order = wifi_dict_value(sg4, CFSTR("ServiceOrder"));
    so = (order && CFGetTypeID(order) == CFArrayGetTypeID()) ? (int)CFArrayGetCount(order) : 0;
    CFRelease(sg4);
  }

  int lk = -1;
  CFPropertyListRef linkDict = SCDynamicStoreCopyValue(NULL, CFSTR("State:/Network/Interface/en0/Link"));
  if (linkDict) {
    CFTypeRef active = wifi_dict_value(linkDict, CFSTR("Active"));
    lk = (active && CFGetTypeID(active) == CFBooleanGetTypeID()) ? (CFBooleanGetValue(active) ? 1 : 0) : 0;
    CFRelease(linkDict);
  }

  int e4 = -1;
  CFPropertyListRef e4Dict = SCDynamicStoreCopyValue(NULL, CFSTR("State:/Network/Interface/en0/IPv4"));
  if (e4Dict) {
    CFArrayRef addrs = wifi_dict_value(e4Dict, CFSTR("Addresses"));
    e4 = (addrs && CFGetTypeID(addrs) == CFArrayGetTypeID()) ? (int)CFArrayGetCount(addrs) : 0;
    CFRelease(e4Dict);
  }

  int s4a = -1, s4r = -1, s4i = -1, sd = -1;
  if (target[0]) {
    CFStringRef s4Key = CFStringCreateWithFormat(NULL, NULL, CFSTR("State:/Network/Service/%s/IPv4"), target);
    if (s4Key) {
      CFPropertyListRef s4Dict = SCDynamicStoreCopyValue(NULL, s4Key);
      if (s4Dict) {
        CFArrayRef addrs = wifi_dict_value(s4Dict, CFSTR("Addresses"));
        CFStringRef router = wifi_dict_value(s4Dict, CFSTR("Router"));
        CFStringRef ifn = wifi_dict_value(s4Dict, CFSTR("InterfaceName"));
        s4a = (addrs && CFGetTypeID(addrs) == CFArrayGetTypeID()) ? (int)CFArrayGetCount(addrs) : 0;
        s4r = (router && CFGetTypeID(router) == CFStringGetTypeID() && CFStringGetLength(router) > 0) ? 1 : 0;
        s4i = (ifn && CFGetTypeID(ifn) == CFStringGetTypeID() && CFEqual(ifn, CFSTR("en0"))) ? 1 : 0;
        CFRelease(s4Dict);
      }
      CFRelease(s4Key);
    }
    CFStringRef sdKey = CFStringCreateWithFormat(NULL, NULL, CFSTR("State:/Network/Service/%s/DNS"), target);
    if (sdKey) {
      CFPropertyListRef sdDict = SCDynamicStoreCopyValue(NULL, sdKey);
      if (sdDict) {
        CFArrayRef srvs = wifi_dict_value(sdDict, CFSTR("ServerAddresses"));
        sd = (srvs && CFGetTypeID(srvs) == CFArrayGetTypeID()) ? (int)CFArrayGetCount(srvs) : 0;
        CFRelease(sdDict);
      }
      CFRelease(sdKey);
    }
  }

  CFPropertyListRef g4Dict = SCDynamicStoreCopyValue(NULL, CFSTR("State:/Network/Global/IPv4"));
  const int g4 = g4Dict ? 1 : 0;
  if (g4Dict)
    CFRelease(g4Dict);
  CFPropertyListRef gdDict = SCDynamicStoreCopyValue(NULL, CFSTR("State:/Network/Global/DNS"));
  const int gd = gdDict ? 1 : 0;
  if (gdDict)
    CFRelease(gdDict);

  char diag[200];
  snprintf(diag, sizeof(diag),
      "su=%d st=%d se=%d so=%d lk=%d e4=%d s4=%d/%d/%d sd=%d g4=%d gd=%d sid=%.12s",
      su, st, se, so, lk, e4, s4a, s4r, s4i, sd, g4, gd, target[0] ? target : "none");
  write_wifi_report("/private/var/run/unixnu-wifi-path-diag", diag);
}

static void verify_test_path(void)
{
  const char *path = "/private/var/run/unixnu-wifi-path";
  bool ready = false;
  for (unsigned attempt = 0; attempt < 44; ++attempt) {
    CFPropertyListRef ipv4 = SCDynamicStoreCopyValue(NULL, CFSTR("State:/Network/Global/IPv4"));
    CFPropertyListRef dns = SCDynamicStoreCopyValue(NULL, CFSTR("State:/Network/Global/DNS"));
    CFStringRef primary = wifi_dict_value(ipv4, CFSTR("PrimaryInterface"));
    CFStringRef router = wifi_dict_value(ipv4, CFSTR("Router"));
    CFArrayRef servers = wifi_dict_value(dns, CFSTR("ServerAddresses"));
    const bool on_wifi = primary && CFEqual(primary, CFSTR("en0"));
    const bool has_router = router && CFGetTypeID(router) == CFStringGetTypeID() && CFStringGetLength(router);
    const CFIndex count = servers && CFGetTypeID(servers) == CFArrayGetTypeID() ? CFArrayGetCount(servers) : 0;
    if (ipv4)
      CFRelease(ipv4);
    if (dns)
      CFRelease(dns);

    ready = on_wifi && has_router && count > 0;
    char message[96];
    snprintf(message, sizeof(message), "ready=%d primary=%d router=%d dns=%ld",
        ready, on_wifi, has_router, count);
    write_wifi_report(path, message);
    if (attempt == 10 || ready)
      write_path_diag(wifi_service_id);
    if (ready)
      break;
    usleep(500 * 1000);
  }
  if (!ready)
    write_path_diag(wifi_service_id);
  if (ready) {
    struct addrinfo hints = { .ai_family = AF_INET, .ai_socktype = SOCK_STREAM };
    struct addrinfo *addresses = NULL;
    const int error = getaddrinfo("cn.bing.com", "443", &hints, &addresses);
    if (addresses)
      freeaddrinfo(addresses);
    char message[32];
    snprintf(message, sizeof(message), "getaddrinfo=%d", error);
    write_wifi_report("/private/var/run/unixnu-wifi-dns", message);
  }
}

static void wifi_ip_prepare(void *context)
{
  (void)context;
  if (wifi_ip_ready)
    return;
  int status = -1;
  const char *step = configure_wifi_ip(&status);
  wpa_printf(status ? MSG_WARNING : MSG_INFO, "sheng: en0 IP configuration %s: %d", step, status);

  char report[64];
  snprintf(report, sizeof(report), "%s %d", step, status);
  write_wifi_report("/private/var/run/unixnu-wifi-ip", report);
  wifi_ip_ready = status == 0;
}

static void wifi_ip_configure_after_join(void *context)
{
  wifi_ip_prepare(context);
  // Read the replay flag from the same config file launchd passed to wpa_supplicant.
  FILE *config = fopen("/private/var/ngpu/etc/wifi/wpa_supplicant.conf", "r");
  if (!config)
    return;
  char line[64];
  const bool replay = fgets(line, sizeof(line), config) &&
      !strcmp(line, "# unixnu-wifi-web-test\n");
  fclose(config);
  if (replay)
    verify_test_path();
}

static void wifi_ip_create_queue(void *context)
{
  (void)context;
  wifi_ip_queue = dispatch_queue_create("org.unixnu.wifi.ip", DISPATCH_QUEUE_SERIAL);
}

static void wifi_ip_schedule(bool joined)
{
  dispatch_once_f(&wifi_ip_once, NULL, wifi_ip_create_queue);
  dispatch_async_f(wifi_ip_queue, NULL, joined ? wifi_ip_configure_after_join : wifi_ip_prepare);
}
