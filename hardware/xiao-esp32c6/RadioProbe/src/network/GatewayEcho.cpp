#include "GatewayEcho.h"
#include "../core/RadioJobs.h"
#include <WiFi.h>
#include <esp_random.h>
#include <lwip/inet_chksum.h>
#include <lwip/sockets.h>

// A single local echo before the TCP pair. No background task or callbacks
// survive cancellation. A missing measurement is distinct from a timeout.
static int echo(int fd, int id, const sockaddr_in &gateway) {
  int ttl = 1;
  if (setsockopt(fd, IPPROTO_IP, IP_TTL, &ttl, sizeof(ttl))) return -2;
  uint8_t request[12] = {8};
  esp_fill_random(request + 4, 8);
  uint16_t checksum = inet_chksum(request, sizeof(request));
  memcpy(request + 2, &checksum, sizeof(checksum));
  uint32_t start = millis();
  if (sendto(fd, request, sizeof(request), MSG_DONTWAIT,
             (const sockaddr *)&gateway, sizeof(gateway)) != sizeof(request)) return -2;
  while (millis() - start < 400 && cancelled != id) {
    uint8_t packet[80];
    sockaddr_in source{};
    socklen_t length = sizeof(source);
    int n = recvfrom(fd, packet, sizeof(packet), MSG_DONTWAIT, (sockaddr *)&source, &length);
    if (n < 0 && errno != EAGAIN && errno != EWOULDBLOCK) return -2;
    if (n > 0 && source.sin_addr.s_addr == gateway.sin_addr.s_addr &&
        gatewayReply(packet, n, request) && !inet_chksum(packet + n - 12, 12)) {
      return int(millis() - start);
    }
    delay(2);
  }
  return -1;
}

int gatewayEcho(int id) {
  sockaddr_in gateway{};
  gateway.sin_family = AF_INET;
  gateway.sin_addr.s_addr = uint32_t(WiFi.gatewayIP());
  if (!localGateway(ntohl(uint32_t(WiFi.localIP())), ntohl(uint32_t(WiFi.subnetMask())),
                    ntohl(gateway.sin_addr.s_addr))) return -2;
  int fd = socket(AF_INET, SOCK_RAW, IPPROTO_ICMP);
  if (fd < 0) return -2;
  int ms = echo(fd, id, gateway);
  close(fd);
  return ms;
}
