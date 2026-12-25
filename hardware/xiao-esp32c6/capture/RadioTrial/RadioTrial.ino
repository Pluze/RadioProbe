// One-shot receive-only trial. Slot 1 only, never upload through the IDE.
#include <esp_ota_ops.h>
#include <esp_rom_crc.h>
#include <driver/usb_serial_jtag.h>
#include <heap_memory_layout.h>
#include <soc/soc.h>
#include <esp_timer.h>
namespace raw10 { bool receive(unsigned,bool(*)()); }
extern "C" bool verifyRollbackLater(){return true;}
extern "C" bool verifyOta(){return false;}
SOC_RESERVE_MEMORY_REGION(0x40840000,0x40860000,trial_adc);
constexpr unsigned control=0x600a9004, count=16380;
static uint32_t *const dataIQ=reinterpret_cast<uint32_t*>(0x40840000);
static bool snapshot(){
  struct Field {unsigned reg,mask,value,saved;};
  Field fs[]={{0x600a9804,~0u,~0u,0},{0x600a9814,0x7ffff,0x7ffff,0},
    {0x600a980c,~0u,~0u,0},{0x600a9014,0x1ffffff,0xc2040,0},
    {0x600a9008,15u<<15,15u<<15,0},{0x600a20b4,1,0,0},
    {0x60095004,0xf00,1u<<10,0}};
  if(REG_READ(control)&BIT(31))return false;
  for(unsigned i=0;i<=count;i++)dataIQ[i]=0xdeadbeef;
  for(auto &f:fs){
    f.saved=REG_READ(f.reg);
    REG_WRITE(f.reg,(f.saved&~f.mask)|f.value);
  }
  asm volatile("fence rw,rw":::"memory");
  (void)REG_READ(0x60095004);
  unsigned req=count|(3u<<15),run=req|BIT(31);
  const unsigned commands[]={req|BIT(18),run,run|BIT(19),run}; for(unsigned x:commands)REG_WRITE(control,x);
  auto t=esp_timer_get_time();
  while(!(REG_READ(control)&BIT(18)) && esp_timer_get_time()-t<10000){}
  bool ok=REG_READ(control)&BIT(18);
  REG_WRITE(control,0);
  for(int i=6;i>=0;--i){
    auto &f=fs[i];
    REG_WRITE(f.reg,(REG_READ(f.reg)&~f.mask)|(f.saved&f.mask));
  }
  asm volatile("fence rw,rw":::"memory");
  (void)REG_READ(0x60095004);
  for(unsigned i=0;i<count;i++){
    if(dataIQ[i]==0xdeadbeef)return false;
    dataIQ[i]&=0xfffff;
  }
  return ok && dataIQ[count]==0xdeadbeef;
}
void setup(){
  auto p=esp_ota_get_running_partition();
  esp_ota_img_states_t state;
  if(!p || p->address!=0x210000 || esp_ota_get_state_partition(p,&state)!=ESP_OK ||
     state!=ESP_OTA_IMG_PENDING_VERIFY || !esp_ota_check_rollback_is_possible())return;
  usb_serial_jtag_driver_config_t cfg={};
  cfg.rx_buffer_size=512; cfg.tx_buffer_size=4096;
  if(usb_serial_jtag_driver_install(&cfg)==ESP_OK){
    char c=0;
    for(unsigned i=0;i<100;i++){
      if(usb_serial_jtag_read_bytes(&c,1,pdMS_TO_TICKS(100))==1 && c=='R')break;
    }
    if(c=='R' && raw10::receive(2115,snapshot)){
      auto bytes=reinterpret_cast<const uint8_t*>(dataIQ);
      uint32_t header[]={0x31515052,16000000,count,esp_rom_crc32_le(0,bytes,4*count)};
      usb_serial_jtag_write_bytes(header,sizeof(header),pdMS_TO_TICKS(250));
      for(unsigned off=0;off<4*count;){
        unsigned size=min(256u,4*count-off);
        int sent=usb_serial_jtag_write_bytes(bytes+off,size,pdMS_TO_TICKS(250));
        if(sent<=0)break;
        off+=sent;
        delay(1);
      }
      delay(400);
    }
  }
  esp_restart();
}
void loop(){delay(100);}
