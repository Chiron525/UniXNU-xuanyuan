#!/usr/bin/env python3
"""Check the hardware evidence from one platform and memory boot."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import runpy
from statistics import median
import struct
import subprocess
import tomllib


FAT_MAP = '::/EFI/BOOT/dada-uefi-memmap.txt'
FAT_PAYLOAD = '::/EFI/UniXNU/Payloads/'
FAT_CONFIG = '::/EFI/UniXNU/unixnu.toml'
RESCUE_BASELINE = 'd0293243c9b2b56b802208b6ff545e7effd5f874cff42f8ff33094e6de165a6c'
SMMUV2_CONTEXT_FAULT = 0xC00001FE
EFI_PAGE_SIZE = 4096
EFI_RESERVED = 0
EFI_LOADER_CODE = 1
EFI_BOOT_SERVICES_DATA = 4
EFI_CONVENTIONAL_MEMORY = 7
# dadaPkg MemoryMapLib publishes this firmware volume as boot-services data.
UEFI_FD_BASE = 0xA7100000
UEFI_FD_SIZE = 0x300000
ADT_MEMORY_PROPERTIES = ('dram-base', 'dram-size', 'darwinboot-memory-size')
XYLOG_BLOCKS = 8192
XYLOG_PANIC_BLOCK = 5132
UFS_CHECKPOINT_BLOCK = XYLOG_BLOCKS - 2
DMA_PROBE_BITS = {'ufs': (1, 4), 'wifi': (2, 8)}
# (context bank, stream count, IOVA, bytes) from AppsSmmuDmaPort.h and .cpp.
APPS_DMA_LAYOUT = {'ufs': (81, 1, 0xeb7c0000, 0x3e000), 'wifi': (82, 2, 0xe3c00000, 0x7800000)}


def need(condition, message):
    if not condition:
        raise ValueError(message)


def file_sha256(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def fat_read(esp, filename):
    return subprocess.check_output(['mtype', '-i', esp, filename])


def check_log_capture(run, decoded):
    before = (run / 'xylog-before-header.sha256').read_text().strip()
    after = (run / 'xylog-after-header.sha256').read_text().strip()
    need(re.fullmatch(r'[\da-f]{64}', before) and re.fullmatch(r'[\da-f]{64}', after) and before != after,
         'The current XYLOG header was not distinguished from the preceding boot')
    raw = decoded.with_suffix('.bin').read_bytes()
    need(len(raw) == XYLOG_BLOCKS * EFI_PAGE_SIZE, 'Unexpected raw XYLOG length')
    need(hashlib.sha256(raw[:EFI_PAGE_SIZE]).hexdigest() == after,
         'The raw XYLOG header differs from the captured record')
    captured = (run / 'xylog-decoded.sha256').read_text().strip()
    decoded_data = decoded.read_bytes()
    need(hashlib.sha256(decoded_data).hexdigest() == captured,
         'The decoded XYLOG differs from the log captured for this run')
    need(not (run / 'panic-record.txt').exists(), 'The persistent XNU panic record changed during this boot')
    panic_before, panic_after = (run / f'panic-{when}.sha256' for when in ('before', 'after'))
    if panic_before.exists() or panic_after.exists():
        need(panic_before.exists() and panic_after.exists(), 'Missing persistent XNU panic-slot fingerprint')
        prior = panic_before.read_text().strip()
        current = panic_after.read_text().strip()
        panic_at = XYLOG_PANIC_BLOCK * EFI_PAGE_SIZE
        observed = hashlib.sha256(raw[panic_at:panic_at + EFI_PAGE_SIZE]).hexdigest()
        need(prior == current == observed,
             'The persistent XNU panic slot changed during this boot')
    decoder = runpy.run_path(str(Path(__file__).resolve().parents[2] / 'work-bh472/decode_xylog.py'))
    expected = hashlib.sha256()
    for line in decoder['current_capture_lines'](raw):
        expected.update(line.encode('utf-8'))
    need(expected.hexdigest() == captured, 'The decoded XYLOG differs from the retained raw rounds')
    return decoded_data.decode('utf-8'), {
        'xylog_raw_sha256': hashlib.sha256(raw).hexdigest(),
        'xylog_decoded_sha256': captured,
    }


def verify_ufs_checkpoint(run, raw, slot):
    need(slot == UFS_CHECKPOINT_BLOCK, 'The UFS reset checkpoint is outside the designated XYLOG slot')
    before = (run / 'ufs-reset-before.sha256').read_text().strip()
    header_after = (run / 'xylog-after-header.sha256').read_text().strip()
    need(re.fullmatch(r'[0-9a-f]{64}', before), 'Invalid pre-boot UFS checkpoint fingerprint')
    with raw.open('rb') as stream:
        need(stream.seek(0, 2) == XYLOG_BLOCKS * EFI_PAGE_SIZE, 'Unexpected raw XYLOG length')
        stream.seek(0)
        need(hashlib.sha256(stream.read(EFI_PAGE_SIZE)).hexdigest() == header_after,
             'The raw XYLOG header differs from the captured record')
        stream.seek(slot * EFI_PAGE_SIZE)
        block = stream.read(EFI_PAGE_SIZE)
    after = hashlib.sha256(block).hexdigest()
    checkpoint = {'before': before, 'after': after, 'fresh': before != after}
    if checkpoint['fresh']:
        need(block[:8] == b'XURST001', 'The UFS checkpoint changed without the expected record magic')
        tick, phase = struct.unpack_from('<QI', block, 8)
        need(tick > 0 and 1 <= phase <= 8, 'Invalid UFS checkpoint tick or phase')
        stage, separator, _ = block[20:84].partition(b'\0')
        need(stage and separator, 'Missing UFS checkpoint stage')
        checkpoint.update(tick=tick, phase=phase, stage=stage.decode('ascii'))
    recorded = json.loads((run / 'ufs-reset-checkpoint.json').read_text())
    need(checkpoint == recorded, 'The captured UFS checkpoint differs from its raw XYLOG block')
    return checkpoint


def parse_map(data):
    lines = data.decode('ascii').rstrip().splitlines()
    header = re.fullmatch(r'EFI memory map: (\d+) descriptors .*', lines[0]) if lines else None
    need(header is not None, 'Missing UEFI memory-map header')
    count = int(header[1])
    summary = re.fullmatch(r'total (\d+) pages \((\d+) MiB\), conventional (\d+) pages \((\d+) MiB\)', lines[-1])
    if summary:
        lines.pop()
    regions = []
    for number, line in enumerate(lines[1:], start=2):
        if not line.strip():
            continue
        match = re.fullmatch(r'\s*([0-9A-Fa-f]+)\s+(\d+) pages\s+type=(\d+) attr=[0-9A-Fa-f]+\s*', line)
        need(match is not None, f'Invalid UEFI memory descriptor on line {number}')
        address, pages, region_type = match.groups()
        start = int(address, 16)
        end = start + int(pages) * EFI_PAGE_SIZE
        need(start % EFI_PAGE_SIZE == 0 and start < end <= (1 << 64),
             f'Invalid UEFI memory region on line {number}')
        regions.append((start, end, int(region_type)))
    need(0 < len(regions) == count, f'UEFI memory map is incomplete ({len(regions)} of {count})')
    regions.sort()
    for (start, end, _), (next_start, _, _) in zip(regions, regions[1:]):
        need(end <= next_start, f'UEFI descriptors overlap at {start:#x} and {next_start:#x}')
    if summary:
        total = sum((end - start) // EFI_PAGE_SIZE for start, end, _ in regions)
        free = sum((end - start) // EFI_PAGE_SIZE for start, end, kind in regions if kind == EFI_CONVENTIONAL_MEMORY)
        need(tuple(map(int, summary.groups())) == (total, total >> 8, free, free >> 8),
             'UEFI memory-map totals differ from the descriptor list')
    return regions


def require_coverage(regions, label, start, size, types):
    end = start + size
    overlaps = [(a, b, kind) for a, b, kind in regions if a < end and start < b]
    cursor = start
    for base, limit, kind in overlaps:
        need(kind in types, f'{label} overlaps a UEFI descriptor of type {kind} at {base:#x}')
        need(base <= cursor, f'{label} has an uncovered page at {cursor:#x}')
        cursor = max(cursor, min(limit, end))
    need(cursor == end, f'{label} has an uncovered page at {cursor:#x}')


def fdt_reg(dtb, path):
    values = subprocess.check_output(['fdtget', '-t', 'x', dtb, path, 'reg'], text=True).split()
    need(len(values) == 4, f'{path} should have one 64-bit address and size')
    high_address, low_address, high_size, low_size = (int(value, 16) for value in values)
    return (high_address << 32) | low_address, (high_size << 32) | low_size


def verify_memory_handoff(dtb, adt, declared):
    adt_reader = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'patch_adt_homebar.py'))
    root, end = adt_reader['parse_adt'](adt)
    need(end == len(adt), 'Expected one complete booted ADT')
    chosen = [node for node in root['children'] if adt_reader['prop_dict'](node).get('name') == b'chosen\0']
    need(len(chosen) == 1, 'The booted ADT should have one /chosen node')
    values = [(name, value) for name, value in chosen[0]['props'] if name in ADT_MEMORY_PROPERTIES]
    need(len(values) == len(ADT_MEMORY_PROPERTIES) and all(len(value) == 8 for _, value in values),
         'Expected three 64-bit memory properties in the booted ADT')
    actual = {name: int.from_bytes(value, 'little') for name, value in values}
    need(actual == {name: int(declared[name], 16) for name in ADT_MEMORY_PROPERTIES},
         'The booted ADT memory properties differ from the build manifest')
    nodes = subprocess.check_output(['fdtget', '-l', dtb, '/'], text=True).splitlines()
    memory = [node for node in nodes if node == 'memory' or node.startswith('memory@')]
    need(len(memory) == 1, 'The hardware DTB should have one memory node')
    base, size, window_size = (actual[name] for name in ADT_MEMORY_PROPERTIES)
    need(fdt_reg(dtb, '/' + memory[0]) == (base, size),
         'The booted ADT DRAM range differs from the hardware DTB')
    return base, size, window_size


def translated_domains(data, expected=('ufs', 'wifi')):
    domains = {}
    for device, phase, bank, asid, iova, pa, size, pages, streams in re.findall(
            r'XDMA (ufs|wifi) (active=1|reattach rc=0) bank=(\d+) asid=(\d+)\b'
            r'(?: iova=([\da-f]+) pa=([\da-f]+) bytes=([\da-f]+) pages=(\d+) routes=(\d+)\b)?', data):
        if device not in expected:
            continue
        bank, asid = int(bank), int(asid)
        need(1 <= asid <= 255, f'{device} reported an invalid DMA ASID')
        if phase == 'reattach rc=0':
            # A parked bank can receive a fresh ASID if another driver acquired its old one.
            domain = domains.get(device)
            need(domain is not None and domain['bank'] == bank,
                 f'{device} reattached outside its recorded DMA bank')
            domain['asid'] = asid
            continue
        need(iova, f'{device} DMA activation record is incomplete')
        domain = {'bank': bank, 'asid': asid, 'iova': int(iova, 16),
                  'base': int(pa, 16), 'size': int(size, 16), 'pages': int(pages),
                  'streams': int(streams), 'mode': 'stage1'}
        need(domain['pages'] > 0 and domain['size'] == EFI_PAGE_SIZE * domain['pages'] and
             domain['base'] != domain['iova'], f'{device} did not report a bounded and non-identity DMA map')
        need(tuple(domain[key] for key in ('bank', 'streams', 'iova', 'size')) == APPS_DMA_LAYOUT[device],
             f'{device} DMA activation differs from the board DMA layout')
        need(domains.setdefault(device, domain) == domain, f'{device} DMA activation records disagree')
    missing = set(expected) - domains.keys()
    need(not missing, f'Missing translated DMA activation for {", ".join(sorted(missing))}')
    if len(domains) == 2:
        ufs, wifi = domains['ufs'], domains['wifi']
        need(ufs['bank'] != wifi['bank'] and ufs['asid'] != wifi['asid'], 'The DMA contexts share a bank or ASID')
    if 'wifi' in domains:
        wifi = domains['wifi']
        routes = set(re.findall(r'XDMA wifi routes sid=1401 slot=(\d+) sid=1400 slot=(\d+) bank=(\d+) bme=0\b',
                                data))
        need(len(routes) == 1, 'The two Wi-Fi requester IDs lack a consistent route record')
        slot, root_slot, bank = map(int, routes.pop())
        need(slot != root_slot and bank == wifi['bank'],
             'The two Wi-Fi requester IDs were not bound before enabling bus mastering')
        wifi['slots'] = [slot, root_slot]
    return domains


def check_translated_ranges(domains, arena, window):
    arena_end = arena['base'] + arena['size']
    for device, domain in domains.items():
        iova, base, size = (domain[key] for key in ('iova', 'base', 'size'))
        need(arena['base'] <= iova < iova + size <= arena_end - EFI_PAGE_SIZE,
             f'{device} DMA IOVA exceeds the reserved sandbox or covers its guard page')
        need(base % EFI_PAGE_SIZE == 0, f'{device} DMA backing is not page aligned')
        if device == 'wifi':
            need(base == arena['base'] and base + size <= arena_end - EFI_PAGE_SIZE,
                 'Wi-Fi DMA pages differ from the board reservation')
        else:
            need(window[0] <= base < base + size <= window[1], 'UFS DMA pages are outside the DarwinBoot allocation')


def dma_ownership(data, translated):
    if translated:
        domains = translated_domains(data)
        return domains['ufs'], domains['wifi']

    ownership = re.search(r'UFS_SMMU bypass=1 .*?ufs_bank=(\d+) wifi_bank=(\d+) slot=(\d+) rp_slot=(\d+) pa=([\da-f]+) bytes=([\da-f]+) cb=1 .*?tlbg=0\b', data)
    need(ownership is not None and ownership[1] != ownership[2] and ownership[3] != ownership[4],
         'Wi-Fi DMA arena or separate stream routes were not published')
    return ({'bank': int(ownership[1]), 'mode': 'bypass'},
            {'bank': int(ownership[2]), 'slots': [int(ownership[3]), int(ownership[4])],
             'base': int(ownership[5], 16), 'size': int(ownership[6], 16)})


def check_sample_window(data, require_full=True):
    header = re.search(r'^# xylog header .*\bround=(\d+) .*\bpanicp=(\d+) trapp=(\d+)', data, re.M)
    if require_full:
        need(header is not None and header.groups() == ('180', '0', '0'),
             'XNU did not complete 180 samples with zero panic and trap records')
    else:
        need(header is not None and int(header[1]) > 0 and header[2] == header[3] == '0',
             'The probe has no samples or XNU recorded a panic or trap')


def check_cpu_counters(data):
    cpu_samples = re.findall(r'XGPU SMP run=7 t=([\d/]+) sgi=([\d/]+)', data)
    need(len(cpu_samples) >= 2, 'Expected at least two eight-core timer and IPI samples')
    growth = {}
    for index, label in enumerate(('timer', 'ipi')):
        first = list(map(int, cpu_samples[0][index].split('/')))
        last = list(map(int, cpu_samples[-1][index].split('/')))
        need(len(first) == len(last) == 8 and all(end > start for start, end in zip(first, last)),
             f'{label} did not advance on every CPU')
        growth[label] = [end - start for start, end in zip(first, last)]
    return growth


def check_gpu_presentation(data):
    samples = [tuple(map(int, sample)) for sample in re.findall(
        r'XGPU GOP rdy=1 fail=(\d+) tr=0 off=(\d+) cmp=(\d+) gfail=(\d+) abn=(\d+)\b', data)]
    need(len(samples) >= 2 and samples[-1][2] > samples[0][2],
         'GOP GPU copy completions did not advance')
    need(all(not (failure or copy_failure or abandoned)
             for failure, _, _, copy_failure, abandoned in samples),
         'GOP GPU copy failed or was abandoned')
    _, offered, completed, _, _ = samples[-1]
    need(0 <= offered - completed <= 1, 'GOP GPU copies did not keep up with offers')
    return {'display_gpu_offers': offered, 'display_gpu_completions': completed}


def check_flip_copy_timing(data):
    copies = (tuple(map(int, item)) for item in re.findall(
        r'xuanyuan-fb: copy (\d+): 18432000 bytes in (\d+) us\b', data))
    alternating = [[], []]
    for number, usec in copies:
        alternating[number % 2].append(usec)
    need(all(len(group) >= 4 for group in alternating), 'Missing copy timings for one of the GOP buffers')
    even, odd = map(median, alternating)
    need(max(even, odd) <= 1_000_000 / 60, 'A GOP buffer exceeded the 60 Hz frame budget for its median copy')
    return {'display_copy_median_us': {'even': even, 'odd': odd},
            'display_copy_samples': {'even': len(alternating[0]), 'odd': len(alternating[1])}}


def check_flip_cadence(data, poll_ms, direct_fence_poll=False):
    results = {}
    pattern = (r'XGPU XCADENCE phase=(home|scroll|stress) poll-ms=(\d+) window-us=(\d+) flips=(\d+) '
               r'gt25=(\d+) gt34=(\d+) gt50=(\d+) max-gap-us=(\d+) latch-max-us=(\d+) '
               r'fence-max-us=(\d+) fence-gt8=(\d+)\b(?: poll-only=(\d+)\b)?')
    for phase, *fields in re.findall(pattern, data):
        observed_poll, window, flips, gt25, gt34, gt50, gap, latch, fence, slow_fences = map(int, fields[:-1])
        need(phase not in results and observed_poll == poll_ms and window > 0,
             'Cadence phase or polling interval does not match the candidate')
        need(max(flips - 1, 0) >= gt25 >= gt34 >= gt50, 'Cadence gap counters are inconsistent')
        results[phase] = {'poll_ms': observed_poll, 'window_us': window, 'flips': flips,
                          'gaps_over_25ms': gt25, 'gaps_over_34ms': gt34, 'gaps_over_50ms': gt50,
                          'max_gap_us': gap, 'max_latch_us': latch, 'max_producer_fence_us': fence,
                          'producer_fences_over_8ms': slow_fences}
        if fields[-1]:
            results[phase]['producer_only_polls'] = int(fields[-1])
    need(set(results) == {'home', 'scroll', 'stress'}, 'Missing home, continuous scroll or stress cadence')
    need(re.search(r'XGPU XCADENCE scroll-swipes=12\b', data), 'The uninterrupted scroll replay did not finish')
    if direct_fence_poll:
        need(results['stress'].get('producer_only_polls', 0) > 0,
             'The stress replay did not exercise direct producer-fence polling')
    return results


def check_xnu(data, translated=False, gpu_present=False, check_flip_copy=False):
    check_sample_window(data)
    growth = check_cpu_counters(data)
    roots = ('OS', 'SystemOS')
    loaded_roots = {volume for volume in roots if f'XGPU UFS INIT {volume} manifest_ms=' in data}
    # The compressed root cache can serve verified blocks only after the
    # signed manifest is open. Its later records survive an early KMSG burst.
    loaded_roots.update(re.findall(r'\bXGPU UFS CACHE (OS|SystemOS) [^\r\n]*\bhits=[1-9]\d* '
                                   r'misses=[1-9]\d* [^\r\n]*\bvfyms=[1-9]\d*\b', data))
    need(loaded_roots == set(roots), 'Missing UFS manifest or verified read evidence for one or both roots')
    need(re.search(r'^PROC \d+ \d+ \d+ SpringBoard\b', data, re.M), 'SpringBoard was not observed')
    fences = list(re.finditer(r'XGPU FENCE now=(\d+) queued=(\d+)', data))
    need(fences and int(fences[-1][1]) > 10, 'No completed GPU runtime fences were observed')
    completed, submitted = map(int, fences[-1].groups())
    late_fence = None
    if gpu_present:
        need(any(10 < int(earlier[2]) <= completed for earlier in fences[:-1]),
             'GPU completion did not advance past an earlier runtime submission')
    else:
        if check_flip_copy and completed < submitted:
            later = data[fences[-1].end():]
            if not re.search(r'XGPU XFENCE drop\b', later):
                late_fence = next((int(done) for queued, done in re.findall(
                    r'XGPU XFENCE wait n=\d+ target=\d+ issued=(\d+) done=(\d+)\b', later)
                    if submitted <= int(done) <= int(queued)), None)
        need(completed == submitted or late_fence is not None, 'GPU completion did not catch up to submission')
    gpu_faults = re.findall(r'XGPU RUNTIME .*? smmu=(\d+) gmu=(\d+) hangs=(\d+)', data)
    need(gpu_faults and all(sample == ('0', '0', '0') for sample in gpu_faults),
         'GPU runtime fault samples are missing or show a fault')
    if gpu_present:
        display = check_gpu_presentation(data)
    else:
        flips = re.findall(r'XGPU XFLIP state=\d+ active=1 lost=(\d+) front=\d+ frames=(\d+)', data)
        need(flips and int(flips[-1][1]) > 0 and all(lost == '0' for lost, _ in flips),
             'Display scanout did not keep the active flip path')
        display = {'display_latched_frames': int(flips[-1][1])}
        if check_flip_copy:
            display.update(check_flip_copy_timing(data))
        if late_fence is not None:
            display['gpu_fence_later_completion'] = late_fence
    touch_reads = re.findall(r'XTCMCONTACT HEARTBEAT .*? reads=(\d+) errors=(\d+)', data)
    need(len(touch_reads) >= 2 and int(touch_reads[-1][0]) > int(touch_reads[0][0]) and
         all(errors == '0' for _, errors in touch_reads), 'S3910 reads did not advance without errors')
    bt_scan = re.findall(r'XBT LE_SCAN rc=0 events=(\d+) reports=(\d+)', data)
    bt_uart_ready = 'XBT UART firmware=206 interface=0 dma=0' in data or (
        'XBT HCI QCA setup on UART is completed' in data and
        'XBT UART_SK register=0 speed=3200000' in data)
    need(bt_uart_ready and bt_scan and int(bt_scan[-1][1]) > 0,
         'Bluetooth did not complete its UART scan')
    ufs_dma, wifi_dma = dma_ownership(data, translated)
    samples = re.findall(r'XWIFI SMMU_FLT(?:_S4)? ok=1 gfsr=([\da-f]+) fsr=([\da-f]+) .*?\bbank=(\d+)', data)
    need(samples and all(int(global_fsr, 16) == 0 and not int(context_fsr, 16) & SMMUV2_CONTEXT_FAULT
                         and int(bank) == wifi_dma['bank'] for global_fsr, context_fsr, bank in samples),
         'Wi-Fi SMMU snapshots are missing or show a fault or unexpected bank')
    if translated:
        controls = re.findall(r'XWIFI SMMU_FLT ok=1 .*?sctlr=([\da-f]+) bank=(\d+)', data)
        need(any(int(value, 16) & 1 and int(bank) == wifi_dma['bank'] for value, bank in controls),
             'No Wi-Fi runtime sample confirmed SCTLR.M is set')
    wmi_events = re.findall(r'XWIFI ATH\[[^\]]+\] wmi: rx #\d+ id=0x[\da-f]+ len=[1-9]\d*', data)
    qmi_ready = re.search(r'\bXWIFI ATH\[[^\]]+\] qmi: FW_READY\b', data)
    htc_ready = re.search(r'\bXWIFI ATH\[[^\]]+\] htc: target credits=[1-9]\d* size=[1-9]\d*\b', data)
    observed_startup = re.search(r'\bXWIFI DMA_STARTUP qmi_ready=1 htc_credits=[1-9]\d* htc_size=[1-9]\d*\b', data)
    need((observed_startup or (qmi_ready and htc_ready)) and wmi_events,
         'Wi-Fi did not receive hardware firmware and WMI messages')
    scans = [(int(g2), int(g5)) for g2, g5 in re.findall(r'XWIFI BSS_BANDS 2G=(\d+) 5G=(\d+)', data)]
    scan_commands = re.findall(r'\bWMI_START_SCAN rc=(-?\d+)\b', data)
    wifi_dma['fsr_samples'] = [hex(int(context_fsr, 16)) for _, context_fsr, _ in samples]
    wifi_dma['wmi_events_logged'] = len(wmi_events)
    return {
        'cpu_counter_growth': growth,
        'ufs_root_manifests': list(roots),
        'ufs_dma': ufs_dma,
        'gpu_fence': [completed, submitted],
        **display,
        'touch_reads': int(touch_reads[-1][0]),
        'bluetooth_le_reports': int(bt_scan[-1][1]),
        'wifi_best_dual_band_scan': max(((g2, g5) for g2, g5 in scans if g2 and g5), key=sum, default=None),
        'wifi_scan_commands': list(map(int, scan_commands)),
        'wifi_settings_unavailable': 'settled Settings view unavailable' in data,
        'wifi_dma': wifi_dma,
    }


def ui_cpu_ticks(data):
    bursts = [int(tick) for tick in re.findall(r'XGPU XUI BURST cycle=\d+ tick=(\d+)', data)]
    need(len(bursts) >= 2 and min(bursts) < max(bursts), 'No repeated UI replay to measure CPU placement')
    first_burst, last_burst = min(bursts), max(bursts)
    start, end = {}, {}
    tick = 0
    for event in re.finditer(r'^ROUND \d+ TICKS (\d+)$|'
                             r'^AMP_UI (SpringBoard|Preferences) pid=(\d+) unique=(\d+) e=(\d+) p=(\d+)$',
                             data, re.M):
        if event[1]:
            tick = int(event[1])
            continue
        if tick:
            process = tuple(event.group(i) for i in (2, 3, 4))
            sample = (int(event[5]), int(event[6]))
            if tick <= first_burst:
                start[process] = sample
            if tick >= last_burst:
                end.setdefault(process, sample)
    measured = {}
    for process in start.keys() & end.keys():
        efficiency, performance = (after - before for before, after in zip(start[process], end[process]))
        need(min(efficiency, performance) >= 0, 'UI CPU counters went backwards during the same process lifetime')
        measured[process[0]] = {'efficiency_ticks': efficiency, 'performance_ticks': performance}
    return measured


WIFI_ROOT_DMA_READBACK = (r'sbr root-dma verified=([01]) command=([\da-f]+)/([\da-f]+)/([\da-f]+) '
                          r'cfg=([\da-f]+)/([\da-f]+)/([\da-f]+) entry=([\da-f]+)/([\da-f]+)/([\da-f]+)')


def wifi_root_dma_readback(event):
    reported, *values = event.groups()
    registers = [tuple(int(value, 16) for value in values[start:start + 3]) for start in (0, 3, 6)]
    commands, configs, entries = registers
    verified = (reported == '1' and all(0xffffffff not in reads for reads in registers) and
                all(commands[i] & 6 == 6 and not configs[i] & 1 and entries[i] == 0x1000100 for i in (0, 2)))
    return {'verified': verified, 'command': list(map(hex, commands)),
            'bdf_config': list(map(hex, configs)), 'peach_entry': list(map(hex, entries))}


def check_warm_reset(data, mode, devices, kernel=b'', ufs_checkpoint_completed=False):
    # Only require phase logs the kernel in the read-back ESP can emit.
    ufs_controller_cycle = all(marker in kernel for marker in (
        b'XDMA ufs queues-stopped hce=%x hcs=%x', b'XDMA ufs link-startup attempt=%u result=%x hcs=%x'))
    wifi_decode_reset = b'XDMA wifi sbr endpoint-reset=1 command=%x/%x bar=%s' in kernel
    wifi_root_dma_restore = b'XDMA wifi sbr root-dma verified=%u' in kernel
    wifi_scan_sessions = b'XDMA wifi scan-session phase=%s' in kernel
    wifi_secondary_reset = wifi_decode_reset or b'XDMA wifi sbr endpoint-reset=1 command=0 bar=0' in kernel
    wifi_endpoint_reset = (r'sbr endpoint-reset=1 command=([\da-f]+)/([\da-f]+) bar=(?:cleared|retained)'
                           if wifi_decode_reset else 'sbr endpoint-reset=1 command=0 bar=0')
    wifi_start_scan = re.compile(r'\bWMI_START_SCAN rc=0\b')
    wifi_guard = r'guard-dma denied=1 programmed=1 bus-master-off=1 status=[013]'
    if b'XDMA wifi guard-dma denied=%u programmed=%u bus-master-off=%u status=%u issued=%u seq=%x' in kernel:
        wifi_guard += r' issued=1 seq=0*[1-9a-f][\da-f]*'
    result = {}
    for device, before_reset, reset, guards, completion in (
            ('ufs', 'before-reset read=1 lun=0 lba=0 bytes=4096', 'reset-n asserted=1 released=1 gpio=215',
             r'guard-dma denied=1 io=0*[1-9a-f][\da-f]* intact=1',
             'warm-reset passed=1 lun=0 lba=0 bytes=4096 identical=1 sha256_bytes=32'),
            ('wifi', r'before-reset scan=1 bss=[1-9]\d*', wifi_endpoint_reset,
             wifi_guard, 'warm-reset passed=1 start=0')):
        reset_bit, guard_bit = DMA_PROBE_BITS[device]
        if not mode & reset_bit:
            continue
        recorded_ufs_completion = device == 'ufs' and ufs_controller_cycle and ufs_checkpoint_completed
        bank, asid = (devices[device][key] for key in ('bank', 'asid'))
        session_probe = device == 'wifi' and wifi_scan_sessions
        start = 'scan-session phase=before-reset' if session_probe else 'before-reset'
        starts = list(re.finditer(rf'\bXDMA {device} {start}\b', data))
        attempt = data[starts[-1].start():] if starts else ''

        def event(expression):
            return re.search(rf'\bXDMA {device} (?:{expression})\b', attempt)

        before = event(before_reset)
        parked = event(f'park rc=0 bank={bank}')
        reset_done = event(reset)
        rebound = event(f'reattach rc=0 bank={bank} asid={asid}')
        acknowledgement_limit = rebound
        phases = [before, parked]
        if device == 'wifi':
            if session_probe:
                session_before = event(r'scan-session phase=before-reset session=([1-9]\d*) generation=([1-9]\d*)')
                phases.insert(0, session_before)
            if wifi_decode_reset and reset_done:
                cmd_before, cmd_after = (int(value, 16) for value in reset_done.groups())
                if (0xffffffff in (cmd_before, cmd_after) or cmd_before & 6 != 2 or cmd_after & 6):
                    reset_done = None
            if wifi_secondary_reset or reset_done:
                phases.extend((event(r'sbr link=1 held-ltssm=[\da-f]+'), reset_done))
            else:
                reset_done = event('perst asserted=1 released=1 retrained=1 gpio=102')
                phases.append(reset_done)
            if wifi_root_dma_restore:
                route = event(WIFI_ROOT_DMA_READBACK)
                phases.append(route if route and wifi_root_dma_readback(route)['verified'] else None)
        else:
            phases.append(reset_done)
            if ufs_controller_cycle:
                stopped = event(r'queues-stopped hce=([\da-f]+) hcs=([\da-f]+)')
                started = event(r'link-startup attempt=[1-3] result=0 hcs=([\da-f]+)')
                if stopped and (int(stopped[1], 16) & 1 or int(stopped[2], 16) == 0xffffffff):
                    stopped = None
                if started and int(started[1], 16) == 0xffffffff:
                    started = None
                phases.insert(1, stopped)
                phases.append(started)
                acknowledgement_limit = started
        if rebound or not recorded_ufs_completion:
            phases.append(rebound)
        if device == 'wifi':
            scan_start = rebound
            if session_probe:
                scan_start = event(r'scan-session phase=after-reset session=([1-9]\d*) generation=([1-9]\d*)')
                if scan_start and session_before and any(int(new) <= int(old)
                        for old, new in zip(session_before.groups(), scan_start.groups())):
                    scan_start = None
                phases.append(scan_start)
            if wifi_secondary_reset and b'WMI_START_SCAN rc=%d' in kernel:
                phases.append(wifi_start_scan.search(attempt, scan_start.end()) if scan_start else None)
            phases.append(event(r'after-reset scan=1 bss=[1-9]\d*'))
        finished = event(completion)
        if finished or not recorded_ufs_completion:
            phases.append(finished)
        failed = event(r'warm-reset (?:failed|passed=0)|quarantine|sbr link=0|reattach rc=[1-9]\d*')
        warm_reset = f'{device}_warm_reset'
        result[warm_reset] = (not failed and all(phase is not None for phase in phases) and
                              all(a.end() <= b.start() for a, b in zip(phases, phases[1:])))
        if not mode & guard_bit:
            continue
        guard = event(guards)
        allowed = (0x60,) if device == 'ufs' else (0x1400, 0x1401)
        guard_readbacks = [
            readback for readback in re.finditer(
                rf'\bXDMA {device} guard-irq verified=1 bank=(\d+) sid=([\da-f]+) '
                r'fsr=([\da-f]+) far=([\da-f]+) syndrome=([\da-f]+) global=0\b', attempt)
            if int(readback[1]) == bank and int(readback[2], 16) in allowed
            and (int(readback[3], 16) & (SMMUV2_CONTEXT_FAULT & ~(1 << 31))) == 2
            and 0xeb7ff000 <= int(readback[4], 16) < 0xeb800000
            and bool(int(readback[5], 16) & 0x10) == (device == 'ufs')
        ]
        irq = next((readback for readback in guard_readbacks
                    if before and guard and before.end() <= readback.start() and readback.end() <= guard.start()), None)
        denied = bool(irq and (not parked or guard.end() <= parked.start()))
        result[f'{device}_guard_dma_denied'] = denied
        if result[warm_reset]:
            # The driver's acknowledgement verifies the latched fault again after
            # resetting the device, before UFS link startup or Wi-Fi rebind.
            result[warm_reset] = denied and any(
                reset_done.end() <= readback.start() and readback.end() <= acknowledgement_limit.start()
                and readback.group(2, 4) == irq.group(2, 4) for readback in guard_readbacks)
    return result


def wifi_sbr_readback(data):
    # Register fields from the Qualcomm PCIe PARF flush handshake. A missing
    # readback or an all-ones MMIO value cannot establish a cleared mode.
    flush_mode, flush_completed = 1 << 11, 1 << 8
    events = []
    for result, status, before, after in re.findall(
            r'\bXDMA wifi sbr flush cleared=([01])(?: step=drain)? status=([0-9a-f]+)'
            r'(?: before=([0-9a-f]+) after=([0-9a-f]+))?\b', data):
        status_value = int(status, 16)
        drained = status_value != 0xffffffff and bool(status_value & flush_completed)
        event = {'parf_status': f'0x{status}', 'drain_complete': drained, 'flush_released': False}
        if before and after:
            event.update(ltssm_before=f'0x{before}', ltssm_after=f'0x{after}')
            after_value = int(after, 16)
            event['flush_released'] = (result == '1' and drained and int(before, 16) != 0xffffffff and
                                       after_value != 0xffffffff and not after_value & flush_mode)
        events.append(event)
    report = {'flush_readbacks': events}
    resets = []
    for complete, core_high, phy_high, core_low, phy_low in re.findall(
            r'\bXDMA wifi sbr gcc-recovery complete=([01]) held=([0-9a-f]+)/([0-9a-f]+)'
            r' released=([0-9a-f]+)/([0-9a-f]+)\b', data):
        high = [int(core_high, 16), int(phy_high, 16)]
        low = [int(core_low, 16), int(phy_low, 16)]
        resets.append({'asserted': [hex(value) for value in high], 'released': [hex(value) for value in low],
                       'complete': (complete == '1' and 0xffffffff not in high + low and
                                    all(value & 1 for value in high) and not any(value & 1 for value in low))})
    if resets:
        report['gcc_recovery_readbacks'] = resets
    if re.search(r'\bXDMA wifi sbr link=1 held-ltssm=[0-9a-f]+\b', data):
        report['link_recovered'] = True
    routes = list(re.finditer(rf'\bXDMA wifi {WIFI_ROOT_DMA_READBACK}\b', data))
    if routes:
        report['root_dma_readbacks'] = list(map(wifi_root_dma_readback, routes))
    faults = re.findall(r'\bXDMA wifi restart-fault observed=(-?\d+) gfsr=([\da-f]+) fsr=([\da-f]+) '
                        r'far=([\da-f]+) fsynr=([\da-f]+) bank=(\d+)\b', data)
    if faults:
        report['restart_fault_readbacks'] = [
            {'status': int(status), 'gfsr': f'0x{gfsr}', 'fsr': f'0x{fsr}', 'far': f'0x{far}',
             'fsynr': f'0x{fsynr}', 'bank': int(bank)}
            for status, gfsr, fsr, far, fsynr, bank in faults
        ]
    terminal = re.findall(r'\bXDMA wifi sbr link=0[^\r\n]* parf-ltssm=([0-9a-f]+)/([0-9a-f]+)/([0-9a-f]+)'
                          r' parf-status=([0-9a-f]+) phy-status=([0-9a-f]+)\b', data)
    if terminal:
        before, released, final, status, phy = terminal[-1]
        final_value = int(final, 16)
        status_value = int(status, 16)
        report['link_failure'] = {'ltssm_before_sbr': f'0x{before}', 'ltssm_after_sbr': f'0x{released}',
                                  'ltssm_final': f'0x{final}', 'parf_status': f'0x{status}',
                                  'phy_status': f'0x{phy}',
                                  'flush_mode': final_value != 0xffffffff and bool(final_value & flush_mode),
                                  'drain_complete': status_value != 0xffffffff and
                                                    bool(status_value & flush_completed)}
    return report


def completed_ufs_checkpoint(checkpoint, data, kernel):
    if (not checkpoint or not checkpoint['fresh'] or checkpoint['phase'] != 2
            or checkpoint['stage'] != 'UFS reset completed'):
        return False
    if (b'UFS reset completed\0' not in kernel
            or b'XDMA ufs warm-reset passed=1 lun=0 lba=0 bytes=4096 identical=1 sha256_bytes=%zu' not in kernel):
        return False
    first_sample = re.search(r'^ROUND 1 TICKS (\d+)$', data, re.M)
    roots = set(re.findall(r'\bXGPU UFS CACHE (OS|SystemOS) [^\r\n]*\bmisses=[1-9]\d*\b', data))
    return bool(first_sample and checkpoint['tick'] <= int(first_sample[1]) and roots == {'OS', 'SystemOS'})


def report_individual_probes(data, mode, arena, window, kernel=b'', ufs_checkpoint=None):
    result = {}
    for device, (reset_bit, guard_bit) in DMA_PROBE_BITS.items():
        if mode and not mode & reset_bit:
            continue
        event_prefix = f'XDMA {device}'
        if device == 'wifi':
            event_prefix += r'|XWIFI FAIL step=isolated-dma\b'
        record = {'recent_events': re.findall(rf'\b(?:{event_prefix})[^\r\n]*', data)[-12:]}
        try:
            check_sample_window(data, require_full=not mode)
            domains = translated_domains(data, (device,))
            check_translated_ranges(domains, arena, window)
            record['dma'] = domains[device]
            # A lossy KMSG sample can miss early successful UFS operations.
            # The driver writes phase 2 only after rebind and the full SHA-256 comparison.
            checkpoint_completed = device == 'ufs' and bool(mode & reset_bit) and completed_ufs_checkpoint(
                ufs_checkpoint, data, kernel)
            if device == 'ufs' and mode & reset_bit:
                record['ufs_warm_reset_checkpoint'] = checkpoint_completed
            record.update(check_warm_reset(data, mode & (reset_bit | guard_bit), domains, kernel, checkpoint_completed))
        except ValueError as error:
            record['evidence_error'] = str(error)
        result[device] = record
    return result


def check_cpu_clusters(data, build):
    expected = build['cpu_clusters']
    e_cores = sum(kind == 'E' for kind in expected.values())
    p_cores = sum(kind == 'P' for kind in expected.values())
    need(e_cores == 6 and p_cores == 2, 'Expected both xuanyuan CPU clusters in the staged ADT')
    match = re.search(r'XGPU SMP edge clusters=(\d+) e=(\d+) p=(\d+) psets=(\d+)', data)
    need(match is not None and tuple(map(int, match.groups())) == (2, e_cores, p_cores, 2),
         'XNU did not initialize the expected Edge CPU clusters')
    result = {'edge_cpu_clusters': expected}
    if build.get('cpu_cluster_ui_trace'):
        result['ui_cpu_ticks'] = ui_cpu_ticks(data)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=Path)
    parser.add_argument('xylog', type=Path)
    parser.add_argument('--translated-dma', action='store_true')
    parser.add_argument('--warm-reset', action='store_true')
    args = parser.parse_args()
    if args.warm_reset and not args.translated_dma:
        parser.error('--warm-reset requires --translated-dma')

    build = json.loads((args.run / 'platform-build.json').read_text())
    device = json.loads((args.run / 'device-result.json').read_text())
    esp = args.run / 'esp-readback.img'
    dtb = args.run / 'hardware.dtb'
    digest = hashlib.sha256
    for name, sha in build['images'].items():
        need(file_sha256(args.run / name) == sha, f'{name} differs from the build manifest')
    need(file_sha256(dtb) == build['hardware_dtb_sha256'], 'The hardware DTB differs from the build manifest')
    need(device['image_sha256'] == build['images']['boot.img'] and
         device['rescue_before'] == build['images']['esp.img'] and device['boot_exit_code'] == 0,
         'The device did not start the expected boot image and ESP')
    need(device['android_complete'] and device['before_boot_id'] != device['after_boot_id'],
         'Android did not complete a fresh boot')
    need((args.run / 'rescue-restore.txt').read_text().strip() == f'restored_sha256={RESCUE_BASELINE}',
         'The rescue restore hash differs from the baseline')
    need(file_sha256(esp) == device['rescue_after'], 'The ESP readback hash differs from the device result')
    adt = fat_read(esp, FAT_PAYLOAD + 'kernel.macho.adt')
    need(digest(adt).hexdigest() == build['adt_sha256'],
         'The booted ESP contains an unexpected ADT')
    base, dram_size, window_size = verify_memory_handoff(dtb, adt, build['adt_memory'])
    dma_probe = build.get('dma_probe', 0)
    gpu_present = build.get('display_presentation') == 'gpu-gop'
    check_flip_copy = (build.get('display_presentation') == 'cpu-pageflip' and
                       build.get('gop_memory_attribute') == 'Device-GRE')
    gop_poll_ms = build.get('gop_presentation_poll_ms')
    direct_fence_poll = build.get('gop_direct_fence_poll', False)
    need(gop_poll_ms is None or (check_flip_copy and gop_poll_ms in (1, 3)),
         'Cadence profiling requires the double-buffered GOP mode and a known polling interval')
    need(not direct_fence_poll or gop_poll_ms == 1, 'Direct producer polling requires the 1 ms cadence mode')
    need(not dma_probe or args.translated_dma, 'An enabled DMA probe requires --translated-dma')
    need(not (dma_probe or gpu_present or check_flip_copy) or 'boot_config_sha256' in build,
         'The selected run mode lacks its boot configuration checksum')
    if 'boot_config_sha256' in build:
        config_bytes = fat_read(esp, FAT_CONFIG)
        need(digest(config_bytes).hexdigest() == build['boot_config_sha256'],
             'The booted ESP contains an unexpected boot configuration')
        config = tomllib.loads(config_bytes.decode('utf-8'))
        entry = next(item for item in config['entry'] if item['id'] == 'xnu')
        boot_args = entry['args'].split()
        probe_args = [part for part in boot_args if part.startswith('xdr=')]
        need(probe_args == ([f'xdr={dma_probe}'] if dma_probe else []),
             'The actual XNU arguments do not select the recorded DMA probe mode')
        if gpu_present:
            need([part for part in boot_args if part.startswith('fb-gpu=')] == ['fb-gpu=1'] and
                 not any(part.startswith(('xflip=', 'dpu-scanout=')) for part in boot_args) and
                 [part for part in boot_args if part.startswith('xfence=')] == ['xfence=1'],
                 'The actual XNU arguments do not select GPU GOP presentation with a fenced CPU fallback')
        if check_flip_copy:
            flip_mode = 5 if direct_fence_poll else {None: 2, 3: 3, 1: 4}[gop_poll_ms]
            need([part for part in boot_args if part.startswith('xflip=')] == [f'xflip={flip_mode}'] and
                 [part for part in boot_args if part.startswith('fb-gpu=')] == ['fb-gpu=0'],
                 'The actual XNU arguments do not select the double-buffered GOP timing case')
    if args.warm_reset:
        need(dma_probe == 15, 'The boot image did not select both reset and guard probes')
    kernel = fat_read(esp, FAT_PAYLOAD + 'kernel.macho')
    kernel_sha256 = digest(kernel).hexdigest()
    need(kernel_sha256 == build['preserved_esp_files']['EFI/UniXNU/Payloads/kernel.macho'],
         'The booted ESP contains an unexpected kernel')

    memory_map = fat_read(esp, FAT_MAP)
    regions = parse_map(memory_map)
    reservations = {}
    for label, node in (('pil', 'firmware@89e00000'), ('wifi', 'wifi-dma@e3800000'),
                        ('display', 'framebuffer@fc800000')):
        start, reserved_size = fdt_reg(dtb, f'/reserved-memory/{node}')
        require_coverage(regions, label, start, reserved_size, (EFI_RESERVED,))
        reservations[label] = {'base': start, 'size': reserved_size}
    require_coverage(regions, 'UEFI firmware volume', UEFI_FD_BASE, UEFI_FD_SIZE, (EFI_BOOT_SERVICES_DATA,))
    windows = [(start, end) for start, end, kind in regions
               if kind == EFI_LOADER_CODE and end - start == window_size]
    need(len(windows) == 1 and base <= windows[0][0] < base + 0x200000,
         'UEFI did not report the aligned high DarwinBoot allocation')
    need(windows[0][1] <= base + dram_size,
         'The aligned DarwinBoot allocation exceeds the declared hardware handoff range')
    require_coverage(regions, 'High DRAM', base, dram_size, (EFI_LOADER_CODE, EFI_CONVENTIONAL_MEMORY))
    report = {
        'boot_sha256': device['image_sha256'],
        'kernel_sha256': kernel_sha256,
        'readback_sha256': device['rescue_after'],
        'memmap_sha256': digest(memory_map).hexdigest(),
        'handoff_dram': {'base': base, 'size': dram_size},
        'darwinboot_window': {'base': windows[0][0], 'size': window_size},
        'firmware_reserved': reservations,
        'firmware_volume': {'base': UEFI_FD_BASE, 'size': UEFI_FD_SIZE, 'type': EFI_BOOT_SERVICES_DATA},
        'android_complete': device['android_complete'],
        'rescue_restored': RESCUE_BASELINE,
    }
    raw = args.xylog.with_suffix('.bin')
    checkpoint_slot = build.get('ufs_reset_checkpoint_block')
    try:
        if checkpoint_slot is not None and raw.is_file():
            report['ufs_reset_checkpoint'] = verify_ufs_checkpoint(args.run, raw, checkpoint_slot)
        if dma_probe or 'cpu_clusters' in build or (args.run / 'xylog-decoded.sha256').exists():
            log, capture = check_log_capture(args.run, args.xylog)
            report.update(capture)
        else:
            log = args.xylog.read_text()
    except (OSError, ValueError) as error:
        report['platform_regression_error'] = str(error)
        print(json.dumps(report, indent=2))
        raise
    if dma_probe & DMA_PROBE_BITS['wifi'][0]:
        report['wifi_sbr_readback'] = wifi_sbr_readback(log)
    arena = reservations['wifi']
    xnu = {}
    try:
        if gop_poll_ms is not None:
            report['display_cadence'] = check_flip_cadence(log, gop_poll_ms, direct_fence_poll)
        xnu = check_xnu(log, args.translated_dma, gpu_present, check_flip_copy)
        if 'cpu_clusters' in build:
            xnu.update(check_cpu_clusters(log, build))
    except ValueError as error:
        report.update(xnu)
        report['platform_regression_error'] = str(error)
        try:
            check_sample_window(log)
            report['cpu_counter_growth'] = check_cpu_counters(log)
            if 'cpu_clusters' in build:
                report.update(check_cpu_clusters(log, build))
        except ValueError as cpu_error:
            report['cpu_evidence_error'] = str(cpu_error)
        if gpu_present:
            try:
                report.update(check_gpu_presentation(log))
            except ValueError as display_error:
                report['display_evidence_error'] = str(display_error)
        elif check_flip_copy:
            try:
                report.update(check_flip_copy_timing(log))
            except ValueError as display_error:
                report['display_evidence_error'] = str(display_error)
        if args.translated_dma:
            key = 'dma_probes' if dma_probe else 'dma_observations'
            report[key] = report_individual_probes(log, dma_probe, arena, windows[0], kernel,
                                                  report.get('ufs_reset_checkpoint'))
        print(json.dumps(report, indent=2))
        raise
    if args.translated_dma:
        check_translated_ranges({name: xnu[f'{name}_dma'] for name in ('ufs', 'wifi')}, arena, windows[0])
    else:
        need(all(xnu['wifi_dma'][field] == arena[field] for field in ('base', 'size')),
             'Wi-Fi uses a DMA arena different from the firmware reservation')
    reset_result = check_warm_reset(log, dma_probe, {
        device: xnu[f'{device}_dma'] for device in ('ufs', 'wifi')
    }, kernel, completed_ufs_checkpoint(report.get('ufs_reset_checkpoint'), log, kernel)) if dma_probe else {}
    print(json.dumps({**report, **xnu, **reset_result}, indent=2))
    if reset_result:
        need(all(reset_result.values()), 'One or more hardware guard or warm-reset probes lack evidence')
    if build.get('cpu_cluster_ui_trace'):
        springboard = xnu['ui_cpu_ticks'].get('SpringBoard')
        need(springboard and springboard['performance_ticks'] > springboard['efficiency_ticks'],
             'SpringBoard did not spend most of its CPU time on the performance cluster during UI replay')
    need(xnu['wifi_best_dual_band_scan'] is not None,
         'Wi-Fi did not return BSS entries in both bands')


if __name__ == '__main__':
    main()
