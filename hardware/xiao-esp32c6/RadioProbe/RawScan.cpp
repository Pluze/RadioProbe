#include "RadioJobs.h"
#include "Advertisements.h"
#include <BLEDevice.h>

static Observations<128> reports;

void beginLegacy() {
  reports.size = reports.dropped = 0;
}

void recordLegacy(const uint8_t *addr, uint8_t event, const uint8_t *data, uint8_t len, int rssi) {
  // Extended HCI reports carry scan responses separately. Preserve boundaries.
  if (!(event & 16)) return;
  bool rsp = event & 8;
  uint8_t kind = rsp ? 4 : (event & 4) ? 1 : (event & 1) ? 0 : (event & 2) ? 2 : 3;
  reports.add(addr, kind, data, rsp ? 0 : len, rsp ? len : 0, rssi, millis());
}

void hexBytes(char *dst, const uint8_t *src, int length) {
  const char digits[] = "0123456789abcdef";
  for (int i = 0; i < length; ++i) {
    *dst++ = digits[src[i] >> 4];
    *dst++ = digits[src[i] & 15];
  }
  *dst = 0;
}


static String uuidText(const uint8_t *data, unsigned width) {
  if (width == 16) return BLEUUID(const_cast<uint8_t *>(data), 16, false).toString();
  uint32_t value = 0;
  memcpy(&value, data, width);
  return BLEUUID(value).toString();
}

struct Details {
  int company = -1, appearance = -1, peak = -128;
  char name[63] = {};
  String service, serviceData;

  void add(const Observation &o) {
    if (o.peak > peak) peak = o.peak;
    const uint8_t *p = o.data;
    const uint8_t *end = p + o.adv + o.rsp;
    while (p < end) {
      unsigned size = *p++;
      if (!size || size > (unsigned)(end-p)) break;
      unsigned kind = *p++, n = size-1;
      if (kind == 9 || (kind == 8 && !name[0])) hexBytes(name, p, n);
      if (kind == 255 && n >= 2) company = p[0] | (p[1] << 8);
      if (kind == 25 && n >= 2) appearance = p[0] | (p[1] << 8);
      if (kind >= 2 && kind <= 7 && !service.length()) {
        unsigned width = kind < 4 ? 2 : kind < 6 ? 4 : 16;
        if (n >= width) service = uuidText(p, width);
      }
      if ((kind == 22 || kind == 32 || kind == 33) && !serviceData.length()) {
        unsigned width = kind == 22 ? 2 : kind == 32 ? 4 : 16;
        if (n >= width) serviceData = uuidText(p, width);
      }
      p += n;
    }
  }
};

bool legacyResults(const Job &job, uint32_t &dropped) {
  int id = job.id;
  if (job.operation != BleRaw) {
    bool seen[128] = {};
    unsigned seq = 0;
    for (size_t i=0; i<reports.size && cancelled != id; ++i) {
      if (seen[i]) continue;
      Details d;
      auto &o = reports.items[i];
      for (size_t j=i; j<reports.size; ++j) {
        if (memcmp(o.address, reports.items[j].address, 6)) continue;
        seen[j] = true;
        if (job.operation == BleDetails) d.add(reports.items[j]);
      }
      if (job.operation == BleDetails) {
        char fields[340], tag[13];
        if (!deviceTag(o.address, tag)) return false;
        int n = snprintf(fields,sizeof(fields),
          "\"seq\":%u,\"tag\":\"%s\",\"rssi_dbm\":%d,\"name_hex\":\"%s\","
          "\"company_id\":%d,\"appearance\":%d,\"service\":\"%s\",\"service_data_uuid\":\"%s\",\"t_ms\":%lu",
          seq,tag,d.peak,d.name,d.company,d.appearance,d.service.c_str(),d.serviceData.c_str(),millis());
        if (n <= 0 || n >= sizeof(fields)) return false;
        emit(id,"sample",fields);
      }
      ++seq;
    }
    if (job.operation == BleSurvey) {
      char fields[96];
      snprintf(fields,sizeof(fields),"\"seq\":0,\"devices\":%u,\"t_ms\":%lu",seq,millis());
      emit(id,"sample",fields);
    }
    return true;
  }
  dropped = reports.dropped;
  for (size_t i = 0; i < reports.size && cancelled != id; ++i) {
    const auto &o = reports.items[i];
    char tag[13], adv[63], rsp[63], fields[340];
    if (!deviceTag(o.address, tag)) return false;
    hexBytes(adv, o.data, o.adv);
    hexBytes(rsp, o.data + o.adv, o.rsp);
    int n = snprintf(fields, sizeof(fields),
      "\"seq\":%u,\"tag\":\"%s\",\"event\":%u,\"first_ms\":%lu,\"last_ms\":%lu,"
      "\"reports\":%lu,\"peak_dbm\":%d,\"adv_hex\":\"%s\",\"rsp_hex\":\"%s\"",
      (unsigned)i, tag, o.event, (unsigned long)o.first, (unsigned long)o.last,
      (unsigned long)o.count, o.peak, adv, rsp);
    if (n <= 0 || n >= sizeof(fields)) return false;
    emit(id, "sample", fields);
  }
  return true;
}
