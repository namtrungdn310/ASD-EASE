// Characterize isolated benchmark headers. This does not certify a candidate
// for production: signal/reference and negative controls are scored separately.
#include "processing/ppg_beat_tracker.h"
#include "processing/hr_stability.h"
#include <cassert>
#include <cmath>
#include <iostream>

int main() {
  asd::PpgBeatTracker tracker;
  uint64_t previous = 0;
  unsigned validPolls = 0, timestampChanges = 0;
  for (uint64_t t = 1000; t < 31000; t += 20) {
    const double phase = (t - 1000) * 2.0 * 3.141592653589793 * 75.0 / 60000.0;
    const auto& estimate = tracker.update(static_cast<uint32_t>(10000 + 150 * std::sin(phase)), t);
    if (t >= 11000 && estimate.valid) {
      ++validPolls;
      if (estimate.measuredAtMs != previous) ++timestampChanges;
      previous = estimate.measuredAtMs;
    }
  }
  assert(validPolls > 950);
#ifdef RR_CLOCK_FIXED
  // Twenty seconds at 75 BPM contains about 25 accepted RR intervals.
  assert(timestampChanges >= 23 && timestampChanges <= 27);
#else
  // Characterization of the existing per-PPG timestamp renewal bug.
  assert(timestampChanges == validPolls);
#endif
  tracker.update(10000, 32000); // A sample gap must invalidate the old estimate.
  assert(!tracker.estimate().valid);
  tracker.reset();
  for (uint64_t t = 1000; t < 21000; t += 20) tracker.update(10000, t);
  assert(!tracker.estimate().valid);

  asd::HrStabilityFilter filter;
  for (uint64_t t : {1000ULL, 2000ULL, 3000ULL}) filter.update(t, true, true, 80, t);
  assert(filter.isFreshStable(3000));
  const auto acceptedAt = filter.lastStableAtMs();
  const auto bpm = filter.stableBpm();
  filter.update(3020, true, false, 0, 0);
#ifdef HR_CACHE_RETAIN
  assert(filter.isFreshStable(3020));
#else
  assert(!filter.isFreshStable(3020));
#endif
  filter.update(3040, true, true, 80, 3000); // Polling the same estimate is not a new RR.
  assert(filter.lastStableAtMs() == acceptedAt && filter.stableBpm() == bpm);
  filter.update(6001, true, false, 0, 0);
  assert(!filter.isFreshStable(6001)); // No extension of the original 3s lease.

  filter.reset();
  for (uint64_t t : {1000ULL, 2000ULL, 3000ULL}) filter.update(t, true, true, 80, t);
  filter.update(3020, false, false, 0, 0);
  assert(!filter.isFreshStable(3020)); // No cached green HR without contact.
  filter.reset();
  assert(!filter.isFreshStable(4000));
  std::cout << "PASS: clock_changes=" << timestampChanges << "/" << validPolls
            << ", flat/gap/reset, original lease and no-contact behavior\n";
}
