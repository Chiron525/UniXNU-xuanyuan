#!/usr/bin/env python3
"""Build a platform test image from an existing, verified BH547 image pair."""

import argparse
import hashlib
import json
from pathlib import Path
import runpy
import shutil
import struct
import subprocess
import sys
import tempfile
import tomllib
import zlib


PAYLOAD = '::/EFI/UniXNU/Payloads/'
ADT_FILE = PAYLOAD + 'kernel.macho.adt'
BOOT_CONFIG_FILE = '::/EFI/UniXNU/unixnu.toml'
EDGE_MARKER = b'XGPU SMP edge clusters='
UI_CPU_MARKER = b'AMP_UI %s pid='
UFS_CHECKPOINT_MARKER = b'XGPU XDMA ufs checkpoint phase='
MEMORY_PROPERTIES = ('dram-base', 'dram-size', 'darwinboot-memory-size')
PRESERVED_ESP_FILES = (
    PAYLOAD + 'kernel.macho',
    PAYLOAD + 'kernel.macho.trustcache',
    PAYLOAD + 'kernel.macho.gpuaddon',
    PAYLOAD + 'scratch-data.img',
    BOOT_CONFIG_FILE,
    '::/EFI/BOOT/BOOTAA64.EFI',
)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def checksum(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def boot_device_tree(path, report):
    image = path.read_bytes()
    if digest(image) != report['image_sha256'] or image[:8] != b'ANDROID!':
        raise ValueError(f'{path} differs from the recorded Android boot image')
    kernel_size, ramdisk_size = struct.unpack_from('<II', image, 8)
    if struct.unpack_from('<I', image, 40)[0] != 4 or ramdisk_size:
        raise ValueError('Expected a version 4 BH547 boot image with a separate ESP')
    decoder = zlib.decompressobj(wbits=31)
    plain = decoder.decompress(image[4096:4096 + kernel_size])
    boot_dtb = decoder.unused_data
    if not decoder.eof or boot_dtb[:4] != bytes.fromhex('d00dfeed'):
        raise ValueError('Expected gzip firmware followed by an appended boot FDT')
    if digest(plain[report['shim_bytes']:]) != report['fd_sha256']:
        raise ValueError('Baseline firmware differs from boot.json')
    if digest(boot_dtb) != report['dtb_sha256']:
        raise ValueError('Baseline boot FDT differs from boot.json')
    return boot_dtb


def fat_read(image, name):
    return subprocess.check_output(['mtype', '-i', image, name])


def configure_dma_probe(esp, output, boot_config, mode):
    ufs_checkpoint = False
    if mode:
        kernel = fat_read(esp, PAYLOAD + 'kernel.macho')
        if b'gpu-prime' in kernel or b'xdr\0' not in kernel:
            raise ValueError('Unexpected DMA probe boot argument support in the selected kernel')
        inactive = b' gpu-prime=0 '
        if boot_config.count(inactive) != 1 or b' xdr=' in boot_config:
            raise ValueError('Could not replace the retired gpu-prime argument')
        boot_config = boot_config.replace(inactive, f' xdr={mode} '.encode('ascii'), 1)
        config = tomllib.loads(boot_config.decode('utf-8'))
        entry = next(item for item in config['entry'] if item['id'] == 'xnu')
        if len(entry['args'].encode('ascii')) > 1023 or f'xdr={mode}' not in entry['args'].split():
            raise ValueError('The DMA boot command does not fit the DarwinBoot command line')
        ufs_checkpoint = bool(mode & 1 and UFS_CHECKPOINT_MARKER in kernel)
    config_path = output / 'unixnu.toml'
    config_path.write_bytes(boot_config)
    if mode:
        subprocess.run(['mcopy', '-o', '-i', esp, config_path, BOOT_CONFIG_FILE], check=True)
    if fat_read(esp, BOOT_CONFIG_FILE) != boot_config:
        raise ValueError('The boot configuration did not round-trip through the ESP')
    return digest(boot_config), ufs_checkpoint


def memory_properties(adt, chosen):
    properties = {}
    for name, value, offset in chosen(adt)[0]:
        if name in MEMORY_PROPERTIES:
            if name in properties or len(value) != 8:
                raise ValueError(f'Expected one 64-bit ADT property {name}')
            properties[name] = (value, offset)
    if set(properties) != set(MEMORY_PROPERTIES):
        raise ValueError('ADT does not describe all three handoff memory properties')
    return properties


def platform_properties(adt, read_node, include_cluster_types=True):
    root, end = read_node(adt, 0)
    if end != len(adt):
        raise ValueError('Expected one complete ADT')

    def children(node):
        return {properties(child)['name']: child for child in node[1]}

    def properties(node):
        return {name: value for name, value, _ in node[0]}

    def select(node, *keys):
        return tuple(properties(node)[key] for key in keys)

    nodes = children(root)
    arm_io = nodes[b'arm-io\0']
    cpu_nodes = children(nodes[b'cpus\0'])
    cpu_values = {
        name: (*select(node, 'reg', 'state', 'timebase-frequency'),
               properties(node).get('cluster-type') if include_cluster_types else None)
        for name, node in cpu_nodes.items()
    }
    if len(cpu_values) != 8:
        raise ValueError('Expected eight CPU nodes for xuanyuan')
    return (
        cpu_values,
        select(nodes[b'psci\0'], 'method', 'compatible'),
        select(arm_io, 'ranges'),
        select(children(arm_io)[b'intc\0'], 'reg', 'redistributor-stride', 'compatible'),
    )


def apply_cpu_clusters(adt, cluster_types):
    adt_io = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'patch_adt_homebar.py'))
    parse, encode, props, put = (adt_io[name] for name in ('parse_adt', 'encode_node', 'prop_dict', 'set_prop'))
    root, end = parse(adt)
    if end != len(adt) or encode(root) != adt:
        raise ValueError('Staged ADT cannot be round-tripped without changes')
    cpus = next(node for node in root['children'] if props(node)['name'] == b'cpus\0')
    nodes = {props(node)['name']: node for node in cpus['children']}
    if nodes.keys() != cluster_types.keys():
        raise ValueError('CPU cluster profile and staged ADT have different CPU nodes')
    for name, node in nodes.items():
        put(node, 'cluster-type', cluster_types[name])
    return encode(root)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for path in ('unixnu', 'board', 'soc', 'firmware-board', 'uefi', 'fd', 'baseline', 'output'):
        parser.add_argument(f'--{path}', required=True, type=Path)
    parser.add_argument('--dma-probe', type=int, choices=(0, 1, 2, 3, 5, 7, 10, 11, 15), default=0,
                        help='xdr mask for UFS and Wi-Fi warm-reset and guard probes')
    parser.add_argument('--cpu-amp', action='store_true',
                        help='add the measured CPU cluster classes to an Edge scheduler build')
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)

    sys.path.insert(0, str(args.unixnu / 'scripts'))
    from unixnu import bootimg, devicetree
    from unixnu.cli import parser as unixnu_parser
    from unixnu.config import Context

    baseline_report = json.loads((args.baseline / 'boot.json').read_text())
    baseline_dtb = boot_device_tree(args.baseline / 'boot.img', baseline_report)
    adt_reader = runpy.run_path(str(args.unixnu / 'local-tools/adt-chosen.py'))
    chosen = adt_reader['find_chosen']
    read_node = adt_reader['read_node']

    with tempfile.TemporaryDirectory(prefix='platform-image-', dir=args.output.parent) as directory:
        output = Path(directory) / 'image'
        output.mkdir()
        hardware_dtb = output / 'hardware.dtb'
        stock_dtb = Path(directory) / 'bootloader.dtb'
        stock_dtb.write_bytes(baseline_dtb)
        dts = args.board / 'dts/xuanyuan.dts'
        includes = ['-i', args.soc / 'dts', '-i', dts.parent, '-i', Path(__file__).resolve().parent]
        board = tomllib.loads((args.board / 'board.toml').read_text())

        def compile_adt(source):
            subprocess.run([
                'dtc', '-I', 'dts', '-O', 'dtb', *includes, '-o', hardware_dtb, source,
            ], check=True)
            return devicetree.generate(hardware_dtb, board)

        generated_adt = compile_adt(dts)
        generated_properties = platform_properties(generated_adt, read_node, args.cpu_amp)
        if args.cpu_amp and all(cpu[3] is None for cpu in generated_properties[0].values()):
            # Archived board inputs predate the stock cluster classification.
            staged_dts = Path(directory) / 'xuanyuan-amp.dts'
            staged_dts.write_text(dts.read_text() + '\n/include/ "xuanyuan-cpu-clusters.dtsi"\n')
            generated_adt = compile_adt(staged_dts)
            generated_properties = platform_properties(generated_adt, read_node)
        expected = memory_properties(generated_adt, chosen)
        memory = {name: int.from_bytes(value, 'little') for name, (value, _) in expected.items()}
        if not 0 < memory['darwinboot-memory-size'] <= memory['dram-size']:
            raise ValueError('DarwinBoot requests more RAM than the hardware handoff describes')

        opts = unixnu_parser().parse_args([
            'status', '-D', str(args.firmware_board), '--out', str(Path(directory) / 'build'),
            '--local-module', f'soc:sm8750={args.soc}',
        ])
        ctx = Context(opts)
        bootimg.build(ctx, args.uefi, args.fd, stock_dtb, output=output / 'boot.img')
        report = json.loads((output / 'boot.json').read_text())
        if boot_device_tree(output / 'boot.img', report) != baseline_dtb:
            raise ValueError('The bootloader compatibility FDT changed')
        if report['fd_sha256'] != checksum(args.fd):
            raise ValueError('The boot image did not use the candidate firmware')

        original_esp = args.baseline / 'esp.img'
        esp = output / 'esp.img'
        shutil.copyfile(original_esp, esp)
        baseline_kernel = fat_read(original_esp, PAYLOAD + 'kernel.macho')
        if (EDGE_MARKER in baseline_kernel) != args.cpu_amp:
            raise ValueError('The CPU cluster profile must match the selected kernel scheduler')
        baseline_adt = fat_read(original_esp, ADT_FILE)
        original = memory_properties(baseline_adt, chosen)
        candidate_adt = bytearray(baseline_adt)
        for name, (value, _) in expected.items():
            _, offset = original[name]
            candidate_adt[offset:offset + len(value)] = value
        candidate_adt = bytes(candidate_adt)
        if args.cpu_amp:
            cluster_types = {name: cpu[3] for name, cpu in generated_properties[0].items()}
            expected_clusters = [struct.pack('<I', ord('E'))] * 6 + [struct.pack('<I', ord('P'))] * 2
            if [value for _, value in sorted(cluster_types.items())] != expected_clusters:
                raise ValueError('Expected six E and two P cores in the xuanyuan cluster profile')
            candidate_adt = apply_cpu_clusters(candidate_adt, cluster_types)
        if generated_properties != platform_properties(candidate_adt, read_node):
            raise ValueError('CPU, PSCI or GIC properties in the ESP ADT differ from the selected board')
        adt_path = output / 'kernel.macho.adt.patched'
        adt_path.write_bytes(candidate_adt)
        subprocess.run(['mcopy', '-o', '-i', esp, adt_path, ADT_FILE], check=True)
        if fat_read(esp, ADT_FILE) != candidate_adt:
            raise ValueError('The patched ADT did not round-trip through the ESP')

        preserved = {}
        for path in PRESERVED_ESP_FILES:
            if args.dma_probe and path == BOOT_CONFIG_FILE:
                continue
            before = digest(fat_read(original_esp, path))
            if digest(fat_read(esp, path)) != before:
                raise ValueError(f'Unexpected change to {path}')
            preserved[path.removeprefix('::/')] = before
        config_sha256, ufs_checkpoint = configure_dma_probe(
            esp, output, fat_read(original_esp, BOOT_CONFIG_FILE), args.dma_probe)
        for name in ('data-volatile.json', 'prelink.json', 'kernel-checksum.txt'):
            shutil.copyfile(args.baseline / name, output / name)

        hashes = {name: checksum(output / name) for name in ('boot.img', 'esp.img')}
        (output / 'sha256.txt').write_text(''.join(f'{sha}  {name}\n' for name, sha in hashes.items()))
        evidence = {
            'baseline': str(args.baseline),
            'baseline_boot_sha256': baseline_report['image_sha256'],
            'baseline_esp_sha256': checksum(original_esp),
            'firmware_sha256': report['fd_sha256'],
            'bootloader_dtb_sha256': report['dtb_sha256'],
            'hardware_dtb_sha256': checksum(hardware_dtb),
            'adt_sha256': digest(candidate_adt),
            'adt_memory': {name: hex(value) for name, value in memory.items()},
            'preserved_esp_files': preserved,
            'boot_config_sha256': config_sha256,
            'dma_probe': args.dma_probe,
            'images': hashes,
        }
        if args.cpu_amp:
            evidence['cpu_clusters'] = {
                name.rstrip(b'\0').decode('ascii'): chr(int.from_bytes(kind, 'little'))
                for name, kind in cluster_types.items()
            }
            if UI_CPU_MARKER in baseline_kernel:
                evidence['cpu_cluster_ui_trace'] = True
        if ufs_checkpoint:
            evidence['ufs_reset_checkpoint_block'] = 8190
        (output / 'platform-build.json').write_text(json.dumps(evidence, indent=2) + '\n')
        output.rename(args.output)
    print(args.output)


if __name__ == '__main__':
    main()
