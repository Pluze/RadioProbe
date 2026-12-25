#include "src/core/RadioJobs.h"
#include "src/core/RequestLine.h"
#include <cJSON.h>
#include "src/sdr/Dual.h"
#include "src/sdr/Frame.h"
bool dualMemory();
#include <esp_app_desc.h>
#include "src/sdr/Resident.h"
bool sensorBusy();
#include <driver/usb_serial_jtag.h>

QueueHandle_t jobs;
SemaphoreHandle_t output;
std::atomic<int> active{0}, cancelled{0}, ringJob{0}, freezeJob{0};
static uint32_t boot;
std::atomic<uint32_t> pathHeartbeat{0};
#include <driver/temperature_sensor.h>
static temperature_sensor_handle_t dieSensor;

static void initDieSensor() {
  temperature_sensor_config_t config = TEMPERATURE_SENSOR_CONFIG_DEFAULT(0, 80);
  if (temperature_sensor_install(&config, &dieSensor) != ESP_OK) dieSensor = nullptr;
  if (dieSensor && temperature_sensor_enable(dieSensor) != ESP_OK) {
    temperature_sensor_uninstall(dieSensor);
    dieSensor = nullptr;
  }
}

// Caller holds output until the entire frame has entered the USB driver.
void writeFrame(int id, const char *type, const char *fields) {
  char data[900];
  int size = snprintf(data, sizeof(data), "{\"id\":%d,\"type\":\"%s\",%s}\n", id, type, fields);
  if (size <= 0 || size >= sizeof(data)) return;
  usb_serial_jtag_write_bytes(data, size, pdMS_TO_TICKS(250));
}

void emit(int id, const char *type, const char *fields) {
  xSemaphoreTake(output, portMAX_DELAY);
  if (strcmp(type, "sample") || cancelled != id) writeFrame(id, type, fields);
  xSemaphoreGive(output);
}

static void dispatch(char *line) {
  cJSON *root = cJSON_ParseWithOpts(line, nullptr, true);
  auto idNode = cJSON_GetObjectItemCaseSensitive(root, "id");
  auto cmd = cJSON_GetStringValue(cJSON_GetObjectItemCaseSensitive(root, "op"));
  int id = cJSON_IsNumber(idNode) ? idNode->valueint : 0;
  if (id <= 0 || idNode->valuedouble != id || !cmd || strstr(line, "\\u0000")) emit(0, "error", "\"code\":\"invalid_request\"");
  else if (!strcmp(cmd, "system.info")) {
    auto pulse = cJSON_GetObjectItemCaseSensitive(root,"job_id");
    if (cJSON_IsNumber(pulse) && pulse->valueint>0 && pulse->valuedouble==active.load())
      pathHeartbeat.store(millis());
    char fields[860], die[16] = "null";
    float celsius;
    if (dieSensor && temperature_sensor_get_celsius(dieSensor,&celsius) == ESP_OK && isfinite(celsius))
      snprintf(die,sizeof(die),"%.1f",celsius);
    char digest[65];
    const auto *description = esp_app_get_description();
    for (size_t i = 0; i < 32; ++i) {
      snprintf(digest + 2 * i, 3, "%02x", (unsigned)description->app_elf_sha256[i]);
    }
    snprintf(fields, sizeof(fields), "\"protocol\":1,\"path_arp_hz\":1,\"path_tcp_every\":true,\"iq_pair20\":true,\"iq_wide\":true,\"iq_dual\":%s,\"iq_frame\":%s,\"path_max_samples\":86400,\"firmware\":\"0.1\",\"elf_sha256\":\"%s\",\"boot\":%lu,\"free_heap_bytes\":%lu,\"min_heap_bytes\":%lu,\"largest_block_bytes\":%lu,\"uptime_ms\":%lu,\"die_c\":%s,\"reset_reason\":%d,\"capabilities\":[\"wifi.scan\",\"wifi.list\",\"wifi.check\",\"wifi.path\",\"ble.observe\",\"ble.scan\",\"ble.raw\",\"ble.ext\",\"wifi.csi\",\"wifi.sense\",\"gatt.read\",\"rf.energy\",\"rf.watch\",\"wifi.activity\",\"ble.trend\",\"wpan.frames\",\"sdr.iq\",\"sdr.ring\",\"sdr.stream\",\"sdr.freeze\",\"sensor.burst\",\"sensor.start\",\"sensor.stop\",\"job.cancel\"]",
      dualMemory()?"true":"false", frame::available()?"true":"false", digest, (unsigned long)boot, (unsigned long)ESP.getFreeHeap(),
      (unsigned long)ESP.getMinFreeHeap(), (unsigned long)ESP.getMaxAllocHeap(),
      (unsigned long)millis(), die, (int)esp_reset_reason());
    emit(id, "result", fields);
#ifdef RP_IQ10_DIGEST
  } else if (!strcmp(cmd,"sdr.trial")) {
    auto confirm=cJSON_GetStringValue(cJSON_GetObjectItemCaseSensitive(root,"confirm"));
    auto session=cJSON_GetObjectItemCaseSensitive(root,"boot");
    if(active.load() || sensorBusy() || !confirm || strcmp(confirm,"one-shot") ||
       !cJSON_IsNumber(session) || session->valuedouble!=boot){
      emit(id,"error","\"code\":\"trial_busy_or_stale\"");
    } else {
      const auto *trial=qualifiedTrial();
      if(!trial || esp_ota_set_boot_partition(trial)!=ESP_OK){
        emit(id,"error","\"code\":\"trial_unavailable\"");
      } else {
        emit(id,"result","\"restarting\":true,\"mhz\":" RP_TEXT(RP_IQ10_CENTER));
        delay(150);
        esp_restart();
      }
    }
#endif
  } else if (!strcmp(cmd, "sdr.freeze")) {
    auto target = cJSON_GetObjectItemCaseSensitive(root,"job_id");
    xSemaphoreTake(output, portMAX_DELAY);
    if (cJSON_IsNumber(target) && target->valueint>0 && target->valuedouble==ringJob.load()) {
      freezeJob = target->valueint;
      writeFrame(id,"result","\"requested\":true");
    } else writeFrame(id,"error","\"code\":\"unknown_job\"");
    xSemaphoreGive(output);
  } else if (!strcmp(cmd, "job.cancel")) {
    auto target = cJSON_GetObjectItemCaseSensitive(root, "job_id");
    // Serialize the decision and acknowledgement with the worker's terminal frame.
    xSemaphoreTake(output, portMAX_DELAY);
    if (cJSON_IsNumber(target) && target->valueint > 0 && target->valuedouble == active.load()) {
      cancelled = target->valueint;
      writeFrame(id, "result", "\"requested\":true");
    } else {
      writeFrame(id, "error", "\"code\":\"unknown_job\"");
    }
    xSemaphoreGive(output);
  } else {
    Operation op;
    bool known = true;
    if (!strcmp(cmd, "wifi.scan")) op = WifiSurvey;
    else if (!strcmp(cmd, "wifi.list")) op = WifiList;
    else if (!strcmp(cmd, "wifi.check")) op = WifiCheck;
    else if (!strcmp(cmd, "wifi.path")) op = WifiPath;
    else if (!strcmp(cmd, "ble.observe")) op = BleSurvey;
    else if (!strcmp(cmd, "ble.scan")) op = BleDetails;
    else if (!strcmp(cmd, "ble.raw")) op = BleRaw;
    else if (!strcmp(cmd, "ble.ext")) op = BleExt;
    else if (!strcmp(cmd, "wifi.sense")) op = FixedCsi;
    else if (!strcmp(cmd, "wifi.csi")) op = Csi;
    else if (!strcmp(cmd, "gatt.read")) op = Gatt;
    else if (!strcmp(cmd, "rf.energy")) op = Energy;
    else if (!strcmp(cmd, "rf.watch")) op = Watch;
    else if (!strcmp(cmd, "wifi.activity")) op = Activity;
    else if (!strcmp(cmd, "wpan.frames")) op = Wpan;
    else if (!strcmp(cmd, "ble.trend")) op = BleTrend;
    else if (!strcmp(cmd,"sdr.stream")) op = StreamIQ;
    else if (!strcmp(cmd, "sdr.iq") || !strcmp(cmd,"sdr.ring")) op = IQ;
    else if (!strcmp(cmd, "sensor.burst")) op = SensorBurst;
    else if (!strcmp(cmd, "sensor.start")) op = SensorStart;
    else if (!strcmp(cmd, "sensor.stop")) op = SensorStop;
    else known = false;
    if (!known) emit(id, "error", "\"code\":\"unknown_op\"");
    else if (active.load()) emit(id, "error", "\"code\":\"busy\"");
    else {
      Job job{};
      job.id = id;
      job.operation = op;
      if (op == FixedCsi) {
        auto ssid = cJSON_GetStringValue(cJSON_GetObjectItemCaseSensitive(root, "ssid_hex"));
        if (!job.target.parse(ssid, 1)) {
          emit(id, "error", "\"code\":\"invalid_target\"");
          cJSON_Delete(root);
          return;
        }
      }
      if (op == WifiCheck || op == WifiPath) {
        auto ssid = cJSON_GetStringValue(cJSON_GetObjectItemCaseSensitive(root, "ssid_hex"));
        auto samples = cJSON_GetObjectItemCaseSensitive(root, "samples");
        auto fast = cJSON_GetObjectItemCaseSensitive(root, "arp_1hz");
        job.fast = op == WifiPath && cJSON_IsTrue(fast);
        auto channel = cJSON_GetObjectItemCaseSensitive(root, "channel");
        if (channel && op == WifiPath && cJSON_IsNumber(channel) &&
            channel->valuedouble == channel->valueint && channel->valueint >= 1 && channel->valueint <= 14)
          job.target.channel = channel->valueint;
        auto cadence = cJSON_GetObjectItemCaseSensitive(root,"tcp_every");
        job.target.tcpEvery = cadence ? cadence->valueint : 1;
        if ((cadence && (!job.fast || !cJSON_IsNumber(cadence) ||
             cadence->valuedouble!=cadence->valueint || cadence->valueint<0 || cadence->valueint>60)) ||
            (fast && !job.fast) || (channel && !job.target.channel) || !cJSON_IsNumber(samples) ||
            samples->valuedouble != samples->valueint || !job.target.parse(ssid, samples->valueint, job.fast)) {
          emit(id, "error", "\"code\":\"invalid_target\"");
          cJSON_Delete(root);
          return;
        }
      }
      if (op == IQ || op == StreamIQ) {
        auto number = [root](const char *name) -> unsigned {
          auto v = cJSON_GetObjectItemCaseSensitive(root,name);
          return cJSON_IsNumber(v) && v->valueint>0 && v->valuedouble==v->valueint ? v->valueint : 0;
        };
        job.mhz=number("mhz"); job.rate=number("rate"); job.count=number("count");
        const bool ring = !strcmp(cmd,"sdr.ring");
        job.duration = (ring || op==StreamIQ) ? number("duration_ms") : 0;
        auto packing = cJSON_GetObjectItemCaseSensitive(root,"pair20");
        job.packedIQ = op==IQ && cJSON_IsTrue(packing) && !(job.count & 1);
        const bool wide = op==IQ && !ring && cJSON_IsTrue(cJSON_GetObjectItemCaseSensitive(root,"wide"));
        const bool dualShot = op==IQ && !ring && job.packedIQ && job.rate==16 && job.count==dual::count;
        auto decimate=cJSON_GetObjectItemCaseSensitive(root,"decimate");
        job.frameIQ=decimate && number("decimate")==10 && op==IQ && !ring &&
                    !packing && job.rate==16 &&
                    (job.count==frame::shortCount || job.count==frame::longCount);
        if ((decimate && !job.frameIQ) || (packing && !job.packedIQ) || (op==StreamIQ && (job.duration<100 || job.duration>8000 || job.rate || job.count)) ||
            (ring && (job.duration<100 || job.duration>8000 || job.count>8192)) ||
            (wide ? job.mhz<1960 || job.mhz>2670 : job.mhz<2412 || job.mhz>2462 || (job.mhz-2412)%5) ||
            (op==IQ && ((job.rate!=16 && job.rate!=40 && job.rate!=80) ||
            job.count<256 || (job.count>16380 && !dualShot && !job.frameIQ)))) {
          emit(id,"error","\"code\":\"invalid_iq\"");
          cJSON_Delete(root);
          return;
        }
      }
      if (op == Gatt) {
        auto tag = cJSON_GetStringValue(cJSON_GetObjectItemCaseSensitive(root, "tag"));
        auto profile = cJSON_GetStringValue(cJSON_GetObjectItemCaseSensitive(root, "profile"));
        if (!tag || strlen(tag) != 12 || strspn(tag, "0123456789abcdef") != 12 ||
            !profile || (strcmp(profile,"model") && strcmp(profile,"fixture"))) {
          emit(id, "error", "\"code\":\"invalid_target\"");
          cJSON_Delete(root);
          return;
        }
        memcpy(job.tag, tag, 13);
        job.fixture = !strcmp(profile, "fixture");
      }
      active = id; cancelled = 0;
      freezeJob = 0;
      ringJob = (op==IQ && job.duration) ? id : 0;
      emit(id, "accepted", "\"queued\":true");
      xQueueSend(jobs, &job, portMAX_DELAY);
    }
  }
  cJSON_Delete(root);
}

void setup() {
#if ARDUINO_USB_CDC_ON_BOOT
#error "Set USB CDC On Boot to Disabled. RadioProbe owns the native USB driver."
#endif
  usb_serial_jtag_driver_config_t config = {};
  config.rx_buffer_size = 1024;
  config.tx_buffer_size = 4096;
  ESP_ERROR_CHECK(usb_serial_jtag_driver_install(&config));
  boot = esp_random();
  initDieSensor();
  jobs = xQueueCreate(1, sizeof(Job));
  output = xSemaphoreCreateMutex();
  xTaskCreate(worker, "radio", 8192, nullptr, 1, nullptr);
}

void loop() {
  static RequestLine line;
  uint8_t buffer[128];
  int count = usb_serial_jtag_read_bytes(buffer, sizeof(buffer), pdMS_TO_TICKS(20));
  for (int i = 0; i < count; ++i) {
    auto result = line.push(buffer[i]);
    if (result == RequestLine::Ready) dispatch(line.data());
    if (result == RequestLine::Invalid) emit(0, "error", "\"code\":\"invalid_request\"");
  }
  delay(1);
}
