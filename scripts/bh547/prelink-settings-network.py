#!/usr/bin/env python3
"""Add the pinned 24A446 IONetworkingFamily to the Settings test kernel."""

import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys


FAMILY = "com.apple.iokit.IONetworkingFamily"
KERNEL_CACHE_SHA256 = "38e6d9fa5f789b8228f4617ef4c6d2a3fd8ab564abdc9b62920f1db53fc1780a"

# Donor symbols reviewed by their position in the original XNU routine groups,
# original call sites and instruction/argument shape. The stock kernel is stripped.
NETWORK_IMPORTS = {
    0xFFFFFE000AD78F30: "_semaphore_signal",
    0xFFFFFE000AFACBA8: "_ifnet_dequeue_service_class",
    0xFFFFFE000AFACE6C: "_ifnet_dequeue_multi",
    0xFFFFFE000AFAD074: "_ifnet_dequeue_multi_bytes",
    0xFFFFFE000AFAD27C: "_ifnet_dequeue_service_class_multi",
    0xFFFFFE000AFBC888: "_ether_del_proto",
    0xFFFFFE000AFBD5E8: "_ether_frameout",
    0xFFFFFE000AFBD8B4: "_ether_check_multi",
    0xFFFFFE000AFFC024: "_ifnet_set_link_quality",
    0xFFFFFE000AFFF320: "_ifmaddr_address",
    0xFFFFFE000B29AF98: "_mbuf_data_to_physical",
    0xFFFFFE000B29C2A0: "_mbuf_add_drvaux",
    0xFFFFFE000B4AD798: "__ZN21IONaturalMemoryCursor13outputSegmentEN14IOMemoryCursor15PhysicalSegmentEPvj",
    0xFFFFFE000B4ADE1C: "__ZN17IOBigMemoryCursor13outputSegmentEN14IOMemoryCursor15PhysicalSegmentEPvj",
    0xFFFFFE000B4AE4AC: "__ZN20IOLittleMemoryCursor13outputSegmentEN14IOMemoryCursor15PhysicalSegmentEPvj",
    0xFFFFFE000B4AEBD0: "__ZN15OSMetaClassBaseD2Ev",
    0xFFFFFE000B53C10C: "__ZN14IOPMrootDomain14publishFeatureEPKcjPj",
    0xFFFFFE000B549350: "__ZN14IOPMrootDomain22removePublishedFeatureEj",
    0xFFFFFE000B554604: "__ZN14IOPMrootDomain18releasePMAssertionEy",
    0xFFFFFE000B554660: "__ZN14IOPMrootDomain19setPMAssertionLevelEyj",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tree", type=Path, required=True)
    parser.add_argument("--board-status", type=Path, required=True)
    parser.add_argument("--baseline-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()

    status = json.loads(args.board_status.read_text())["board"]["kernel"]["prelink"]
    baseline = json.loads((args.baseline_dir / "kernel.json").read_text())
    pairing = json.loads((args.baseline_dir / "kernel.map.json").read_text())
    if status["kernelcache_sha256"] != KERNEL_CACHE_SHA256 or pairing["inputs"]["kernelcache_sha256"] != KERNEL_CACHE_SHA256:
        raise ValueError("The networking import addresses are for the pinned 24A446 donor")
    if baseline["inputs"] != pairing["inputs"] or baseline["missing"] or FAMILY in baseline["closure"]:
        raise ValueError("The baseline must be the verified collection without IONetworkingFamily")

    tool = args.tree / status["tool"]
    sys.path.insert(0, str(tool.parent))
    from fileset_emit import validate_map
    from kc_image import Image

    donor_path = Path(baseline["kernelcache"])
    native_path = Path(baseline["native"])
    donor, native = donor_path.read_bytes(), native_path.read_bytes()
    validate_map(donor, native, pairing)
    cache, kernel = Image(donor), Image(native)
    family = Image(donor, cache.entries[FAMILY][1])
    original = Image(donor, cache.entries["com.apple.kernel"][1])
    starts = set(original.function_starts())
    targets = set(NETWORK_IMPORTS)
    imports = {site: pointer for site, pointer in cache.fixups().items()
               if pointer[0] in targets and family.section(site)}
    if Counter(pointer[0] for pointer in imports.values()) != Counter(targets) or not targets <= starts:
        raise ValueError("The pinned networking fixups do not match the reviewed imports")

    symbols = {name: address for address, names in kernel.symbols().items() for name in names}
    for original_address, symbol in NETWORK_IMPORTS.items():
        key = hex(original_address)
        native_address = symbols[symbol]
        if key in pairing["functions"] or key in pairing["data"] or kernel.section(native_address)["segment"] != "__TEXT_EXEC":
            raise ValueError(f"Unexpected binding for networking symbol {symbol}")
        pairing["functions"][key] = {"native": hex(native_address), "name": symbol, "addend": 0,
                                     "how": "24a446-settings-network"}
        print(f"{key} -> {native_address:#x} {symbol}", flush=True)

    args.output_dir.mkdir()
    path = args.output_dir / "kernel.map.json"
    path.write_text(json.dumps(pairing, indent=2) + "\n")
    roots = [*status["roots"], FAMILY]
    output = args.output_dir / "kernel.macho"
    command = [sys.executable, str(tool), "--kernel", str(native_path), "--prelinked", str(donor_path),
               "--fileset-map", str(path), f"--slide={status['slide']}", "--output", str(output)]
    for root in roots:
        command.extend(("--root", root))
    command.extend(("--early-security-init", status["early_security_init"]))
    if baseline["allow_missing"]:
        command.append("--allow-missing")
    subprocess.run(command, check=True, cwd=args.tree)

    report = json.loads(output.with_suffix(".json").read_text())
    if (not report["mapping_complete"] or report["missing"] or report["stubbed"] != baseline["stubbed"]
            or set(report["closure"]) != set(baseline["closure"]) | {FAMILY}):
        raise ValueError("The networking candidate changed the verified closure or added unbound imports")
    layout = report["statistics"]["segment_layout"]
    shifts = {name: hex(int(segment["new"], 16) - int(segment["old"], 16)) for name, segment in layout.items()}
    delta = int(report["collection_slide"], 16)
    text_shift = int(shifts["__TEXT_EXEC"], 16)
    emitted = Image(output.read_bytes()).fixups()
    for site, original_pointer in imports.items():
        target = int(pairing["functions"][hex(original_pointer[0])]["native"], 16) + text_shift
        pointer = emitted[site + delta]
        if pointer[0] != target or pointer[1:5] != original_pointer[1:5]:
            raise ValueError(f"Networking pointer fixup mismatch at {site:#x}")

    (args.output_dir / "shifts.json").write_text(json.dumps(shifts, indent=2) + "\n")
    print(f"Settings network prelink passed: {len(report['closure'])} components and {len(NETWORK_IMPORTS)} bound imports")


if __name__ == "__main__":
    main()
