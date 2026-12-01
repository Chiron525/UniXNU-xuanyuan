#!/usr/bin/env python3
"""Build QcaBluetooth with the firmware selection for xuanyuan's Ganges 2.0."""

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess


QBT_REVISION = "e24972d027ad0d503ce89b01cc434a0c9130e451"
BUILD_INPUTS = Path("/root/work/xuanyuan-24A446/tmp")


def replace_once(text, before, after):
    if text.count(before) != 1:
        raise ValueError(f"Missing or ambiguous source anchor: {before!r}")
    return text.replace(before, after, 1)


def qbt_linux_source(path):
    source = path.read_text()
    speed = "static int set_speed(struct qbt *q,uint32_t speed,uint8_t baud) {"
    source = replace_once(
        source, speed,
        '''/* Ganges has a peripheral baud selector in addition to HCI 0xfc48.
 * The sequence follows Nova-Deck's WCN7860 hci_qca peri_set_baudrate. */
static int ganges_peripheral_speed(struct qbt *q, uint8_t baud)
{
    const uint8_t wake = 0xfd;
    const uint8_t select[] = {0x31, 0x00, 0xf1, 0xff, 0x02, 0x02, baud};
    void *context = q->ops.context;
    if (q->ops.uart_write(context, &wake, sizeof(wake)) != sizeof(wake))
        return -EIO;
    int error = qbt_drain(q, q->ops.now_ns(context) + QBT_COMMAND_TIMEOUT);
    if (error)
        return error;
    qbt_delay(q, 10);
    if (q->ops.uart_write(context, select, sizeof(select)) != sizeof(select))
        return -EIO;
    error = qbt_drain(q, q->ops.now_ns(context) + QBT_COMMAND_TIMEOUT);
    if (error)
        return error;
    qbt_delay(q, 100);
    qbt_linux_log(q, 6, "Ganges peripheral baud selector sent (id=%u)", baud);
    return 0;
}
''' + speed,
    )
    source = replace_once(
        source, "        if(speed!=115200)e=set_speed(q,speed,baud);",
        "        if (q->info.product != 0x21 || q->info.soc != 0x40210200 ||\n"
        "            q->info.rom != 0x0200)\n"
        "            e = -ENODEV;\n"
        "        if (!e && speed != 115200)\n"
        "            e = ganges_peripheral_speed(q, baud);\n"
        "        if (!e && speed != 115200)\n"
        "            e = set_speed(q, speed, baud);",
    )
    return replace_once(
        source, "    if(!e)e=qca_uart_setup(&h,baud,QCA_WCN7850,version,NULL,NULL);",
        '    if (!e)\n'
        '        e = qca_uart_setup(&h, baud, QCA_WCN7850, version,\n'
        '            "gngbtnv20", "gngbtfw20.mbn");',
    )


def btqca_source(path):
    source = replace_once(
        path.read_text(), "if (rampatch_name) {\n",
        "if (rampatch_name) {\n"
        '\t\tif (!strcmp(rampatch_name, "gngbtfw20.mbn"))\n'
        "\t\t\tconfig.type = ELF_TYPE_PATCH;\n",
    )
    return replace_once(
        source,
        "\t\tret = qca_tlv_send_segment(hdev, segsize, segment,\n"
        "\t\t\t\t\t   config->dnld_mode, soc_type);\n"
        "\t\tif (ret)\n"
        "\t\t\tgoto out;",
        "\t\tret = qca_tlv_send_segment(hdev, segsize, segment,\n"
        "\t\t\t\t\t   config->dnld_mode, soc_type);\n"
        "\t\tif (ret) {\n"
        "\t\t\tbt_dev_err(hdev, \"QCA transfer offset %d/%d mode=%d rc=%d\",\n"
        "\t\t\t\t   size - remain - segsize, size, config->dnld_mode, ret);\n"
        "\t\t\tgoto out;\n"
        "\t\t}",
    )


def qbt_transport_source(path, runtime=False):
    source = replace_once(
        path.read_text(), "#include <sys/sysctl.h>",
        "#include <sys/sysctl.h>\n#include <IOKit/IOBSD.h>",
    )
    source = replace_once(
        source, "#define BT_SK_FIFO 8192u",
        "extern void kprintf(const char *, ...) __printflike(1, 2);\n\n#define BT_SK_FIFO 8192u",
    )
    entry = ("static errno_t bt_sk_connect(kern_ctl_ref ref __unused,"
             "struct sockaddr_ctl *sac,void **unitinfo)\n{\n")
    source = replace_once(
        source, entry,
        entry + '    if (!IOCurrentTaskHasEntitlement("com.apple.bluetooth.iokit-user-access"))\n'
        '        return EPERM;\n',
    )
    registration = 'printf("[bluetooth sk] ctl_register com.apple.uart.sk.bluetooth error=%d firmware=%s speed=%u\\n",error,firmware,speed);'
    source = replace_once(
        source, registration,
        'kprintf("XGPU XBT UART_SK register=%d speed=%u\\n", error, speed);',
    )
    if not runtime:
        return source
    return source + '''
extern bool xuanyuan_bt_uart_present(void);

static int xuanyuan_bt_uart_sysctl SYSCTL_HANDLER_ARGS
{
#pragma unused(oidp,arg1,arg2)
    int present = xuanyuan_bt_uart_present();
    static unsigned seen;
    if (req->oldptr && __atomic_fetch_add(&seen, 1, __ATOMIC_RELAXED) < 4)
        kprintf("XGPU XBT NATIVE capability=%d pid=%d\\n", present, proc_pid(current_proc()));
    return SYSCTL_OUT(req, &present, sizeof(present));
}
SYSCTL_PROC(_kern, OID_AUTO, xuanyuan_bt_uart, CTLTYPE_INT | CTLFLAG_RD | CTLFLAG_LOCKED,
    NULL, 0, xuanyuan_bt_uart_sysctl, "I", "Board physical Bluetooth UART");

/* The board worker starts the radio. BlueTool receives its actual result. */
SYSCTL_PROC(_kern, OID_AUTO, qbt_power_on, CTLTYPE_INT | CTLFLAG_RD | CTLFLAG_LOCKED,
    NULL, 0, bt_sk_boot_sysctl, "I", "Bluetooth startup result");
SYSCTL_PROC(_kern, OID_AUTO, qbt_boot, CTLTYPE_INT | CTLFLAG_RD | CTLFLAG_LOCKED,
    NULL, 0, bt_sk_boot_sysctl, "I", "Bluetooth controller state");
SYSCTL_STRING(_kern, OID_AUTO, qbt_firmware, CTLFLAG_RD | CTLFLAG_LOCKED,
    bt_sk.firmware, sizeof(bt_sk.firmware), "Bluetooth firmware build label");
'''


def build_object(record, source, output, includes):
    command = record["arguments"].copy()
    command[command.index("-xc") + 1] = str(source)
    command[command.index("-o") + 1] = str(output)
    if "-MF" in command:
        command[command.index("-MF") + 1] = str(output.with_suffix(".d"))
    command.extend("-I" + str(path) for path in includes)
    command.append("-Wno-sign-compare")
    result = subprocess.run(
        command, cwd=record["directory"], text=True,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    output.with_suffix(".log").write_text(result.stdout)
    if result.returncode:
        raise SystemExit(result.stdout)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tree", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--native", action="store_true")
    parser.add_argument("--runtime", action="store_true")
    args = parser.parse_args()
    if args.runtime and not args.native:
        parser.error("the runtime capability requires the native transport")
    component = BUILD_INPUTS / "settings-qca-bluetooth"
    linux = BUILD_INPUTS / "bh547-ganges-hci-check1/out/linux"
    sha = subprocess.check_output(
        ["git", "-C", str(component), "rev-parse", "HEAD"], text=True
    ).strip()
    if sha != QBT_REVISION:
        raise ValueError("Unexpected QcaBluetooth source revision")
    subprocess.run(["git", "-C", str(component), "diff", "HEAD", "--quiet"], check=True)
    lock = json.loads((component / "tools/source-lock.json").read_text())
    for source, expected in lock["files"].items():
        data = (linux / Path(source).name).read_bytes()
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError(f"Locked Linux source differs: {source}")

    args.output.mkdir()
    qbt_linux = args.output / "qbt_linux.c"
    btqca = args.output / "btqca.c"
    qbt_linux.write_text(qbt_linux_source(component / "src/qbt_linux.c"))
    btqca.write_text(btqca_source(linux / "btqca.c"))
    records = args.tree / "build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837/bsd/DEVELOPMENT"
    record = json.loads((records / "kern_exec.o.json").read_text().strip().rstrip(","))
    includes = (component / "include", component / "src", component / "shim", linux)
    sources = [component / "src/qbt_core.c", qbt_linux, btqca]
    if args.native:
        transport = args.output / "qbt_transport.c"
        transport.write_text(qbt_transport_source(component / "src/qbt_transport.c", args.runtime))
        sources.append(transport)
    objects = []
    for src in sources:
        obj = args.output / (src.stem + ".o")
        build_object(record, src, obj, includes)
        objects.append(obj)

    original_archive = BUILD_INPUTS / "bh547-ath12k/libAth12kWifi.a"
    combined = args.output / "libWifiBluetooth.a"
    shutil.copyfile(original_archive, combined)
    subprocess.run(["llvm-ar", "r", str(combined), *(str(item) for item in objects)], check=True)
    manifest = {
        "component_revision": sha,
        "linux_revision": lock["commit"],
        "source_sha256": {src.name: hashlib.sha256(src.read_bytes()).hexdigest() for src in sources},
        "object_sha256": {obj.name: hashlib.sha256(obj.read_bytes()).hexdigest() for obj in objects},
        "archive_sha256": hashlib.sha256(combined.read_bytes()).hexdigest(),
    }
    (args.output / "report.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"Compiled {len(objects)} Ganges objects against {records}")


if __name__ == "__main__":
    main()
