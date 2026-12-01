#!/usr/bin/env bash
set -euo pipefail

M=/mnt/f/UniXNU/work-bh547
ROOT=/root/work/xuanyuan-24A446
SYSCALLS="$ROOT/out-xuanyuan/xuanyuan/ipados-27.0.1-24A446/xuanyuan_ipados27/tree/.cache/xnu-work/bsd/dev/arm/systemcalls.c"
OBJ_BSD="$ROOT/out-xuanyuan/xuanyuan/ipados-27.0.1-24A446/xuanyuan_ipados27/tree/build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837/bsd"
ORIG_SHA="894f65aba715f4ef1d7039e69013889a44606e5c63951f6a4af2bcdd297736af"
BACKUP="$M/systemcalls.c.orig"

test -f "$SYSCALLS"
ACTUAL_SHA="$(sha256sum "$SYSCALLS" | awk '{print $1}')"
if [[ "$ACTUAL_SHA" != "$ORIG_SHA" ]]; then
    echo "FAIL: systemcalls.c SHA mismatch: $ACTUAL_SHA != $ORIG_SHA"
    exit 1
fi

cp "$SYSCALLS" "$BACKUP"
restore_syscalls() {
    cp "$BACKUP" "$SYSCALLS"
    cmp "$BACKUP" "$SYSCALLS"
    local restored_sha
    restored_sha="$(sha256sum "$SYSCALLS" | awk '{print $1}')"
    if [[ "$restored_sha" != "$ORIG_SHA" ]]; then
        echo "FAIL: systemcalls.c restore SHA mismatch: $restored_sha"
        exit 99
    fi
    rm -f "$OBJ_BSD/DEVELOPMENT/systemcalls.o" "$OBJ_BSD/DEVELOPMENT/systemcalls.o.json" "$OBJ_BSD/DEVELOPMENT/systemcalls.d"
    echo "Restored systemcalls.c ($restored_sha) and cleared patched .o"
}
trap restore_syscalls EXIT

python3 - "$SYSCALLS" <<'PY'
from pathlib import Path
import sys

p = Path(sys.argv[1])
text = p.read_text()

anchor = """\toff += (size_t)n;

\tproc_list_lock();"""

old_kmsg = """\t{
\t\tuint32_t seq = __atomic_load_n(&xy_kmsg_head, __ATOMIC_RELAXED);
\t\tuint32_t first_seq = xy_kmsg_printed;
\t\tuint32_t shown = 0;
\t\tuint32_t k;
\t\tif (seq - first_seq > XY_KMSG_SLOTS) {
\t\t\tfirst_seq = seq - XY_KMSG_SLOTS;
\t\t}
\t\tfor (k = first_seq; k < seq && off + 300 < cap && shown < 24u; k++, shown++) {
\t\t\tconst char *t = xy_kmsg[k % XY_KMSG_SLOTS];
\t\t\tn = snprintf(buf + off, cap - off, "KMSG #%u %s\\n", k, t);
\t\t\tif (n > 0 && (size_t)n < cap - off) {
\t\t\t\toff += (size_t)n;
\t\t\t}
\t\t}
\t\txy_kmsg_printed = seq;
\t}"""

new_kmsg = """\t{
\t\tuint32_t seq = __atomic_load_n(&xy_kmsg_head, __ATOMIC_RELAXED);
\t\tuint32_t first_seq = xy_kmsg_printed;
\t\tuint32_t shown = 0;
\t\tuint32_t k;
\t\tif (seq - first_seq > XY_KMSG_SLOTS) {
\t\t\tfirst_seq = seq - XY_KMSG_SLOTS;
\t\t}
\t\tfor (k = first_seq; k < seq && off + 300 < 4096u && shown < 32u; k++, shown++) {
\t\t\tconst char *t = xy_kmsg[k % XY_KMSG_SLOTS];
\t\t\tn = snprintf(buf + off, cap - off, "KMSG #%u %s\\n", k, t);
\t\t\tif (n > 0 && (size_t)n < cap - off) {
\t\t\t\toff += (size_t)n;
\t\t\t}
\t\t}
\t\txy_kmsg_printed = k;
\t}"""

assert text.count(anchor) == 1, f"anchor count={text.count(anchor)}"
assert text.count(old_kmsg) == 1, f"old_kmsg count={text.count(old_kmsg)}"

text = text.replace(old_kmsg + "\n", "", 1)
text = text.replace(anchor, "\toff += (size_t)n;\n\n" + new_kmsg + "\n\n\tproc_list_lock();", 1)
p.write_text(text, newline="\n")
print("Patched systemcalls.c (KMSG-first, cap=4096u, max=32, spill=k)")
PY

rm -f "$OBJ_BSD/DEVELOPMENT/systemcalls.o" "$OBJ_BSD/DEVELOPMENT/systemcalls.o.json" "$OBJ_BSD/DEVELOPMENT/systemcalls.d"
bash "$M/01-rebuild.sh"
echo "KMSG REBUILD COMPLETE"
