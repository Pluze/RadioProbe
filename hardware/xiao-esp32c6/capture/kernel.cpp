#include "Window.h"
using namespace raw10;
// Called by the isolated receiver after a bank change. No RTOS dependencies.
extern "C" bool accept_window(Window *state,U first,U end,U owner,U cycles) {
  return state->accept(reinterpret_cast<U *>(0x40800000),first,end,owner,cycles);
}
