#include "../core/RadioJobs.h"
#include "BleStorage.h"
#include <BLEDevice.h>

namespace {
// The ADC uses only the low 64 KiB of reserved bank 2. Keep report
// storage beyond the 96 KiB estimator queue. The worker never runs GAP scans during IQ.
static_assert(sizeof(BleStorage)<=0x7000);
// Long IQ windows borrow this space only while the BLE host is parked.
BleStorage *reportsBuffer;
struct ScanStorage {
  ScanStorage() { reportsBuffer=new (reinterpret_cast<void *>(0x40859000)) BleStorage; }
  ~ScanStorage() { reportsBuffer->~BleStorage(); reportsBuffer=nullptr; }
};
PeerList peers;
size_t used;
uint32_t lost, finished;
bool valid;
unsigned trendCount;
uint32_t trendStart, omitted;

void observeTrend(TrendReports &trends, const esp_ble_gap_ext_adv_report_t &r) {
  uint32_t now = millis();
  unsigned bin = (now-trendStart)/1000;
  if (bin >= 8 || r.rssi == 127 || r.addr_type == 0xff) { ++omitted; return; }
  unsigned i = 0;
  while (i < trendCount && memcmp(trends[i].addr,r.addr,6)) ++i;
  if (i == trends.size()) { ++omitted; return; }
  auto &t = trends[i];
  if (i == trendCount) {
    ++trendCount;
    memcpy(t.addr,r.addr,6);
    memset(t.peak,0x80,sizeof(t.peak));
    t.reports = t.sumSquares = 0;
    t.first = now;
  } else {
    uint32_t gap = now - t.last;
    t.sumSquares += gap * gap;
  }
  t.last = now;
  ++t.reports;
  if (r.rssi > t.peak[bin]) t.peak[bin] = r.rssi;
}

const char *emitTrends(int id) {
  for (unsigned i=0; i<trendCount && cancelled != id; ++i) {
    const auto &t = std::get<TrendReports>(*reportsBuffer)[i];
    char tag[13], bins[64]={}, fields[320], mean[16]="null", jitter[16]="null";
    if (t.reports > 1) {
      double avg = (double)(t.last - t.first)/(t.reports-1);
      double variance = (double)t.sumSquares/(t.reports-1) - avg*avg;
      snprintf(mean,sizeof(mean),"%.2f",avg);
      snprintf(jitter,sizeof(jitter),"%.2f",sqrt(variance > 0 ? variance : 0));
    }
    if (!deviceTag(t.addr,tag)) return "tag_failed";
    size_t n = 0;
    for (int j=0; j<8; ++j) {
      if (j) bins[n++]=',';
      if (t.peak[j] == -128) n += snprintf(bins+n,sizeof(bins)-n,"null");
      else n += snprintf(bins+n,sizeof(bins)-n,"%d",t.peak[j]);
    }
    snprintf(fields,sizeof(fields),
      "\"seq\":%u,\"tag\":\"%s\",\"reports\":%u,\"t_ms\":%lu,\"bin_ms\":1000,\"peaks_dbm\":[%s],\"gap_ms\":%s,\"jitter_ms\":%s",
      i,tag,t.reports,(unsigned long)trendStart,bins,mean,jitter);
    emit(id,"sample",fields);
  }
  return nullptr;
}
std::atomic<int> demoAck{-1};
enum Phase { Idle, Configuring, Ready, Starting, Running, Stopped, Failed };
std::atomic<Phase> phase{Idle};

void collect(ExtendedReports &records, const esp_ble_gap_ext_adv_report_t &r) {
  uint32_t now = millis();
  if (r.adv_data_len > sizeof(records[0].data) || r.adv_data_len > sizeof(r.adv_data)) { ++lost; return; }
  for (size_t i = 0; i < used; ++i) {
    auto &p = records[i];
    if (p.sid != r.sid || p.type != r.addr_type || p.event != r.event_type ||
        p.primary != r.primary_phy || p.secondary != r.secondly_phy ||
        p.status != r.data_status || p.len != r.adv_data_len ||
        memcmp(p.addr, r.addr, 6) || memcmp(p.data, r.adv_data, p.len)) continue;
    ++p.count;
    p.last = now;
    if (p.peak < r.rssi) p.peak = r.rssi;
    return;
  }
  if (used == records.size()) { ++lost; return; }
  auto &p = records[used++];
  memcpy(p.addr, r.addr, 6);
  p.type = r.addr_type;
  p.sid = r.sid;
  p.primary = r.primary_phy;
  p.secondary = r.secondly_phy;
  p.event = r.event_type;
  p.status = r.data_status;
  p.len = r.adv_data_len;
  memcpy(p.data, r.adv_data, p.len);
  p.count = 1;
  p.first = p.last = now;
  p.peak = r.rssi;
}

bool waitWhile(Phase state, uint32_t ms) {
  uint32_t begin = millis();
  while (phase == state && millis() - begin < ms) delay(5);
  return phase != state;
}
}

// Use a single HCI command family for legacy and extended observations.
void extendedEvent(esp_gap_ble_cb_event_t e, esp_ble_gap_cb_param_t *p) {
  if (e == ESP_GAP_BLE_EXT_ADV_SET_PARAMS_COMPLETE_EVT) demoAck = p->ext_adv_set_params.status;
  if (e == ESP_GAP_BLE_EXT_ADV_DATA_SET_COMPLETE_EVT) demoAck = p->ext_adv_data_set.status;
  if (e == ESP_GAP_BLE_EXT_ADV_START_COMPLETE_EVT) demoAck = p->ext_adv_start.status;
  if (e == ESP_GAP_BLE_EXT_ADV_STOP_COMPLETE_EVT) demoAck = p->ext_adv_stop.status;
  if (e == ESP_GAP_BLE_SET_EXT_SCAN_PARAMS_COMPLETE_EVT && phase == Configuring)
    phase = p->set_ext_scan_params.status == ESP_BT_STATUS_SUCCESS ? Ready : Failed;
  else if (e == ESP_GAP_BLE_EXT_SCAN_START_COMPLETE_EVT && phase == Starting) {
    trendStart = millis();
    phase = p->ext_scan_start.status == ESP_BT_STATUS_SUCCESS ? Running : Failed;
  }
  else if (e == ESP_GAP_BLE_EXT_ADV_REPORT_EVT && phase == Running)
  {
    const auto &r = p->ext_adv_report.params;
    if (auto *trends = std::get_if<TrendReports>(reportsBuffer)) observeTrend(*trends, r);
    else if (auto *records = std::get_if<ExtendedReports>(reportsBuffer)) collect(*records, r);
    else if (auto *legacy = std::get_if<LegacyReports>(reportsBuffer))
      recordLegacy(*legacy, r.addr, r.event_type, r.adv_data, r.adv_data_len, r.rssi);
  }
  else if (e == ESP_GAP_BLE_SCAN_TIMEOUT_EVT && phase == Running)
    phase = Stopped;
  else if (e == ESP_GAP_BLE_EXT_SCAN_STOP_COMPLETE_EVT && phase == Running)
    phase = p->ext_scan_stop.status == ESP_BT_STATUS_SUCCESS ? Stopped : Failed;
}

bool installGapHandler() { return esp_ble_gap_register_callback(extendedEvent)==ESP_OK; }

static bool ack(esp_err_t rc) {
  if (rc != ESP_OK) return false;
  uint32_t start = millis();
  while (demoAck == -1 && millis()-start < 800) delay(5);
  return demoAck.exchange(-1) == ESP_BT_STATUS_SUCCESS;
}

bool setDemoAdvertising(bool enable) {
  uint8_t instance = 0;
  demoAck = -1;
  if (!enable) return ack(esp_ble_gap_ext_adv_stop(1,&instance));
  esp_ble_gap_ext_adv_params_t params{};
  params.type = ESP_BLE_GAP_SET_EXT_ADV_PROP_LEGACY_IND;
  params.interval_min = 160;
  params.interval_max = 192;
  params.channel_map = ADV_CHNL_ALL;
  params.own_addr_type = BLE_ADDR_TYPE_PUBLIC;
  params.tx_power = EXT_ADV_TX_PWR_NO_PREFERENCE;
  params.primary_phy = ESP_BLE_GAP_PRI_PHY_1M;
  params.secondary_phy = ESP_BLE_GAP_PHY_1M;
  const uint8_t data[] = {2,1,6,3,3,0x1a,0x18,16,9,'R','a','d','i','o','P','r','o','b','e',' ','D','e','m','o'};
  esp_ble_gap_ext_adv_t adv{};
  return ack(esp_ble_gap_ext_adv_set_params(0,&params)) &&
         ack(esp_ble_gap_config_ext_adv_data_raw(0,sizeof(data),data)) &&
         ack(esp_ble_gap_ext_adv_start(1,&adv));
}

const char *extendedScan(const Job &job, uint32_t &dropped) {
  ScanStorage scope;
  auto &storage=*reportsBuffer;
  int id = job.id;
  const bool trend = job.operation == BleTrend;
  const bool extended = job.operation == BleExt;
  if (trend) {
    storage.emplace<TrendReports>();
    trendCount = omitted = 0;
  } else if (extended) {
    storage.emplace<ExtendedReports>();
    valid = false;
    peers.size = used = lost = 0;
  } else {
    storage.emplace<LegacyReports>();
  }
  const uint32_t duration = trend ? 800 : extended ? 500 : job.operation == BleSurvey ? 200 : job.operation == BleDetails ? 400 : 300;
  phase = Configuring;
  esp_ble_ext_scan_params_t params{};
  params.own_addr_type = BLE_ADDR_TYPE_PUBLIC;
  params.filter_policy = BLE_SCAN_FILTER_ALLOW_ALL;
  params.scan_duplicate = BLE_SCAN_DUPLICATE_DISABLE;
  params.cfg_mask = ESP_BLE_GAP_EXT_SCAN_CFG_UNCODE_MASK;
  if (extended) params.cfg_mask |= ESP_BLE_GAP_EXT_SCAN_CFG_CODE_MASK;
  params.uncoded_cfg = {(trend || job.operation == BleSurvey) ? BLE_SCAN_TYPE_PASSIVE : BLE_SCAN_TYPE_ACTIVE,40,40};
  params.coded_cfg = params.uncoded_cfg;
  if (esp_ble_gap_set_ext_scan_params(&params) != ESP_OK || !waitWhile(Configuring, 1200) || phase != Ready) {
    phase = Idle;
    return "ext_config";
  }
  phase = Starting;
  if (esp_ble_gap_start_ext_scan(duration, 0) != ESP_OK || !waitWhile(Starting, 1200) || phase != Running) {
    esp_ble_gap_stop_ext_scan();
    phase = Idle;
    return "ext_start";
  }
  uint32_t start = millis();
  while (phase == Running && cancelled != id && millis() - start < duration*10+500) delay(10);
  if (phase == Running) {
    esp_ble_gap_stop_ext_scan();
    waitWhile(Running, 1000);
  }
  bool ok = phase == Stopped;
  phase = Idle;
  if (!ok) return "ext_stop";
  if (trend) { dropped = omitted; return emitTrends(id); }
  if (!extended)
    return legacyResults(job, dropped, std::get<LegacyReports>(storage)) ? nullptr : "legacy_report";
  const auto &records = std::get<ExtendedReports>(storage);
  dropped = lost;
  for (size_t i = 0; i < used && cancelled != id; ++i) {
    auto &p = records[i];
    char tag[13], data[503], fields[800];
    if (!deviceTag(p.addr, tag)) return "tag_failed";
    hexBytes(data, p.data, p.len);
    int n = snprintf(fields, sizeof(fields),
      "\"seq\":%u,\"tag\":\"%s\",\"event\":%u,\"legacy\":%s,\"connectable\":%s,"
      "\"primary_phy\":%u,\"secondary_phy\":%u,\"sid\":%u,\"data_status\":%u,"
      "\"reports\":%lu,\"first_ms\":%lu,\"last_ms\":%lu,\"peak_dbm\":%d,\"data_hex\":\"%s\"",
      (unsigned)i, tag, p.event, p.event & 16 ? "true" : "false",
      p.event & 1 ? "true" : "false", p.primary, p.secondary, p.sid, p.status,
      (unsigned long)p.count, (unsigned long)p.first, (unsigned long)p.last, p.peak, data);
    if (n < 0 || n >= sizeof(fields)) return "ext_length";
    peers.remember(p);
    emit(id, "sample", fields);
  }
  finished = millis();
  valid = cancelled != id;
  return nullptr;
}

// Never choose a peer by RSSI or by a guessed brand.
bool resolvePeer(const char *tag, uint8_t *addr, uint8_t &type) {
  if (!valid || millis() - finished > 60000) return false;
  bool found = false;
  for (size_t i = 0; i < peers.size; ++i) {
    const auto &p = peers.entries[i];
    char candidate[13];
    if (!deviceTag(p.addr, candidate) || strcmp(tag, candidate)) continue;
    if (found && (memcmp(addr, p.addr, 6) || type != p.type)) return false;
    memcpy(addr, p.addr, 6);
    type = p.type;
    found = true;
  }
  return found;
}
