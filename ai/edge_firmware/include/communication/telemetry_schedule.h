#pragma once
#include <cstdint>

namespace asd {
// Sensing stays independent. Ordinary snapshots remain 1 Hz; a grace boundary
// must not wait behind that clock before a browser can show its actual timer.
class TelemetrySchedule {
 public:
  bool due(uint64_t now, uint64_t capturedAt, uint64_t measurement,
           uint16_t graceRemaining, bool lifecycle) const {
    if (!sent_ || now >= nextMs_) return true;
    if (!lifecycle) return false;
    const bool grace = graceRemaining > 0;
    return measurement != measurement_ || grace != grace_ ||
      (grace && capturedAt + graceRemaining > graceDeadline_ + 250);
  }
  void sent(uint64_t now, uint64_t capturedAt, uint64_t measurement,
            uint16_t graceRemaining) {
    sent_ = true; nextMs_ = now + 1000; measurement_ = measurement;
    grace_ = graceRemaining > 0;
    graceDeadline_ = grace_ ? capturedAt + graceRemaining : 0;
  }
  void reconnect() { sent_ = false; }
 private:
  bool sent_ = false, grace_ = false;
  uint64_t nextMs_ = 0, measurement_ = 0, graceDeadline_ = 0;
};
} // namespace asd
