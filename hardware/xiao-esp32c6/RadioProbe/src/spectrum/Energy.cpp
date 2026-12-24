#include "../core/RadioJobs.h"
#include <esp_ieee802154.h>

// A single outstanding ED request. Never touch USB or allocate in the ISR.
static QueueHandle_t readings;
extern "C" void IRAM_ATTR esp_ieee802154_energy_detect_done(int8_t power) {
  BaseType_t wake = pdFALSE;
  xQueueSendFromISR(readings, &power, &wake);
  if (wake) portYIELD_FROM_ISR();
}

static const char *readPower(int8_t &power) {
  if (esp_ieee802154_energy_detect(128) != ESP_OK) return "energy_start";
  if (xQueueReceive(readings, &power, pdMS_TO_TICKS(150)) != pdTRUE) return "energy_timeout";
  return nullptr;
}

struct Peak { int channel = 11, power = -129; };

static const char *sweep(int id, int seq, Peak *peak = nullptr) {
  const uint32_t start = millis();
  char values[96];
  size_t used = 0;
  for (int channel = 11; channel <= 26; ++channel) {
    if (cancelled == id) return nullptr;
    int8_t power;
    if (esp_ieee802154_set_channel(channel) != ESP_OK ||
        esp_ieee802154_get_channel() != channel) return "energy_channel";
    if (auto error = readPower(power)) return error;
    if (peak && power > peak->power) *peak = {channel, power};
    used += snprintf(values + used, sizeof(values) - used, "%s%d", channel == 11 ? "" : ",", power);
  }
  if (peak) return nullptr;
  char fields[220];
  snprintf(fields, sizeof(fields),
    "\"seq\":%d,\"t_ms\":%lu,\"span_ms\":%lu,\"first_channel\":11,\"dwell_us\":2048,\"power_dbm\":[%s]",
    seq, (unsigned long)start, (unsigned long)(millis() - start), values);
  emit(id, "sample", fields);
  return nullptr;
}

static const char *watchPeak(int id) {
  Peak peak;
  for (int i=0; i<8 && cancelled != id; ++i) {
    if (auto error = sweep(id, i, &peak)) return error;
    delay(5);
  }
  if (cancelled == id) return nullptr;
  if (esp_ieee802154_set_channel(peak.channel) != ESP_OK ||
      esp_ieee802154_get_channel() != peak.channel) return "energy_channel";
  for (int i=0; i<32; ++i) {
    uint32_t start = millis();
    int lo=127, hi=-128, hits=0;
    for (int j=0; j<32; ++j) {
      if (cancelled == id) return nullptr;
      int8_t power;
      if (auto error = readPower(power)) return error;
      if (power < lo) lo = power;
      if (power > hi) hi = power;
      if (power >= -75) ++hits;
    }
    char fields[260];
    snprintf(fields, sizeof(fields),
      "\"seq\":%d,\"t_ms\":%lu,\"span_ms\":%lu,\"channel\":%d,\"center_mhz\":%d,"
      "\"search_dbm\":%d,\"min_dbm\":%d,\"peak_dbm\":%d,\"hits\":%d,\"samples\":32,\"threshold_dbm\":-75,\"dwell_us\":2048",
      i,(unsigned long)start,(unsigned long)(millis()-start),peak.channel,
      2350 + 5*peak.channel,peak.power,lo,hi,hits);
    emit(id,"sample",fields);
    delay(5);
  }
  return nullptr;
}

const char *energySurvey(int id, bool watch) {
  if (!readings) readings = xQueueCreate(1, sizeof(int8_t));
  if (!readings || esp_ieee802154_enable() != ESP_OK) return "energy_enable";
  xQueueReset(readings);
  const char *error = nullptr;
  if (watch) error = watchPeak(id);
  else for (int seq = 0; seq < 32 && cancelled != id; ++seq) {
    error = sweep(id, seq);
    if (error) break;
    delay(50);
  }
  esp_ieee802154_sleep();
  if (esp_ieee802154_disable() != ESP_OK) return "energy_disable";
  return error;
}
