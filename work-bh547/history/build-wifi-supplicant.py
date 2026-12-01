#!/usr/bin/env python3
"""Build and sign the local supplicant for the Peach board's Wi-Fi test."""

import argparse
import hashlib
import json
from pathlib import Path
import plistlib
import runpy
import shlex
import shutil
import subprocess
import sys


WORK = Path(__file__).resolve().parents[1]
DRIVER = Path('/root/work/xuanyuan-24A446/tmp/bh547-ath12k/Ath12kWifi')
DARWIN = Path('/root/work/xuanyuan-v38-irq-v44/metal-userspace')


def adapt(root):
    adapter = WORK / 'history/wifi-ip-configuration.inc'
    shutil.copyfile(adapter, root / 'userspace' / adapter.name)
    path = root / 'userspace/driver_sheng.c'
    before = path.read_text()
    include = '#include "nw_supplicant_frontend.h"\n'
    assert before.count(include) == 1
    before = before.replace(include, include + '#include "wifi-ip-configuration.inc"\n', 1)
    port = '  return sheng_u32(priv, NW_CONTROL_SET_PORT, NW_CONTROL_ATTR_AUTHORIZED, !!authorized);\n'
    assert before.count(port) == 1
    before = before.replace(port, '''  int result = sheng_u32(priv, NW_CONTROL_SET_PORT, NW_CONTROL_ATTR_AUTHORIZED, !!authorized);
  if (!result && authorized)
    wifi_ip_schedule(true);
  return result;
''', 1)
    registered = '  if (eloop_register_read_sock(nw_control_client_fd(driver->client), sheng_read, driver, NULL)) goto fail;\n  return driver;'
    assert before.count(registered) == 1
    before = before.replace(registered, registered.replace('  return driver;', '  wifi_ip_schedule(false);\n  return driver;'), 1)
    anchor = '  if (nw_control_put(&b, NW_CONTROL_ATTR_SCAN_SSIDS, ssids, parameters->num_ssids * 33) ||'
    assert before.count(anchor) == 1
    path.write_text(before.replace(anchor, '''  /* A wildcard uses Peach's passive beacon scan. */
  const bool wildcard = parameters->num_ssids == 1 && !parameters->ssids[0].ssid_len;
  if ((!wildcard && parameters->num_ssids &&
       nw_control_put(&b, NW_CONTROL_ATTR_SCAN_SSIDS, ssids, parameters->num_ssids * 33)) ||'''))

    path = root / 'userspace/nw_supplicant_frontend.c'
    before = path.read_text()
    anchor = '        for (size_t i = 0; i < bytes / 4; i++) list[i] = (int)WPA_GET_LE32(frequencies + i * 4);\n'
    assert before.count(anchor) == 1
    path.write_text(before.replace(anchor, '''        size_t count = 0;
        for (size_t i = 0; i < bytes / 4; i++) {
          const int value = (int)WPA_GET_LE32(frequencies + i * 4);
          const int *allowed = supplicant->conf->freq_list;
          if (allowed) {
            while (*allowed && *allowed != value) allowed++;
            if (!*allowed) continue;
          }
          list[count++] = value;
        }
        /* The scan implementation falls back to the configured list if the
         * UI asks only for channels outside that list. */
        if (!count) {
          os_free(list);
          list = NULL;
        }
'''))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('staging', type=Path)
    args = parser.parse_args()
    root = args.staging.resolve()
    root.mkdir(mode=0o700)
    for item in ('tools', 'deps', 'include', 'src', 'userspace'):
        subprocess.run(['cp', '-a', '--reflink=auto', DRIVER / item, root / item], check=True)
    (root / 'out').mkdir()
    adapt(root)
    subprocess.run([sys.executable, '-B', root / 'tools/prepare-supplicant.py'], check=True)
    src = root / 'out/wpa-src/wpa_supplicant'
    output = root / 'out/wpa-arm64'
    output.mkdir()
    target = ['-target', 'arm64-apple-ios17.0', '-isysroot', str(DARWIN / 'sdk-source/iPhoneOS17.5.sdk')]
    flags = ['-Os', '-g0', '-Werror=implicit-function-declaration', f'-I{root / "include"}',
        f'-I{root / "userspace"}', f'-I{src}', *target]
    command = ['make', '-j12', 'wpa_supplicant', 'V=1', f'CC={DARWIN / "darwin-tools/clang"}',
        f'BUILDDIR={output}', f'EXTRA_CFLAGS={shlex.join(flags)}',
        f'LDFLAGS={shlex.join([*target, "-framework", "CoreFoundation", "-framework", "SystemConfiguration", "-Wl,-dead_strip", "-Wl,-no_adhoc_codesign"])}']
    with (output / 'build.log').open('x') as log:
        subprocess.run(command, cwd=src, stdout=log, stderr=subprocess.STDOUT, check=True)
    unsigned = output / 'unixnu-wpa_supplicant.unsigned'
    shutil.copyfile(src / 'wpa_supplicant', unsigned)
    subprocess.run(['llvm-strip', '-x', unsigned], check=True)
    entitlements = output / 'entitlements.plist'
    entitlements.write_bytes(plistlib.dumps({'com.apple.private.security.no-container': True}))
    signed = output / 'unixnu-wpa_supplicant'
    subprocess.run([DARWIN / 'rcodesign-0.29.0/rcodesign', 'sign', '-C', '/dev/null', '--digest', 'sha256',
        '--binary-identifier', 'org.unixnu.wifi.supplicant', '--entitlements-xml-file', entitlements, unsigned, signed], check=True)
    signed.chmod(0o755)
    checker = runpy.run_path(str(WORK.parent / 'xuanyuan/work/v38-resume/metal-userspace-smoke/verify-plugin-signatures.py'))
    _, signature = checker['code_directory'](signed)
    assert signature['page_size'] == 4096
    adapters = [root / 'userspace'/ name for name in ('driver_sheng.c', 'nw_supplicant_frontend.c', 'wifi-ip-configuration.inc')]
    signature['adapter_sources'] = {name.name: hashlib.sha256(name.read_bytes()).hexdigest() for name in adapters}
    (output / 'signature.json').write_text(json.dumps(signature, indent=2) + '\n')
    print(signed, signature['cdhash'])


if __name__ == '__main__':
    main()
