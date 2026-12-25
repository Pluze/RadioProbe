#pragma once
#include <stddef.h>
#include <stdint.h>
#include <string.h>

struct LinkTarget {
  char ssid[33];
  int samples;
  int channel;
  int tcpEvery;

  bool tcpDue(int seq) const {
    return tcpEvery>0 && seq%tcpEvery==0;
  }

  bool parse(const char *hex, int count, bool extended=false) {
    if (!hex || count < 1 || count > (extended ? 86400 : 240)) return false;
    size_t n = strlen(hex);
    if (!n || n > 64 || n % 2) return false;
    const char *alphabet = "0123456789abcdef";
    for (size_t i = 0; i < n; i += 2) {
      auto hi = strchr(alphabet, hex[i]);
      auto lo = strchr(alphabet, hex[i+1]);
      if (!hi || !lo) return false;
      ssid[i/2] = char((hi - alphabet) * 16 + (lo - alphabet));
      if (!ssid[i/2]) return false;
    }
    ssid[n/2] = 0;
    samples = count;
    return true;
  }
};
