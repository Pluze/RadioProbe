#include "raw_window.h"
#include "src/sdr/Frame.h"
#include "src/sdr/Dual.h"
#include "src/sdr/IQPair.h"
#include "src/network/LinkEvidence.h"
#include "src/core/RequestLine.h"
#include "src/sensing/CsiBins.h"
#include "src/network/LinkTarget.h"
#include "src/network/GatewayEcho.h"
#include "src/ble/BleStorage.h"
#include <cassert>
#include <cstring>

int main() {
  window_test::check();
  LinkTarget schedule{};
  for(int interval=0;interval<=60;++interval){
    schedule.tcpEvery=interval;
    int sent=0;
    for(int i=0;i<240;++i)sent+=schedule.tcpDue(i);
    assert(sent==(interval?(239/interval+1):0));
  }
  for (unsigned v=0; v<=10230; ++v) {
    uint32_t words[10];
    for (unsigned j=0;j<10;++j) {
      unsigned a=v/10+(j<v%10);
      words[j]=(a|((1023-a)<<10))^0x80200u;
    }
    auto sum=frame::sum10(words);
    assert(sum==(v|((10230-v)<<16)));
    assert(frame::compactPair(sum)==(v/40|(((10230-v)/40)<<8)));
  }
  {
    using namespace dual;
    static uint32_t x[size], y[size];
    for (unsigned i=0;i<size;++i) x[i]=y[i]=mark;
    for (unsigned i=0;i<14500;++i) {
      x[(3000+i)&mask]=i;
      y[(17500+i)&mask]=i+14500;
    }
    Span a,b;
    assert(identify(x,a) && identify(y,b) && joined(a,b));
    assert(a.first==3000 && a.length==14500 && b.first==(17500&mask));
    ++b.first;
    assert(!joined(a,b));
    x[5000]=mark;
    assert(!identify(x,a));
    for(auto &v:y)v=1;
    assert(!identify(y,b));
  }
  for (uint32_t i=0;i<1024;i++) {
    uint32_t a=i|((1023-i)<<10), b=a^0xfffff;
    uint8_t pair[5];
    packIQPair(pair, a|0xfff00000, b|0xaaa00000);
    uint64_t word=0;
    for (int j=4;j>=0;j--) word=(word<<8)|pair[j];
    assert(word==(a|(uint64_t(b)<<20)));
  }
  ArpPeer peer{{2},{4},5,6};
  uint8_t pkt[62]={0x88,2};
  pkt[4]=2; pkt[10]=4;
  uint8_t arp[]={170,170,3,0,0,0,8,6,0,1,8,0,6,4,0,2};
  memcpy(pkt+26,arp,16);
  memcpy(pkt+48,&peer.gateway,4);
  memcpy(pkt+58,&peer.local,4);
  pkt[52]=2;
  assert(peer.matches(pkt,62));
  for (size_t n=0;n<62;n++) assert(!peer.matches(pkt,n));
  for (int j : {1,4,10,41,48,52,58}) {
    pkt[j]^=1;
    assert(!peer.matches(pkt,62));
    pkt[j]^=1;
  }
  LinkEvidence ev;
  uint8_t vm[]={0,0,0x5e,0,1,7};
  memcpy(pkt+42,vm,6);
  ev.matched(pkt); ev.matched(pkt);
  assert(ev.virtualKind==1 && ev.changes==0);
  pkt[42]=2;
  ev.matched(pkt);
  assert(ev.virtualKind==0 && ev.changes==1);
  memset(pkt+4,255,6);
  memcpy(pkt+58,&peer.gateway,4);
  ev.group(peer,pkt,62);
  assert(ev.counts.arp==1 && ev.counts.announcements==1);
  uint8_t bp[64]={8,2,0,0,1,128,194,0,0,0,4};
  bp[24]=bp[25]=66; bp[26]=3; bp[31]=1;
  for (size_t n=0;n<62;n++) ev.group(peer,bp,n);
  assert(!ev.counts.bpdu);
  ev.group(peer,bp,62);
  bp[32]=1; bp[31]=0;
  ev.group(peer,bp,62);
  bp[10]=7;
  ev.group(peer,bp,62);
  assert(ev.counts.bpdu==2 && ev.counts.topology==1 && ev.counts.rootChanges==1);
  int8_t raw[2048] = {127, 127, 127, 127, 3, -4};
  uint32_t bins[32];
  assert(!binPower(raw, 66, bins) && !binPower(raw, 69, bins));
  assert(binPower(raw, 68, bins) && bins[0] == 25 && bins[31] == 0);
  memset(raw, 128, sizeof(raw));
  assert(binPower(raw, sizeof(raw), bins));
  unsigned sum = 0;
  for (unsigned v : bins) sum += v;
  assert(sum == 1022 * 32768 && bins[31] == 32 * 32768);
  const uint32_t station = 0xc000020a, mask = 0xffffff00, router = 0xc0000201;
  assert(localGateway(station, mask, router));
  assert(!localGateway(station, mask, station));
  assert(!localGateway(station, mask, 0xc00002ff));
  assert(!localGateway(station, mask, 0xc0000200));
  assert(!localGateway(station, mask, 0xc0000301));
  assert(!localGateway(station, 0, router));
  assert(!localGateway(station, 0xff00ff00, router));
  assert(!localGateway(0xe0000002, mask, 0xe0000001));
  uint8_t request[12] = {8,0,0,0,1,2,3,4,5,6,7,8};
  uint8_t reply[32] = {0x45};
  reply[9] = 1;
  memcpy(reply + 24, request + 4, 8);
  assert(gatewayReply(reply, sizeof(reply), request));
  assert(!gatewayReply(reply, sizeof(reply)-1, request));
  reply[20] = 8;
  assert(!gatewayReply(reply, sizeof(reply), request));
  reply[20] = 0;
  reply[31] ^= 1;
  assert(!gatewayReply(reply, sizeof(reply), request));
  reply[31] ^= 1;
  reply[0] = 0x4f;
  assert(!gatewayReply(reply, sizeof(reply), request));
  LinkTarget target{};
  assert(!target.parse("41", 241));
  assert(target.parse("41", 86400, true));
  assert(!target.parse("41", 86401, true));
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
  // The largest scan plus a compact peer lookup must fit together.
  static_assert(sizeof(BleStorage) + sizeof(PeerList) <= sizeof(ExtendedReports) + 1024);
  BleStorage storage;
  PeerList eligible;
  auto &legacy = std::get<LegacyReports>(storage);
  legacy.add(addr, 0, packet, 3, 0, -40, 1);
  legacy.add(addr, 0, packet, 32, 0, -40, 2);
  assert(legacy.size == 1 && legacy.dropped == 1);
  auto &extended = storage.emplace<ExtendedReports>();
  assert(!std::get_if<LegacyReports>(&storage));
  auto &report = extended[0];
  eligible.remember(report);
  report.event = 1;
  report.type = 2;
  eligible.remember(report);
  assert(eligible.size == 0);
  report.type = 1;
  report.addr[0] = 42;
  eligible.remember(report);
  report.type = 0;
  for (size_t i = 0; i < extended.size(); ++i) eligible.remember(report);
  assert(eligible.size == extended.size() && eligible.entries[1].type == 0);
  storage.emplace<TrendReports>()[0].addr[0] = 9;
  auto &next = storage.emplace<LegacyReports>();
  assert(next.size == 0 && next.dropped == 0);
  assert(eligible.entries[0].addr[0] == 42 && eligible.entries[0].type == 1);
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
