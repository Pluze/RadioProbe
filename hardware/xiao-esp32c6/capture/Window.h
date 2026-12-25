#pragma once
namespace raw10 {
using U=unsigned;
static_assert(sizeof(U)==4);
constexpr U bank=32768, ring=16384, pairs=160000, interval=16008;
constexpr U groups=2013, local=ring/5;
static_assert(groups*8 >= interval+94);
constexpr U codeWords=48*1024/4, protectedWords=20*1024/4;
constexpr U outerGroups=4*groups-local, firstCapacity=(bank-codeWords)/5;
static_assert(2*outerGroups <= firstCapacity+(bank-protectedWords)/5);
static_assert(interval*10-47 >= pairs);

// Only the inactive bank and the two outside regions may be accessed.
constexpr U beforeBoundary(U src,U g) {
  if(g<local) return local-g;
  if(src==1 && g-local<firstCapacity) return firstCapacity-(g-local);
  return 4*groups-g;
}
constexpr U block(U k,U group) {
  U src=1+k%2,g=k/2*groups+group;
  if(g<local) return src*bank+ring+g*5;
  // Both outer regions are always CPU owned. Spill only whole groups.
  U outer=(src-1)*outerGroups+g-local;
  if(outer<firstCapacity) return codeWords+outer*5;
  return 3*bank+(outer-firstCapacity)*5;
}
inline void pack(U *__restrict d,const U *__restrict s,U groups) {
  while(groups--){
    U a=s[0]&0xfffff,b=s[1]&0xfffff,c=s[2]&0xfffff,e=s[3]&0xfffff;
    U f=s[4]&0xfffff,g=s[5]&0xfffff,h=s[6]&0xfffff,i=s[7]&0xfffff;
    d[0]=a|(b<<20);d[1]=(b>>12)|(c<<8)|(e<<28);
    d[2]=(e>>4)|(f<<16);d[3]=(f>>16)|(g<<4)|(h<<24);
    d[4]=(h>>8)|(i<<12);
    s+=8;d+=5;
  }
}

struct Window {
  U starts[10],lengths[10],visits=0,total=0;
  bool failed=false;
  // first and end are independently measured circular marker edges.
  // Owner zero means stopped. The last two visits stay in their ADC rings.
  bool accept(U *ram,U first,U end,U owner,U cycles) {
    if(failed) return false;
    // A rejected handoff invalidates the whole shot. Never splice a retry.
    failed=true;
    if(!ram) return false;
    U k=visits,src=1+k%2;
    if(k>=10 || first!=total%ring || end>=ring ||
       owner!=(k==9?0:3-src) || cycles<150000 || cycles>=163840) return false;
    U n=(end-first)&(ring-1),target=(k+1)*interval;
    if(total+n+47<target || total+n>target+47 || n>groups*8) return false;
    starts[k]=first; lengths[k]=n;
    if(k<8) {
      U *p=ram+src*bank;
      for(U t=0;t<n;) {
        U at=(first+t)%ring,g=t/8;
        U count=(ring-at)/8;
        if(count>(n-t)/8) count=(n-t)/8;
        U slot=k/2*groups+g;
        U room=beforeBoundary(src,slot);
        if(count>room) count=room;
        if(count){
          pack(ram+block(k,g),p+at,count);
          t+=8*count;
        } else {
          U tail[8]={};
          for(U j=0;j<8 && t+j<n;j++) tail[j]=p[(at+j)%ring];
          pack(ram+block(k,g),tail,1);
          t+=8;
        }
      }
    }
    total+=n; ++visits; failed=false;
    return true;
  }
  bool ready() const {return !failed && visits==10 && total>=pairs;}
};
}
