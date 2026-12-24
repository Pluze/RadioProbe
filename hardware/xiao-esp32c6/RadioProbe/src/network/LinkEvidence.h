#pragma once
#include "ArpReply.h"

// Session-local comparisons only. Never report addresses or packet contents.
struct LinkCounts {
  unsigned arp=0, announcements=0, bpdu=0, topology=0, rootChanges=0;
};
struct LinkEvidence {
  LinkCounts counts;
  uint8_t gatewayMac[6]{}, root[8]{};
  bool known=false, rootKnown=false;
  unsigned changes=0;
  int virtualKind=-1;

  void matched(const uint8_t *p) {
    size_t h = p[0]==8 ? 24 : (p[1]&128 ? 30 : 26);
    const uint8_t *sha=p+h+16;
    if (sha[0]&1 || !memcmp(sha,"\0\0\0\0\0\0",6)) return;
    if (known && memcmp(sha,gatewayMac,6)) ++changes;
    memcpy(gatewayMac,sha,6);
    known=true;
    const uint8_t vrrp[]={0,0,0x5e,0,1}, hsrp[]={0,0,0x0c,7,0xac};
    virtualKind=!memcmp(sha,vrrp,5) ? 1 :
      (!memcmp(sha,hsrp,5) || (!memcmp(sha,"\x00\x00\x0c\x9f",4) &&
       (sha[4]&0xf0)==0xf0)) ? 2 : 0;
  }

  void group(const ArpPeer &peer,const uint8_t *p,size_t n) {
    if (n<32 || (p[0]!=8 && p[0]!=0x88) || (p[1]&0x4f)!=2 ||
        !(p[4]&1) || memcmp(p+10,peer.ap,6)) return;
    size_t h=p[0]==8 ? 24 : (p[1]&128 ? 30 : 26);
    if (n<h+8 || (h>24 && (p[24]&128))) return;
    const uint8_t *q=p+h;
    const uint8_t bridge[]={1,0x80,0xc2,0,0,0};
    const uint8_t llc[]={0x42,0x42,3,0,0};
    if (!memcmp(p+4,bridge,6) && !memcmp(q,llc,5)) {
      if (q[5]==0 && q[6]==0x80) {++counts.bpdu; ++counts.topology; return;}
      if (n<h+38 || !((q[5]==0 && q[6]==0) ||
          ((q[5]==2 || q[5]==3) && q[6]==2 && n>=h+39))) return;
      ++counts.bpdu;
      if (q[7]&1) ++counts.topology;
      if (rootKnown && memcmp(root,q+8,8)) ++counts.rootChanges;
      memcpy(root,q+8,8);
      rootKnown=true;
      return;
    }
    const uint8_t arp[]={170,170,3,0,0,0,8,6,0,1,8,0,6,4,0};
    if (n>=h+36 && !memcmp(q,arp,15) && (q[15]==1 || q[15]==2)) {
      ++counts.arp;
      if (!memcmp(q+22,&peer.gateway,4) && !memcmp(q+32,&peer.gateway,4))
        ++counts.announcements;
    }
  }
};
