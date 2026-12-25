#pragma once
namespace raw10 {
// Storage belongs to the boot adapter. An incomplete request never authorizes
// a capture. A normal boot must never re-arm a consumed request.
struct Ticket {
  unsigned magic, inverse;
  bool consume(bool softwareReset, bool pendingVerify, bool primaryVerified,
               bool watchdogArmed, bool isolated) volatile {
    const bool valid=magic==0x4652414du && inverse==~0x4652414du;
    magic=0;
    inverse=0;
    return valid && softwareReset && pendingVerify && primaryVerified &&
           watchdogArmed && isolated;
  }
};
template<class Platform> bool once(volatile Ticket &ticket,Platform &p) {
  bool allowed=ticket.consume(p.softwareReset(),p.pendingVerify(),p.primaryVerified(),
                              p.watchdogArmed(),p.isolated());
  bool ok=false;
  if(allowed && p.save()){
    ok=p.capture();
    p.restore();
  }
  // No success path marks this transient image valid.
  p.returnToPrimary(ok);
  return ok;
}
}
