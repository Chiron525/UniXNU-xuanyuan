#!/usr/bin/env python3
"""Stage the xuanyuan Ganges UART bring-up in an isolated route4 build."""

import argparse
from pathlib import Path
import tomllib


def replace_once(text, before, after):
    if text.count(before) != 1:
        raise ValueError(f"Missing or ambiguous build anchor: {before!r}")
    return text.replace(before, after, 1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("generator", type=Path)
    parser.add_argument("board", type=Path)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--native", action="store_true")
    parser.add_argument("--runtime", action="store_true")
    args = parser.parse_args()
    if args.native and not args.archive:
        parser.error("the native transport requires the Bluetooth archive")
    if args.runtime and not args.native:
        parser.error("the userspace runtime requires the native transport")

    generator = args.generator.read_text()
    source_hook = "dst = dst.replace(worker_anchor, s2b_helpers + worker_anchor, 1)"
    bt_source = 'bt_uart = Path("/mnt/f/UniXNU/work-bh547/bluetooth-uart.inc").read_text()\n'
    if args.archive:
        if not args.archive.is_file():
            raise ValueError("The Bluetooth archive is missing")
        generator = replace_once(
            generator,
            "EXTRA_LATE_ARCHIVE=/root/work/xuanyuan-24A446/tmp/bh547-ath12k/libAth12kWifi.a",
            f"EXTRA_LATE_ARCHIVE={args.archive}",
        )
        bt_source += (
            'bt_uart = "#define BH547_BT_STACK 1\\n" + bt_uart + "\\n" + '
            'Path("/mnt/f/UniXNU/work-bh547/bluetooth-stack.inc").read_text()\n'
        )
    if args.native:
        bt_source += (
            'bt_uart = "#define BH547_BT_NATIVE 1\\n" + bt_uart + "\\n" + '
            'Path("/mnt/f/UniXNU/work-bh547/bluetooth-native.inc").read_text()\n'
        )
    if args.runtime:
        bt_source += 'bt_uart = "#define BH547_BT_RUNTIME 1\\n" + bt_uart\n'
    generator = replace_once(
        generator,
        source_hook,
        bt_source + 'dst = dst.replace(worker_anchor, s2b_helpers + bt_uart + "\\n" + worker_anchor, 1)',
    )
    publish_hook = r'                    kprintf("XGPU XWIFI IF_PUBLISH rc=%d\n", publishRc);'
    generator = replace_once(
        generator,
        publish_hook,
        publish_hook + "\n                    if (publishRc == 0)\n                        btStartUartProbe();",
    )

    board = args.board.read_text()
    encoding = '[adt.bluetooth.u32]\ntransport-encoding = 1\n'
    modem = '\n[adt.baseband.string]\ndevice_type = "baseband"\ncompatible = "qcom,sm8750-mpss"\nstatus = "okay"\n'
    board = replace_once(board, encoding, encoding + 'transport-speed = 3200000\n')
    board = replace_once(board, modem, "")
    properties = tomllib.loads(board)["adt"]
    if properties["bluetooth"]["u32"] != {"transport-encoding": 1, "transport-speed": 3_200_000}:
        raise ValueError("Unexpected Bluetooth ADT properties")
    if "baseband" in properties:
        raise ValueError("Board must retain the verified Settings navigation configuration")

    args.generator.write_text(generator, newline="\n")
    args.board.write_text(board, newline="\n")


if __name__ == "__main__":
    main()
