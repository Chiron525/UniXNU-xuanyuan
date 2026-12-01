#!/usr/bin/env bash
set -euo pipefail

here=$(cd -- "$(dirname -- "$0")" && pwd)
root=/root/work/xuanyuan-24A446
repo="$root/UniXNU"
driver="$repo/drivers/AdrenoMetal"
baseline="$repo/build/adreno-metal-plugin27"
metal_tools=/root/work/xuanyuan-v38-irq-v44/metal-userspace
signer="$metal_tools/rcodesign-0.29.0/rcodesign"
out=${1:?pass a new absolute build directory}
[[ "$out" == "$root"/tmp/display-metal-* && ! -e "$out" ]]
mkdir -p "$out"
out=$(realpath "$out")
export PATH="$root/tmp/darwin-tools-ios27:$PATH"

frontend="$out/NativeBridgeMetalFrontend.mm"
plugin="$out/NativeAdrenoMetalPlugin.mm"
python3 "$here/patch-display-metal.py" "$driver/NativeBridgeMetalFrontend.mm" "$frontend"
python3 "$here/patch-display-metal.py" --plugin "$driver/NativeAdrenoMetalPlugin.mm" "$plugin"
if [[ $# -gt 1 ]]; then
    bridge=$(realpath "$2")
    test -f "$bridge"
else
    bridge="$baseline/libadreno_metal_bridge_pac.a"
fi
sdk=$(xcrun --sdk iphoneos --show-sdk-path)
src_hash=$(cat "$plugin" "$frontend" | sha256sum | cut -d ' ' -f 1)
base=(-target arm64e-apple-ios27.0 -isysroot "$sdk" -O2 -g -Wall -Wextra -Werror
      -Wno-unused-but-set-global -fstack-protector-strong "-DNATIVE_METAL_BUILD_ID=\"$src_hash\"")
# This host's SDK predates the math-mode enums. The frontend resolves their selectors at runtime.
# Values are the public enums from Apple metal-cpp's Metal/MTLLibrary.hpp.
base+=(-DMTLMathModeSafe=0 -DMTLMathModeRelaxed=1 -DMTLMathModeFast=2
       -DMTLMathFloatingPointFunctionsFast=0 -DMTLMathFloatingPointFunctionsPrecise=1)
includes=(-I "$driver" -I "$repo/drivers/Adreno740" -I "$repo/kits/AdrenoPM4"
          -I "$repo/.cache/mesa-work/include" -I "$repo/build/turnip-smoke")

bundle="$out/NativeAdrenoMetal.bundle"
mkdir -p "$bundle/_CodeSignature"
cp -- "$baseline/NativeAdrenoMetal.bundle/Info.plist" "$bundle/"
cp -- "$baseline/NativeAdrenoMetal.bundle/libvulkan_freedreno.dylib" "$bundle/"
cp -- "$baseline/NativeAdrenoMetal.bundle/_CodeSignature/CodeResources" "$bundle/_CodeSignature/"
python3 - "$baseline/NativeAdrenoMetal.bundle/gpu-build.json" "$bundle/gpu-build.json" "$src_hash" <<'PY'
import json
from pathlib import Path
import sys

manifest = json.loads(Path(sys.argv[1]).read_text())
manifest['metal_source_sha256'] = sys.argv[3]
Path(sys.argv[2]).write_text(json.dumps(manifest, indent=2) + '\n')
PY

exe="$out/NativeAdrenoMetal.unsigned"
xcrun clang++ "${base[@]}" -std=c++17 -fobjc-arc -Wno-deprecated-declarations -bundle "${includes[@]}" \
    -x objective-c++ "$plugin" "$frontend" -x none \
    "$baseline/AdrenoPM4.o" "$bridge" "$baseline/RustPacBoundary.o" \
    "-Wl,-map,$out/NativeAdrenoMetal.map" -Wl,-dead_strip -lobjc \
    -framework Foundation -framework Metal -framework IOSurface -o "$exe"
python3 "$repo/scripts/rust-pac-rewrite.py" "$exe" "$out/NativeAdrenoMetal.map" "$(basename -- "$bridge")"
strip -x "$exe"

# Apply the bundle's resource-sealing rule without re-signing the known-good Turnip library.
python3 - "$bundle" <<'PY'
import hashlib
import plistlib
from pathlib import Path
import sys

bundle = Path(sys.argv[1])
resources = bundle / '_CodeSignature/CodeResources'
seal = plistlib.loads(resources.read_bytes())
manifest = (bundle / 'gpu-build.json').read_bytes()
if 'gpu-build.json' in seal['files']:
    seal['files']['gpu-build.json'] = hashlib.sha1(manifest).digest()
if 'gpu-build.json' in seal['files2']:
    row = seal['files2']['gpu-build.json']
    if 'hash' in row:
        row['hash'] = hashlib.sha1(manifest).digest()
    if 'hash2' in row:
        row['hash2'] = hashlib.sha256(manifest).digest()
resources.write_bytes(plistlib.dumps(seal))
PY

"$signer" sign --binary-identifier org.blu-sharky.NativeAdrenoMetal --digest sha256 \
    --info-plist-file "$bundle/Info.plist" --code-resources-file "$bundle/_CodeSignature/CodeResources" \
    "$exe" "$bundle/NativeAdrenoMetal"
verifier="$here/../xuanyuan/work/v38-resume/metal-userspace-smoke/verify-plugin-signatures.py"
sed 's/0x100000c, 0)/0x100000c, 2)/' "$verifier" > "$out/verify-plugin-signatures-arm64e.py"
python3 "$out/verify-plugin-signatures-arm64e.py" "$bundle"
