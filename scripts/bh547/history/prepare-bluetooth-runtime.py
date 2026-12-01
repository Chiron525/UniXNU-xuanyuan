#!/usr/bin/env python3
"""Stage the owner-signed Bluetooth runtime for the fixed-size xuanyuan ESP."""

import argparse
import difflib
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys


HERE = Path(__file__).resolve().parent
WORK = HERE.parent
ROOT = Path("/root/work/xuanyuan-24A446")
APPLE_DAEMON = ROOT / "tmp/settings-apfs/os/root/usr/sbin/bluetoothd"
STOCK_SHA256 = "cfd94854d0a2efd3ca4a2de6e55349f43fd0d274a4b8bfa9937f29d9f7208cb1"
FAT_TRUST = "::/EFI/UniXNU/Payloads/kernel.macho.trustcache"


def stage_kernel(tree, patch_log):
    relative = "bsd/kern/kern_exec.c"
    source = tree / ".cache/xnu-work" / relative
    original = source.read_text()
    setup = "static void\nnative_gpu_addon_prepare(proc_t p, user_addr_t scratch)\n"
    call = "#undef NATIVE_WALLPAPER_ANIMATION\n\tnative_cryptex_os_view(p, scratch);"
    if original.count(setup) != 1 or original.count(call) != 1:
        raise ValueError("The expected owner Data setup points changed")
    runtime = (HERE / "bluetooth-runtime.inc").read_text()
    updated = original.replace(setup, runtime + "\n" + setup, 1)
    updated = updated.replace(call, call.replace("\tnative_cryptex", "\txuanyuan_bt_mount_runtime(p, scratch);\n\tnative_cryptex"), 1)
    diff = difflib.unified_diff(original.splitlines(keepends=True), updated.splitlines(keepends=True),
        f"a/{relative}", f"b/{relative}")
    with patch_log.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(f"diff --git a/{relative} b/{relative}\n" + "".join(diff))
    source.write_text(updated, newline="\n")


def hash_file(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def make_delta(stock, updated):
    header = struct.Struct("<8sIII32s32s")
    pages = []
    result = bytearray(stock[:len(updated)].ljust(len(updated), b"\0"))
    for at in range(0, len(updated), 4096):
        content = updated[at:at + 4096]
        if content != result[at:at + len(content)]:
            pages.append(struct.pack("<II", at, len(content)) + content)
            result[at:at + len(content)] = content
    if not pages or len(pages) > 256 or result != updated:
        raise ValueError("The runtime update no longer fits its page format")
    return header.pack(b"XBTDEL01", len(stock), len(updated), len(pages),
        hashlib.sha256(stock).digest(), hashlib.sha256(updated).digest()) + b"".join(pages)


def verify_signatures(binaries):
    source = WORK.parent / "xuanyuan/work/v38-resume/metal-userspace-smoke/verify-plugin-signatures.py"
    expected = "0x100000c, 0)"
    check = source.read_text()
    if check.count(expected) != 1:
        raise ValueError("The existing code-page verifier changed")
    scope = {"__name__": "verify_arm64e_signatures"}
    exec(compile(check.replace(expected, "0x100000c, 2)", 1), str(source), "exec"), scope)
    records = {}
    for binary in binaries:
        _, records[binary.name] = scope["code_directory"](binary)
    return records


def pack_runtime(run, artifacts, build, original_daemon):
    binary, bluetool, library = [artifacts / name for name in ("bluetoothd", "BlueTool", "QcaBTType0.dylib")]
    if hash_file(original_daemon) != STOCK_SHA256:
        raise ValueError("The mounted original daemon differs from 24A446")
    signatures = verify_signatures((binary, bluetool, library))
    build.mkdir()
    delta = build / "bluetoothd.delta"
    delta.write_bytes(make_delta(original_daemon.read_bytes(), binary.read_bytes()))
    marker = build / "QcaBluetooth.runtime"
    marker.write_text(json.dumps(signatures, sort_keys=True, indent=2) + "\n")
    records = {
        "bluetooth-runtime/bluetoothd.delta": delta,
        "bluetooth-bin/QcaBluetooth.runtime": marker,
        "bluetooth-bin/BlueTool": bluetool,
        "bluetooth-lib/QcaBTType0.dylib": library,
    }
    command = [sys.executable, "-B", str(WORK / "patch_gpuaddon_batch.py"), str(run),
        "--mode", "bluetooth-bin/BlueTool=0755"]
    command.extend(f"{name}={path}" for name, path in records.items())
    subprocess.run(command, check=True)

    esp = run / "esp.img"
    original = build / "trust.before"
    updated = build / "trust.after"
    original.write_bytes(subprocess.check_output(["mtype", "-i", str(esp), FAT_TRUST]))
    subprocess.run([sys.executable, "-B", ROOT / "UniXNU/scripts/trust-append-module.py", original,
        updated, *(entry["cdhash"] for entry in signatures.values())], check=True)
    subprocess.run(["mcopy", "-o", "-i", esp, updated, FAT_TRUST], check=True)
    if subprocess.check_output(["mtype", "-i", esp, FAT_TRUST]) != updated.read_bytes():
        raise ValueError("Native runtime trust readback differed")
    (run / "sha256.txt").write_text("".join(f"{hash_file(run / name)}  {name}\n" for name in ("boot.img", "esp.img")))
    (run / "bluetooth-runtime-signatures.json").write_bytes(marker.read_bytes())
    subprocess.run(["sha256sum", "-c", "sha256.txt"], cwd=run, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    operations = parser.add_subparsers(dest="action", required=True)
    kernel = operations.add_parser("stage-kernel")
    kernel.add_argument("tree", type=Path)
    kernel.add_argument("patch_log", type=Path)
    pack = operations.add_parser("pack")
    pack.add_argument("run", type=Path)
    pack.add_argument("artifacts", type=Path)
    pack.add_argument("build", type=Path)
    pack.add_argument("--original-daemon", type=Path, default=APPLE_DAEMON)
    args = parser.parse_args()
    if args.action == "stage-kernel":
        stage_kernel(args.tree, args.patch_log)
    else:
        pack_runtime(args.run, args.artifacts, args.build, args.original_daemon)


if __name__ == "__main__":
    main()
