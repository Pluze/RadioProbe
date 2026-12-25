#pragma once
#ifdef RP_IQ10_DIGEST
#include <esp_ota_ops.h>
#include <cstring>
#define RP_TEXT_RAW(x) #x
#define RP_TEXT(x) RP_TEXT_RAW(x)
static_assert(sizeof(RP_TEXT(RP_IQ10_DIGEST))==65);
static_assert(RP_IQ10_CENTER>=1960 && RP_IQ10_CENTER<=2670);

// Opt in only after independently qualifying the bootloader and both slots.
static const esp_partition_t *qualifiedTrial(){
  auto primary=esp_ota_get_running_partition();
  auto trial=esp_partition_find_first(ESP_PARTITION_TYPE_APP,ESP_PARTITION_SUBTYPE_APP_OTA_1,"capture");
  esp_ota_img_states_t state;
  if(!primary || primary->subtype!=ESP_PARTITION_SUBTYPE_APP_OTA_0 ||
     primary->address!=0x10000 || primary->size!=0x200000 ||
     strcmp(primary->label,"app0") || esp_ota_get_boot_partition()!=primary ||
     esp_ota_get_state_partition(primary,&state)!=ESP_OK || state!=ESP_OTA_IMG_VALID ||
     !trial || trial->address!=0x210000 || trial->size!=0x100000 ||
     esp_ota_get_state_partition(trial,&state)!=ESP_OK || state!=ESP_OTA_IMG_ABORTED)
    return nullptr;
  uint8_t digest[32];
  if(esp_partition_get_sha256(trial,digest)!=ESP_OK)return nullptr;
  char hex[65];
  for(unsigned i=0;i<32;i++)snprintf(hex+2*i,3,"%02x",unsigned(digest[i]));
  return !strcmp(hex,RP_TEXT(RP_IQ10_DIGEST)) ? trial : nullptr;
}
#endif
