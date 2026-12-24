#include "../core/RadioJobs.h"
#include <esp_ieee802154.h>

namespace {
struct Window {
  unsigned types[5], quality;
  int peak;
};
Window counts;
int listening;
portMUX_TYPE mux = portMUX_INITIALIZER_UNLOCKED;
}

// Only inspect the frame type bits. Return the driver's buffer immediately.
extern "C" void IRAM_ATTR esp_ieee802154_receive_done(uint8_t *frame, esp_ieee802154_frame_info_t *info) {
  if (!frame) return;
  if (info && frame[0] >= 4 && frame[0] <= 127) {
    unsigned type = frame[1] & 7;
    portENTER_CRITICAL_ISR(&mux);
    if (listening && info->channel == listening) {
      ++counts.types[type < 4 ? type : 4];
      counts.quality += info->lqi;
      if (info->rssi > counts.peak) counts.peak = info->rssi;
    }
    portEXIT_CRITICAL_ISR(&mux);
  }
  esp_ieee802154_receive_handle_done(frame);
}

static const char *listenChannels(int id) {
  if (esp_ieee802154_set_promiscuous(true) != ESP_OK ||
      !esp_ieee802154_get_promiscuous() ||
      esp_ieee802154_set_rx_when_idle(true) != ESP_OK) return "wpan_config";
  for (int ch=11; ch<=26 && cancelled != id; ++ch) {
    if (esp_ieee802154_set_channel(ch) != ESP_OK || esp_ieee802154_get_channel() != ch ||
        esp_ieee802154_receive() != ESP_OK) return "wpan_receive";
    uint32_t start = millis();
    portENTER_CRITICAL(&mux);
    counts = {};
    counts.peak = -128;
    listening = ch;
    portEXIT_CRITICAL(&mux);
    delay(250);
    portENTER_CRITICAL(&mux);
    listening = 0;
    Window w = counts;
    portEXIT_CRITICAL(&mux);
    uint32_t span = millis()-start;
    if (esp_ieee802154_sleep() != ESP_OK) return "wpan_sleep";
    unsigned *n = w.types;
    unsigned total = n[0]+n[1]+n[2]+n[3]+n[4];
    char fields[280], peak[12]="null", quality[16]="null";
    if (total) {
      snprintf(peak,sizeof(peak),"%d",w.peak);
      snprintf(quality,sizeof(quality),"%.1f",(double)w.quality/total);
    }
    snprintf(fields,sizeof(fields),
      "\"seq\":%d,\"channel\":%d,\"t_ms\":%lu,\"span_ms\":%lu,\"frames\":%u,"
      "\"beacon\":%u,\"data\":%u,\"ack\":%u,\"command\":%u,\"other\":%u,\"peak_dbm\":%s,\"mean_lqi\":%s",
      ch-11,ch,(unsigned long)start,(unsigned long)span,total,n[0],n[1],n[2],n[3],n[4],peak,quality);
    emit(id,"sample",fields);
  }
  return nullptr;
}

const char *wpanSurvey(int id) {
  if (esp_ieee802154_enable() != ESP_OK) return "wpan_enable";
  const char *error = listenChannels(id);
  esp_ieee802154_set_rx_when_idle(false);
  esp_ieee802154_sleep();
  esp_ieee802154_set_promiscuous(false);
  if (esp_ieee802154_disable() != ESP_OK) return "wpan_disable";
  return error;
}
