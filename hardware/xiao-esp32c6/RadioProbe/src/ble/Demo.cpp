// A fixed GATT database can be registered after each idle stack handoff
// without accumulating Arduino server, service or descriptor allocations.
#include "Demo.h"
#include <Arduino.h>
#include <BLEDevice.h>
#include <esp_gatts_api.h>
#include <atomic>

namespace {
constexpr uint16_t app=0x526;
uint16_t primary=ESP_GATT_UUID_PRI_SERVICE, service=0x181a;
uint16_t declaration=ESP_GATT_UUID_CHAR_DECLARE, temperature=0x2a6e;
uint16_t config=ESP_GATT_UUID_CHAR_CLIENT_CONFIG;
uint8_t properties=ESP_GATT_CHAR_PROP_BIT_READ|ESP_GATT_CHAR_PROP_BIT_NOTIFY;
uint8_t initial[2]={0xd0,7}, disabled[2]={};
const esp_gatts_attr_db_t database[] = {
  {{ESP_GATT_AUTO_RSP},{2,(uint8_t*)&primary,ESP_GATT_PERM_READ,2,2,(uint8_t*)&service}},
  {{ESP_GATT_AUTO_RSP},{2,(uint8_t*)&declaration,ESP_GATT_PERM_READ,1,1,&properties}},
  {{ESP_GATT_AUTO_RSP},{2,(uint8_t*)&temperature,ESP_GATT_PERM_READ,2,2,initial}},
  {{ESP_GATT_AUTO_RSP},{2,(uint8_t*)&config,ESP_GATT_PERM_READ|ESP_GATT_PERM_WRITE,2,2,disabled}}
};
std::atomic<int> ready{0}, demoPeer{-1};
std::atomic<bool> subscribed{false};
esp_gatt_if_t iface=ESP_GATT_IF_NONE;
uint16_t handles[4];

void event(esp_gatts_cb_event_t e,esp_gatt_if_t id,esp_ble_gatts_cb_param_t *p) {
  if (e==ESP_GATTS_REG_EVT && p->reg.app_id==app) {
    iface=id;
    if (p->reg.status!=ESP_GATT_OK ||
        esp_ble_gatts_create_attr_tab(database,id,4,0)!=ESP_OK) ready=-1;
  } else if (id!=iface) return;
  else if (e==ESP_GATTS_CREAT_ATTR_TAB_EVT) {
    auto &a=p->add_attr_tab;
    if (a.status!=ESP_GATT_OK || a.num_handle!=4) { ready=-1; return; }
    memcpy(handles,a.handles,sizeof(handles));
    if (esp_ble_gatts_start_service(handles[0])!=ESP_OK) ready=-1;
  } else if (e==ESP_GATTS_START_EVT) {
    ready=p->start.status==ESP_GATT_OK ? 1 : -1;
  } else if (e==ESP_GATTS_CONNECT_EVT) {
    subscribed=false;
    demoPeer=p->connect.conn_id;
  } else if (e==ESP_GATTS_DISCONNECT_EVT) {
    demoPeer=-1;
    subscribed=false;
  } else if (e==ESP_GATTS_WRITE_EVT && p->write.handle==handles[3] &&
             p->write.len==2 && !p->write.is_prep) {
    subscribed=p->write.value[0]==1 && !p->write.value[1];
  }
}
}

bool prepareDemo() {
  if (ready==1) return true;
  if (ready!=0) return false;
  ready=2;
  if (esp_ble_gatts_register_callback(event)!=ESP_OK) { ready=-1; return false; }
  if (esp_ble_gatts_app_register(app)!=ESP_OK) { ready=-1; return false; }
  for (int i=0;i<200 && ready==2;++i) delay(5);
  return ready==1;
}
bool demoConnected() { return demoPeer>=0; }
void releaseDemo() {
  iface=ESP_GATT_IF_NONE;
  ready=0;
  subscribed=false;
  demoPeer=-1;
}
void updateDemo(int16_t value) {
  if (ready!=1) return;
  auto data=reinterpret_cast<uint8_t*>(&value);
  esp_ble_gatts_set_attr_value(handles[2],2,data);
  const int peer=demoPeer.load();
  if (peer>=0 && subscribed)
    esp_ble_gatts_send_indicate(iface,peer,handles[2],2,data,false);
}
