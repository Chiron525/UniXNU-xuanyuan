#!/usr/bin/env python3
"""Prepare a RAM-backed temporary boot using a key received over stdin."""

import argparse
import hashlib
import runpy
import struct
import time
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import zlib


WORK = Path(__file__).resolve().parents[1]
WIFI_CONFIG = 'etc/wifi/wpa_supplicant.conf'


def set_boot_utc(run):
    adt = runpy.run_path(str(WORK / 'patch_adt_homebar.py'))
    image = run / 'esp.img'
    path = '::/EFI/UniXNU/Payloads/kernel.macho.adt'
    reader = ['mtype', '-i', str(image), path]
    raw = subprocess.check_output(reader)
    tree, used = adt['parse_adt'](raw)
    if used != len(raw) or adt['encode_node'](tree) != raw:
        raise ValueError('The temporary ADT did not round-trip')
    chosen = next(node for node in tree['children'] if adt['prop_dict'](node)['name'] == b'chosen\0')
    epoch = int(time.time())
    if not 1735689600 <= epoch < 4102444800:
        raise ValueError('The host UTC clock is outside the supported range')
    adt['set_prop'](chosen, 'xuanyuan-boot-utc', struct.pack('<Q', epoch))
    updated = adt['encode_node'](tree)
    local = run.parent / 'timed-test.adt'
    local.write_bytes(updated)
    subprocess.run(['mcopy', '-o', '-i', image, local, path], check=True)
    if subprocess.check_output(reader) != updated:
        raise ValueError('Could not verify the temporary ADT UTC marker')
    hashes = []
    for name in ('boot.img', 'esp.img'):
        with (run / name).open('rb') as stream:
            hashes.append(f"{hashlib.file_digest(stream, 'sha256').hexdigest()}  {name}\n")
    (run / 'sha256.txt').write_text(''.join(hashes), encoding='ascii')
    local.unlink()


def stage_replay_config(run, channel):
    parse = runpy.run_path(str(WORK / 'patch_gpuaddon_batch.py'))['parse_ngpuadd2']
    entries = parse(subprocess.check_output(['mtype', '-i', str(run / 'esp.img'),
        '::/EFI/UniXNU/Payloads/kernel.macho.gpuaddon']))
    entry = next(record for record in entries if record[0] == WIFI_CONFIG)
    contents = zlib.decompress(entry[3])
    if channel is not None:
        contents = f'ap_scan=1\nfreq_list={2407 + 5 * channel}\n'.encode('ascii')
    config = run.parent / 'target-test.conf'
    config.write_bytes(b'# unixnu-wifi-web-test\n' + contents)
    return config


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('tag')
    parser.add_argument('--host-utc', action='store_true', help='seed the temporary guest from host UTC')
    parser.add_argument('--channel', type=int, choices=range(1, 14), help='target 2.4 GHz test channel')
    args = parser.parse_args()
    source = args.source.resolve(strict=True)
    tag = args.tag
    if source.parent != WORK or not source.name.startswith('boot-full-image4-bh-547-ipad11-wifi-web'):
        raise ValueError('Expected a local Wi-Fi replay build')
    if not re.fullmatch(r'bh-547-ipad11-bing[1-9][0-9]*', tag):
        raise ValueError('Expected a fresh Bing run tag')
    for script in ('run-unattended.ps1', 'Test-TemporaryBoot.ps1'):
        if not (WORK / script).is_file():
            raise ValueError('The temporary device runner is missing')
    passwd = bytearray(sys.stdin.buffer.readline(67).rstrip(b'\r\n'))
    if not 8 <= len(passwd) <= 63 or not all(48 <= char <= 57 for char in passwd):
        raise ValueError('Expected a Wi-Fi test key of 8–63 digits')
    root = Path(tempfile.mkdtemp(prefix='bh547-wifi-test-', dir='/dev/shm'))
    key = root / 'wifi.key'
    try:
        run = root / f'boot-full-image4-{tag}'
        run.mkdir(mode=0o700)
        for item in ('esp.img', 'boot.img', 'boot.json', 'sha256.txt'):
            shutil.copyfile(source / item, run / item)
        for script in ('run-unattended.ps1', 'Test-TemporaryBoot.ps1'):
            shutil.copyfile(WORK / script, root / script)
        key.touch(mode=0o600, exist_ok=False)
        key.write_bytes(passwd)
        config = stage_replay_config(run, args.channel)
        command = [sys.executable, '-B', WORK / 'patch_gpuaddon_batch.py', run,
            '--mode', 'etc/wifi/ui-test-key=0600', '--drop', WIFI_CONFIG]
        records = [f'etc/wifi/ui-test-key={key}', f'{WIFI_CONFIG}={config}']
        if subprocess.run(command + records, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode:
            raise RuntimeError('Could not stage the temporary ESP')
        if args.host_utc:
            set_boot_utc(run)
        print(root, flush=True)
    except BaseException:
        shutil.rmtree(root)
        raise
    finally:
        passwd[:] = bytes(len(passwd))
        key.unlink(missing_ok=True)


if __name__ == '__main__':
    print('Waiting for the temporary Wi-Fi test key on stdin', flush=True)
    main()
