#!/usr/bin/env python3
"""Initialize the xuanyuan software IPI distributor registers on the boot CPU."""

from pathlib import Path
import sys


def replace(source, old, new, count=1):
    if source.count(old) != count:
        raise ValueError(f"Expected {count} occurrences of {old!r}")
    return source.replace(old, new)


def patch_cpu(source):
    start = source.index("// Distributor side of the software IPI")
    end = source.index("static void spiIpiSend", start)
    source = source[:start] + r'''// The eight software IPIs share the distributor group and trigger words.
// Configure those words and the individual routes before any CPU can signal.
extern "C" {
volatile uint32_t armcpu_ipi_config[4];
}

static void spiIpiConfigure (uintptr_t dist)
{
  constexpr uint32_t word = (kIpiSpiBase / 32u) * 4u;
  constexpr uint32_t config = 0xc00u + (kIpiSpiBase / 16u) * 4u;
  const ml_topology_info_t *topology = ml_get_topology_info ();
  uint32_t mask = 0, edges = 0;
  for (unsigned i = 0; i < topology->num_cpus; ++i) {
    const uint32_t physical = topology->cpus[i].phys_id;
    const int core = ml_get_cpu_number (physical);
    if (core < 0 || core >= 8) { continue; }
    const uint32_t id = kIpiSpiBase + static_cast<uint32_t> (core);
    mask |= 1u << (id % 32u);
    edges |= 2u << ((id % 16u) * 2u);
    write8 (dist, 0x400u + id, 0x80u);
    write64 (dist, 0x6000u + 8u * id, physical & 0xff00ffffffULL);
  }
  write32 (dist, 0x80u + word, read32 (dist, 0x80u + word) | mask);
  write32 (dist, config, read32 (dist, config) | edges);
  write32 (dist, 0x280u + word, mask);
  __asm__ volatile ("dsb sy" ::: "memory");
  write32 (dist, 0x100u + word, mask);
  __asm__ volatile ("dsb sy" ::: "memory");
  armcpu_ipi_config[0] = mask;
  armcpu_ipi_config[1] = read32 (dist, 0x80u + word) & mask;
  armcpu_ipi_config[2] = read32 (dist, config) & edges;
  armcpu_ipi_config[3] = read32 (dist, 0x100u + word) & mask;
}

''' + source[end:]
    init = '''  for (unsigned id = 32; id < interrupts && id < 1020; id += 32) {
    write32 (dist, 0x180 + id / 8, 0xffffffff);
  }
  return true;'''
    source = replace(source, init, init.replace("  return true;", "  if (gSpiIpi) { spiIpiConfigure (dist); }\n  return true;"))
    old_call = "if (gSpiIpi) { spiIpiConfigure (gDist, logicalId, affinity); }"
    if source.count(old_call) != 3:
        raise ValueError("Expected three per-core distributor setup calls")
    return "".join(line for line in source.splitlines(keepends=True) if line.strip() != old_call)


def main():
    cpu, probe = map(Path, sys.argv[1:])
    source = patch_cpu(cpu.read_text())
    source = replace(source, "armcpu_smp_running = armcpu_smp_running + 1;",
                     "__atomic_fetch_add (&armcpu_smp_running, 1u, __ATOMIC_RELAXED);")
    diag = "static void xy_diag_show(unsigned tick)\n"
    probe_source = replace(probe.read_text(), diag, 'extern "C" volatile uint32_t armcpu_ipi_config[4];\n\n' + diag)
    marker = '        kprintf("XGPU SMP run=%u'
    probe_source = replace(probe_source, marker, r'''        kprintf("XGPU SMP IPI wanted=%x group=%x edge=%x enabled=%x\n",
            armcpu_ipi_config[0], armcpu_ipi_config[1], armcpu_ipi_config[2], armcpu_ipi_config[3]);
''' + marker)
    cpu.write_text(source, newline="\n")
    probe.write_text(probe_source, newline="\n")


if __name__ == "__main__":
    main()
