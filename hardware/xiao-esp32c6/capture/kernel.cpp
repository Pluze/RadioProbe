#include "Window.h"
using namespace raw10;
// Called by the isolated receiver after a bank change. No RTOS dependencies.
#ifdef ESP_PLATFORM
#include <esp_attr.h>
#else
#define IRAM_ATTR
#endif
extern "C" IRAM_ATTR __attribute__((optimize("O3"))) bool accept_window(Window *state,U first,U end,U owner,U cycles) {
  return state->accept(reinterpret_cast<U *>(0x40800000),first,end,owner,cycles);
}

// Expose the actual compiled boundary to the post-link map checker.
#if !defined(RP_TAKEOVER) && (defined(ESP_PLATFORM) || defined(RP_NATIVE_LAYOUT))
static_assert(codeWords*4==0x14000);
asm(".global rp_output_start\n.set rp_output_start,0x40814000");
#else
static_assert(codeWords*4==0xc000);
asm(".global rp_output_start\n.set rp_output_start,0x4080c000");
#endif
