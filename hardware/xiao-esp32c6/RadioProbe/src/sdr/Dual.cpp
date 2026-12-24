#include "../core/RadioJobs.h"
#include "Dual.h"
#include <soc/soc.h>
#include <esp_cpu.h>

// The linker places .noinit before all controller BSS. Refuse dual capture
// unless the entire second ADC window lies inside this private allocation.
static __attribute__((section(".noinit"),used,aligned(16))) uint8_t scratch[0x12a00];
bool dualMemory() {
  const auto start=reinterpret_cast<uintptr_t>(scratch);
  return start<=0x40820000 && start+sizeof(scratch)>=0x40830000;
}

// No RTOS, DSP or USB work while the C6 owns either bank. At 16 MS/s the
// two visits take about 1.82 ms. Abort on a stalled or late write cursor.
bool IRAM_ATTR __attribute__((noinline)) rotateBanks(uint32_t saved) {
  constexpr uintptr_t owner=0x60095004, ctrl=0x600a9004, cursor=0x600a9008;
  constexpr unsigned config=(3u<<15)|BIT(17)|dual::size;
  unsigned irq, start, now;
  asm volatile("csrrci %0, mstatus, 8" : "=r"(irq) :: "memory");
  REG_WRITE(ctrl,config|BIT(18));
  REG_WRITE(ctrl,config);
  REG_WRITE(ctrl,config|BIT(31));
  const unsigned base=REG_READ(cursor);
  start=esp_cpu_get_cycle_count();
  unsigned index;
  do {
    index=REG_READ(cursor);
    now=esp_cpu_get_cycle_count();
  } while (((index-base)&dual::mask)<14500 && now-start<160000);
  const bool timely=now-start<160000;
  if (timely) {
    REG_WRITE(owner,(saved&~0x10f00u)|BIT(9));
    asm volatile("fence rw,rw" ::: "memory");
    (void)REG_READ(owner);
    const unsigned second=REG_READ(cursor);
    do {
      index=REG_READ(cursor);
      now=esp_cpu_get_cycle_count();
    } while (((index-second)&dual::mask)<14500 && now-start<315000);
  }
  REG_WRITE(ctrl,0);
  REG_WRITE(owner,saved);
  asm volatile("fence rw,rw" ::: "memory");
  (void)REG_READ(owner);
  if (irq&8) asm volatile("csrsi mstatus, 8" ::: "memory");
  return timely && now-start<315000;
}
