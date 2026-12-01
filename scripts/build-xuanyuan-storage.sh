#!/usr/bin/env bash
set -euo pipefail

tree=$PWD
output=$tree/build/xuanyuan-storage
archive=$output/libXuanyuanStorage.a
case " ${XNU_EXTRA_LD_ARCHIVES:-} " in
    *" -Wl,-force_load,$archive "*) ;;
    *) exit 0 ;; # Historical storage profiles supply their own archive.
esac

mkdir -p "$output"
staging=$(mktemp -d "$output/.build.XXXXXXXX")
trap 'rm -rf -- "$staging"' EXIT

runner=/mnt/f/UniXNU/work-bh547/00-build-ufs-wifi.sh
sed 's/\r$//' "$runner" |
    BH547_TRANSLATED_DMA=1 BH547_STORAGE_PREFIX_MAP="$staging=$output/generated" bash -s -- "$staging" "$tree"
candidate=$staging/archive/libXuanyuanStorage.a
if ! cmp -s "$candidate" "$archive"; then
    mv -f -- "$candidate" "$archive"
fi
sha256sum "$archive"
