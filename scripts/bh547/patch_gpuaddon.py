#!/usr/bin/env python3
"""Append an entry into ::/EFI/UniXNU/Payloads/kernel.macho.gpuaddon inside <run-dir>/esp.img."""
import hashlib
import struct
import subprocess
import sys
import zlib
from pathlib import Path


def parse_ngpuadd2(blob: bytes):
    assert len(blob) >= 24, "gpuaddon too short"
    magic, count, zero, total = struct.unpack("<8sIIQ", blob[:24])
    assert magic == b"NGPUADD2", f"bad magic {magic!r}"
    assert zero == 0, f"bad reserved field {zero}"
    assert total == len(blob), f"total {total} != len {len(blob)}"
    off = 24
    entries = []
    for _ in range(count):
        plen, mode, size, csize = struct.unpack("<IIQQ", blob[off:off + 24])
        off += 24
        path = blob[off:off + plen].rstrip(b"\x00").decode("utf-8")
        off += (plen + 7) & ~7
        cdata = blob[off:off + csize]
        off += (csize + 7) & ~7
        entries.append((path, mode, size, cdata))
    assert off == len(blob), f"parse ended at {off} != {len(blob)}"
    return entries


def main():
    if len(sys.argv) != 4:
        raise SystemExit(f"Usage: {sys.argv[0]} <run-dir> <addon-rel-path> <source-file-or-@empty>")
    run_dir = Path(sys.argv[1])
    rel_path = sys.argv[2].lstrip("/")
    src_arg = sys.argv[3]
    esp_img = run_dir / "esp.img"
    assert esp_img.is_file() and esp_img.stat().st_size == 134217728

    raw_bytes = b"" if src_arg == "@empty" else Path(src_arg).read_bytes()
    zdata = zlib.compress(raw_bytes, 6)

    addon_fat_path = "::/EFI/UniXNU/Payloads/kernel.macho.gpuaddon"
    orig_blob = subprocess.check_output(["mtype", "-i", str(esp_img), addon_fat_path])
    entries = parse_ngpuadd2(orig_blob)
    assert all(e[0] != rel_path for e in entries), f"{rel_path} already exists in gpuaddon"

    path_b = rel_path.encode("utf-8") + b"\x00"
    assert len(path_b) <= 160
    rec = (
        struct.pack("<IIQQ", len(path_b), 0o644, len(raw_bytes), len(zdata))
        + path_b + bytes((-len(path_b)) % 8)
        + zdata + bytes((-len(zdata)) % 8)
    )
    new_count = len(entries) + 1
    new_total = len(orig_blob) + len(rec)
    new_blob = b"NGPUADD2" + struct.pack("<IIQ", new_count, 0, new_total) + orig_blob[24:] + rec

    # Round-trip verify
    new_entries = parse_ngpuadd2(new_blob)
    assert len(new_entries) == new_count
    assert new_entries[-1][0] == rel_path
    assert zlib.decompress(new_entries[-1][3]) == raw_bytes

    patched_file = run_dir / "kernel.macho.gpuaddon.patched"
    patched_file.write_bytes(new_blob)
    subprocess.run(["mcopy", "-o", "-i", str(esp_img), str(patched_file), addon_fat_path], check=True)
    readback = subprocess.check_output(["mtype", "-i", str(esp_img), addon_fat_path])
    assert readback == new_blob, "mtype readback mismatch after mcopy"
    assert esp_img.stat().st_size == 134217728

    lines = []
    for name in ("boot.img", "esp.img"):
        h = hashlib.sha256((run_dir / name).read_bytes()).hexdigest()
        lines.append(f"{h}  {name}\n")
    (run_dir / "sha256.txt").write_text("".join(lines), newline="\n")
    subprocess.run(["sha256sum", "-c", "sha256.txt"], cwd=str(run_dir), check=True)
    print(f"GPUADDON PATCHED OK: +{rel_path} ({len(raw_bytes)}B -> z={len(zdata)}B), count={len(entries)}->{new_count}, total={len(orig_blob)}->{new_total}")


if __name__ == "__main__":
    main()
