// ESP32-C6 IQ estimator (register descriptions in esp-sdr-zephyr, C6 front end).
// A separate low-rate path. Measure every integration interval, including overruns.
#include "../core/RadioJobs.h"
#include <WiFi.h>
#include <esp_wifi.h>
#include <esp_timer.h>
#include <esp_rom_crc.h>
#include <soc/soc.h>

namespace {
constexpr uintptr_t modeReg=0x600a0470, counter=0x600a0474;
constexpr unsigned capacity=8192, batch=24, period=250;
struct Reading { uint32_t us; int32_t i,q; };
static_assert(sizeof(Reading)==12);
Reading *const queueData=reinterpret_cast<Reading *>(0x40840000);
portMUX_TYPE gate=portMUX_INITIALIZER_UNLOCKED;
struct State {
  int64_t start;
  uint32_t setup, goal, produced, consumed;
  bool live, overflow;
};
State run;

void integrate() {
  REG_WRITE(counter,run.setup);
  REG_WRITE(counter,run.setup|1u);
  REG_WRITE(counter,run.setup|3u);
}

// Task-dispatched timer. No heap allocation, serial I/O, blocking or radio changes.
void tick(void *) {
  portENTER_CRITICAL(&gate);
  if (run.live) {
    if (run.produced-run.consumed>=capacity) {
      run.live=false;
      run.overflow=true;
    } else {
      auto &r=queueData[run.produced%capacity];
      r.us=uint32_t(esp_timer_get_time()-run.start);
      r.i=int32_t(REG_READ(0x600a0488))>>6;
      r.q=int32_t(REG_READ(0x600a048c))>>6;
      if (++run.produced==run.goal) run.live=false;
      else integrate();
    }
  }
  portEXIT_CRITICAL(&gate);
}

const char *stream(const Job &job) {
  if (esp_wifi_set_promiscuous(true)!=ESP_OK ||
      esp_wifi_set_channel((job.mhz-2407)/5,WIFI_SECOND_CHAN_NONE)!=ESP_OK)
    return "stream_channel";
  delay(12);
  esp_timer_handle_t timer=nullptr;
  esp_timer_create_args_t cfg{};
  cfg.callback=tick;
  cfg.name="rp_iq";
  if (esp_timer_create(&cfg,&timer)!=ESP_OK) return "stream_timer";
  uint32_t oldMode=REG_READ(modeReg), oldCounter=REG_READ(counter);
  REG_WRITE(modeReg,(oldMode & ~(3u<<26)) | BIT(26));
  run={};
  run.goal=job.duration*4;
  run.setup=(oldCounter & ~0x19ffffu) | (2u<<19) | (32767u<<2);
  run.live=true;
  run.start=esp_timer_get_time();
  integrate();
  const char *error=nullptr;
  if (esp_timer_start_periodic(timer,period)!=ESP_OK) error="stream_timer";
  unsigned seq=0;
  while (!error && cancelled!=job.id && run.consumed<run.goal) {
    if (esp_timer_get_time()-run.start > job.duration*1000LL+2000000) {
      error="stream_timeout";
      break;
    }
    const unsigned off=run.consumed;
    const unsigned n=min(batch,unsigned(run.goal-off));
    Reading part[batch];
    portENTER_CRITICAL(&gate);
    bool ready=run.produced-off>=n;
    if (run.overflow) error="stream_overflow";
    if (ready) {
      for (unsigned j=0;j<n;++j) part[j]=queueData[(off+j)%capacity];
      run.consumed+=n;
    }
    portEXIT_CRITICAL(&gate);
    if (!ready) { delay(1); continue; }
    const auto *payload=reinterpret_cast<const uint8_t *>(part);
    char hex[batch*sizeof(Reading)*2+1],fields[760];
    hexBytes(hex,payload,n*sizeof(Reading));
    snprintf(fields,sizeof(fields),
      "\"seq\":%u,\"offset\":%u,\"mhz\":%u,\"period_us\":250,\"crc\":%lu,\"samples\":\"%s\"",
      seq++,off,job.mhz,(unsigned long)esp_rom_crc32_le(0,payload,n*sizeof(Reading)),hex);
    emit(job.id,"sample",fields);
  }
  esp_timer_stop(timer);
  portENTER_CRITICAL(&gate);
  run.live=false;
  REG_WRITE(counter,oldCounter);
  REG_WRITE(modeReg,oldMode);
  portEXIT_CRITICAL(&gate);
  esp_timer_delete(timer);
  return error;
}
}

const char *iqStream(const Job &job) {
  if (!WiFi.mode(WIFI_STA)) return "stream_wifi";
  const char *error=stream(job);
  esp_wifi_set_promiscuous(false);
  if (!WiFi.mode(WIFI_OFF)) return "wifi_release";
  return error;
}
