#pragma once
#include <stdint.h>

namespace dual {
constexpr unsigned count = 28672;
constexpr unsigned size = 16384;
constexpr unsigned mask = size-1;
constexpr uint32_t mark = 0xdeadbeef;

// Verify both circular arcs independently, including the untouched complement.
// One common cursor must join the arcs. Index wrap alone is not evidence.
struct Span { unsigned first=0, length=0; };
inline bool identify(const volatile uint32_t *data, Span &span) {
  unsigned starts=0;
  span.length=0;
  for (unsigned i=0;i<size;++i) {
    if (data[i]==mark) continue;
    ++span.length;
    if (data[(i-1)&mask]==mark) {
      ++starts;
      span.first=i;
    }
  }
  return starts==1 && span.length>=14000 && span.length<=15500;
}
inline bool joined(const Span &a, const Span &b) {
  return ((a.first+a.length)&mask)==b.first && a.length+b.length>=count;
}
}
