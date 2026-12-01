#!/usr/bin/env python3
"""Stage the verified owner-built Metal bundle in a new temporary-boot image."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tomllib
import uuid

from patch_adt_homebar import encode_node, parse_adt, prop_dict, set_prop


PAYLOAD = '::/EFI/UniXNU/Payloads'
PLUGIN_PATH = 'addons/NativeAdrenoMetal.bundle'
REPLACED_FILES = ('NativeAdrenoMetal', 'gpu-build.json', '_CodeSignature/CodeResources')
KEEP_PAYLOADS = ('kernel.macho', 'kernel.macho.adt', 'scratch-data.img')


def file_hash(path: Path) -> str:
    with path.open('rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()


def require(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def fat_read(image: Path, path: str) -> bytes:
    return subprocess.check_output(['mtype', '-i', str(image), path])


def replace_owner_plugin(data: bytes, old: bytes, new: bytes, turnip: bytes) -> bytes:
    count, = struct.unpack_from('<I', data)
    require(count == 4, 'Unexpected trust-container layout')
    starts = struct.unpack_from('<4I', data, 4)
    start = starts[-1]
    version, _, entries = struct.unpack_from('<I16sI', data, start)
    require(version == 2 and entries == 2 and len(data) - start == 72, 'Invalid owner module')
    require(old not in data[:start] and new not in data and old != new, 'Unexpected registered hash')
    register = data[start + 24:]
    expected = b''.join(h + b'\x02\0\0\0' for h in sorted((old, turnip)))
    require(register == expected, 'The owner module does not match the baseline driver pair')
    pair = sorted((new, turnip))
    identity = uuid.uuid5(uuid.NAMESPACE_URL, 'org.blu-sharky.adreno-metal:' + ''.join(h.hex() for h in pair))
    owner = struct.pack('<I16sI', 2, identity.bytes, len(pair))
    return data[:start] + owner + b''.join(h + b'\x02\0\0\0' for h in pair)


def configure_boot(path: Path, esp: Path, memoryless_off: bool, pool_mib: int | None,
                   page_flip: int | None) -> None:
    text = path.read_text()
    match, = list(re.finditer(r'^args[ \t]*=[ \t]*"([^"\n]*)"$', text, re.M))
    new_args = match[1]
    if pool_mib is not None:
        new_args, occurrences = re.subn(r'(?<!\S)xpool=\d+(?=\s|$)', f'xpool={pool_mib}', new_args)
        require(occurrences == 1, 'Expected one GPU pool argument')
    if page_flip is not None:
        new_args, occurrences = re.subn(r'(?<!\S)xflip=[12](?=\s|$)', f'xflip={page_flip}', new_args)
        require(occurrences == 1, 'Expected one double-buffering argument')
    if memoryless_off:
        require('ca-memoryless=' not in new_args, 'The base already selects memoryless behavior')
        new_args += ' ca-memoryless=0'
    require(len(new_args.encode()) < 1024, 'Updated boot line exceeds the loader limit')
    changed = text[:match.start(1)] + new_args + text[match.end(1):]
    parsed = next(e for e in tomllib.loads(changed)['entry'] if e['id'] == 'xnu')
    require(parsed['args'] == new_args, 'Updated args are outside the XNU entry')
    path.write_text(changed, newline='\n')
    fat_path = '::/EFI/UniXNU/unixnu.toml'
    subprocess.run(['mcopy', '-o', '-i', str(esp), str(path), fat_path], check=True)
    require(fat_read(esp, fat_path) == path.read_bytes(), 'Boot arguments readback differs')


def configure_machine_timeouts(path: Path, esp: Path, limits_ms: dict[str, int]) -> None:
    raw = path.read_bytes()
    tree, end = parse_adt(raw)
    require(end == len(raw) and encode_node(tree) == raw, 'Cannot round-trip the staged ADT')
    compatible = prop_dict(tree)['compatible'].rstrip(b'\0').split(b'\0')
    require(b'xiaomi,xuanyuan' in compatible, 'Expected the xuanyuan board')
    nodes = [node for node in tree['children'] if prop_dict(node)['name'] == b'machine-timeouts\0']
    require(len(nodes) <= 1, 'Duplicate machine-timeouts nodes')
    if nodes:
        timeouts = nodes[0]
    else:
        timeouts = {'props': [('name', b'machine-timeouts\0')], 'children': []}
        tree['children'].append(timeouts)
    for name, milliseconds in limits_ms.items():
        value = struct.pack('<Q', milliseconds * 1_000_000_000)
        set_prop(timeouts, name, value)
        # DEVELOPMENT kernels reload these timeouts at the end of bsd_init.
        set_prop(timeouts, f'{name}-b', value)
    path.write_bytes(encode_node(tree))
    fat_path = f'{PAYLOAD}/kernel.macho.adt'
    subprocess.run(['mcopy', '-o', '-i', str(esp), str(path), fat_path], check=True)
    require(fat_read(esp, fat_path) == path.read_bytes(), 'Machine timeout ADT readback differs')


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('base', type=Path)
    parser.add_argument('build', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('--baseline-report', type=Path, required=True)
    parser.add_argument('--ca-memoryless-off', action='store_true')
    parser.add_argument('--gpu-pool-mib', type=int, choices=(512, 768, 1024))
    parser.add_argument('--page-flip-mode', type=int, choices=(1, 2))
    parser.add_argument('--interrupt-timeout-ms', type=int, choices=(1, 2, 3, 4, 5))
    parser.add_argument('--preemption-timeout-ms', type=int, choices=(10, 12, 15, 20))
    args = parser.parse_args()
    files = ('boot.img', 'esp.img')
    subprocess.run(['sha256sum', '-c', 'sha256.txt'], check=True, cwd=args.base)

    baseline = json.loads(args.baseline_report.read_text())
    built = json.loads((args.build / 'verified-signatures.json').read_text())
    bundle = args.build / 'NativeAdrenoMetal.bundle'
    for key, name in (('plugin', 'NativeAdrenoMetal'), ('turnip', 'libvulkan_freedreno.dylib')):
        require(file_hash(bundle / name) == built[key]['sha256'], f'{name} differs from the verified build')
    require(baseline['turnip'] == built['turnip'], 'Turnip differs from the baseline')
    trust_path = f'{PAYLOAD}/kernel.macho.trustcache'
    old_trust = fat_read(args.base / 'esp.img', trust_path)
    trust = replace_owner_plugin(old_trust, bytes.fromhex(baseline['plugin']['cdhash']),
                                bytes.fromhex(built['plugin']['cdhash']), bytes.fromhex(baseline['turnip']['cdhash']))

    args.out.mkdir()
    for name in (*files, 'boot.json', 'data-volatile.json', 'kernel-checksum.txt',
                 'kernel.macho.adt.orig', 'kernel.macho.adt.patched', 'prelink.json', 'unixnu.toml'):
        shutil.copyfile(args.base / name, args.out / name)
    esp = args.out / 'esp.img'
    if args.ca_memoryless_off or args.gpu_pool_mib is not None or args.page_flip_mode is not None:
        configure_boot(args.out / 'unixnu.toml', esp, args.ca_memoryless_off, args.gpu_pool_mib, args.page_flip_mode)
    limits_ms = {name: value for name, value in (
        ('interrupt-masked', args.interrupt_timeout_ms), ('sched-preemption', args.preemption_timeout_ms),
    ) if value is not None}
    if limits_ms:
        configure_machine_timeouts(args.out / 'kernel.macho.adt.patched', esp, limits_ms)
    target = args.out / 'owner-trust-verified.bin'
    target.write_bytes(trust)
    subprocess.run(['mcopy', '-o', '-i', str(esp), str(target), trust_path], check=True)
    require(fat_read(esp, trust_path) == trust, 'Trust readback differs from the verified owner module')

    command = [sys.executable, str(Path(__file__).with_name('patch_gpuaddon_batch.py')), str(args.out)]
    for path in REPLACED_FILES:
        command.extend(('--drop', f'{PLUGIN_PATH}/{path}'))
    command.extend(f'{PLUGIN_PATH}/{path}={bundle / path}' for path in REPLACED_FILES)
    subprocess.run(command, check=True)
    for name in KEEP_PAYLOADS:
        path = f'{PAYLOAD}/{name}'
        expected = ((args.out / 'kernel.macho.adt.patched').read_bytes()
                    if name == 'kernel.macho.adt' and limits_ms
                    else fat_read(args.base / 'esp.img', path))
        require(fat_read(esp, path) == expected, f'{name} differs from the expected payload')
    shutil.copyfile(args.build / 'verified-signatures.json', args.out / 'verified-signatures.json')


if __name__ == '__main__':
    main()
