#pragma once
#include <stdint.h>
#include <stddef.h>
#include <string.h>

struct ArpPeer {
  uint8_t mac[6], ap[6];
  uint32_t local, gateway; // network order
  bool matches(const uint8_t *p, size_t n) const {
    // Downlink data or QoS data on our open infrastructure link only.
    if (n < 24 || (p[0] != 8 && p[0] != 0x88) || (p[1] & 0x47) != 2 ||
        memcmp(p+4, mac, 6) || memcmp(p+10, ap, 6)) return false;
    size_t h = p[0] == 8 ? 24 : (p[1] & 128 ? 30 : 26);
    const uint8_t header[] = {170,170,3,0,0,0,8,6,0,1,8,0,6,4,0,2};
    return n >= h+36 && !memcmp(p+h, header, sizeof(header)) &&
           !memcmp(p+h+22, &gateway, 4) && !memcmp(p+h+26, mac, 6) &&
           !memcmp(p+h+32, &local, 4);
  }
};
