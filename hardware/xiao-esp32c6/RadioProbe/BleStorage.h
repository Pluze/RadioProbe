#pragma once
#include "Advertisements.h"
#include <array>
#include <variant>

// GAP sends only one kind of report at a time. Select the buffer while
// idle, before configuring the controller. Capacity is unchanged per job.
struct ExtendedReport {
  uint8_t addr[6], type, sid, primary, secondary, status, len;
  uint16_t event;
  int8_t peak;
  uint32_t count, first, last;
  uint8_t data[251];
};

struct TrendReport {
  uint8_t addr[6];
  int8_t peak[8];
  unsigned reports;
  uint32_t first, last, sumSquares;
};

using LegacyReports = Observations<128>;
using ExtendedReports = std::array<ExtendedReport, 96>;
using TrendReports = std::array<TrendReport, 96>;
using BleStorage = std::variant<LegacyReports, ExtendedReports, TrendReports>;

// Only the last complete extended scan can authorize a tag lookup.
// Retain only eligible addresses and their types outside the shared buffer.
struct PeerList {
  struct Entry { uint8_t addr[6], type; };
  std::array<Entry, std::tuple_size_v<ExtendedReports>> entries;
  size_t size = 0;
  void remember(const ExtendedReport &report) {
    if (!(report.event & 1) || report.type > 1 || size >= entries.size()) return;
    Entry &peer = entries[size++];
    memcpy(peer.addr, report.addr, sizeof(peer.addr));
    peer.type = report.type;
  }
};

struct Job;
void recordLegacy(LegacyReports &reports, const uint8_t *addr, uint8_t event,
                  const uint8_t *data, uint8_t len, int rssi);
bool legacyResults(const Job &job, uint32_t &dropped, const LegacyReports &reports);
