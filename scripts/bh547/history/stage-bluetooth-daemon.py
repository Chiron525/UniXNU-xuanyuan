#!/usr/bin/env python3
"""Adapt the pinned 24A446 daemon to the board's physical Bluetooth UART."""

import argparse
import json
from pathlib import Path
import struct
import subprocess
import sys


QBT_REVISION = "a47409377c4f150fa8a92e5c6199a1c9bb376e2b"

# The two call sites query the platform's VM state and then decide whether
# to inspect a Bluetooth controller and to run its initialization.
HARDWARE_CHECKS = (
    ("physical_controller_available", 0x1001F3D3C, 0x34000260, 0x1001F3D88),
    ("physical_controller_initialize", 0x10062946C, 0x340002C0, 0x1006294C4),
)
UART_PROPERTY = b"kern.xuanyuan_bt_uart\0"


def stage(original, component, output):
    revision = subprocess.check_output(
        ["git", "-C", str(component), "rev-parse", "HEAD"], text=True,
    ).strip()
    if revision != QBT_REVISION:
        raise ValueError("Unexpected native QcaBluetooth revision")
    subprocess.run(["git", "-C", str(component), "diff", "--quiet", "HEAD"], check=True)
    sys.path.insert(0, str(component / "tools"))
    import native_ios27 as native

    class BoardImage(native.NativeImage):
        def put(self, address, words, expected=None):
            # Leave the VM predicate and its other callers untouched.
            if address == native.VIRTUAL_MACHINE_CHECK:
                if [self.word(address), self.word(address + 4)] != expected:
                    raise ValueError("Unexpected VM predicate")
                return
            super().put(address, words, expected)

    image = BoardImage(original)
    image.vendor_routing().h4_shutdown().capability_adapter()
    name = UART_PROPERTY.ljust((len(UART_PROPERTY) + 3) // 4 * 4, b"\0")
    property_address = image.emit("board_uart_property", [word for (word,) in struct.iter_unpack("<I", name)])
    entry = image.cursor
    probe = image.emit("board_has_physical_uart", [
        native.PACIBSP,
        0xA9BE7BFD,  # stp x29, x30, [sp, #-32]!
        native.add(29, 31, 0),
        native.memory(0xB9000000, 31, 31, 16, 4),  # int value = 0
        native.mov_w(8, 4),
        native.memory(0xF9000000, 8, 31, 24, 8),  # size_t size = sizeof(value)
        *image.address_words(0, property_address),
        native.add(1, 31, 16), native.add(2, 31, 24),
        native.mov_w(3, 0), native.mov_w(4, 0),
        lambda pc: native.branch(pc, image.stubs["_sysctlbyname"], True),
        lambda pc: native.cbnz(pc, 0, entry + 18 * 4),
        native.memory(0xB9400000, 8, 31, 16, 4),
        0x7100051F,  # cmp w8, #1
        0x1A9F17E0,  # cset w0, eq
        lambda pc: native.branch(pc, entry + 19 * 4),
        native.mov_w(0, 0),
        0xA8C27BFD, 0xD65F0FFF,  # ldp x29, x30, [sp], #32; retab
    ])

    for label, site, original_branch, physical in HARDWARE_CHECKS:
        entry = image.cursor
        veneer = image.emit(label, [
            lambda pc: native.cbnz(pc, 0, entry + 8),
            lambda pc: native.branch(pc, physical),
            0xF81F0FFE,  # str x30, [sp, #-16]!
            lambda pc: native.branch(pc, probe, True),
            0xF84107FE,  # ldr x30, [sp], #16
            lambda pc: native.cbnz(pc, 0, entry + 32),
            native.mov_w(0, 1),
            lambda pc: native.branch(pc, site + 4),
            native.mov_w(0, 0),
            lambda pc: native.branch(pc, physical),
        ])
        image.put(site, [native.branch(site, veneer)], [original_branch])

    vm_at = image.offset(native.VIRTUAL_MACHINE_CHECK)
    if image.data[vm_at:vm_at + 0x38] != image.original[vm_at:vm_at + 0x38]:
        raise ValueError("The native virtual-machine predicate changed")
    with output.open("xb") as stream:
        stream.write(image.data)
    report = image.report()
    report["board_uart_property"] = UART_PROPERTY.rstrip(b"\0").decode()
    report["virtual_machine_predicate_preserved"] = True
    with output.with_suffix(output.suffix + ".json").open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2)
        stream.write("\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original", type=Path)
    parser.add_argument("component", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    stage(args.original, args.component, args.output)


if __name__ == "__main__":
    main()
