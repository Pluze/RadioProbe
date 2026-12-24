#pragma once
#include <stdint.h>
#include <string.h>

// Keep each different legacy advertisement / response pair, even from one address.
struct Observation {
  uint8_t address[6], event, adv, rsp, data[62];
  uint32_t first, last, count;
  int peak;
};

template<size_t Capacity>
struct Observations {
  Observation items[Capacity];
  size_t size = 0;
  uint32_t dropped = 0;

  void add(const uint8_t *address, uint8_t event, const uint8_t *data,
           uint8_t adv, uint8_t rsp, int rssi, uint32_t now) {
    if (adv > 31 || rsp > 31) { ++dropped; return; }
    for (size_t i = 0; i < size; ++i) {
      Observation &o = items[i];
      if (o.event != event || o.adv != adv || o.rsp != rsp ||
          memcmp(o.address, address, 6) || memcmp(o.data, data, adv + rsp)) continue;
      ++o.count;
      o.last = now;
      if (rssi > o.peak) o.peak = rssi;
      return;
    }
    if (size == Capacity) { ++dropped; return; }
    Observation &o = items[size++];
    memcpy(o.address, address, 6);
    memcpy(o.data, data, adv + rsp);
    o.event = event;
    o.adv = adv;
    o.rsp = rsp;
    o.first = o.last = now;
    o.count = 1;
    o.peak = rssi;
  }
};
