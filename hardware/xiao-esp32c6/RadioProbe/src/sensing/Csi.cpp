#include "../core/RadioJobs.h"
#include <WiFi.h>
#include <esp_wifi.h>

namespace {
// Bin coefficient magnitudes only. No MACs, packet headers or payload bytes.
struct Bucket {
  uint32_t frames, pairs, sums[8], counts[8];
  int32_t rssi;
};
Bucket bucket;
portMUX_TYPE mux = portMUX_INITIALIZER_UNLOCKED;
uint8_t listening;

void observe(void *, wifi_csi_info_t *info) {
  if (!info || !info->buf || info->len < 20 || info->len > 2048) return;
  Bucket sample{};
  for (unsigned i = info->first_word_invalid ? 4 : 0; i+1 < info->len; i+=2) {
    unsigned bin = i * 8 / info->len;
    int q = info->buf[i], in = info->buf[i+1];
    sample.sums[bin] += q*q + in*in;
    ++sample.counts[bin];
    ++sample.pairs;
  }
  portENTER_CRITICAL(&mux);
  if (listening && listening == info->rx_ctrl.channel) {
    ++bucket.frames;
    bucket.pairs += sample.pairs;
    bucket.rssi += info->rx_ctrl.rssi;
    for (int i=0; i<8; ++i) {
      bucket.sums[i] += sample.sums[i];
      bucket.counts[i] += sample.counts[i];
    }
  }
  portEXIT_CRITICAL(&mux);
}

const char *measure(int id) {
  wifi_csi_config_t config{};
  config.enable = config.acquire_csi_legacy = config.acquire_csi_ht20 = 1;
  config.acquire_csi_su = 1;
  if (esp_wifi_set_csi_config(&config) != ESP_OK ||
      esp_wifi_set_csi_rx_cb(observe, nullptr) != ESP_OK ||
      esp_wifi_set_csi(true) != ESP_OK) return "csi_config";
  if (esp_wifi_set_promiscuous(true) != ESP_OK) return "csi_rx";
  for (int seq=0; seq<12 && cancelled != id; ++seq) {
    int ch = 1 + 5*(seq%3);
    if (esp_wifi_set_channel(ch, WIFI_SECOND_CHAN_NONE) != ESP_OK) return "csi_channel";
    delay(10);
    uint32_t start = millis();
    portENTER_CRITICAL(&mux);
    bucket = {};
    listening = ch;
    portEXIT_CRITICAL(&mux);
    delay(250);
    portENTER_CRITICAL(&mux);
    listening = 0;
    Bucket b = bucket;
    portEXIT_CRITICAL(&mux);
    char bins[96] = {}, mean[16] = "null", fields[320];
    if (b.frames) snprintf(mean, sizeof(mean), "%.1f", (double)b.rssi/b.frames);
    size_t used = 0;
    for (int i=0; i<8; ++i) {
      if (i) bins[used++] = ',';
      if (b.counts[i]) used += snprintf(bins+used, sizeof(bins)-used, "%.2f", sqrt((double)b.sums[i]/b.counts[i]));
      else used += snprintf(bins+used, sizeof(bins)-used, "null");
    }
    snprintf(fields, sizeof(fields),
      "\"seq\":%d,\"channel\":%d,\"t_ms\":%lu,\"span_ms\":%lu,\"frames\":%lu,"
      "\"pairs\":%lu,\"mean_dbm\":%s,\"rms\":[%s]",seq,ch,(unsigned long)start,
      (unsigned long)(millis()-start),(unsigned long)b.frames,(unsigned long)b.pairs,mean,bins);
    emit(id,"sample",fields);
  }
  return nullptr;
}
}

const char *csiSurvey(int id) {
  if (!WiFi.mode(WIFI_STA)) return "csi_wifi";
  const char *error = measure(id);
  esp_wifi_set_promiscuous(false);
  esp_wifi_set_csi(false);
  if (!WiFi.mode(WIFI_OFF)) return "wifi_release";
  return error;
}
