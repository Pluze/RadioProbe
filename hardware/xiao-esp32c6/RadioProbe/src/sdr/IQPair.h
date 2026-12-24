#pragma once
#include <stdint.h>

// Two low-20-bit C6 words, preserving both signed lanes, little endian.
inline void packIQPair(uint8_t *out, uint32_t a, uint32_t b) {
  out[0]=uint8_t(a);
  out[1]=uint8_t(a>>8);
  out[2]=uint8_t(((a>>16)&15u) | (b<<4));
  out[3]=uint8_t(b>>4);
  out[4]=uint8_t(b>>12);
}
