#include "../core/RadioJobs.h"
#include "GatewayEcho.h"
#include "LinkEvidence.h"
#include <WiFi.h>
#include <esp_wifi.h>
#include <esp_netif.h>
#include <lwip/etharp.h>
#include <lwip/dhcp.h>
#include <lwip/sockets.h>
#include <fcntl.h>

namespace {
ArpPeer peer;
LinkEvidence evidence;
portMUX_TYPE lock = portMUX_INITIALIZER_UNLOCKED;
uint32_t started;
int reply = -2;
unsigned beacons;
struct Lease { int state=-1, tries=-1; unsigned long age=0, duration=0; };

void observeReply(void *data, wifi_promiscuous_pkt_type_t kind) {
  if (kind == WIFI_PKT_MGMT) {
    auto *m = static_cast<wifi_promiscuous_pkt_t *>(data);
    if (!m->rx_ctrl.rx_state && m->rx_ctrl.sig_len >= 40 && m->payload[0]==0x80) {
      portENTER_CRITICAL(&lock);
      if (!memcmp(m->payload+16,peer.ap,6)) ++beacons;
      portEXIT_CRITICAL(&lock);
    }
    return;
  }
  if (kind != WIFI_PKT_DATA) return;
  auto *pkt = static_cast<wifi_promiscuous_pkt_t *>(data);
  if (pkt->rx_ctrl.rx_state || pkt->rx_ctrl.sig_len < 36) return;
  portENTER_CRITICAL(&lock);
  evidence.group(peer,pkt->payload,pkt->rx_ctrl.sig_len-4);
  if (reply == -1 && peer.matches(pkt->payload, pkt->rx_ctrl.sig_len-4)) {
    uint32_t elapsed = millis()-started;
    if (elapsed < 400) { reply = elapsed; evidence.matched(pkt->payload); }
  }
  portEXIT_CRITICAL(&lock);
}

esp_err_t request(void *context) {
  auto *sta = esp_netif_get_handle_from_ifkey("WIFI_STA_DEF");
  if (!sta) return ESP_FAIL;
  auto *n = netif_get_by_index(esp_netif_get_netif_impl_index(sta));
  if (!n || netif_ip4_gw(n)->addr != peer.gateway ||
      netif_ip4_addr(n)->addr != peer.local) return ESP_FAIL;
  if (auto *d=netif_dhcp_data(n)) {
    auto *lease=static_cast<Lease *>(context);
    lease->state=d->state;
    lease->tries=d->tries;
    lease->age=static_cast<unsigned long>(d->lease_used)*DHCP_COARSE_TIMER_SECS;
    lease->duration=d->offered_t0_lease;
  }
  return etharp_request(n, netif_ip4_gw(n)) == ERR_OK ? ESP_OK : ESP_FAIL;
}

// Start both fixed connections without waiting for the first timeout.
void pairCheck(int id, int *ms, uint32_t &offset) {
  int fd[2] = {-1,-1};
  uint32_t t[2];
  for (int i=0;i<2;i++) {
    t[i] = millis();
    sockaddr_in dst{};
    dst.sin_family = AF_INET;
    dst.sin_port = htons(443);
    dst.sin_addr.s_addr = i ? htonl(0x08080808) : htonl(0x01010101);
    fd[i] = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    if (fd[i]<0 || fcntl(fd[i], F_SETFL, O_NONBLOCK)<0) continue;
    if (!connect(fd[i], (sockaddr *)&dst, sizeof(dst))) ms[i] = millis()-t[i];
    else if (errno == EINPROGRESS) ms[i] = -1;
    else if (errno != ENOMEM && errno != ENOBUFS) ms[i] = -3;
  }
  offset = t[1]-t[0];
  while (cancelled != id && millis()-t[0]<450) {
    fd_set w, e;
    FD_ZERO(&w); FD_ZERO(&e);
    int top = -1;
    for (int i=0;i<2;i++) if (ms[i]==-1) {
      FD_SET(fd[i],&w); FD_SET(fd[i],&e);
      if (fd[i]>top) top=fd[i];
    }
    if (top<0) break;
    timeval wait{0,20000};
    if (select(top+1,nullptr,&w,&e,&wait)<0) {
      for (int i=0;i<2;i++) if (ms[i]==-1) ms[i]=-2;
      break;
    }
    for (int i=0;i<2;i++) if (ms[i]==-1 && (FD_ISSET(fd[i],&w)||FD_ISSET(fd[i],&e))) {
      int error=0; socklen_t size=sizeof(error);
      ms[i] = getsockopt(fd[i],SOL_SOCKET,SO_ERROR,&error,&size) ? -2 :
              error ? -3 : int(millis()-t[i]);
    }
  }
  for (int i=0;i<2;i++) {
    if (fd[i]>=0) close(fd[i]);
    if (ms[i]==-3) ms[i]=-1;
  }
}
}

const char *fastPath(const Job &job, const uint8_t *ap, int channel) {
  ArpPeer target{};
  target.local=uint32_t(WiFi.localIP());
  target.gateway=uint32_t(WiFi.gatewayIP());
  if (!localGateway(ntohl(target.local),ntohl(uint32_t(WiFi.subnetMask())),ntohl(target.gateway)) ||
      esp_wifi_get_mac(WIFI_IF_STA,target.mac)!=ESP_OK) return "gateway_unavailable";
  memcpy(target.ap,ap,6);
  portENTER_CRITICAL(&lock);
  peer=target; beacons=0; evidence=LinkEvidence{};
  portEXIT_CRITICAL(&lock);
  wifi_promiscuous_filter_t filter{WIFI_PROMIS_FILTER_MASK_DATA | WIFI_PROMIS_FILTER_MASK_MGMT};
  if (esp_wifi_set_promiscuous_filter(&filter)!=ESP_OK ||
      esp_wifi_set_promiscuous_rx_cb(observeReply)!=ESP_OK) return "arp_setup";
  const char *error = esp_wifi_set_promiscuous(true)==ESP_OK ? nullptr : "arp_setup";
  uint32_t next=millis();
  pathHeartbeat.store(next);
  for (int i=0; !error && i<job.target.samples && cancelled!=job.id; i++) {
    while (int32_t(next-millis())>0 && cancelled!=job.id) delay(2);
    if (cancelled==job.id) break;
    if (WiFi.status()!=WL_CONNECTED) {error="link_lost"; break;}
    if (job.target.samples>240 && millis()-pathHeartbeat.load()>30000) {
      error="host_timeout"; break;
    }
    int rssi=WiFi.RSSI();
    uint32_t begin=millis();
    next+=1000;
    if (int32_t(next-begin)<=0) next=begin+1000;
    portENTER_CRITICAL(&lock);
    unsigned count=beacons; beacons=0;
    LinkCounts prev=evidence.counts; evidence.counts=LinkCounts{};
    started=begin; reply=-1;
    portEXIT_CRITICAL(&lock);
    Lease lease;
    bool sent=esp_netif_tcpip_exec(request,&lease)==ESP_OK;
    int gateway=gatewayEcho(job.id);
    uint32_t t=millis(), offset=0;
    int ms[2]={-2,-2};
    const bool due=job.target.tcpDue(i);
    if (due && cancelled!=job.id) pairCheck(job.id,ms,offset);
    uint32_t span=millis()-t;
    while (millis()-begin<400 && cancelled!=job.id) delay(2);
    portENTER_CRITICAL(&lock);
    unsigned changes=evidence.changes; int kind=evidence.virtualKind;
    int arp=reply; reply=-2;
    portEXIT_CRITICAL(&lock);
    if (cancelled==job.id) break;
    if (WiFi.status()!=WL_CONNECTED) {error="link_lost"; break;}
    if (due && (ms[0]==-2 || ms[1]==-2)) {error="socket_unavailable"; break;}
    char a[16]="null",g[16]="null",fields[720];
    if (sent) snprintf(a,sizeof(a),"%d",arp);
    if (gateway>=-1) snprintf(g,sizeof(g),"%d",gateway);
    char tcp[144];
    if (due) snprintf(tcp,sizeof(tcp),
      "\"tcp1_ms\":%d,\"tcp2_ms\":%d,\"tcp2_offset_ms\":%lu,\"span_ms\":%lu,",
      ms[0],ms[1],(unsigned long)offset,(unsigned long)span);
    else strcpy(tcp,"\"tcp_skipped\":true,\"tcp1_ms\":null,\"tcp2_ms\":null,\"tcp2_offset_ms\":null,\"span_ms\":null,");
    snprintf(fields,sizeof(fields),
      "\"seq\":%d,\"t_ms\":%lu,\"channel\":%d,\"rssi_dbm\":%d,"
      "%s"
      "\"gateway_ms\":%s,\"gateway_lead_ms\":%lu,\"arp_ms\":%s,\"round_ms\":%lu,"
      "\"beacons\":%u,\"dhcp_state\":%d,\"dhcp_tries\":%d,\"lease_age_s\":%lu,\"lease_s\":%lu,"
      "\"mac_changes\":%u,\"virtual_kind\":%d,\"group_arp\":%u,\"gateway_announce\":%u,"
      "\"bpdu\":%u,\"topology_flags\":%u,\"root_changes\":%u",
      i,(unsigned long)t,channel,rssi,tcp,
      g,(unsigned long)(t-begin),a,(unsigned long)(millis()-begin),
      count,lease.state,lease.tries,lease.age,lease.duration,changes,kind,
      prev.arp,prev.announcements,prev.bpdu,prev.topology,prev.rootChanges);
    emit(job.id,"sample",fields);
  }
  esp_wifi_set_promiscuous(false);
  esp_wifi_set_promiscuous_rx_cb(nullptr);
  return error;
}
