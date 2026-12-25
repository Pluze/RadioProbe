#pragma once
#include <stdint.h>

namespace frame {
constexpr unsigned shortCount=16000, longCount=32000;
constexpr unsigned decimation=10;
constexpr unsigned bytes=64000;
constexpr unsigned base=0x40850000;
constexpr unsigned temp=0x4081ee00;
struct Report { unsigned visits=0, source=0, worst=0, failure=0; };
bool available();
bool acquire(uint32_t saved, bool compact, Report &report);

// Signed 10-bit I and negative-Q. Bias before accumulation so the two
// independent 16-bit lanes cannot carry into each other.
inline __attribute__((always_inline)) uint32_t sum10(const uint32_t *p) {
  unsigned a=0,b=0;
  #pragma GCC unroll 10
  for (unsigned i=0;i<10;++i) {
    unsigned w=p[i]^0x80200u;
    a+=w&1023u;
    b+=w&0xffc00u;
  }
  return a|(b<<6);
}
inline uint16_t compactPair(uint32_t sum) {
  // Exact floor of each biased sum divided by 40 for the range 0..10230.
  return uint16_t((((sum&65535)*52429u)>>21) | ((((sum>>16)*52429u)>>21)<<8));
}
}
