#!/usr/bin/env python3
"""Extract the replay screenshots recorded in a current XYLOG pair."""

import argparse
from pathlib import Path
import re
import struct

from PIL import Image


BLOCK_SIZE = 4096
SHOT_HEADER = struct.Struct("<8sQIII4xQ")
SHOT_LINE = re.compile(r"XGPU XUI SHOT ([a-z0-9-]+) block=(\d+) rc=(-?\d+)\s*$", re.M)


def extract(raw: bytes, boot_tick: int, block: int) -> Image.Image:
    offset = block * BLOCK_SIZE
    header, tick, width, height, stride, size = SHOT_HEADER.unpack_from(raw, offset)
    if header != b"XSHOT001" or not 0 < tick <= boot_tick:
        raise ValueError(f"Invalid screenshot header at block {block}")
    if not width or not height or stride != width * 4 or size != stride * height:
        raise ValueError(f"Invalid screenshot dimensions at block {block}")
    start = offset + BLOCK_SIZE
    end = start + size
    if end > len(raw):
        raise ValueError(f"Truncated screenshot at block {block}")
    return Image.frombytes("RGB", (width, height), raw[start:end], "raw", "BGRX")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw", type=Path)
    parser.add_argument("decoded", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    raw = args.raw.read_bytes()
    if len(raw) != 8192 * BLOCK_SIZE or raw[:8] != b"XYLOG001":
        raise ValueError("Expected a complete 32 MiB XYLOG")
    boot_tick = struct.unpack_from("<Q", raw, 16)[0]
    lines = SHOT_LINE.findall(args.decoded.read_text(encoding="utf-8"))
    if not lines:
        raise ValueError("The decoded XYLOG contains no UI screenshots")

    failures = []
    for name, block, status in lines:
        if status != "0":
            failures.append(f"{name} rc={status}")
            continue
        with extract(raw, boot_tick, int(block)) as screenshot:
            path = args.output / f"ui-{name}.png"
            with path.open("xb") as target:
                screenshot.save(target, format="PNG")
            print(f"{path.name} {screenshot.width}x{screenshot.height}")
    if failures:
        raise SystemExit(", ".join(failures))


if __name__ == "__main__":
    main()
