#include "../core/RadioJobs.h"
#include "Dual.h"
#include <soc/soc.h>
#include <esp_cpu.h>

// The linker places .noinit before all controller BSS. Refuse dual capture
// unless the entire second ADC window lies inside this private allocation.
static __attribute__((section(".noinit"),used,aligned(16))) uint8_t scratch[0x11600];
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

#include "Frame.h"
namespace frame {
namespace {
constexpr uintptr_t banks=0x60095004, command=0x600a9004, indexReg=0x600a9008;
constexpr unsigned ring=dual::size, wrap=dual::mask;
constexpr unsigned interval=11200, margin=48;
constexpr unsigned mode=(3u<<15)|BIT(17)|ring;
#define FORCE_FRAME_INLINE inline __attribute__((always_inline))
FORCE_FRAME_INLINE void paint(volatile uint32_t *p,unsigned at) {
  for (unsigned j=at-margin;j!=at+margin;++j) p[j&wrap]=dual::mark;
}
FORCE_FRAME_INLINE bool edge(const volatile uint32_t *p,unsigned at,bool first,unsigned &actual) {
  // Two guarded transitions per visit. A missed or extra edge invalidates
  // the entire observation rather than interpolating across the switch.
  unsigned j=at-margin;
  if ((p[j&wrap]==dual::mark)!=first) return false;
  while (j!=at+margin && (p[j&wrap]==dual::mark)==first) ++j;
  actual=j&wrap;
  if (j==at+margin) return false;
  while (j!=at+margin) if ((p[(j++)&wrap]==dual::mark)==first) return false;
  return true;
}

template<bool small>
struct Integrator {
  using Lane=typename std::conditional<small,uint16_t,uint32_t>::type;
  uint32_t tail[10];
  unsigned used=0, produced=0, pending=0;
  static constexpr unsigned limit=small ? longCount : shortCount;
  FORCE_FRAME_INLINE Lane sample(const uint32_t *p) {
    const uint32_t sum=sum10(p);
    return small ? compactPair(sum) : sum;
  }
  void IRAM_ATTR __attribute__((noinline,optimize("O3"))) consume(const uint32_t *p,unsigned n,Lane *&out) {
    if (used) {
      while (used<10 && n) {tail[used++]=*p++; --n;}
      if (used==10) { *out++=sample(tail); used=0; }
    }
    while (n>=10) {
      *out++=sample(p);
      p+=10;
      n-=10;
    }
    while (n--) tail[used++]=*p++;
  }
  FORCE_FRAME_INLINE void flush() {
    Lane *dst=reinterpret_cast<Lane *>(base)+produced-pending;
    auto *src=reinterpret_cast<const Lane *>(temp);
    for (unsigned i=0;i<pending;++i) dst[i]=src[i];
    pending=0;
  }
  FORCE_FRAME_INLINE void visit(const uint32_t *p,bool defer,unsigned at,unsigned n) {
    if (!defer) flush();
    Lane *start=reinterpret_cast<Lane *>(defer ? temp : base)+(defer ? 0 : produced);
    Lane *out=start;
    unsigned need=(limit-produced)*10-used;
    if (n>need) n=need;
    const unsigned part=n<ring-at ? n : ring-at;
    consume(p+at,part,out);
    if (n>part) consume(p,n-part,out);
    if (defer) pending=out-start;
    produced+=out-start;
  }
};

// Stack and code must remain accessible while either modem bank is busy.
// No calls to flash, the scheduler or the allocator while sampling.
template<bool small>
bool IRAM_ATTR __attribute__((noinline,optimize("O3"))) run(uint32_t saved,Report &result) {
  Integrator<small> state;
  unsigned start=0, expected=0, fail=0, prev=0, worst=0, visits=0;
  unsigned irq;
  asm volatile("csrrci %0, mstatus, 8" : "=r"(irq) :: "memory");
  REG_WRITE(command,mode|BIT(18));
  REG_WRITE(command,mode);
  REG_WRITE(command,mode|BIT(31));
  unsigned epoch=esp_cpu_get_cycle_count();
  for (unsigned unit=0;unit<30;++unit) {
    uint32_t *p=reinterpret_cast<uint32_t *>((unit&1)?0x40820000:0x40840000);
    unsigned idx, age;
    do {
      idx=REG_READ(indexReg)&wrap;
      age=esp_cpu_get_cycle_count()-epoch;
    } while (((idx-start)&wrap)<interval && age<138000);
    if (age<101000 || age>=138000 || ((idx-start)&wrap)>=interval+margin-12) {
      fail=1; break;
    }
    const bool last=(unit+1)*interval>=Integrator<small>::limit*10+margin;
    if (last) REG_WRITE(command,0);
    REG_WRITE(banks,last ? saved : (saved&~0x10f00u)|((unit&1)?BIT(10):BIT(9)));
    asm volatile("fence rw,rw" ::: "memory");
    (void)REG_READ(banks);
    epoch=esp_cpu_get_cycle_count();
    unsigned a,b;
    if (!edge(p,start,true,a) || !edge(p,start+interval,false,b)) {fail=2; break;}
    if (a!=prev) {fail=3; break;}
    unsigned n=(b-a)&wrap;
    if (n<interval-2*margin || n>interval+2*margin) {fail=4; break;}
    state.visit(p,unit&1,a,n);
    ++visits;
    expected+=n;
    prev=b;
    if (last) { state.flush(); break; }
    paint(p,start+2*interval);
    paint(p,start+3*interval);
    start=(start+interval)&wrap;
    unsigned work=esp_cpu_get_cycle_count()-epoch;
    if (work>worst) worst=work;
    if (work>=111800) {fail=5; break;}
  }
  REG_WRITE(command,0);
  REG_WRITE(banks,saved);
  asm volatile("fence rw,rw" ::: "memory");
  (void)REG_READ(banks);
  if (irq&8) asm volatile("csrsi mstatus, 8" ::: "memory");
  result={visits,expected,worst,fail};
  return !fail && state.produced==Integrator<small>::limit;
}
}
bool available() { return dualMemory() && reinterpret_cast<uintptr_t>(scratch)<=temp; }
bool acquire(uint32_t saved,bool compact,Report &report) {
  uintptr_t sp;
  asm volatile("mv %0, sp":"=r"(sp));
  if (!available() || sp<0x40860800 || sp>=0x40880000) {
    report.failure=6; return false;
  }
  return compact ? run<true>(saved,report) : run<false>(saved,report);
}
}
