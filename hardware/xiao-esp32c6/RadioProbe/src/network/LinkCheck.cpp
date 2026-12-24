#include "../core/RadioJobs.h"
#include <WiFi.h>
#include <esp_wifi.h>

// TCP connection only. Never send application data or accept arbitrary destinations.
static int connectMs(IPAddress address) {
  WiFiClient client;
  uint32_t start = millis();
  bool ok = client.connect(address, 443, 1200);
  int elapsed = int(millis() - start);
  client.stop();
  return ok ? elapsed : -1;
}

static const char *measure(const Job &job) {
  const int id = job.id;
  if (!WiFi.mode(WIFI_STA) || esp_wifi_set_storage(WIFI_STORAGE_RAM) != ESP_OK ||
      !WiFi.setAutoReconnect(false)) return "station_setup";
  int count = WiFi.scanNetworks(false, false, true, 150);
  if (cancelled == id) return nullptr;
  if (count < 0) return "scan_failed";
  int best = -1;
  for (int i = 0; i < count; ++i) {
    if (job.target.channel && WiFi.channel(i) != job.target.channel) continue;
    if (WiFi.encryptionType(i) == WIFI_AUTH_OPEN && WiFi.SSID(i) == job.target.ssid &&
        (best < 0 || WiFi.RSSI(i) > WiFi.RSSI(best))) best = i;
  }
  if (best < 0) return "open_ap_missing";
  uint8_t bssid[6];
  memcpy(bssid, WiFi.BSSID(best), sizeof(bssid));
  int channel = WiFi.channel(best);
  WiFi.scanDelete();
  if (cancelled == id) return nullptr;
  WiFi.begin(job.target.ssid, nullptr, channel, bssid);
  uint32_t start = millis();
  while (WiFi.status() != WL_CONNECTED) {
    if (cancelled == id) return nullptr;
    if (millis() - start >= 10000) {
      wifi_ap_record_t ap{};
      if (job.operation == WifiPath && esp_wifi_sta_get_ap_info(&ap) == ESP_OK)
        return "address_timeout";
      return "join_timeout";
    }
    delay(50);
  }
  wifi_ap_record_t ap{};
  if (esp_wifi_sta_get_ap_info(&ap) != ESP_OK || ap.primary != channel ||
      ap.authmode != WIFI_AUTH_OPEN || memcmp(ap.bssid, bssid, sizeof(bssid))) return "link_lost";
  if (job.fast) return fastPath(job, bssid, channel);
  for (int seq = 0; seq < job.target.samples && cancelled != id; ++seq) {
    if (WiFi.status() != WL_CONNECTED) return "link_lost";
    uint32_t begin = millis();
    int gateway = job.operation == WifiPath ? gatewayEcho(id) : -2;
    if (cancelled == id) break;
    uint32_t t = millis();
    int rssi = WiFi.RSSI();
    int first = connectMs(IPAddress(1,1,1,1));
    if (cancelled == id) break;
    uint32_t offset = millis() - t;
    int second = connectMs(IPAddress(8,8,8,8));
    if (WiFi.status() != WL_CONNECTED) return "link_lost";
    char extra[72] = {};
    if (job.operation == WifiPath) {
      char value[16] = "null";
      if (gateway >= -1) snprintf(value, sizeof(value), "%d", gateway);
      snprintf(extra, sizeof(extra), ",\"gateway_ms\":%s,\"gateway_lead_ms\":%lu",
               value, (unsigned long)(t - begin));
    }
    char fields[256];
    snprintf(fields, sizeof(fields),
             "\"seq\":%d,\"t_ms\":%lu,\"channel\":%d,\"rssi_dbm\":%d,"
             "\"tcp1_ms\":%d,\"tcp2_ms\":%d,"
             "\"tcp2_offset_ms\":%lu,\"span_ms\":%lu%s",
             seq, (unsigned long)t, channel, rssi, first, second,
             (unsigned long)offset, (unsigned long)(millis() - t), extra);
    emit(id, "sample", fields);
    while (seq + 1 < job.target.samples && millis() - begin < 3000 && cancelled != id) delay(25);
  }
  return nullptr;
}

const char *checkLink(const Job &job) {
  bool reconnect = WiFi.getAutoReconnect();
  const char *error = measure(job);
  WiFi.scanDelete();
  WiFi.disconnect(false, false);
  bool released = WiFi.mode(WIFI_OFF);
  WiFi.setAutoReconnect(reconnect);
  return released ? error : "wifi_release";
}
