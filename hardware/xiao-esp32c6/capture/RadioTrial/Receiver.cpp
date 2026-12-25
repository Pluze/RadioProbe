#ifdef RP_TAKEOVER
extern "C" void ic_disable_rx();
#endif
// Trial image only. The callback must return before the watchdog expires.
#include <esp_wifi.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>
extern "C" void phy_set_freq(unsigned,int);
extern "C" unsigned rom_chip_i2c_readReg(unsigned,unsigned,unsigned);
extern "C" void rom_chip_i2c_writeReg(unsigned,unsigned,unsigned,unsigned);
extern "C" void rom_pbus_xpd_tx_off();
extern "C" void ram_stop_tx_tone(unsigned);
extern "C" void pbus_workmode();
extern "C" void ram_pbus_xpd_rx_on(unsigned);
extern "C" void set_rxclk_en(unsigned);

namespace raw10 {
bool receive(unsigned mhz,bool (*capture)()){
  if(!capture || mhz<1960 || mhz>2670) return false;
  wifi_init_config_t config=WIFI_INIT_CONFIG_DEFAULT();
  config.nvs_enable=0;
  if(esp_wifi_init(&config)!=ESP_OK) return false;
  bool started=esp_wifi_set_storage(WIFI_STORAGE_RAM)==ESP_OK &&
               esp_wifi_set_mode(WIFI_MODE_STA)==ESP_OK &&
               esp_wifi_start()==ESP_OK;
  bool rx=started && esp_wifi_set_promiscuous(true)==ESP_OK;
  bool ok=false;
  if(rx && esp_wifi_set_channel(1,WIFI_SECOND_CHAN_NONE)==ESP_OK){
    vTaskDelay(pdMS_TO_TICKS(12)+1);
    unsigned old=rom_chip_i2c_readReg(0x62,1,16);
    bool divide=mhz<2210;
    unsigned khz=mhz*(divide?1200u:1000u);
    phy_set_freq(khz/1000,khz%1000);
    ram_stop_tx_tone(1);
    pbus_workmode();
    rom_pbus_xpd_tx_off();
    ram_pbus_xpd_rx_on(1);
    set_rxclk_en(1);
    rom_chip_i2c_writeReg(0x62,1,16,(old&~8u)|(divide?8u:0u));
    vTaskDelay(pdMS_TO_TICKS(4)+1);
#ifdef RP_TAKEOVER
    // Stop MAC reception before reclaiming driver buffers. The ADC is separate.
    ic_disable_rx();
    vTaskDelay(pdMS_TO_TICKS(4)+1);
    if(!(*reinterpret_cast<volatile unsigned*>(0x600a4080)&(1u<<31)))
#endif
    ok=capture();
    rom_chip_i2c_writeReg(0x62,1,16,old);
    phy_set_freq(2412,0);
  }
  if(rx && esp_wifi_set_promiscuous(false)!=ESP_OK) ok=false;
  if(started && esp_wifi_stop()!=ESP_OK) ok=false;
  return esp_wifi_deinit()==ESP_OK && ok;
}
}

// Stable name for the IDF footprint target. No automatic radio startup.
extern "C" bool rp_receiver(unsigned mhz,bool (*capture)()){
  return raw10::receive(mhz,capture);
}
