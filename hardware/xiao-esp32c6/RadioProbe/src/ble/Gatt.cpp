#include "../core/RadioJobs.h"
#include <BLEDevice.h>
#include <esp_gattc_api.h>

namespace {
constexpr uint16_t APP = 0x524;
struct Reply {
  esp_gattc_cb_event_t event;
  esp_gatt_if_t iface;
  esp_gatt_status_t status;
  uint16_t conn, first, last, length;
  uint8_t bytes[64];
};
QueueHandle_t replies;
std::atomic<int> current{ESP_GATT_IF_NONE};

void receiveGatt(esp_gattc_cb_event_t e, esp_gatt_if_t iface, esp_ble_gattc_cb_param_t *p) {
  Reply r{};
  r.event = e;
  r.iface = iface;
  if (e == ESP_GATTC_REG_EVT && p->reg.app_id == APP) {
    r.status = p->reg.status;
  } else if (iface != current || iface == ESP_GATT_IF_NONE) return;
  else if (e == ESP_GATTC_OPEN_EVT) {
    r.conn = p->open.conn_id;
    r.status = p->open.status;
  } else if (e == ESP_GATTC_SEARCH_RES_EVT) {
    r.first = p->search_res.start_handle;
    r.last = p->search_res.end_handle;
    r.conn = p->search_res.conn_id;
  } else if (e == ESP_GATTC_SEARCH_CMPL_EVT) {
    r.status = p->search_cmpl.status;
    r.conn = p->search_cmpl.conn_id;
  } else if (e == ESP_GATTC_READ_CHAR_EVT) {
    r.status = p->read.status;
    r.conn = p->read.conn_id;
    r.length = p->read.value_len;
    if (r.length && r.length <= sizeof(r.bytes) && p->read.value)
      memcpy(r.bytes, p->read.value, r.length);
    else r.status = ESP_GATT_ERROR;
  } else if (e != ESP_GATTC_CLOSE_EVT && e != ESP_GATTC_UNREG_EVT) return;
  xQueueSend(replies, &r, 0);
}

bool waitFor(esp_gattc_cb_event_t event, Reply &out, uint32_t limit) {
  uint32_t start = millis();
  uint16_t first = 0, last = 0;
  while (millis() - start < limit) {
    Reply r;
    if (xQueueReceive(replies, &r, pdMS_TO_TICKS(25)) != pdTRUE) continue;
    if (r.event == ESP_GATTC_SEARCH_RES_EVT) {
      first = r.first;
      last = r.last;
    }
    if (r.event == event) {
      out = r;
      out.first = first;
      out.last = last;
      return r.status == ESP_GATT_OK;
    }
    if (r.event == ESP_GATTC_CLOSE_EVT && event != ESP_GATTC_UNREG_EVT) break;
  }
  return false;
}

const char *readValue(const Job &job, esp_gatt_if_t iface, uint16_t conn) {
  // An explicit, read-only profile. No arbitrary handles, pairing or writes.
  BLEUUID service(job.fixture ? "5b67a930-67be-44a5-925e-e76b3331ed01" : "180a");
  BLEUUID value(job.fixture ? "5b67a930-67be-44a5-925e-e76b3331ed02" : "2a24");
  Reply r;
  if (cancelled == job.id) return nullptr;
  if (esp_ble_gattc_search_service(iface, conn, service.getNative()) != ESP_OK ||
      !waitFor(ESP_GATTC_SEARCH_CMPL_EVT, r, 3000) || r.conn != conn || !r.first) return "service_missing";
  uint16_t count = 1;
  esp_gattc_char_elem_t ch{};
  if (esp_ble_gattc_get_char_by_uuid(iface, conn, r.first, r.last, *value.getNative(), &ch, &count)
      != ESP_GATT_OK || !count || !(ch.properties & ESP_GATT_CHAR_PROP_BIT_READ)) return "not_readable";
  if (cancelled == job.id) return nullptr;
  if (esp_ble_gattc_read_char(iface, conn, ch.char_handle, ESP_GATT_AUTH_REQ_NONE) != ESP_OK ||
      !waitFor(ESP_GATTC_READ_CHAR_EVT, r, 2000) || r.conn != conn) return "read_failed";
  char data[129], fields[256];
  hexBytes(data, r.bytes, r.length);
  snprintf(fields, sizeof(fields), "\"seq\":0,\"tag\":\"%s\",\"profile\":\"%s\",\"value_hex\":\"%s\",\"t_ms\":%lu",
           job.tag, job.fixture ? "fixture" : "model", data, millis());
  emit(job.id, "sample", fields);
  return nullptr;
}
}

const char *gattRead(const Job &job) {
  uint8_t addr[6], type;
  if (!resolvePeer(job.tag, addr, type)) return "unknown_or_expired_tag";
  if (!replies) {
    replies = xQueueCreate(10, sizeof(Reply));
    if (!replies) return "no_memory";
  }
  if (esp_ble_gattc_register_callback(receiveGatt)!=ESP_OK) return "client_register";
  xQueueReset(replies);
  Reply r{};
  if (esp_ble_gattc_app_register(APP) != ESP_OK || !waitFor(ESP_GATTC_REG_EVT, r, 1000)) return "client_register";
  auto iface = r.iface;
  current = iface;
  const char *error = nullptr;
  if (cancelled != job.id) {
    if (esp_ble_gattc_aux_open(iface, addr, (esp_ble_addr_type_t)type, true) != ESP_OK ||
        !waitFor(ESP_GATTC_OPEN_EVT, r, 3500)) error = "open_failed";
    else {
      uint16_t conn = r.conn;
      error = readValue(job, iface, conn);
      if (esp_ble_gattc_close(iface, conn) != ESP_OK || !waitFor(ESP_GATTC_CLOSE_EVT, r, 1000))
        if (!error) error = "close_failed";
    }
  }
  esp_ble_gattc_app_unregister(iface);
  waitFor(ESP_GATTC_UNREG_EVT, r, 500);
  current = ESP_GATT_IF_NONE;
  return error;
}
