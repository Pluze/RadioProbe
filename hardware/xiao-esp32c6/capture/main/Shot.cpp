#include "../Window.h"
#include <esp_attr.h>
#include <esp_cpu.h>
#include <hal/usb_serial_jtag_ll.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>
#include <hal/wdt_hal.h>
using namespace raw10;
extern "C" bool rp_receiver(unsigned,bool(*)());
extern "C" bool accept_window(Window*,U,U,U,U);
static RTC_NOINIT_ATTR __attribute__((aligned(16))) unsigned char shot_stack[4096];
extern "C" [[noreturn]] void shot();
extern "C" char _iram_end[];
static bool transfer(){
  if(reinterpret_cast<uintptr_t>(_iram_end)>0x40800000+codeWords*4 ||
     reinterpret_cast<uintptr_t>(shot_stack)<0x50000000 ||
     reinterpret_cast<uintptr_t>(shot_stack+sizeof shot_stack)>0x50004000)return false;
  wdt_hal_context_t wd=RWDT_HAL_CONTEXT_DEFAULT();
  if(!wdt_hal_is_enabled(&wd)) return false;
  auto top=reinterpret_cast<uintptr_t>(shot_stack+sizeof shot_stack);
  unsigned irq;
  asm volatile("csrrci %0,mstatus,8":"=r"(irq)::"memory");
  if(*reinterpret_cast<volatile U*>(0x600a4080)&(1u<<31)){
    if(irq&8)asm volatile("csrsi mstatus,8":::"memory");
    return false;
  }
  asm volatile("mv sp,%0\n tail shot"::"r"(top):"memory");
  __builtin_unreachable();
}
#ifndef RP_TRIAL_MHZ
#define RP_TRIAL_MHZ 2115
#endif
static_assert(RP_TRIAL_MHZ>=1960 && RP_TRIAL_MHZ<=2670);
bool request_frame(){
  for(int i=0;i<300;i++){
    uint8_t key[4];
    if(usb_serial_jtag_ll_read_rxfifo(key,4)==4 && key[0]=='I' && key[1]=='Q' &&
       key[2]=='1' && key[3]=='0') return rp_receiver(RP_TRIAL_MHZ,transfer);
    vTaskDelay(1);
  }
  return false;
}

// No return into the abandoned task stack. All state lives on the RTC stack.
// Only the pending trial may enter this path. Reset by the independent watchdog.
namespace {
constexpr U mark=0xdeadbeef, mask=ring-1;
#define HOT inline __attribute__((always_inline))
HOT volatile U &reg(U addr){return *reinterpret_cast<volatile U*>(addr);}
HOT U tick(){return esp_cpu_get_cycle_count();}
HOT void fence(){asm volatile("fence iorw,iorw":::"memory");}
HOT void paint(volatile U *p,U center){
  for(U i=center-48;i!=center+48;++i)p[i&mask]=mark;
}
HOT bool edge(volatile U *p,U center,bool first,U &result){
  U i=center-48;
  if((p[i&mask]==mark)!=first)return false;
  while(i!=center+48 && (p[i&mask]==mark)==first)++i;
  result=i&mask;
  if(i==center+48)return false;
  while(i!=center+48)if((p[i++&mask]==mark)==first)return false;
  return true;
}
struct Output {
  U crc=~0u,used=0;
  uint8_t buf[64];
  HOT void flush(){
    U sent=0;
    while(sent<used){
      if(!usb_serial_jtag_ll_txfifo_writable())continue;
      sent+=usb_serial_jtag_ll_write_txfifo(buf+sent,used-sent);
      usb_serial_jtag_ll_txfifo_flush();
    }
    used=0;
  }
  HOT void word(U v){
    for(U j=0;j<4;++j){
      buf[used++]=v&255;
      crc^=v&255;
      for(U i=0;i<8;++i)crc=(crc>>1)^((0u-(crc&1))&0xedb88320u);
      v>>=8;
    }
    if(used==64)flush();
  }
};
}
extern "C" IRAM_ATTR __attribute__((optimize("O3"))) void shot(){
  constexpr U ctrl=0x600a9004,owner=0x60095004,index=0x600a9008;
  constexpr U mode=(3u<<15)|(1u<<17)|ring;
  U *ram=reinterpret_cast<U*>(0x40800000);
  Window w{};
  U why=1,worst=0;
  U saved=reg(owner);
  if(!(reg(ctrl)&(1u<<31)) && !(saved&0xf00)){
    reg(0x600a9804)=~0u;reg(0x600a980c)=~0u;
    reg(0x600a9814)|=0x7ffff;
    reg(0x600a9014)=(reg(0x600a9014)&~0x1ffffffu)|0xc2040;
    reg(index)|=15u<<15;
    reg(0x600a20b4)&=~1u;
    for(U k=0;k<2;k++){
      paint(ram+(k+1)*bank,k*interval);
      paint(ram+(k+1)*bank,(k+1)*interval);
    }
    fence();
    reg(owner)=(saved&~0x10f00u)|(1u<<9);
    fence();
    reg(ctrl)=mode|(1u<<18); reg(ctrl)=mode; reg(ctrl)=mode|(1u<<31);
    U epoch=tick();
    for(U k=0;k<rounds;k++){
      U start=k*interval,age,pos;
      do {
        pos=(reg(index)-start)&mask;
        age=tick()-epoch;
      }while(pos<interval && age<163840);
      if(pos>=interval+36 || age<150000 || age>=163840){why=2;break;}
      U next=k+1==rounds?0:2-k%2;
      if(!next)reg(ctrl)=0;
      reg(owner)=next?((saved&~0x10f00u)|(1u<<(8+next))):saved;
      fence();
      U actual=reg(owner);
      epoch=tick();
      if((actual&0xf00)!=(next?1u<<(8+next):0)){why=3;break;}
      U *p=ram+(1+k%2)*bank;
      U a,b;
      if(!edge(p,start,true,a)||!edge(p,start+interval,false,b)){why=4;break;}
      if(!accept_window(&w,a,b,next,age)){why=5;break;}
      if(k<packedVisits){
        paint(p,start+2*interval);
        paint(p,start+3*interval);
        fence();
      }
      U cost=tick()-epoch;
      if(cost>worst)worst=cost;
    }
    reg(ctrl)=0;reg(owner)=saved;fence();
    if(w.ready())why=0;
  }
  Output out{};
  out.word(0x30315149);out.word(why);out.word(w.visits);out.word(worst);
  out.word(w.total);
  if(!why){
    U remaining=pairs;
    for(U k=0;k<rounds;k++){
      U n=w.lengths[k]<remaining?w.lengths[k]:remaining;
      out.word(n);
      for(U t=0;t<n;t+=8){
        U data[5];
        if(k<packedVisits){
          U *s=ram+block(k,t/8);
          for(U j=0;j<5;j++)data[j]=s[j];
        }else{
          U tail[8]={};
          for(U j=0;j<8 && t+j<n;j++)tail[j]=ram[(1+k%2)*bank+((w.starts[k]+t+j)&mask)];
          pack(data,tail,1);
        }
        for(U j=0;j<5;j++)out.word(data[j]);
      }
      remaining-=n;
    }
  }
  out.word(~out.crc);out.flush();
  for(;;)asm volatile("nop");
}
