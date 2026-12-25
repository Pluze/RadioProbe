#pragma once
#include "../capture/Window.h"
#include "../capture/Boot.h"
#include <cassert>
#include <cstdint>

namespace window_test {
using namespace raw10;
struct Stub {
  U flags;
  bool saved=false,returned=false;
  bool softwareReset(){return flags&1;}
  bool pendingVerify(){return flags&2;}
  bool primaryVerified(){return flags&4;}
  bool watchdogArmed(){return flags&8;}
  bool isolated(){return flags&16;}
  bool save(){return saved=bool(flags&32);}
  bool capture(){assert(saved);return flags&64;}
  void restore(){assert(saved);saved=false;}
  void returnToPrimary(bool){assert(!saved);returned=true;}
};
inline void check(){
  for(U f=0;f<128;++f){
    Stub s{f};
    volatile Ticket ticket{0x4652414du,~0x4652414du};
    assert(once(ticket,s)==(f==127));
    assert(s.returned && !once(ticket,s));
  }
  for(U bit=0;bit<32;++bit){
    Stub s{127};
    volatile Ticket torn{0x4652414du,~0x4652414du^(1u<<bit)};
    assert(!once(torn,s) && s.returned && torn.magic==0 && torn.inverse==0);
  }
  static U ram[4*bank],source[pairs+128];
  static bool used[4*bank];
  for(U k=0;k<packedVisits;k++)for(U g=0;g<groups;g++){
    U first=block(k,g);
    assert(first>=codeWords && first+5<=4*bank-protectedWords);
    assert(first/bank!=(k%2?1u:2u));
    if(first/bank==1 || first/bank==2)assert(first%bank>=ring);
    for(U i=first;i<first+5;i++){assert(!used[i]);used[i]=true;}
  }
  U seed=17;
  for(U trial=0;trial<100;++trial){
    for(auto &v:source) v=seed=1664525u*seed+1013904223u;
    for(auto &v:ram)v=0xdeadbeef;
    Window w{};
    for(U j=0;j<rounds;++j){
      U src=1+j%2,stop=(j+1)*interval+source[j]%95-47;
      for(U i=w.total;i<stop;i++)ram[src*bank+i%ring]=source[i];
      U old=w.total;
      U owner=j+1==rounds?0:3-src;
      for(U fault=0;fault<5;fault++){
        Window bad=w;
        assert(!bad.accept(fault==4?nullptr:ram,(old+(fault==1))%ring,
                           (stop+200*(fault==3))%ring,fault==0?src:owner,
                           fault==2?163840:160080));
        assert(!bad.accept(ram,old%ring,stop%ring,owner,160080));
        assert(!bad.ready() && bad.visits==j);
      }
      assert(w.accept(ram,old%ring,stop%ring,j+1==rounds?0:3-src,160080));
      assert(w.ready()==(j+1==rounds));
    }
    U index=0;
    for(U k=0;k<rounds;k++)for(U t=0;t<w.lengths[k] && index<pairs;t++){
      U value;
      if(k>=packedVisits)value=ram[(1+k%2)*bank+(w.starts[k]+t)%ring];
      else{
        U q=block(k,t/8)+(t%8)*20/32,r=t*20%32;
        uint64_t v=ram[q];
        if(r>12)v|=uint64_t(ram[q+1])<<32;
        value=U(v>>r);
      }
      assert((value&0xfffff)==(source[index]&0xfffff));
      ++index;
    }
    assert(index==pairs);
    for(U i=0;i<codeWords;i++)assert(ram[i]==0xdeadbeef);
    for(U i=0;i<protectedWords;i++)assert(ram[4*bank-1-i]==0xdeadbeef);
  }
}
}
