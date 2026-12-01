#!/usr/bin/env bash
set -euo pipefail

export PATH="/opt/unixnu-linux/bin:/opt/unixnu-linux/llvm/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
export TMPDIR="/root/work/xuanyuan-24A446/tmp"
export PYTHONDONTWRITEBYTECODE=1

SRC_ORIG=/mnt/f/UniXNU/work-bh547/src
KERNEL_TREE=${2:-/root/work/xuanyuan-24A446/out-xuanyuan/xuanyuan/ipados-27.0.1-24A446/xuanyuan_ipados27/tree}
if [[ ${BH547_TRANSLATED_DMA:-0} == 1 ]]; then
  build_root=${1:?provide an existing staging directory for the translated DMA build}
  test -d "$build_root"
  SRC_TMP="$build_root/source"
  OUT_DIR="$build_root/archive"
  test ! -e "$SRC_TMP"
  test ! -e "$OUT_DIR"
else
  SRC_TMP=/root/work/xuanyuan-24A446/tmp/bh547-ufs-wifi-src
  OUT_DIR=/root/work/xuanyuan-24A446/tmp/bh547-ufs-wifi
  rm -rf "$SRC_TMP" "$OUT_DIR"
fi
cp -a "$SRC_ORIG" "$SRC_TMP"

python3 - "$SRC_TMP" <<'PY'
from pathlib import Path
import os
import sys

src = Path(sys.argv[1])

# 1. Point isolated build-storage-archive.py to SRC_TMP
bsa = src / "build-storage-archive.py"
bsa_text = bsa.read_text()
old_ref = "/mnt/f/UniXNU/work-bh547/src"
assert bsa_text.count(old_ref) == 4
bsa.write_text(bsa_text.replace(old_ref, f"{src}"), newline="\n")

# 2. Patch isolated DadaUfs.cpp to expose 64 MiB SMMU stream 0x1401 DMA window when xwf >= 3
du = src / "DadaUfs.cpp"
du_text = du.read_text()

top_anchor = "extern const uint8_t verified_root_key[];\n}\n#endif\n"
assert du_text.count(top_anchor) == 1

inc_anchor = "#include <sys/vfs_context.h>\n"
assert du_text.count(inc_anchor) == 1
du_text = du_text.replace(inc_anchor, inc_anchor + "#include <sys/fcntl.h>\n#include <sys/uio.h>\n", 1)

extra_globals = r'''
extern "C" volatile uint32_t native_ufs_extra_stream = 0;
extern "C" uint8_t *native_ufs_extra_va = nullptr;
extern "C" volatile uint32_t native_ufs_extra_uncached = 0;
extern "C" volatile uint32_t native_ufs_extra_iova = 0, native_ufs_extra_bytes = 0;
extern "C" volatile uint64_t native_ufs_extra_phys = 0;
extern "C" volatile uint32_t native_ufs_extra_atos[8] = { 0 };
static uintptr_t gWifiExtraSmmu = 0, gWifiExtraCb = 0;
static uint32_t gWifiExtraBank = 0;
extern "C" int native_ufs_extra_fault(uint32_t *out)
{
  if (!gWifiExtraSmmu || !gWifiExtraCb || !out) return 0;
  out[0] = *reinterpret_cast<const volatile uint32_t *>(gWifiExtraSmmu + 0x48);
  out[1] = *reinterpret_cast<const volatile uint32_t *>(gWifiExtraCb + 0x58);
  out[2] = *reinterpret_cast<const volatile uint32_t *>(gWifiExtraCb + 0x60);
  out[3] = *reinterpret_cast<const volatile uint32_t *>(gWifiExtraCb + 0x64);
  out[4] = *reinterpret_cast<const volatile uint32_t *>(gWifiExtraCb + 0x68);
  out[5] = *reinterpret_cast<const volatile uint32_t *>(gWifiExtraCb + 0x00);
  out[6] = gWifiExtraBank;
  return 1;
}
extern "C" int xuanyuan_wifi_vfs_read(const char *path, uint8_t **data_out, uint32_t *size_out)
{
  if (!path || !data_out || !size_out) return 22;
  *data_out = nullptr;
  *size_out = 0;
  vfs_context_t ctx = vfs_context_kernel();
  vnode_t vp = nullptr;
  int error = vnode_open(path, FREAD, 0, 0, &vp, ctx);
  uint8_t *buf = nullptr;
  size_t length = 0;
  if (!error) {
    struct vnode_attr va;
    VATTR_INIT(&va);
    VATTR_WANTED(&va, va_data_size);
    error = vnode_getattr(vp, &va, ctx);
    if (!error && (vnode_vtype(vp) != VREG || !va.va_data_size || va.va_data_size > 16u * 1024u * 1024u)) {
      error = 22;
    }
    if (!error) {
      length = static_cast<size_t>(va.va_data_size);
      buf = static_cast<uint8_t *>(IOMallocData(length));
      if (!buf) {
        error = 12;
      } else {
        size_t at = 0;
        while (at < length) {
          size_t chunk = length - at;
          if (chunk > (1u << 20)) chunk = (1u << 20);
          int resid = 0;
          error = vn_rdwr(UIO_READ, vp, reinterpret_cast<caddr_t>(buf + at), static_cast<int>(chunk),
                          static_cast<off_t>(at), UIO_SYSSPACE, IO_NOAUTH,
                          vfs_context_ucred(ctx), &resid, vfs_context_proc(ctx));
          if (error || static_cast<size_t>(resid) >= chunk) {
            if (!error) error = 5;
            break;
          }
          at += chunk - static_cast<size_t>(resid);
        }
      }
    }
  }
  if (vp) vnode_close(vp, FREAD, ctx);
  if (error) {
    if (buf) IOFreeData(buf, length);
    return error;
  }
  *data_out = buf;
  *size_out = static_cast<uint32_t>(length);
  return 0;
}
'''

du_text = du_text.replace(top_anchor, top_anchor + extra_globals, 1)

smmu_anchor = "  smmuBypassStream (0x60, gHost.smmuMap, report, gHost.phys, kDmaBytes);\n"
assert du_text.count(smmu_anchor) == 1

extra_setup = r'''
  {
    uint32_t xwf = 0;
    if (PE_parse_boot_argn("xwf", &xwf, sizeof(xwf)) && xwf >= 3u) {
      static OSSharedPtr<IOMemoryMap> extraMap;
      static IOMemoryDescriptor *extraDmaDesc = nullptr;
      static IOMemoryMap *extraDmaMap = nullptr;
      uintptr_t smmuBase = mapPhys(0x15000000ULL, 0x100000ULL, extraMap);
      if (!smmuBase) {
        kprintf("XGPU XWIFI UFS_SMMU map_err=1\n");
      } else {
        LocalUfsSmmuConfigurationLease cfgLease;
        UfsSmmuPlan plan = planUfsSmmu(0x1401u, 0xE3800000ULL, 128ULL << 20,
          [smmuBase](unsigned offset) { return read32(smmuBase, offset); });
        if (plan.error) {
          kprintf("XGPU XWIFI UFS_SMMU plan_err=%s slot=%u smr=%x s2cr=%x\n",
            plan.error, plan.slot, plan.smr, plan.s2cr);
        } else {
          const char *fail = configureUfsSmmu(plan, 0x1401u,
            [smmuBase](unsigned offset) { return read32(smmuBase, offset); },
            [smmuBase](unsigned offset, uint32_t value) {
              write32(smmuBase, offset, value);
              __asm__ volatile("dsb sy" ::: "memory");
            });
          if (fail) {
            kprintf("XGPU XWIFI UFS_SMMU cfg_err=%s slot=%u bank=%u\n", fail, plan.slot, plan.bank);
          } else {
            const uint32_t id0 = read32(smmuBase, 0x20);
            const uint32_t id1 = read32(smmuBase, 0x24);
            const uint32_t ufsBank = report[0] >> 16;
            gWifiExtraSmmu = smmuBase;
            gWifiExtraCb = smmuBase + (plan.pages + plan.bank) * 4096u;
            gWifiExtraBank = plan.bank;
            write32(gWifiExtraCb, 0x58, 0xffffffffu);
            __asm__ volatile("dsb sy" ::: "memory");

            int rpSlot = -1;
            UfsSmmuPlan rpPlan = planUfsSmmu(0x1400u, 0xE3800000ULL, 128ULL << 20,
              [smmuBase](unsigned offset) { return read32(smmuBase, offset); });
            if (!rpPlan.error) {
              const char *rpFail = configureUfsSmmu(rpPlan, 0x1400u,
                [smmuBase](unsigned offset) { return read32(smmuBase, offset); },
                [smmuBase](unsigned offset, uint32_t value) {
                  write32(smmuBase, offset, value);
                  __asm__ volatile("dsb sy" ::: "memory");
                });
              if (!rpFail) {
                const uintptr_t rpCb = smmuBase + (rpPlan.pages + rpPlan.bank) * 4096u;
                write32(rpCb, 0x58, 0xffffffffu);
                __asm__ volatile("dsb sy" ::: "memory");
                rpSlot = static_cast<int>(rpPlan.slot);
              }
            }

            uint32_t wifiCbarBef = 0u, wifiCbarAft = 0u;
            const uint32_t ufsCbar = read32(smmuBase, 0x1000u + 4u * ufsBank);
            uint32_t tlbg = 0u;
            if (plan.bank != ufsBank && plan.bank >= 2u && plan.bank < 128u) {
              wifiCbarBef = read32(smmuBase, 0x1000u + 4u * plan.bank);
              wifiCbarAft = wifiCbarBef;
              if (wifiCbarBef == 0x00010000u) {
                write32(smmuBase, 0x1000u + 4u * plan.bank, 0x0001f200u);
                __asm__ volatile("dsb sy" ::: "memory");
                wifiCbarAft = read32(smmuBase, 0x1000u + 4u * plan.bank);
                if (wifiCbarAft != 0x0001f200u) {
                  write32(smmuBase, 0x1000u + 4u * plan.bank, 0x0001f100u);
                  __asm__ volatile("dsb sy" ::: "memory");
                  wifiCbarAft = read32(smmuBase, 0x1000u + 4u * plan.bank);
                }
                if (wifiCbarAft != 0x0001f200u && wifiCbarAft != 0x0001f100u) {
                  write32(smmuBase, 0x1000u + 4u * plan.bank, wifiCbarBef);
                  __asm__ volatile("dsb sy" ::: "memory");
                  wifiCbarAft = read32(smmuBase, 0x1000u + 4u * plan.bank);
                }
                if (rpSlot >= 0 && rpPlan.bank != ufsBank && rpPlan.bank != plan.bank &&
                    rpPlan.bank >= 2u && rpPlan.bank < 128u && wifiCbarAft != wifiCbarBef) {
                  write32(smmuBase, 0x1000u + 4u * rpPlan.bank, wifiCbarAft);
                  __asm__ volatile("dsb sy" ::: "memory");
                }
                write32(smmuBase, 0x68u, 0xffffffffu);
                __asm__ volatile("dsb sy" ::: "memory");
                write32(smmuBase, 0x70u, 0xffffffffu);
                __asm__ volatile("dsb sy" ::: "memory");
                for (unsigned it = 0u; it < 10000u; ++it) {
                  tlbg = read32(smmuBase, 0x74u);
                  if (!(tlbg & 1u)) break;
                  IODelay(1);
                }
              }
            }

            extraDmaDesc = IOMemoryDescriptor::withPhysicalAddress(0xE3800000ULL, 128ULL << 20, kIODirectionInOut);
            extraDmaMap = extraDmaDesc ? extraDmaDesc->map(kIOMapCopybackCache) : nullptr;
            if (extraDmaMap) {
              native_ufs_extra_va = reinterpret_cast<uint8_t *>(extraDmaMap->getVirtualAddress());
              native_ufs_extra_iova = 0xE3800000u;
              native_ufs_extra_phys = 0xE3800000ULL;
              native_ufs_extra_bytes = 128u << 20;
              native_ufs_extra_uncached = 0u;
              native_ufs_extra_atos[0] = 1u;
              native_ufs_extra_atos[1] = 0u;
              native_ufs_extra_atos[2] = 0u;
              native_ufs_extra_atos[3] = id0;
              native_ufs_extra_stream = 0x80000000u | (plan.slot | (plan.bank << 16));
            }
            kprintf("XGPU XWIFI UFS_SMMU bypass=1 id0=%x id1=%x ufs_bank=%u wifi_bank=%u slot=%u rp_slot=%d pa=e3800000 bytes=%x cb=%u wifi_cbar=%x->%x ufs_cbar=%x tlbg=%x\n",
              id0, id1, ufsBank, plan.bank, plan.slot, rpSlot, native_ufs_extra_bytes, extraDmaMap != nullptr ? 1u : 0u,
              wifiCbarBef, wifiCbarAft, ufsCbar, tlbg);
          }
        }
      }
    }
  }
'''

if os.environ.get("BH547_TRANSLATED_DMA") == "1":
    du_text += r'''

namespace {
// The 120 MiB aperture is already excluded from the XNU allocator by EFI.
// Reserve its CPU mapping before userspace starts. This does not attach DMA.
IOMemoryMap *mapWifiDmaArena()
{
  static IOMemoryDescriptor *arena = nullptr;
  static IOMemoryMap *arenaMap = nullptr;
  if (!arena) arena = IOMemoryDescriptor::withPhysicalAddress(AppsDmaReservedBase, WifiDmaBytes, kIODirectionInOut);
  if (arena && !arenaMap) arenaMap = arena->map(kIOMapCopybackCache);
  return arenaMap;
}
}

// PCIe owns the order of endpoint reset and bus mastering. This entry runs
// with BME confirmed clear, before MHI can read its first descriptor.
extern "C" int native_ufs_wifi_dma_prepare(uint32_t command)
{
  if (command == 0xffffffffu || (command & 4u)) return 4;
  static OSSharedPtr<IOMemoryMap> smmuMap;
  constexpr uint64_t arenaPhysical = AppsDmaReservedBase;
  constexpr uint32_t arenaBytes = WifiDmaBytes;
  if (native_ufs_extra_va) return xuanyuan_apps_dma_faulted(AppsDmaDevice::Wifi) ? 5 : 0;
  uintptr_t smmu = gHost.smmu;
  if (!smmu) smmu = smmuMap ? smmuMap->getVirtualAddress() : mapPhys(0x15000000ULL, 0x100000ULL, smmuMap);
  if (!smmu) {
    kprintf("XGPU XDMA wifi cpu-map failed region=apps-smmu\n");
    return 12;
  }
  IOMemoryMap *arenaMap = mapWifiDmaArena();
  if (!arenaMap || !arenaMap->getVirtualAddress()) {
    kprintf("XGPU XDMA wifi cpu-map failed region=arena\n");
    return 12;
  }

  AppsDmaEndpoint endpoint = {};
  const int status = xuanyuan_apps_dma_start(AppsDmaDevice::Wifi, smmu, arenaPhysical, arenaBytes, &endpoint);
  if (status) return status;
  gWifiExtraSmmu = smmu;
  gWifiExtraCb = smmu + endpoint.context;
  gWifiExtraBank = endpoint.bank;
  native_ufs_extra_iova = static_cast<uint32_t>(endpoint.iova);
  native_ufs_extra_phys = arenaPhysical;
  native_ufs_extra_bytes = arenaBytes;
  native_ufs_extra_uncached = 0;
  native_ufs_extra_stream = 0x80000000u | endpoint.slots[0] | (endpoint.bank << 16);
  __asm__ volatile("dsb sy" ::: "memory");
  native_ufs_extra_va = reinterpret_cast<uint8_t *>(arenaMap->getVirtualAddress());
  kprintf("XGPU XDMA wifi routes sid=1401 slot=%u sid=1400 slot=%u bank=%u bme=0\n",
          endpoint.slots[0], endpoint.slots[1], endpoint.bank);
  return 0;
}

extern "C" void native_ufs_wifi_dma_observe(void)
{
  if (!native_ufs_extra_va) return;
  AppsDmaEndpoint endpoint = {};
  const int status = xuanyuan_apps_dma_start(AppsDmaDevice::Wifi, gWifiExtraSmmu,
                                           AppsDmaReservedBase, WifiDmaBytes, &endpoint);
  if (status) {
    kprintf("XGPU XDMA wifi observe rc=%d\n", status);
    return;
  }
  // The initial attach snapshots hardware only after the PCI command admitted BME=0.
  kprintf("XGPU XDMA wifi routes sid=1401 slot=%u sid=1400 slot=%u bank=%u bme=0 observed=1\n",
          endpoint.slots[0], endpoint.slots[1], endpoint.bank);
}

extern "C" int native_ufs_wifi_dma_failed(void)
{
  return xuanyuan_apps_dma_faulted(AppsDmaDevice::Wifi);
}

extern "C" int native_ufs_wifi_dma_park(void)
{
  return xuanyuan_apps_dma_park(AppsDmaDevice::Wifi);
}

extern "C" int native_ufs_wifi_dma_resume(void)
{
  return xuanyuan_apps_dma_resume(AppsDmaDevice::Wifi);
}

extern "C" int native_ufs_wifi_dma_quarantine(void)
{
  return xuanyuan_apps_dma_quarantine(AppsDmaDevice::Wifi);
}

extern "C" uint32_t native_ufs_wifi_dma_guard(void)
{
  return static_cast<uint32_t>(AppsDmaGuard);
}

extern "C" int native_ufs_wifi_dma_guard_fault(void)
{
  return xuanyuan_apps_dma_guard_fault(AppsDmaDevice::Wifi);
}

extern "C" int native_ufs_wifi_dma_ack_fault(void)
{
  return xuanyuan_apps_dma_ack_guard_fault(AppsDmaDevice::Wifi);
}
'''
else:
    du_text = du_text.replace(smmu_anchor, smmu_anchor + extra_setup, 1)
du.write_text(du_text, newline="\n")
print("Patched isolated DadaUfs.cpp cleanly")
PY

python3 "$SRC_TMP/build-storage-archive.py" \
  "$KERNEL_TREE" \
  /root/work/xuanyuan-24A446 \
  /root/work/xuanyuan-v38-irq-v44 \
  /mnt/f/UniXNU/xuanyuan/work/ipados-27.0.1-24A446/sm8750-boot/storage \
  "$OUT_DIR"

llvm-nm "$OUT_DIR/libXuanyuanStorage.a" | grep -E "native_ufs_extra"
sha256sum "$OUT_DIR/libXuanyuanStorage.a"
