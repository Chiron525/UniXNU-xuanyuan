// SPDX-License-Identifier: BSD-2-Clause-Patent
#include <array>
#include <cassert>
#include <vector>
#include "AppsSmmuDma.h"
#include "AppsSmmuDmaPort.h"
#include "ArmSmmu4KTableMemory.h"

using namespace XuanyuanAppsSmmu;

struct Registers {
    std::vector<uint32_t> words = std::vector<uint32_t>(0x100000 / 4);
    size_t refuse = SIZE_MAX;
    unsigned writes = 0;

    static constexpr size_t context(unsigned bank) { return (128 + bank) * 4096u; }
    uint32_t &at(size_t reg) { return words.at(reg / 4); }

    Registers()
    {
        at(0x20) = 0x4c017e7f;
        at(0x24) = 0x60000053;
        at(0x28) = 0x1222;
        at(0) = 0x406;
    }

    void route(unsigned slot, uint16_t sid, uint32_t s2cr)
    {
        at(smrOffset(slot)) = LegacyValid | sid;
        at(s2crOffset(slot)) = s2cr;
    }

    static int read32(void *user, size_t reg, uint32_t *out)
    {
        *out = static_cast<Registers *>(user)->at(reg);
        return 0;
    }

    static int read64(void *user, size_t reg, uint64_t *out)
    {
        auto &m = *static_cast<Registers *>(user);
        *out = m.at(reg) | (uint64_t(m.at(reg + 4)) << 32);
        return 0;
    }

    static int write32(void *user, size_t reg, uint32_t value)
    {
        auto &m = *static_cast<Registers *>(user);
        ++m.writes;
        if (reg == m.refuse) return -1;
        if (reg >= Registers::context(0) && (reg & 0xfff) == 0x58)
            m.at(reg) &= ~value;
        else
            m.at(reg) = value;
        return 0;
    }

    static int write64(void *user, size_t reg, uint64_t value)
    {
        return write32(user, reg, static_cast<uint32_t>(value)) ||
               write32(user, reg + 4, static_cast<uint32_t>(value >> 32));
    }

    ArmSmmu4KIo io()
    {
        return {this, words.size() * 4, read32, read64, write32, write64,
                [](void *) { return 0; }};
    }
};

struct Tables {
    ArmSmmu4KRange range;
    ArmSmmu4KConfig config;
    ArmSmmu4KResult built = {};
    alignas(4096) std::array<uint64_t, 66 * 512> buffer = {};
    unsigned capacityPages;
    ArmSmmu4KContextConfig context = {};

    Tables(uint64_t iova, uint64_t pa, uint64_t tablePA, size_t bytes, unsigned pages)
        : range{iova, pa, bytes, ArmSmmu4KRead | ArmSmmu4KWrite, 1, 3},
          config{32, 36, tablePA, bytes / 4096}, capacityPages(pages)
    {
        assert(ArmSmmu4KBuild(&config, &range, 1, buffer.data(), pages, &built) == ArmSmmu4KSuccess);
        context.lower = &config;
        context.lower_tables = &built;
        context.coherent_walk = 1;
    }

    void audit(const ArmSmmu4KIo &io, unsigned bank)
    {
        const size_t pages = capacityPages;
        std::vector<unsigned char> visited(pages);
        ArmSmmu4KTableMemory memory = {1, {{buffer.data(), config.table_physical, pages}, {}}};
        ArmSmmu4KAuditRegion region = {&range, 1, pages, pages * 512, visited.data(), visited.size()};
        ArmSmmu4KAuditConfig audit = {{}, &region, nullptr};
        ArmSmmu4KAuditResult checked;
        assert(ArmSmmu4KBindTableMemory(&memory, &audit.io) == ArmSmmu4KSuccess);
        assert(ArmSmmu4KObserveAuditedContext(&io, bank, &context, &audit, &checked) == ArmSmmu4KSuccess);
        assert(checked.complete && checked.lower.leaf_pages == range.bytes / 4096);

        // The full graph check detects a leaf outside the declared aperture.
        if (range.bytes < (2u << 20)) {
            const size_t first = 1024 + ((range.iova >> 12) & 511u);
            assert((range.iova >> 21) == (AppsDmaGuard >> 21));
            const size_t guard = 1024 + ((AppsDmaGuard >> 12) & 511u);
            assert(buffer[first] & 1u);
            assert(buffer[guard] == 0);
            buffer[guard] = buffer[first];
            assert(ArmSmmu4KObserveAuditedContext(&io, bank, &context, &audit, &checked) != ArmSmmu4KSuccess);
            buffer[guard] = 0;
        } else {
            // Peach and its guard fit under the same level-one entry. The
            // guard's 2 MiB interval must have no table or block descriptor.
            assert((range.iova >> 30) == (AppsDmaGuard >> 30));
            const size_t guard = 512 + ((AppsDmaGuard >> 21) & 511u);
            const size_t first = 512 + ((range.iova >> 21) & 511u);
            assert(buffer[guard] == 0 && (buffer[first] & 1u));
            buffer[guard] = buffer[first];
            assert(ArmSmmu4KObserveAuditedContext(&io, bank, &context, &audit, &checked) != ArmSmmu4KSuccess);
            buffer[guard] = 0;
        }
    }
};

static void attach(Registers &regs, DmaDomain &domain, Tables &table, unsigned bank,
                   const uint16_t *sids, unsigned count)
{
    const auto io = regs.io();
    assert(planDma(io, bank, sids, count, domain.plan) == ArmSmmu4KSuccess);
    assert(stageFaultRoutes(io, domain.plan) == ArmSmmu4KSuccess);
    for (unsigned i = 0; i < count; ++i)
        assert(regs.at(s2crOffset(domain.plan.routes[i].stream.slot)) == StreamFault);
    domain.phase = DmaPhase::Parked;
    assert(activateDma(io, domain, table.context) == ArmSmmu4KSuccess);
    assert(domain.phase == DmaPhase::Active);
    table.audit(io, bank);
}

static void test_two_domains_and_reset_rebind()
{
    Registers regs;
    regs.route(7, 0x60, 1);
    regs.route(9, 0xb6, 5);
    regs.at(Registers::context(1)) = 1;
    regs.at(Registers::context(1) + 0x34) = 1;
    regs.at(Registers::context(5)) = 1;
    regs.at(Registers::context(5) + 0x34) = 2;
    Tables ufs(UfsDmaIova, 0x8c0004000, 0x8d0000000, UfsDmaBytes, 3);
    Tables wifi(WifiDmaIova, AppsDmaReservedBase, 0x8d1000000, WifiDmaBytes, WifiDmaBytes / (2u << 20) + 2);
    const uint16_t ufsSid[] = {0x60};
    const uint16_t wifiSids[] = {0x1401, 0x1400};
    DmaDomain ufsDomain{}, wifiDomain{};
    attach(regs, ufsDomain, ufs, 81, ufsSid, 1);
    attach(regs, wifiDomain, wifi, 82, wifiSids, 2);
    assert(ufs.context.asid == 3 && wifi.context.asid == 4);
    assert(regs.at(s2crOffset(7)) == 81 && regs.at(s2crOffset(9)) == 5);
    assert(regs.at(Registers::context(1)) == 1);

    const auto io = regs.io();
    const size_t wifiFsr = Registers::context(82) + 0x58;
    regs.at(wifiFsr) = 2; // A translation fault remains latched until acknowledged.
    assert(parkDma(io, wifiDomain, wifi.context) == ArmSmmu4KSuccess);
    assert(wifiDomain.phase == DmaPhase::Parked && regs.at(Registers::context(82)) == 0);
    assert(regs.at(wifiFsr) == 2);
    for (auto route : wifiDomain.plan.routes)
        assert(regs.at(s2crOffset(route.stream.slot)) == StreamFault);
    assert(regs.at(s2crOffset(7)) == 81 && regs.at(s2crOffset(9)) == 5);
    const unsigned writes = regs.writes;
    assert(activateDma(io, wifiDomain, wifi.context) == ArmSmmu4KFault);
    assert(regs.writes == writes && wifiDomain.phase == DmaPhase::Parked);
    assert(io.write32(io.cookie, wifiFsr, 2) == 0 && regs.at(wifiFsr) == 0);

    // Another context acquired the released ASID while PCIe was stopped.
    regs.route(10, 0x123, 6);
    regs.at(Registers::context(6)) = 1;
    regs.at(Registers::context(6) + 0x34) = 4;
    assert(activateDma(io, wifiDomain, wifi.context) == ArmSmmu4KSuccess);
    assert(wifi.context.asid == 5);
    wifi.audit(io, 82);

    // The device failed after reattaching. Keep its context and any in-flight
    // backing alive, fault both Wi-Fi routes and leave UFS and touch alone.
    regs.at(wifiFsr) = 0x402;
    auto expected = regs.words;
    for (const auto &route : wifiDomain.plan.routes)
        expected.at(s2crOffset(route.stream.slot) / 4) = StreamFault;
    assert(quarantineActiveDma(io, wifiDomain) == ArmSmmu4KSuccess);
    assert(wifiDomain.phase == DmaPhase::Quarantined && regs.words == expected);
    const unsigned stoppedWrites = regs.writes;
    assert(activateDma(io, wifiDomain, wifi.context) == ArmSmmu4KStateMismatch);
    assert(regs.writes == stoppedWrites);
}

static void test_refuse_before_writes()
{
    Registers regs;
    const auto io = regs.io();
    const uint16_t wifi[] = {0x1401, 0x1400};
    DmaPlan plan = {};
    regs.route(3, 0x1400, 1);
    regs.at(smrOffset(3)) |= 1u << 16;
    assert(planDma(io, 82, wifi, 2, plan) == ArmSmmu4KOverlap);
    regs.route(3, 0x301, 82);
    assert(planDma(io, 82, wifi, 2, plan) == ArmSmmu4KBusy);
    regs.route(3, 0x301, 7);
    regs.at(0) = 6;
    assert(planDma(io, 82, wifi, 2, plan) == ArmSmmu4KFault);
    regs.at(0) = 0x406;
    assert(planDma(io, 82, wifi, 2, plan) == ArmSmmu4KSuccess);
    regs.route(plan.routes[1].stream.slot, 0x402, 7);
    assert(stageFaultRoutes(io, plan) == ArmSmmu4KStateMismatch && regs.writes == 0);
}

static void test_failed_park_retains_context()
{
    Registers regs;
    Tables wifi(WifiDmaIova, AppsDmaReservedBase, 0x8d1000000, WifiDmaBytes, WifiDmaBytes / (2u << 20) + 2);
    const uint16_t wifiSids[] = {0x1401, 0x1400};
    DmaDomain domain{};
    attach(regs, domain, wifi, 82, wifiSids, 2);
    regs.refuse = s2crOffset(domain.plan.routes[0].stream.slot);
    const auto io = regs.io();
    assert(parkDma(io, domain, wifi.context) == ArmSmmu4KIoError);
    assert(domain.phase == DmaPhase::Quarantined && (regs.at(Registers::context(82)) & 1));
    assert(regs.at(s2crOffset(domain.plan.routes[1].stream.slot)) == StreamFault);
    assert(activateDma(io, domain, wifi.context) == ArmSmmu4KStateMismatch);
}

static void test_failed_staging_cannot_activate()
{
    Registers regs;
    const auto io = regs.io();
    Tables wifi(WifiDmaIova, AppsDmaReservedBase, WifiDmaTables, WifiDmaBytes, WifiDmaBytes / (2u << 20) + 2);
    const uint16_t wifiSids[] = {0x1401, 0x1400};
    DmaDomain domain{};
    regs.route(3, 0x1400, 7);
    regs.route(5, 0x60, 1);
    assert(planDma(io, 82, wifiSids, 2, domain.plan) == ArmSmmu4KSuccess);
    regs.refuse = s2crOffset(3);
    assert(stageFaultRoutes(io, domain.plan) == ArmSmmu4KIoError);
    assert(regs.at(s2crOffset(3)) == 7 && regs.at(s2crOffset(5)) == 1);
    assert(regs.at(s2crOffset(domain.plan.routes[0].stream.slot)) == StreamFault);
    assert(regs.at(Registers::context(82)) == 0);
    assert(activateDma(io, domain, wifi.context) == ArmSmmu4KStateMismatch);
}

static void test_ufs_loaded_window()
{
    constexpr uint64_t base = 0x8c0004000;
    constexpr uint64_t memory = 0x200000000;
    constexpr uint64_t loadedEnd = 0x8ca000000;
    assert(ufsDmaInLoadedWindow(0x8c49dd000, UfsDmaBytes, base, memory, loadedEnd));
    assert(ufsDmaInLoadedWindow(loadedEnd - UfsDmaBytes, UfsDmaBytes, base, memory, loadedEnd));
    assert(!ufsDmaInLoadedWindow(base - 4096, UfsDmaBytes, base, memory, loadedEnd));
    assert(!ufsDmaInLoadedWindow(loadedEnd - 4096, UfsDmaBytes, base, memory, loadedEnd));
    assert(!ufsDmaInLoadedWindow(loadedEnd, UfsDmaBytes, base, memory, loadedEnd));
    assert(!ufsDmaInLoadedWindow(base + 1, UfsDmaBytes, base, memory, loadedEnd));
    assert(!ufsDmaInLoadedWindow(base, UfsDmaBytes, base, memory, base));
    assert(!ufsDmaInLoadedWindow(base, UfsDmaBytes, base, memory, base + memory + 4096));
    assert(!ufsDmaInLoadedWindow(base, UfsDmaBytes, base, UINT64_MAX, loadedEnd));

    constexpr uint64_t crossing = AppsDmaReservedBase - 4096;
    assert(!ufsDmaInLoadedWindow(crossing, UfsDmaBytes, crossing, 0x10000000, AppsDmaReservedEnd));
    assert(!ufsDmaInLoadedWindow(UfsDmaTables, UfsDmaBytes, crossing, 0x10000000, AppsDmaReservedEnd));
}

int main()
{
    test_two_domains_and_reset_rebind();
    test_refuse_before_writes();
    test_failed_park_retains_context();
    test_failed_staging_cannot_activate();
    test_ufs_loaded_window();
}
