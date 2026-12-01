// SPDX-License-Identifier: BSD-2-Clause-Patent
#pragma once

#include <stdint.h>

enum class AppsDmaDevice { Ufs, Wifi };

// Both device-visible test apertures stay inside the existing UEFI reservation
// even if the hardware unexpectedly forwards an untranslated transaction.
constexpr uint64_t AppsDmaReservedBase = 0xe3800000;
constexpr uint64_t AppsDmaReservedEnd = 0xeb800000;
constexpr uint64_t WifiDmaIova = 0xe3c00000;
constexpr uint32_t WifiDmaBytes = 120u << 20;
constexpr uint64_t UfsDmaTables = 0xeb500000;
constexpr uint64_t WifiDmaTables = 0xeb504000;
constexpr uint64_t UfsDmaIova = 0xeb7c0000;
constexpr uint32_t UfsDmaBytes = 253952;
constexpr uint64_t AppsDmaGuard = AppsDmaReservedEnd - 4096;
static_assert(WifiDmaIova + WifiDmaBytes <= UfsDmaTables);
static_assert(AppsDmaReservedBase + WifiDmaBytes <= UfsDmaTables);
static_assert(UfsDmaTables + 3 * 4096 <= WifiDmaTables);
static_assert(WifiDmaTables + (WifiDmaBytes / (2u << 20) + 2) * 4096 <= UfsDmaIova);
static_assert(UfsDmaIova + UfsDmaBytes <= AppsDmaGuard);

// UFS uses a static buffer in the loaded kernel image. DarwinBoot allocates
// the image and its sidecars at the head of the window before any exclusions.
constexpr bool ufsDmaInLoadedWindow(uint64_t physical, uint32_t bytes,
                                   uint64_t base, uint64_t memoryBytes, uint64_t loadedEnd)
{
    if (!bytes || ((physical | bytes) & 4095u) || memoryBytes > UINT64_MAX - base ||
        base >= loadedEnd || loadedEnd - base > memoryBytes || physical < base ||
        physical >= loadedEnd || bytes > loadedEnd - physical)
        return false;
    return physical >= AppsDmaReservedEnd || physical + bytes <= AppsDmaReservedBase;
}

struct AppsDmaEndpoint {
    uint64_t iova;
    uint32_t bank, context, slots[2];
};

// Called after the driver has stopped the master's request submission and
// verified it is idle. SMMU internals do not stop UFS or PCIe themselves.
int xuanyuan_apps_dma_start(AppsDmaDevice, uintptr_t smmu, uint64_t physical, uint32_t bytes,
                           AppsDmaEndpoint *);
int xuanyuan_apps_dma_park(AppsDmaDevice);
int xuanyuan_apps_dma_resume(AppsDmaDevice);
// Fault the routes after a failed reset and keep the context and buffers
// owned for any transactions already in flight.
int xuanyuan_apps_dma_quarantine(AppsDmaDevice);
bool xuanyuan_apps_dma_faulted(AppsDmaDevice);
bool xuanyuan_apps_dma_guard_fault(AppsDmaDevice);
int xuanyuan_apps_dma_ack_guard_fault(AppsDmaDevice);
