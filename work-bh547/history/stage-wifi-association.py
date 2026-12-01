#!/usr/bin/env python3
"""Connect the existing station adapter to the project's userspace supplicant."""

import difflib
from pathlib import Path
import sys


WALLPAPER = '7570.iPadOS_17-720w-1600h@2x~ipad.wallpaper'
BACKGROUND = f'{WALLPAPER}/7570.iPadOS_17_Background-720w-1600h@2x~ipad.ca'
FLOATING = f'{WALLPAPER}/7570.iPadOS_17_Floating-720w-1600h@2x~ipad.ca'


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f'The expected Wi-Fi source anchor changed: {old!r}')
    return text.replace(old, new, 1)


def stage_worker(source, donor):
    endpoint = donor[donor.index('struct ControlClient {'):donor.index('\nvoid wifiStack(')]
    endpoint = replace_once(endpoint, 'void controlWake(void *) {sheng_wifi_wake();}',
        '// The board worker polls while this endpoint is active.\nvoid controlWake(void *) {}')
    endpoint = replace_once(endpoint, '*information = owner; return 0;',
        '*information = owner;\n'
        '    kprintf("XGPU XWIFI SUPPLICANT attached session=%llu\\n",\n'
        '        static_cast<unsigned long long>(owner->session));\n'
        '    return 0;')
    endpoint = replace_once(endpoint,
        'IOFree(owner, sizeof(*owner)); return 0;\n}',
        'IOFree(owner, sizeof(*owner));\n'
        '    kprintf("XGPU XWIFI SUPPLICANT detached\\n");\n'
        '    return 0;\n}')
    endpoint = replace_once(endpoint, '    if (!result) return NW_CONTROL_SEND_OK;', r'''    if (!result) {
        struct nw_control_view view = {};
        if (!nw_control_decode(bytes, length, &view)) {
            const auto &h = view.header;
            if ((h.kind == NW_CONTROL_REPLY && (h.operation == NW_CONTROL_AUTHENTICATE ||
                h.operation == NW_CONTROL_ASSOCIATE || h.operation == NW_CONTROL_SET_PORT ||
                h.operation == NW_CONTROL_SET_KEY)) || (h.kind == NW_CONTROL_EVENT &&
                (h.operation == NW_CONTROL_SCAN_DONE || h.operation == NW_CONTROL_DISCONNECTED))) {
                kprintf("XGPU XWIFI AUTH kind=%u op=%u status=%u\n", h.kind, h.operation, h.status);
            }
        }
        return NW_CONTROL_SEND_OK;
    }''')
    header_path = '/root/work/xuanyuan-24A446/tmp/bh547-ath12k/Ath12kWifi/include/nw_control.h'
    for name in ('IOLocks.h','kern_control.h','kern_control_private.h','kpi_mbuf.h','errno.h'):
        header = 'IOKit/' + name if name == 'IOLocks.h' else 'sys/' + name
        anchor = f'#include "{header_path}"\n'
        source = replace_once(source, anchor, f'#include <{header}>\n' + anchor)
    source = replace_once(source, header_path, header_path.replace('nw_control.h', 'nw_control_endpoint.h'))
    source = replace_once(source, '''struct nw_control_transport {
    void *context;
    int (*send)(void *context, uint64_t session, const void *bytes, size_t length);
    void (*wake)(void *context);
};
''', '')
    source = replace_once(source, 'static void wifiCtrlWake(void *) {}\n',
        'static void wifiCtrlWake(void *) {}\n\n' + endpoint + '\n')
    source = replace_once(source, 'const int ctrlSetRc = nw_wifi_control_transport_set(&ctrlTransport);',
        'const int ctrlSetRc = systemInterface ? controlStart() : nw_wifi_control_transport_set(&ctrlTransport);')
    source = replace_once(source, 'if (nw_wifi_stats.stage >= 4u && !ctrlAttached) {',
        'if (!systemInterface && nw_wifi_stats.stage >= 4u && !ctrlAttached) {')
    return replace_once(source, 'if (systemInterface && curGen != 0ull && !publishAttempted) {',
        'if (systemInterface && nw_wifi_stats.stage >= 4u && !publishAttempted) {')


def stage_boot_mounts(source, cache_patch):
    # The catalog already contains these files verbatim. Both wallpaper views
    # can read that backing directory, leaving ESP space for the Wi-Fi service.
    source = replace_once(source, '"/private/var/ngpu/wallpaper",',
        f'"/private/var/ngpu/wallpaper-catalog/{BACKGROUND}",')
    source = replace_once(source, '"/private/var/ngpu/wallpaper-floating",',
        f'"/private/var/ngpu/wallpaper-catalog/{FLOATING}",')
    mounts = cache_patch[cache_patch.index('+\t/* iPadOS'):cache_patch.index(' \tnative_cryptex_os_view')]
    mounts = '\n'.join(line[1:] for line in mounts.splitlines() if line.startswith('+'))
    if mounts.count('native_gpu_addon_mount') != 2:
        raise ValueError('The reference Wi-Fi mounts changed')
    return replace_once(source, '\tnative_cryptex_os_view(p, scratch);\n',
        mounts + '\n\tnative_cryptex_os_view(p, scratch);\n')


def stage_event_delivery(source):
    return replace_once(source, r'''	if (total_size > MLEN) {
		os_atomic_inc(&kevtstat.kes_toobig, relaxed);
		return EMSGSIZE;
	}

	m = m_get(wait, MT_DATA);
''', r'''	if (total_size > MLEN) {
		/* 24A446 Apple80211 association completion: interface and result. */
		if (event_msg->vendor_code != KEV_VENDOR_APPLE ||
		    event_msg->kev_class != KEV_IEEE80211_CLASS ||
		    event_msg->kev_subclass != 1 || event_msg->event_code != 9 ||
		    event_msg->dv[0].data_length != 16 ||
		    event_msg->dv[1].data_length != 540 ||
		    event_msg->dv[2].data_length != 0 ||
		    total_size != KEV_MSG_HEADER_SIZE + 16 + 540 ||
		    total_size > MCLBYTES) {
			os_atomic_inc(&kevtstat.kes_toobig, relaxed);
			return EMSGSIZE;
		}
		m = m_getcl(wait, MT_DATA, 0);
	} else {
		m = m_get(wait, MT_DATA);
	}
''')


def main():
    tree, generator, donor, evidence = map(Path, sys.argv[1:])
    sources = tree / '.cache/xnu-work'
    cache_patch = (donor / 'patches/xnu-12377/sheng-wifi-launchd-cache.patch').read_text()
    exec_path = sources / 'bsd/kern/kern_exec.c'
    event_path = sources / 'bsd/kern/kern_event.c'
    original_exec, original_event = exec_path.read_text(), event_path.read_text()
    staged_exec = stage_boot_mounts(original_exec, cache_patch)
    staged_event = stage_event_delivery(original_event)
    new_generator = stage_worker(generator.read_text(), (donor / 'package/WifiProbe.cpp').read_text())
    with evidence.open('x', encoding='utf-8') as out:
        for path, original, staged in (
            (exec_path, original_exec, staged_exec), (event_path, original_event, staged_event)
        ):
            relative = path.relative_to(sources).as_posix()
            out.writelines(difflib.unified_diff(original.splitlines(keepends=True), staged.splitlines(keepends=True),
                f'a/{relative}', f'b/{relative}'))
            path.write_text(staged, newline='\n')
    generator.write_text(new_generator, newline='\n')


if __name__ == '__main__':
    main()
