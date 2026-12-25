// ESP-IDF trial image only. No Arduino startup or automatic validation.
// Prove a one-shot return before integrating a receiver or switching SRAM.
#include <esp_ota_ops.h>
#include <esp_system.h>
#include <esp_log.h>
#include <hal/wdt_hal.h>
#include <cstring>
#include "../Boot.h"
#if !CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE
#error Receiver requires bootloader rollback
#endif

#ifdef RP_TAKEOVER
extern bool request_frame();
#endif
namespace {
RTC_NOINIT_ATTR raw10::Ticket ticket;
struct Trial {
  const esp_partition_t *self;
  bool softwareReset(){return esp_reset_reason()==ESP_RST_SW;}
  bool pendingVerify(){
    esp_ota_img_states_t state;
    return esp_ota_get_state_partition(self,&state)==ESP_OK &&
           state==ESP_OTA_IMG_PENDING_VERIFY;
  }
  bool primaryVerified(){
    auto primary=esp_partition_find_first(ESP_PARTITION_TYPE_APP,
                                         ESP_PARTITION_SUBTYPE_APP_OTA_0,"app0");
    esp_ota_img_states_t state;
    return primary && primary->address==0x10000 && primary->size==0x200000 &&
           esp_ota_get_state_partition(primary,&state)==ESP_OK &&
           state==ESP_OTA_IMG_VALID && esp_ota_check_rollback_is_possible();
  }
  // Keep the trial watchdog alive across all exits, including rollback errors.
  bool watchdogArmed(){
    wdt_hal_context_t watchdog=RWDT_HAL_CONTEXT_DEFAULT();
    return wdt_hal_is_enabled(&watchdog);
  }
  // No SRAM access until radio isolation is qualified.
  bool isolated(){return false;}
  bool save(){return false;}
  bool capture(){return false;}
  void restore(){}
  void returnToPrimary(bool){
    ESP_LOGI("trial","Requesting rollback");
    esp_err_t err=esp_ota_mark_app_invalid_rollback_and_reboot();
    ESP_LOGE("trial","Rollback returned %d",int(err));
    // A pending image stays unconfirmed. Never reselect the trial slot.
    if(pendingVerify() && primaryVerified()) esp_restart();
  }
};
}

extern "C" void app_main(){
  auto self=esp_ota_get_running_partition();
  if(!self || self->subtype!=ESP_PARTITION_SUBTYPE_APP_OTA_1 ||
     self->address!=0x210000 || self->size!=0x100000 ||
     std::strcmp(self->label,"capture")!=0) return;
  // Leave the bootloader timer running. Never extend a trial by feeding it.
  Trial trial{self};
  if(!trial.pendingVerify() || !trial.primaryVerified()) return;
  if(!trial.watchdogArmed()){
    ticket.magic=0;
    ticket.inverse=0;
    trial.returnToPrimary(false);
    return;
  }
#ifdef RP_TAKEOVER
  ticket.magic=ticket.inverse=0;
  request_frame();
  trial.returnToPrimary(false);
#else
  raw10::once(ticket,trial);
#endif
}
