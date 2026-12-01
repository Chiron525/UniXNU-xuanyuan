#!/usr/bin/env python3
"""Add the signed Wi-Fi job and compact byte-identical wallpaper payloads."""

import hashlib
import json
from pathlib import Path
import plistlib
import runpy
import struct
import subprocess
import sys
import zlib


HERE = Path(__file__).resolve().parent
WORK = HERE.parent
ROOT = Path('/root/work/xuanyuan-24A446')
ADDON = '::/EFI/UniXNU/Payloads/kernel.macho.gpuaddon'
TRUST = '::/EFI/UniXNU/Payloads/kernel.macho.trustcache'
PAGE = 4096
DAEMON = 'org.unixnu.wifi.supplicant'
EXECUTABLE = '/usr/libexec/unixnu-wpa_supplicant'
CONFIG = '/private/var/ngpu/etc/wifi/wpa_supplicant.conf'


def sha(value):
    return hashlib.sha256(value).digest()


def detached_signature(data):
    """Create an ad-hoc SHA-256 CodeDirectory for the owner job dictionary."""
    identifier = b'org.unixnu.wifi.launchd-cache\0'
    requirements = struct.pack('>3I', 0xfade0c01, 12, 0)
    cms_wrapper = struct.pack('>2I', 0xfade0b01, 8)
    prefix_size = 96
    hashes = b''.join(sha(data[i:i + PAGE]) for i in range(0, len(data), PAGE))
    hash_offset = prefix_size + len(identifier) + 64
    header = struct.pack('>9I4BI', 0xfade0c02, hash_offset + len(hashes), 0x20500, 2,
        hash_offset, prefix_size, 2, len(hashes) // 32, len(data), 32, 2, 0, 12, 0)
    directory = header.ljust(prefix_size, b'\0') + identifier + sha(requirements) + bytes(32) + hashes
    records = ((0, directory), (2, requirements), (0x10000, cms_wrapper))
    offset = 12 + len(records) * 8
    index = bytearray()
    for slot, payload in records:
        index.extend(struct.pack('>2I', slot, offset))
        offset += len(payload)
    signature = struct.pack('>3I', 0xfade0cc0, offset, len(records)) + index + b''.join(x[1] for x in records)
    return signature, sha(directory)[:20].hex()


def build_job(stock, output):
    original = plistlib.loads(stock.read_bytes())
    merged = plistlib.loads(stock.read_bytes())
    if original['VersionNumber'] != 7:
        raise ValueError('Unexpected 24A446 launchd-cache version')
    key = '/System/Library/LaunchDaemons/' + DAEMON + '.plist'
    jobs = merged['LaunchDaemons']
    if key in jobs or any(job.get('Label') == DAEMON for job in jobs.values()):
        raise ValueError('The OS cache already defines the Wi-Fi service')
    job = {'Label': DAEMON, 'ProgramArguments': [EXECUTABLE, '-Dsheng', '-ien0', '-c' + CONFIG, '-q', '-s'],
        'RunAtLoad': True, 'KeepAlive': True, 'ThrottleInterval': 3, 'UserName': 'root',
        'Umask': 0o77, 'ProcessType': 'Interactive'}
    jobs[key] = job
    # Retain the existing keys, types, and every stock job.
    cache = plistlib.dumps(merged, fmt=plistlib.FMT_BINARY, sort_keys=False)
    audited = plistlib.loads(cache)
    assert audited['LaunchDaemons'].pop(key) == job and audited == original
    sig, cache_hash = detached_signature(cache)
    (output / 'launchd.plist').write_bytes(cache)
    (output / 'launchd.plist.sig').write_bytes(sig)
    (output / 'wpa_supplicant.conf').write_text('ap_scan=1\n', encoding='utf-8')
    return cache_hash


def replace_wallpaper_copies(entries):
    layout = runpy.run_path(str(HERE / 'stage-wifi-association.py'))
    copies = {'wallpaper/': layout['BACKGROUND'], 'wallpaper-floating/': layout['FLOATING']}
    seen = {entry[0]: entry[1:] for entry in entries}
    drop = []
    for name, (mode, size, compressed) in seen.items():
        for old, catalog in copies.items():
            if name.startswith(old):
                actual = 'wallpaper-catalog/' + catalog + '/' + name.removeprefix(old)
                if actual not in seen:
                    raise ValueError(f'Missing wallpaper backing file: {actual}')
                actual_mode, actual_size, actual_bytes = seen[actual]
                if mode != actual_mode or size != actual_size or zlib.decompress(compressed) != zlib.decompress(actual_bytes):
                    raise ValueError(f'Wallpaper bytes or mode differ: {name}')
                drop += ['--drop', name]
    if not drop:
        raise ValueError('No duplicate wallpaper paths were found')
    return drop


def main():
    run, signed, stock, output = map(Path, sys.argv[1:])
    output.mkdir()
    read_codesig = runpy.run_path(str(WORK.parent / 'xuanyuan/work/v38-resume/metal-userspace-smoke/verify-plugin-signatures.py'))
    _, executable = read_codesig['code_directory'](signed)
    assert executable['page_size'] == PAGE
    cache_hash = build_job(stock, output)

    esp = run / 'esp.img'
    readback = ['mtype', '-i', str(esp)]
    parser = runpy.run_path(str(WORK / 'patch_gpuaddon_batch.py'))['parse_ngpuadd2']
    entries = parser(subprocess.check_output([*readback, ADDON]))
    duplicates = replace_wallpaper_copies(entries)
    subprocess.run([sys.executable, '-B', str(WORK / 'patch_gpuaddon_batch.py'), str(run),
        *duplicates, '--mode', 'wifi-bin/unixnu-wpa_supplicant=0755',
        f'wifi-bin/unixnu-wpa_supplicant={signed}',
        f'xpc/launchd.plist={output / "launchd.plist"}',
        f'xpc/launchd.plist.sig={output / "launchd.plist.sig"}',
        f'etc/wifi/wpa_supplicant.conf={output / "wpa_supplicant.conf"}'], check=True)
    original, updated = output / 'trust.before', output / 'trust.after'
    original.write_bytes(subprocess.check_output([*readback, TRUST]))
    subprocess.run([sys.executable, '-B', ROOT / 'UniXNU/scripts/trust-append-module.py', original,
        updated, cache_hash, executable['cdhash']], check=True)
    subprocess.run(['mcopy', '-o', '-i', esp, updated, TRUST], check=True)
    assert subprocess.check_output([*readback, TRUST]) == updated.read_bytes()
    (run / 'sha256.txt').write_text(''.join(f'{sha((run / name).read_bytes()).hex()}  {name}\n' for name in ('boot.img', 'esp.img')))
    (run / 'wifi-association-signatures.json').write_text(json.dumps({
        'supplicant': executable, 'owner_launchd_cache_cdhash': cache_hash, 'removed_wallpaper_duplicates': len(duplicates) // 2}, indent=2) + '\n')
    subprocess.run(['sha256sum', '-c', 'sha256.txt'], cwd=run, check=True)


if __name__ == '__main__':
    main()
