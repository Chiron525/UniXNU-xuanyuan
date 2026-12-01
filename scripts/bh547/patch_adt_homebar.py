#!/usr/bin/env python3
"""Apply the xuanyuan board's iPad identity to a staged kernel.macho.adt."""

import argparse
import hashlib
import re
import struct
import subprocess
import tomllib
from pathlib import Path


def parse_adt(data: bytes, off: int = 0):
    nprops, nchildren = struct.unpack_from("<II", data, off)
    cur = off + 8
    props = []
    flags = {}
    for _ in range(nprops):
        raw_name = data[cur : cur + 32]
        name = raw_name.split(b"\0", 1)[0].decode("ascii")
        plen = struct.unpack_from("<I", data, cur + 32)[0]
        cur += 36
        real_len = plen & 0x7FFFFFFF
        val = data[cur : cur + real_len]
        cur += (real_len + 3) & ~3
        props.append((name, val))
        flags[name] = plen & 0x80000000
    children = []
    for _ in range(nchildren):
        child, cur = parse_adt(data, cur)
        children.append(child)
    return {"props": props, "children": children, "flags": flags}, cur


def encode_node(node) -> bytes:
    props = node["props"]
    children = node["children"]
    flags = node.get("flags", {})
    out = bytearray(struct.pack("<II", len(props), len(children)))
    for name, val in props:
        nb = name.encode("ascii")
        assert len(nb) < 32
        out += nb + b"\0" * (32 - len(nb))
        out += struct.pack("<I", len(val) | flags.get(name, 0))
        out += val
        pad = (-len(val)) & 3
        if pad:
            out += b"\0" * pad
    for ch in children:
        out += encode_node(ch)
    return bytes(out)


def prop_dict(node):
    return {k: v for k, v in node["props"]}


def set_prop(node, key: str, val: bytes):
    for i, (k, _) in enumerate(node["props"]):
        if k == key:
            node["props"][i] = (key, val)
            return
    node["props"].append((key, val))


def read_wifi_address(path: Path) -> bytes:
    value = path.read_text(encoding="ascii").strip()
    value = value.removeprefix("wlan0=").removeprefix("address=").replace(":", "")
    if not re.fullmatch(r"[0-9a-fA-F]{12}", value):
        raise ValueError("The board Wi-Fi address must contain six hexadecimal bytes")
    address = bytes.fromhex(value)
    if not any(address) or address[0] & 1:
        raise ValueError("The board Wi-Fi address is not a unicast hardware address")
    return address


def apply_identity(raw: bytes, board: Path, wifi_address: bytes | None = None) -> bytes:
    from unixnu.devicetree import typed_properties

    tree, end = parse_adt(raw)
    if end != len(raw) or encode_node(tree) != raw:
        raise ValueError("Staged ADT cannot be round-tripped without changes")
    overrides = tomllib.loads(board.read_text())["adt"]
    children = {prop_dict(node)["name"]: node for node in tree["children"]}
    compatible = prop_dict(tree)["compatible"].rstrip(b"\0").split(b"\0")
    root_properties = dict(typed_properties(overrides["root"]))
    apple_model = root_properties["compatible"].rstrip(b"\0")
    if compatible[0] not in (b"J820AP", apple_model) or b"xiaomi,xuanyuan" not in compatible:
        raise ValueError("Expected a xuanyuan ADT with the 24A446 iPad identity")
    root_properties["compatible"] = b"\0".join([apple_model, *compatible[1:]]) + b"\0"
    for key, value in root_properties.items():
        set_prop(tree, key, value)

    radios = tuple(name for name in ("wlan", "bluetooth", "baseband") if name in overrides)
    for name in ("chosen", "product", "buttons", *radios):
        node_name = name.encode() + b"\0"
        parent = tree
        node = children.get(node_name)
        if name in ("wlan", "bluetooth"):
            parent = children[b"arm-io\0"]
            nested = next((entry for entry in parent["children"] if prop_dict(entry)["name"] == node_name), None)
            if node is not None and nested is not None:
                raise ValueError(f"Conflicting root and /arm-io {name} nodes")
            if node is not None:
                tree["children"].remove(node)
                parent["children"].append(node)
            else:
                node = nested
        if node is None:
            if name in ("chosen", "product"):
                raise ValueError(f"The staged ADT has no /{name} node")
            node = {"props": [("name", node_name)], "children": []}
            parent["children"].append(node)
        for key, value in typed_properties(overrides[name]):
            set_prop(node, key, value)
        if name == "wlan" and wifi_address is not None:
            set_prop(node, "local-mac-address", wifi_address)
            set_prop(children[b"chosen\0"], "mac-address-wifi0", wifi_address)
    return encode_node(tree)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--board", type=Path, default=Path(__file__).resolve().parents[1] /
                        "xuanyuan/work/ipados-27.0.1-24A446/board/board.toml")
    parser.add_argument("--wifi-address-file", type=Path)
    args = parser.parse_args()
    run_dir = args.run_dir
    esp_img = run_dir / "esp.img"
    assert esp_img.is_file() and esp_img.stat().st_size == 134217728

    orig_adt = run_dir / "kernel.macho.adt.orig"
    patched_adt = run_dir / "kernel.macho.adt.patched"
    adt_path = "::/EFI/UniXNU/Payloads/kernel.macho.adt"

    raw = subprocess.check_output(["mtype", "-i", str(esp_img), adt_path])
    wifi_address = read_wifi_address(args.wifi_address_file) if args.wifi_address_file else None
    new_raw = apply_identity(raw, args.board, wifi_address)
    if apply_identity(new_raw, args.board, wifi_address) != new_raw:
        raise ValueError("Applying the board identity must be idempotent")
    orig_adt.write_bytes(raw)
    patched_adt.write_bytes(new_raw)
    subprocess.run(["mcopy", "-o", "-i", str(esp_img), str(patched_adt), adt_path], check=True)
    readback = subprocess.check_output(["mtype", "-i", str(esp_img), adt_path])
    assert readback == new_raw, "mtype readback mismatch after mcopy"
    assert esp_img.stat().st_size == 134217728

    lines = []
    for name in ("boot.img", "esp.img"):
        h = hashlib.sha256((run_dir / name).read_bytes()).hexdigest()
        lines.append(f"{h}  {name}\n")
    (run_dir / "sha256.txt").write_text("".join(lines), newline="\n")
    subprocess.run(["sha256sum", "-c", "sha256.txt"], cwd=str(run_dir), check=True)
    root, _ = parse_adt(readback)
    model = prop_dict(root)["model"].rstrip(b"\0").decode("ascii")
    print(f"ADT model {model}: {len(raw)} -> {len(new_raw)} bytes, verified from ESP")


if __name__ == "__main__":
    main()
