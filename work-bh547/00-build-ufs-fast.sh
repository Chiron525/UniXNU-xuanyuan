#!/usr/bin/env bash
set -euo pipefail
export PATH="/opt/unixnu-linux/bin:/opt/unixnu-linux/llvm/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
export TMPDIR="/root/work/xuanyuan-24A446/tmp"
export PYTHONDONTWRITEBYTECODE=1
rm -rf /root/work/xuanyuan-24A446/tmp/bh547-ufs-fast
python3 /mnt/f/UniXNU/work-bh547/src/build-storage-archive.py \
  /root/work/xuanyuan-24A446/out-xuanyuan/xuanyuan/ipados-27.0.1-24A446/xuanyuan_ipados27/tree \
  /root/work/xuanyuan-24A446 \
  /root/work/xuanyuan-v38-irq-v44 \
  /mnt/f/UniXNU/xuanyuan/work/ipados-27.0.1-24A446/sm8750-boot/storage \
  /root/work/xuanyuan-24A446/tmp/bh547-ufs-fast
sha256sum /root/work/xuanyuan-24A446/tmp/bh547-ufs-fast/libXuanyuanStorage.a
