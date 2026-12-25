#include "IQPair.h"
#include "Dual.h"
#include "Frame.h"
bool dualMemory();
bool rotateBanks(uint32_t);
extern "C" void phy_set_freq(unsigned, int);
extern "C" unsigned rom_chip_i2c_readReg(unsigned,unsigned,unsigned);
extern "C" void rom_chip_i2c_writeReg(unsigned,unsigned,unsigned,unsigned);
extern "C" void rom_pbus_xpd_tx_off();
extern "C" void ram_stop_tx_tone(unsigned);
extern "C" void pbus_workmode();
extern "C" void ram_pbus_xpd_rx_on(unsigned);
extern "C" void set_rxclk_en(unsigned);
// C6 receive-only burst and rolling buffer. Register map and lane format documented by ESPARGOS
// (esp-sdr, docs/how-it-works.md). Use the Wi-Fi driver for channel and power.
#include "../core/RadioJobs.h"
#include <WiFi.h>
#include <esp_wifi.h>
#include <esp_rom_crc.h>
#include <heap_memory_layout.h>
#include <soc/soc.h>

#if !CONFIG_IDF_TARGET_ESP32C6
#error "Capture memory and radio registers are specific to ESP32-C6"
#endif
SOC_RESERVE_MEMORY_REGION(0x40840000, 0x40860000, iq_snapshot);

namespace {
constexpr uintptr_t bank = 0x40840000;
constexpr uintptr_t control = 0x600a9004, owner = 0x60095004;
constexpr uint32_t marker = 0xdeadbeef;
volatile uint32_t *const samples = reinterpret_cast<volatile uint32_t *>(bank);

struct Field {
  uintptr_t address;
  uint32_t mask, value, before;
};

constexpr unsigned ringSize = 16384, mask = ringSize-1;
struct Window {
  unsigned first=0, elapsed=0, probes=0, stalls=0, cursor=0;
  bool frozen=false;
  dual::Span a,b;
  frame::Report report;
};

volatile uint32_t *const other = reinterpret_cast<volatile uint32_t *>(0x40820000);
// Rolling snapshots use only bank 2.
// While the modem owns the bank, read only its index register, never the data.
bool rolling(const Job &job, uint32_t divider, Window &window) {
  constexpr uintptr_t index = 0x600a9008;
  const uint32_t config = BIT(17) | ringSize | divider;
  REG_WRITE(control,config | BIT(18));
  REG_WRITE(control,config);
  REG_WRITE(control,config | BIT(31));
  const int64_t started = esp_timer_get_time();
  do {
    delay(2);
    const unsigned p = REG_READ(index) & mask;
    delayMicroseconds(20);
    ++window.probes;
    if ((REG_READ(index) & mask)==p) ++window.stalls;
    if (cancelled==job.id) break;
    if (freezeJob==job.id && esp_timer_get_time()-started>=3000) {
      window.frozen=true;
      break;
    }
  } while (esp_timer_get_time()-started < job.duration*1000LL);
  const int64_t before = esp_timer_get_time();
  window.cursor = REG_READ(index) & mask;
  REG_WRITE(control,config);
  const int64_t stopped = esp_timer_get_time();
  window.elapsed = stopped-started;
  // Leave 512 samples for pipeline latency. Reject delayed stops that could
  // wrap into the retained window even at the fastest supported clock.
  window.first = (window.cursor - 512 - job.count) & mask;
  return window.probes>window.stalls && (stopped-before+2)*job.rate < ringSize-512-job.count;
}

// Restore the previous clock, lane, trigger and memory configuration on timeout too.
bool snapshot(const Job &job, Window &window) {
  const unsigned rate=job.rate, count=job.count;
  const bool paired=count==dual::count;
  if (job.frameIQ && !frame::available()) return false;
  if (paired && (!dualMemory() || rate!=16 || job.duration || !job.packedIQ)) return false;
  const unsigned limit=job.duration || paired || job.frameIQ ? ringSize : count;
  Field setup[] = {
    {0x600a9804, UINT32_MAX, UINT32_MAX},
    {0x600a9814, 0x7ffff, 0x7ffff},
    {0x600a980c, UINT32_MAX, UINT32_MAX},
    {0x600a9014, 0x1ffffff, 0xc2040},
    {0x600a9008, 15u<<15, 15u<<15},
    {0x600a20b4, 1, 0},
    {owner, 0xf00, 1u<<10}
  };
  if (REG_READ(control) & BIT(31)) return false;
  const uint32_t request = count | ((rate == 16 ? 3u : rate == 40 ? 1u : 0u) << 15);
  const uint32_t run = request | BIT(31);
  for (unsigned i=0; i<=limit; ++i) samples[i] = marker;
  if (paired || job.frameIQ) for (unsigned i=0;i<ringSize;++i) other[i]=marker;
  for (auto &f : setup) {
    f.before = REG_READ(f.address);
    REG_WRITE(f.address, (f.before & ~f.mask) | f.value);
  }
  __asm__ volatile("fence rw,rw" ::: "memory");
  (void)REG_READ(owner);
  bool done;
  if (job.frameIQ) {
    done=frame::acquire(setup[6].before,count==frame::longCount,window.report);
  } else if (paired) {
    done=rotateBanks(setup[6].before);
  } else if (job.duration) {
    done = rolling(job, request & (3u<<15), window);
  } else {
    const uint32_t sequence[] = {request | BIT(18), run, run | BIT(19), run};
    for (uint32_t command : sequence) REG_WRITE(control,command);
    const int64_t start = esp_timer_get_time();
    while (!(REG_READ(control) & BIT(18)) && esp_timer_get_time()-start < 10000) {}
    done = REG_READ(control) & BIT(18);
  }
  REG_WRITE(control,0);
  for (int i=int(sizeof(setup)/sizeof(Field))-1; i>=0; --i) {
    const Field &f = setup[i];
    REG_WRITE(f.address,(REG_READ(f.address) & ~f.mask) | (f.before & f.mask));
  }
  __asm__ volatile("fence rw,rw" ::: "memory");
  (void)REG_READ(owner);
  if (job.frameIQ) return done;
  if (!done || samples[limit] != marker) return false;
  if (paired)
    return dual::identify(samples,window.a) && dual::identify(other,window.b) &&
           dual::joined(window.a,window.b);
  for (unsigned i=0; i<limit; ++i) if (samples[i]==marker) return false;
  return true;
}

const char *receive(const Job &job, Window &window) {
  if (esp_wifi_set_promiscuous(true)!=ESP_OK) return "iq_rx";
  const bool wide=job.mhz<2412 || job.mhz>2462 || (job.mhz-2412)%5;
  if (esp_wifi_set_channel(wide ? 1 : (job.mhz-2407)/5,WIFI_SECOND_CHAN_NONE)!=ESP_OK)
    return "iq_channel";
  delay(12);
  if (cancelled == job.id) return nullptr;

  // ESP-SDR C6 LO plan. Calibrate on channel 1 and restore its divider
  // before returning control to Wi-Fi, even if sampling fails.
  const unsigned old=rom_chip_i2c_readReg(0x62,1,16);
  const bool divide=job.mhz<2210;
  const unsigned khz=job.mhz*(divide ? 1200u : 1000u);
  if (wide) phy_set_freq(khz/1000,khz%1000);
  ram_stop_tx_tone(1);
  pbus_workmode();
  rom_pbus_xpd_tx_off();
  ram_pbus_xpd_rx_on(1);
  set_rxclk_en(1);
  rom_chip_i2c_writeReg(0x62,1,16,(old&~8u)|(divide ? 8u : 0u));
  delay(4);
  const bool ok=snapshot(job,window);
  rom_chip_i2c_writeReg(0x62,1,16,old);
  if (wide) phy_set_freq(2412,0);
  if (ok && !job.frameIQ) {
    const unsigned first=window.a.length ? window.a.first : window.first;
    bool counter=true;
    for (unsigned i=1;i<64;++i)
      if (((samples[(first+i)&mask]-samples[first])&0xfffff)!=i) { counter=false; break; }
    if (counter) return "iq_counter";
  }
  return ok ? nullptr : "iq_incomplete";
}
}

const char *iqBurst(const Job &job) {
  if (!WiFi.mode(WIFI_STA)) return "iq_wifi";
  Window window;
  const char *error = receive(job,window);
  esp_wifi_set_promiscuous(false);
  if (!WiFi.mode(WIFI_OFF)) return "wifi_release";
  if (error && window.report.failure) {
    switch (window.report.failure) {
      case 1: return "iq_clock";
      case 2: return "iq_boundary";
      case 3: return "iq_gap";
      case 4: return "iq_span";
      case 5: return "iq_late";
      case 6: return "iq_layout";
    }
  }
  if (error) return error;
  if (job.frameIQ) {
    const unsigned width=job.count==frame::longCount ? 2 : 4;
    const unsigned step=288/width;
    for (unsigned off=0;off<job.count && cancelled!=job.id;off+=step) {
      auto *data=reinterpret_cast<const uint8_t *>(frame::base)+off*width;
      unsigned bytes=min(step,job.count-off)*width;
      char hex[577],fields[840];
      hexBytes(hex,data,bytes);
      snprintf(fields,sizeof(fields),
        "\"seq\":%u,\"offset\":%u,\"mhz\":%u,\"rate\":16,\"count\":%u,\"decimate\":10,"
        "\"visits\":%u,\"source\":%u,\"worst\":%u,\"crc\":%lu,\"iq\":\"%s\"",
        off/step,off,job.mhz,job.count,window.report.visits,window.report.source,
        window.report.worst,(unsigned long)esp_rom_crc32_le(0,data,bytes),hex);
      emit(job.id,"sample",fields);
      delay(1);
    }
    return nullptr;
  }
  char meta[136] = "";
  if (job.duration) {
    snprintf(meta,sizeof(meta),",\"ring_us\":%u,\"probes\":%u,\"stalls\":%u,\"cursor\":%u,\"frozen\":%s",
             window.elapsed,window.probes,window.stalls,window.cursor,window.frozen?"true":"false");
  }
  if (window.a.length)
    snprintf(meta,sizeof(meta),",\"handoff\":%u,\"start_index\":%u,\"next_index\":%u",
             window.a.length,window.a.first,window.b.first);
  auto readPairWord=[&](unsigned i) -> uint32_t {
    if (!window.a.length) return samples[(window.first+i)&mask];
    return i<window.a.length ? samples[(window.a.first+i)&mask] :
        other[(window.b.first+i-window.a.length)&mask];
  };
  // Preserve both signed ten-bit components. No receiver metadata in the high nibble.
  const unsigned chunkSize = job.packedIQ ? (job.duration ? 112 : 128)
                                            : (job.duration ? 96 : 112);
  constexpr unsigned chunk = 112;
  for (unsigned off=0; off<job.count && cancelled!=job.id; off+=chunkSize) {
    uint8_t bytes[chunk*3];
    const unsigned n = min(chunkSize, unsigned(job.count-off));
    const unsigned size = job.packedIQ ? n/2*5 : n*3;
    if (job.packedIQ) {
      for (unsigned j=0; j<n; j+=2) {
        unsigned pos=off+j;
        packIQPair(bytes+5*(j/2),readPairWord(pos),readPairWord(pos+1));
      }
    } else for (unsigned j=0; j<n; ++j) {
      uint32_t w = samples[(window.first+off+j)&mask];
      bytes[3*j]=w;
      bytes[3*j+1]=w>>8;
      bytes[3*j+2]=(w>>16)&15;
    }
    char encoded[chunk*6+1], fields[840];
    hexBytes(encoded,bytes,size);
    snprintf(fields,sizeof(fields),
      "\"seq\":%u,\"offset\":%u,\"mhz\":%u,\"rate\":%u,\"count\":%u,\"crc\":%lu,\"iq\":\"%s\"%s%s",
      off/chunkSize,off,job.mhz,job.rate,job.count,(unsigned long)esp_rom_crc32_le(0,bytes,size),encoded,job.packedIQ?",\"pair20\":true":"",off==0?meta:"");
    emit(job.id,"sample",fields);
    delay(1);
  }
  return nullptr;
}
