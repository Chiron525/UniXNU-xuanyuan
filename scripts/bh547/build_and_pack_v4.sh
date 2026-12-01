#!/usr/bin/env bash
set -euo pipefail

ARCH=/root/work/xuanyuan-24A446/storage-24A446-runtime/libXuanyuanStorage.a
REF=/mnt/f/UniXNU/xuanyuan/work/ipados-27.0.1-24A446/sm8750-boot/storage/libXuanyuanStorageRuntime.a

sha256sum "$ARCH" "$REF" | grep -c a367bf3b18c3bf985ddd297e2078a5dd16c78bb96809c383af4409ef451d7bdb | grep -qx 2

bash /mnt/f/UniXNU/work-bh547/00-build-ufs-fast.sh
bash /mnt/f/UniXNU/work-bh547/01-rebuild.sh

sha256sum "$ARCH" "$REF"
cmp "$ARCH" "$REF"
grep -q a367bf3b18c3bf985ddd297e2078a5dd16c78bb96809c383af4409ef451d7bdb <(sha256sum "$REF")

tr -d '\r' < /mnt/f/UniXNU/work-bh547/pack_bh547_v3.sh \
  | sed 's/TAG=bh-547-boot-speed3/TAG=bh-547-boot-speed4/; s/site-check-v3.txt/site-check-v4.txt/; s/xy-ufs-cache=2048/xy-ufs-cache=3584/g' \
  > /mnt/f/UniXNU/work-bh547/pack_bh547_v4.sh
chmod +x /mnt/f/UniXNU/work-bh547/pack_bh547_v4.sh
bash /mnt/f/UniXNU/work-bh547/pack_bh547_v4.sh
