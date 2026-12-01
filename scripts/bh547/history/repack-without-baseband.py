#!/usr/bin/env python3
"""Repack a new ESP with the unpublished xuanyuan baseband declaration removed."""

import argparse
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from patch_adt_homebar import encode_node, parse_adt, prop_dict


ADT_PATH = "::/EFI/UniXNU/Payloads/kernel.macho.adt"
EXPECTED_BASEBAND = {
    "name": b"baseband\0",
    "device_type": b"baseband\0",
    "compatible": b"qcom,sm8750-mpss\0",
    "status": b"okay\0",
}
PACK_FILES = (
    "boot.img", "boot.json", "data-volatile.json", "esp.img",
    "kernel-checksum.txt", "owner-trust-verified.bin", "prelink.json",
    "unixnu.toml", "verified-signatures.json",
)


def file_hash(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def fat_read(image, name):
    return subprocess.check_output(["mtype", "-i", str(image), name])


def fat_files(image):
    entries = subprocess.check_output(
        ["mdir", "-b", "-s", "-i", str(image), "::/"], text=True
    )
    return {entry for entry in entries.splitlines() if not entry.endswith("/")}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()

    source_image = args.source / "esp.img"
    subprocess.run(["sha256sum", "-c", "sha256.txt"], cwd=args.source, check=True)
    raw = fat_read(source_image, ADT_PATH)
    tree, end = parse_adt(raw)
    if end != len(raw) or encode_node(tree) != raw:
        raise ValueError("The source ADT does not round-trip")
    if b"xiaomi,xuanyuan\0" not in prop_dict(tree)["compatible"]:
        raise ValueError("Expected the xuanyuan board")
    baseband, = [
        node for node in tree["children"]
        if prop_dict(node).get("name") == b"baseband\0"
    ]
    if prop_dict(baseband) != EXPECTED_BASEBAND or baseband["children"]:
        raise ValueError("Expected only the placeholder baseband declaration")
    tree["children"].remove(baseband)
    updated = encode_node(tree)

    args.output.mkdir()
    for name in PACK_FILES:
        shutil.copyfile(args.source / name, args.output / name)
    (args.output / "kernel.macho.adt.orig").write_bytes(raw)
    patched = args.output / "kernel.macho.adt.patched"
    patched.write_bytes(updated)

    esp = args.output / "esp.img"
    subprocess.run(["mcopy", "-o", "-i", str(esp), str(patched), ADT_PATH], check=True)
    if esp.stat().st_size != source_image.stat().st_size:
        raise ValueError("The ESP image size changed")
    if fat_read(esp, ADT_PATH) != updated:
        raise ValueError("The ADT readback differs from the staged tree")
    files = fat_files(source_image)
    if fat_files(esp) != files:
        raise ValueError("The ESP file list changed")
    for name in sorted(files - {ADT_PATH}):
        if fat_read(esp, name) != fat_read(source_image, name):
            raise ValueError(f"Unexpected payload change in {name}")

    if file_hash(args.output / "boot.img") != file_hash(args.source / "boot.img"):
        raise ValueError("The boot image changed")
    manifest = "\n".join(
        f"{file_hash(args.output / name)}  {name}" for name in ("boot.img", "esp.img")
    )
    (args.output / "sha256.txt").write_text(manifest + "\n", encoding="ascii", newline="\n")
    subprocess.run(["sha256sum", "-c", "sha256.txt"], cwd=args.output, check=True)
    print(f"Removed /baseband from the ADT ({len(raw)} -> {len(updated)} bytes)")
    print(f"Verified boot.img and {len(files) - 1} other ESP files byte-for-byte")


if __name__ == "__main__":
    main()
