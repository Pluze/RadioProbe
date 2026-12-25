// Slot 1 qualification only. Never upload this sketch via the IDE.
#include <esp_ota_ops.h>
#include <esp_system.h>
#ifndef CONFIG_APP_ROLLBACK_ENABLE
#error Automatic validation must be suppressed on this build
#endif
extern "C" bool verifyRollbackLater() { return true; }
extern "C" bool verifyOta() { return false; }
void setup() {
  auto self=esp_ota_get_running_partition();
  esp_ota_img_states_t state;
  if(self && self->address==0x210000 && self->subtype==ESP_PARTITION_SUBTYPE_APP_OTA_1 &&
     esp_ota_get_state_partition(self,&state)==ESP_OK && state==ESP_OTA_IMG_PENDING_VERIFY &&
     esp_ota_check_rollback_is_possible()) {
    // Deliberately reset without confirmation to exercise bootloader fallback.
    delay(600);
    esp_restart();
  }
}
void loop(){ delay(100); }
