#include "RequestLine.h"
#include "CsiBins.h"
#include "LinkTarget.h"
#include "Advertisements.h"
#include <cassert>
#include <cstring>

int main() {
  int8_t raw[2048] = {127, 127, 127, 127, 3, -4};
  uint32_t bins[32];
  assert(!binPower(raw, 66, bins) && !binPower(raw, 69, bins));
  assert(binPower(raw, 68, bins) && bins[0] == 25 && bins[31] == 0);
  memset(raw, 128, sizeof(raw));
  assert(binPower(raw, sizeof(raw), bins));
  unsigned sum = 0;
  for (unsigned v : bins) sum += v;
  assert(sum == 1022 * 32768 && bins[31] == 32 * 32768);
  LinkTarget target{};
  assert(!target.parse(nullptr, 1) && !target.parse("", 1));
  assert(!target.parse("00", 1) && !target.parse("6z", 1) && !target.parse("6", 1));
  assert(!target.parse("61", 0) && !target.parse("61", 241));
  assert(target.parse("4c6162", 1) && !strcmp(target.ssid, "Lab"));
  char limit[67];
  memset(limit, '6', 66);
  limit[66] = 0;
  assert(!target.parse(limit, 1));
  limit[64] = 0;
  assert(target.parse(limit, 240) && strlen(target.ssid) == 32 && target.samples == 240);

  Observations<2> capture{};
  uint8_t addr[6] = {}, packet[62] = {1, 2, 3};
  capture.add(addr, 0, packet, 2, 1, -72, 10);
  capture.add(addr, 0, packet, 2, 1, -42, 20);
  assert(capture.size == 1 && capture.items[0].count == 2);
  assert(capture.items[0].first == 10 && capture.items[0].last == 20);
  assert(capture.items[0].peak == -42);
  capture.add(addr, 0, packet, 3, 0, -42, 30);
  packet[0] = 7;
  capture.add(addr, 0, packet, 3, 0, -52, 40);
  capture.add(addr, 0, packet, 32, 0, -52, 50);
  assert(capture.size == 2 && capture.dropped == 2);
  assert(capture.items[1].data[0] == 1);
  RequestLine line;
  for (int i = 0; i < 255; ++i) assert(line.push('x') == RequestLine::Pending);
  assert(line.push('\n') == RequestLine::Ready);
  assert(std::strlen(line.data()) == 255);
  for (int i = 0; i < 256; ++i) line.push('x');
  assert(line.push('\n') == RequestLine::Invalid);
  line.push(0);
  assert(line.push('\n') == RequestLine::Invalid);
  line.push('{');
  line.push(-1);
  line.push('}');
  assert(line.push('\n') == RequestLine::Ready);
  assert(std::strcmp(line.data(), "{}") == 0);
}
