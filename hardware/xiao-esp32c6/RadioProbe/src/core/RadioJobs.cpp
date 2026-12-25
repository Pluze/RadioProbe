#include "RadioJobs.h"
#include <WiFi.h>
#include <esp_bt_main.h>
#include <esp_bt.h>
#include <esp32-hal-bt.h>
#include "../ble/Demo.h"
#include <mbedtls/sha256.h>


static std::atomic<bool> advertising{false};
bool sensorBusy(){ return advertising.load() || demoConnected(); }

static bool sensor(bool enable) {
  if (enable == advertising) return true;
  if (enable && !prepareDemo()) return false;
  if (!setDemoAdvertising(enable)) return false;
  advertising = enable;
  return true;
}

// Use a per-boot salt so reports can be merged without publishing addresses.
bool deviceTag(const uint8_t *address, char *tag) {
  static uint8_t key[22];
  static bool initialized = false;
  if (!initialized) {
    esp_fill_random(key, 16);
    initialized = true;
  }
  memcpy(key + 16, address, 6);
  uint8_t digest[32];
  if (mbedtls_sha256(key, sizeof(key), digest, 0)) return false;

  for (int i = 0; i < 6; ++i) snprintf(tag + i*2, 3, "%02x", (unsigned)digest[i]);
  return true;
}

// Retain the initialized C6 controller. Only release the Bluedroid host
// between radio families. Never destroy controller scan state on a handoff.
static bool startBLE() {
  if (!btStart()) return false;
  if (esp_bluedroid_get_status()==ESP_BLUEDROID_STATUS_UNINITIALIZED &&
      esp_bluedroid_init()!=ESP_OK) return false;
  if (esp_bluedroid_get_status()!=ESP_BLUEDROID_STATUS_ENABLED &&
      esp_bluedroid_enable()!=ESP_OK) return false;
  return installGapHandler();
}

static bool parkBLE() {
  if (esp_bluedroid_get_status()==ESP_BLUEDROID_STATUS_ENABLED &&
      esp_bluedroid_disable()!=ESP_OK) return false;
  if (esp_bluedroid_get_status()==ESP_BLUEDROID_STATUS_INITIALIZED &&
      esp_bluedroid_deinit()!=ESP_OK) return false;
  releaseDemo();
  return esp_bt_controller_get_status()!=ESP_BT_CONTROLLER_STATUS_ENABLED ||
         esp_bt_controller_disable()==ESP_OK;
}

void worker(void *) {
  bool bleReady = false;
  int16_t hundredths = 2000;
  for (;;) {
    Job job;
    if (!xQueueReceive(jobs, &job, pdMS_TO_TICKS(500))) {
      if (advertising) {
        hundredths = hundredths >= 2200 ? 2000 : hundredths + 10;
        updateDemo(hundredths);
      }
      continue;
    }
    bool failed = false;
    uint32_t dropped = 0;
    const char *error = nullptr;
    const bool bleJob = job.operation==BleSurvey || job.operation==BleDetails ||
        job.operation==BleRaw || job.operation==BleExt || job.operation==BleTrend ||
        job.operation==Gatt || job.operation==SensorStart || job.operation==SensorStop ||
        job.operation==SensorBurst;
    // Preserve live peripherals. An idle controller can be reinitialized
    // without releasing Bluetooth memory permanently.
    if (!bleJob && bleReady && !advertising && !demoConnected()) {
      if (!parkBLE()) error="ble_release";
      bleReady=false;
    }
    if (bleJob && !bleReady && !(bleReady=startBLE())) error="ble_start";
    if (error) failed=true;
    else if (!bleJob && (advertising || demoConnected())) {
      error="sensor_active";
      failed=true;
    } else if (job.operation == IQ || job.operation == StreamIQ) {
      error = advertising ? "sensor_active" : (job.operation == IQ ? iqBurst(job) : iqStream(job));
      failed = error != nullptr;
    } else if (job.operation == Energy || job.operation == Watch || job.operation == Wpan) {
      if (advertising) error = "sensor_active";
      else if (!WiFi.mode(WIFI_OFF)) error = "wifi_release";
      else if (job.operation == Wpan) error = wpanSurvey(job.id);
      else error = energySurvey(job.id, job.operation == Watch);
      failed = error != nullptr;
    } else if (job.operation == Csi || job.operation == Activity) {
      error = advertising ? "sensor_active" :
        (job.operation == Csi ? csiSurvey(job.id) : activitySurvey(job.id));
      failed = error != nullptr;
    } else if (job.operation == FixedCsi) {
      error = advertising ? "sensor_active" : fixedCsi(job);
      failed = error != nullptr;
    } else if (job.operation == WifiCheck || job.operation == WifiPath) {
      error = advertising ? "sensor_active" : checkLink(job);
      failed = error != nullptr;
    } else if (job.operation == WifiSurvey || job.operation == WifiList) {
      const bool named = job.operation == WifiList;
      // After controller handoff a first scan can fail before STA settles.
      // Never retry an empty successful survey or reuse stale scan rows.
      int count = -1;
      for (unsigned attempt=0; attempt<2 && cancelled!=job.id; ++attempt) {
        if (WiFi.mode(WIFI_STA)) {
          delay(60);
          if (cancelled==job.id) break;
          count=WiFi.scanNetworks(false, false, true, 120);
        }
        if (count>=0 || attempt || cancelled==job.id) break;
        WiFi.scanDelete();
        if (!WiFi.mode(WIFI_OFF)) { error="wifi_release"; break; }
        delay(120);
      }
      if (count<0 && !error && cancelled!=job.id) error="scan_failed";
      failed = error!=nullptr;
      for (int i = 0; i < count && cancelled != job.id; ++i) {
        char fields[220];
        snprintf(fields, sizeof(fields), "\"seq\":%d,\"channel\":%d,\"rssi_dbm\":%d,\"t_ms\":%lu",
                 i, WiFi.channel(i), WiFi.RSSI(i), (unsigned long)millis());
        if (named) {
          // Keep SSIDs out of passive recordings. Escape arbitrary bytes on the wire.
          String ssid = WiFi.SSID(i);
          char hex[65];
          if (ssid.length() > 32) {
            error = "invalid_ssid";
            failed = true;
            break;
          }
          hexBytes(hex, reinterpret_cast<const uint8_t *>(ssid.c_str()), ssid.length());
          size_t used = strlen(fields);
          snprintf(fields + used, sizeof(fields) - used,
                   ",\"ssid_hex\":\"%s\",\"auth_mode\":%d,\"open\":%s",
                   hex, (int)WiFi.encryptionType(i),
                   WiFi.encryptionType(i) == WIFI_AUTH_OPEN ? "true" : "false");
        }
        emit(job.id, "sample", fields);
      }
      WiFi.scanDelete();
      // Deleting scan rows leaves the station running. Finish the handoff
      // before reporting completion, including on cancellation or failure.
      if (!WiFi.mode(WIFI_OFF)) {
        error = "wifi_release";
        failed = true;
      }
    } else {
      if (job.operation == SensorBurst) {
        if (advertising) error = "sensor_active";
        else if (cancelled != job.id) {
          if (!sensor(true)) error = "demo_control";
          else {
            uint32_t start = millis();
            for (int i=0; i<20 && cancelled!=job.id; ++i) {
              hundredths = 2000 + i*10;
              updateDemo(hundredths);
              while (millis()-start < (i+1)*500u && cancelled!=job.id) delay(20);
            }
            if (!sensor(false)) error = "demo_stop";
          }
        }
      } else if (job.operation == SensorStart || job.operation == SensorStop) {
        if (!sensor(job.operation == SensorStart)) error = "demo_control";
      } else if (advertising && (job.operation == BleExt || job.operation == BleTrend || job.operation == Gatt)) {
        error = "sensor_active";
      } else {
        error = job.operation == Gatt ? gattRead(job) : extendedScan(job, dropped);
      }
      failed = error != nullptr;
    }
    xSemaphoreTake(output, portMAX_DELAY);
    const char *status = failed ? "error" : cancelled == job.id ? "cancelled" : "complete";
    char fields[96];
    if ((job.operation == BleRaw || job.operation == BleTrend || job.operation == BleExt) && !failed)
      snprintf(fields, sizeof(fields), "\"status\":\"%s\",\"dropped\":%lu", status, (unsigned long)dropped);
    else if (failed && error)
      snprintf(fields, sizeof(fields), "\"status\":\"%s\",\"code\":\"%s\"", status,
               error);
    else
      snprintf(fields, sizeof(fields), "\"status\":\"%s\"", status);
    ringJob = 0;
    active = 0;
    writeFrame(job.id, "done", fields);
    xSemaphoreGive(output);
  }
}
