#include "CsiBins.h"
#include "../core/RadioJobs.h"
#include <WiFi.h>
#include <esp_wifi.h>

namespace {
struct Window {
  uint32_t frames, rejected, at;
  int rssi;
  uint32_t power[32];
};

struct Format {
  unsigned bytes, phy, hits;
};

struct State {
  uint8_t source[6];
  int channel;
  bool learning;
  Format formats[16], selected;
  Window window;
};

State state;
portMUX_TYPE guard = portMUX_INITIALIZER_UNLOCKED;

void sample(void *, wifi_csi_info_t *info) {
  if (!info || !info->buf || info->len < 68 || info->len > 2048 || info->len % 2) return;
  unsigned phy = info->rx_ctrl.cur_bb_format;
  portENTER_CRITICAL(&guard);
  if (!state.channel || state.channel != info->rx_ctrl.channel ||
      memcmp(state.source, info->mac, sizeof(state.source))) {
    portEXIT_CRITICAL(&guard);
    return;
  }
  if (state.learning) {
    for (auto &f : state.formats) {
      if (!f.hits || (f.bytes == info->len && f.phy == phy)) {
        f.bytes = info->len;
        f.phy = phy;
        ++f.hits;
        break;
      }
    }
    portEXIT_CRITICAL(&guard);
    return;
  }
  auto &w = state.window;
  if (info->len != state.selected.bytes || phy != state.selected.phy) {
    ++w.rejected;
    portEXIT_CRITICAL(&guard);
    return;
  }
  if (w.frames >= 512) {
    ++w.rejected;
    portEXIT_CRITICAL(&guard);
    return;
  }
  portEXIT_CRITICAL(&guard);

  uint32_t power[32];
  if (!binPower(info->buf, info->len, power)) return;
  portENTER_CRITICAL(&guard);
  if (state.channel && !state.learning) {
    for (int k=0; k<32; ++k) w.power[k] += power[k];
    w.rssi += info->rx_ctrl.rssi;
    if (!w.frames) w.at = millis();
    ++w.frames;
  }
  portEXIT_CRITICAL(&guard);
}

const char *listen(const Job &job) {
  int n = WiFi.scanNetworks(false, false, true, 150);
  if (cancelled == job.id) return nullptr;
  if (n < 0) return "scan_failed";
  int best = -1;
  for (int i=0; i<n; ++i) {
    if (WiFi.SSID(i) == job.target.ssid && (best < 0 || WiFi.RSSI(i) > WiFi.RSSI(best))) best = i;
  }
  if (best < 0) return "ap_missing";
  int channel = WiFi.channel(best);
  uint8_t source[6];
  memcpy(source, WiFi.BSSID(best), sizeof(source));
  WiFi.scanDelete();
  wifi_csi_config_t config{};
  config.enable = config.acquire_csi_legacy = config.acquire_csi_ht20 = config.acquire_csi_su = 1;
  if (esp_wifi_set_channel(channel, WIFI_SECOND_CHAN_NONE) != ESP_OK ||
      esp_wifi_set_csi_config(&config) != ESP_OK ||
      esp_wifi_set_csi_rx_cb(sample, nullptr) != ESP_OK ||
      esp_wifi_set_csi(true) != ESP_OK || esp_wifi_set_promiscuous(true) != ESP_OK) return "csi_config";
  portENTER_CRITICAL(&guard);
  state = {};
  state.channel = channel;
  state.learning = true;
  memcpy(state.source, source, sizeof(source));
  portEXIT_CRITICAL(&guard);
  for (int i=0; i<100 && cancelled != job.id; ++i) delay(20);
  if (cancelled == job.id) return nullptr;
  portENTER_CRITICAL(&guard);
  for (const auto &f : state.formats) if (f.hits > state.selected.hits) state.selected = f;
  Format format = state.selected;
  state.learning = false;
  uint32_t start = millis();
  portEXIT_CRITICAL(&guard);
  if (!format.hits) return "no_csi";
  for (int seq=0; seq<360 && cancelled != job.id; ++seq) {
    while (millis()-start < 200 && cancelled != job.id) delay(5);
    if (cancelled == job.id) break;
    portENTER_CRITICAL(&guard);
    Window w = state.window;
    state.window = {};
    uint32_t end = millis();
    portEXIT_CRITICAL(&guard);
    if (end-start > 400) return "capture_stalled";
    char data[260] = "null", level[12] = "null", timestamp[16] = "null";
    if (w.frames && w.at-start <= end-start) {
      snprintf(level, sizeof(level), "%d", w.rssi/int(w.frames));
      snprintf(timestamp, sizeof(timestamp), "%lu", (unsigned long)w.at);
      data[0]='[';
      size_t used = 1;
      unsigned pairs = (format.bytes-4)/2;
      for (unsigned k=0; k<32; ++k) {
        unsigned count = ((k+1)*pairs/32 - k*pairs/32)*w.frames;
        used += snprintf(data+used,sizeof(data)-used,"%.2f%c",
                         sqrt(double(w.power[k])/count),k==31?']':',');
      }
    }
    char fields[480];
    snprintf(fields,sizeof(fields),
      "\"seq\":%d,\"channel\":%d,\"phy\":%u,\"bytes\":%u,\"t_ms\":%lu,\"span_ms\":%lu,"
      "\"frames\":%lu,\"rejected\":%lu,\"sample_ms\":%s,\"rssi_dbm\":%s,\"rms\":%s",
      seq,channel,format.phy,format.bytes,(unsigned long)start,(unsigned long)(end-start),
      (unsigned long)w.frames,(unsigned long)w.rejected,timestamp,level,data);
    emit(job.id,"sample",fields);
    start = end;
  }
  return nullptr;
}
}

const char *fixedCsi(const Job &job) {
  if (!WiFi.mode(WIFI_STA)) return "csi_wifi";
  const char *error = listen(job);
  portENTER_CRITICAL(&guard);
  state = {};
  portEXIT_CRITICAL(&guard);
  WiFi.scanDelete();
  esp_wifi_set_promiscuous(false);
  esp_wifi_set_csi(false);
  return WiFi.mode(WIFI_OFF) ? error : "wifi_release";
}
