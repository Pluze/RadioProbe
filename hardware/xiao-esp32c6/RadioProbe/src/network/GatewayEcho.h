#pragma once
#include <stdint.h>
#include <stddef.h>
#include <string.h>

// Host-order IPv4. Only a different, on-link unicast gateway is eligible.
inline bool localGateway(uint32_t station, uint32_t mask, uint32_t gateway) {
  uint32_t hosts = ~mask;
  if (!mask || (hosts & (hosts + 1)) || hosts < 3) return false;
  uint32_t first = gateway >> 24;
  return first && first != 127 && first < 224 && station != gateway &&
         (station & mask) == (gateway & mask) && (gateway & hosts) &&
         (gateway & hosts) != hosts;
}

// The socket supplies an IPv4 header before the 12-byte echo. Check the
// identifier, sequence and payload together so a late round cannot match.
inline bool gatewayReply(const uint8_t *packet, size_t size, const uint8_t *request) {
  if (size < 32 || packet[0] >> 4 != 4 || packet[9] != 1) return false;
  size_t header = (packet[0] & 15) * 4;
  if (header < 20 || size != header + 12) return false;
  const uint8_t *echo = packet + header;
  return echo[0] == 0 && echo[1] == 0 && !memcmp(echo + 4, request + 4, 8);
}
