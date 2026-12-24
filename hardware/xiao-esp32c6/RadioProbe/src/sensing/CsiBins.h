#pragma once
#include <stdint.h>

// Always omit the first word so bin boundaries never change.
// At most 32 pairs per bin, 32768 per pair and 512 frames per window.
inline bool binPower(const int8_t *data, unsigned bytes, uint32_t (&power)[32]) {
  if (!data || bytes < 68 || bytes > 2048 || bytes % 2) return false;
  unsigned pairs = (bytes-4)/2;
  for (unsigned k=0; k<32; ++k) {
    power[k] = 0;
    for (unsigned i=k*pairs/32; i<(k+1)*pairs/32; ++i) {
      int q = data[4+2*i], in = data[5+2*i];
      power[k] += q*q + in*in;
    }
  }
  return true;
}
