// SPDX-License-Identifier: BSD-2-Clause-Patent
#include <cassert>
#include <cstdint>
#include <cstring>
#include <vector>

#include "SmmuTakeover.h"

static constexpr uint16_t UfsSid = 0x60;
static constexpr uint16_t WifiSid = 0x1401;
static constexpr uint64_t DmaBase = 0xe3800000;
static constexpr uint64_t DmaSize = 0x08000000;
static constexpr unsigned LegacyValid = 0x80000000;

struct SmmuRegisters {
    using Cells = std::vector<uint32_t>;
    Cells cells = Cells(0x100000 / 4);
    unsigned writes = 0;
    unsigned corruptOffset = 0x100000;
    unsigned withdrawalOffset = 0x100000;

    SmmuRegisters() {
        cells[0x20 / 4] = 0x4c017e7f;
        cells[0x24 / 4] = 0x60000053;
        cells[0x28 / 4] = 0x1222;
    }

    uint32_t read(unsigned offset) const { return cells.at(offset / 4); }

    void write(unsigned offset, uint32_t value) {
        ++writes;
        if (offset == withdrawalOffset && (value & LegacyValid) == 0) return;
        if (offset == corruptOffset) {
            corruptOffset = 0x100000;
            value ^= 1;
        }
        cells.at(offset / 4) = value;
    }

    void route(unsigned slot, uint16_t sid, uint32_t s2cr) {
        cells.at(0x800 / 4 + slot) = LegacyValid | sid;
        cells.at(0xc00 / 4 + slot) = s2cr;
    }

    UfsSmmuPlan plan(uint16_t sid) const {
        return planUfsSmmu(sid, DmaBase, DmaSize, [this](unsigned offset) { return read(offset); });
    }

    const char *configure(const UfsSmmuPlan &plan, uint16_t sid) {
        return configureUfsSmmu(plan, sid, [this](unsigned offset) { return read(offset); },
                                [this](unsigned offset, uint32_t value) { write(offset, value); });
    }
};

static void test_shared_firmware_bank() {
    for (unsigned foreignSlot : {3u, 18u}) {
        SmmuRegisters mmio;
        mmio.route(7, UfsSid, 1);
        mmio.route(foreignSlot, 0x65, 1);
        const auto plan = mmio.plan(UfsSid);
        assert(plan.error && std::strcmp(plan.error, "UFS firmware context bank shared") == 0);
        assert(mmio.configure(plan, UfsSid) == plan.error);
        assert(mmio.writes == 0);
    }
}

static void test_exclusive_routes() {
    SmmuRegisters mmio;
    mmio.route(7, UfsSid, 1);
    mmio.route(9, 0x65, 82);
    constexpr unsigned firmwareContext = (128 + 1) * 4096;
    mmio.cells[firmwareContext / 4] = 0x3454599d;
    const auto ufs = mmio.plan(UfsSid);
    assert(!ufs.error && ufs.reuse && ufs.bank == 1);
    assert(!mmio.configure(ufs, UfsSid));
    assert(mmio.read(firmwareContext) == 0 && mmio.read(0xc00 + 4 * ufs.slot) == 1);
    const auto wifi = mmio.plan(WifiSid);
    assert(!wifi.error && !wifi.reuse && wifi.bank != 82);
    assert(!mmio.configure(wifi, WifiSid));
    assert(mmio.read(0x800 + 4 * wifi.slot) == (LegacyValid | WifiSid));
    assert(mmio.read(0xc00 + 4 * 9) == 82);
}

static void test_recheck() {
    SmmuRegisters mmio;
    const auto plan = mmio.plan(WifiSid);
    assert(!plan.error && !plan.reuse);
    mmio.route(plan.slot, 0x205, 17);
    const auto before = mmio.cells;
    const char *error = mmio.configure(plan, WifiSid);
    assert(error && std::strcmp(error, "SMMU route changed before configuration") == 0);
    assert(mmio.writes == 0 && mmio.cells == before);
}

static void test_unsupported_stream_format() {
    SmmuRegisters mmio;
    mmio.cells[0x20 / 4] |= 1u << 8;
    mmio.cells[0] = 1u << 3;
    const auto plan = mmio.plan(WifiSid);
    assert(plan.error && std::strcmp(plan.error, "unsupported legacy SMMU stream format") == 0);
    assert(mmio.configure(plan, WifiSid) == plan.error && mmio.writes == 0);
}

static void test_failure_withdrawal() {
    for (unsigned field : {0x1000u, 0xc00u, 0x800u}) {
        SmmuRegisters mmio;
        const auto plan = mmio.plan(WifiSid);
        assert(!plan.error && !plan.reuse);
        mmio.cells.at(0xc00 / 4 + plan.slot) = 0x20000;
        const auto before = mmio.cells;
        mmio.corruptOffset = field + 4 * (field == 0x1000 ? plan.bank : plan.slot);
        assert(mmio.configure(plan, WifiSid));
        assert(mmio.cells == before);
    }

    SmmuRegisters mmio;
    const auto plan = mmio.plan(WifiSid);
    assert(!plan.error);
    mmio.corruptOffset = mmio.withdrawalOffset = 0x800 + 4 * plan.slot;
    const char *error = mmio.configure(plan, WifiSid);
    assert(error && std::strcmp(error, "SMMU stream withdrawal unverified") == 0);
    assert(mmio.read(0xc00 + 4 * plan.slot) == plan.bank);
}

static void test_enabled_firmware_context_is_quiesced_on_failure() {
    SmmuRegisters mmio;
    mmio.route(7, UfsSid, 1);
    constexpr unsigned firmwareContext = (128 + 1) * 4096;
    mmio.cells[firmwareContext / 4] = 0x3454599d;
    const auto plan = mmio.plan(UfsSid);
    assert(!plan.error && plan.reuse);
    mmio.corruptOffset = 0x1000 + 4 * plan.bank;
    const char *error = mmio.configure(plan, UfsSid);
    assert(error && std::strcmp(error, "SMMU inherited context quiesced") == 0);
    assert(mmio.read(firmwareContext) == 0);
    assert(mmio.read(0x800 + 4 * plan.slot) == (LegacyValid | UfsSid));
}

int main() {
    test_shared_firmware_bank();
    test_exclusive_routes();
    test_recheck();
    test_unsupported_stream_format();
    test_failure_withdrawal();
    test_enabled_firmware_context_is_quiesced_on_failure();
}
