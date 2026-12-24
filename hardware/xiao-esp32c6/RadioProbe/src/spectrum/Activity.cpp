#include "../core/RadioJobs.h"
#include <WiFi.h>
#include <esp_wifi.h>

namespace {
struct Counts {
  unsigned mgmt, ctrl, data;
  int peak;
};
portMUX_TYPE lock = portMUX_INITIALIZER_UNLOCKED;
Counts counts;
int channel;

// Read RX metadata only. Never copy the packet body or addresses.
void observe(void *buffer, wifi_promiscuous_pkt_type_t type) {
  if (!buffer || (type != WIFI_PKT_MGMT && type != WIFI_PKT_CTRL && type != WIFI_PKT_DATA)) return;
  const auto &rx = static_cast<wifi_promiscuous_pkt_t *>(buffer)->rx_ctrl;
  if (rx.rx_state) return;
  portENTER_CRITICAL(&lock);
  if (channel && rx.channel == channel) {
    if (type == WIFI_PKT_MGMT) ++counts.mgmt;
    else if (type == WIFI_PKT_CTRL) ++counts.ctrl;
    else ++counts.data;
    if (rx.rssi > counts.peak) counts.peak = rx.rssi;
  }
  portEXIT_CRITICAL(&lock);
}

const char *measure(int id) {
  wifi_promiscuous_filter_t filter{};
  filter.filter_mask = WIFI_PROMIS_FILTER_MASK_MGMT | WIFI_PROMIS_FILTER_MASK_CTRL | WIFI_PROMIS_FILTER_MASK_DATA;
  wifi_promiscuous_filter_t controls{};
  controls.filter_mask = WIFI_PROMIS_CTRL_FILTER_MASK_ALL;
  if (esp_wifi_set_promiscuous_filter(&filter) != ESP_OK ||
      esp_wifi_set_promiscuous_ctrl_filter(&controls) != ESP_OK ||
      esp_wifi_set_promiscuous_rx_cb(observe) != ESP_OK ||
      esp_wifi_set_promiscuous(true) != ESP_OK) return "activity_config";
  for (int seq=0; seq<22 && cancelled != id; ++seq) {
    int ch = 1 + seq%11;
    if (esp_wifi_set_channel(ch, WIFI_SECOND_CHAN_NONE) != ESP_OK) return "activity_channel";
    delay(10);
    uint32_t start = millis();
    portENTER_CRITICAL(&lock);
    counts = {0,0,0,-128};
    channel = ch;
    portEXIT_CRITICAL(&lock);
    delay(200);
    portENTER_CRITICAL(&lock);
    channel = 0;
    Counts result = counts;
    portEXIT_CRITICAL(&lock);
    char fields[240], peak[12] = "null";
    unsigned total = result.mgmt + result.ctrl + result.data;
    if (total) snprintf(peak,sizeof(peak),"%d",result.peak);
    snprintf(fields,sizeof(fields),
      "\"seq\":%d,\"channel\":%d,\"t_ms\":%lu,\"span_ms\":%lu,\"frames\":%u,"
      "\"mgmt\":%u,\"ctrl\":%u,\"data\":%u,\"peak_dbm\":%s",
      seq,ch,(unsigned long)start,(unsigned long)(millis()-start),
      total,result.mgmt,result.ctrl,result.data,peak);
    emit(id,"sample",fields);
  }
  return nullptr;
}
}

const char *activitySurvey(int id) {
  if (!WiFi.mode(WIFI_STA)) return "activity_wifi";
  const char *error = measure(id);
  esp_wifi_set_promiscuous(false);
  esp_wifi_set_promiscuous_rx_cb(nullptr);
  if (!WiFi.mode(WIFI_OFF)) return "wifi_release";
  return error;
}
