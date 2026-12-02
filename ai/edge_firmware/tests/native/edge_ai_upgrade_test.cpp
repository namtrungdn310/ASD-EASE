#include <cassert>
#include <cmath>
#include <cstring>
#include <iostream>

// Các xác suất hồi quy bên dưới thuộc model WESAD gốc.
// Model hybrid mặc định được kiểm riêng trong hybrid_inference_test.cpp.
#ifndef ASD_ENABLE_DEVICE_HYBRID
#define ASD_ENABLE_DEVICE_HYBRID 0
#endif
static_assert(ASD_ENABLE_DEVICE_HYBRID == 0, "Use hybrid_inference_test for the hybrid model");

#include "processing/edge_ai_inference.h"
#include "processing/hr_stability.h"
#include "processing/impact_detector.h"
#include "processing/ppg_beat_tracker.h"

namespace {

MAX30102Data makePpg(uint64_t nowMs, float hr, bool valid = true, bool finger = true,
                     uint32_t beatIntervalMs = 0, float beatPeakToPeak = 0.0f) {
  MAX30102Data d{};
  d.fingerDetected = finger;
  d.contactSettled = finger;
  d.valid = valid;
  d.heartRate = hr;
  d.beatIntervalMs = beatIntervalMs;
  d.beatPeakToPeak = beatPeakToPeak;
  d.heartRateMonotonicMs = nowMs;
  d.hasHeartRateTimestamp = valid;
  d.status = finger ? (valid ? PPGStatus::VALID : PPGStatus::PULSE_ACQUIRING) : PPGStatus::NO_FINGER;
  return d;
}

MPU6050Data makeImu(uint64_t nowMs, float ax = 0.0f, float ay = 0.0f, float az = 9.80665f,
                    float gx = 0.0f, float gy = 0.0f, float gz = 0.0f) {
  MPU6050Data d{};
  d.valid = true;
  d.hasSampleTimestamp = true;
  d.sampleMonotonicMs = nowMs;
  d.gyroCalibrated = true;
  d.ax = ax;
  d.ay = ay;
  d.az = az;
  d.gx_deg = gx;
  d.gy_deg = gy;
  d.gz_deg = gz;
  d.accelMagnitude = std::sqrt(ax * ax + ay * ay + az * az);
  d.status = IMUStatus::VALID;
  return d;
}

GSRData makeGsr(float conductanceUs, uint16_t rawAdc = 1800) {
  GSRData d{};
  d.valid = true;
  d.conductanceCalibrated = true;
  d.conductance_uS = conductanceUs;
  d.rawADC = rawAdc;
  d.status = GSRStatus::VALID;
  return d;
}

void testHrStabilityFilter() {
  asd::HrStabilityFilter filter;
  uint64_t t = 10000;

  // 1. Initial lock requires 3 consistent samples
  filter.update(t, true, true, 78.0f, t);
  assert(!filter.isFreshStable(t));
  t += 1000;
  filter.update(t, true, true, 79.0f, t);
  assert(!filter.isFreshStable(t));
  t += 1000;
  filter.update(t, true, true, 78.5f, t);
  assert(filter.isFreshStable(t));
  assert(std::fabs(filter.stableBpm() - 78.5f) < 0.1f);
  const uint64_t stableBeforeSpike = filter.lastStableAtMs();

  // 2. Sudden upward spike + slow decay back down -> hidden until steady back near baseline
  const float spikeRamp[] = {148.0f, 128.0f, 110.0f, 94.0f};
  for (float v : spikeRamp) {
    t += 1000;
    filter.update(t, true, true, v, t);
    assert(!filter.isFreshStable(t));
    // Anchor timestamp stays on last green point so UI bridges continuously <= 15s
    assert(filter.lastStableAtMs() == stableBeforeSpike);
  }
  // Settles back near 79-80 -> resumes green
  t += 1000;
  filter.update(t, true, true, 80.0f, t);
  t += 1000;
  filter.update(t, true, true, 79.5f, t);
  assert(filter.isFreshStable(t));

  // 3. Sudden downward drop + recovery -> hidden until settled
  const float dropRamp[] = {46.0f, 58.0f, 70.0f};
  for (float v : dropRamp) {
    t += 1000;
    filter.update(t, true, true, v, t);
    assert(!filter.isFreshStable(t));
  }
  t += 1000;
  filter.update(t, true, true, 78.5f, t);
  t += 1000;
  filter.update(t, true, true, 79.0f, t);
  assert(filter.isFreshStable(t));

  // 4. Smooth physiological rise (stress) -> accepted cleanly
  const float smoothRise[] = {82.0f, 85.0f, 88.0f, 91.0f, 94.0f, 97.0f};
  for (float v : smoothRise) {
    t += 1000;
    filter.update(t, true, true, v, t);
    assert(filter.isFreshStable(t));
  }
  std::cout << "[PASS] testHrStabilityFilter\n";
}

void testKalmanHarmonicSawtoothAndMotionGating() {
  asd::HrStabilityFilter filter;
  uint64_t t = 10000;

  // 1. Lock baseline around 72 bpm
  for (int i = 0; i < 4; ++i) {
    t += 1000;
    filter.update(t, true, true, 72.0f, t, 0.0f);
  }
  assert(filter.isFreshStable(t));
  const uint64_t anchorTsBeforeHarmonic = filter.lastStableAtMs();

  // 2. Sustained 8s 2x harmonic lock (150, 149, 148, 147, 148, 149, 150, 148) matching real chart spike
  const float harmonicLock[] = {150.0f, 149.0f, 148.0f, 147.0f, 148.0f, 149.0f, 150.0f, 148.0f};
  for (float v : harmonicLock) {
    t += 1000;
    filter.update(t, true, true, v, t, 0.2f);
    assert(!filter.isFreshStable(t));
    assert(filter.lastStableAtMs() == anchorTsBeforeHarmonic);
    assert(filter.rawFilteredEstimate() < 80.0f);
  }

  // Return to true ~72.5 bpm -> recovers smoothly
  t += 1000;
  filter.update(t, true, true, 73.0f, t, 0.0f);
  t += 1000;
  filter.update(t, true, true, 72.5f, t, 0.0f);
  assert(filter.isFreshStable(t));
  assert(std::fabs(filter.stableBpm() - 72.5f) < 2.0f);

  // 3. Sawtooth jitter (+/- 2.25 bpm/s oscillation: 74.5 <-> 70.0, raw span 4.5 bpm) passes stepTooFast -> Kalman smooths it
  float minKf = 999.0f, maxKf = 0.0f;
  int sawAccepted = 0;
  for (int i = 0; i < 10; ++i) {
    t += 1000;
    const float rawBoundedSaw = (i % 2 == 0) ? 74.5f : 70.0f;
    filter.update(t, true, true, rawBoundedSaw, t, 0.0f);
    if (filter.isFreshStable(t)) {
      ++sawAccepted;
      minKf = std::min(minKf, filter.stableBpm());
      maxKf = std::max(maxKf, filter.stableBpm());
    }
  }
  assert(sawAccepted >= 8);
  assert(maxKf > minKf && (maxKf - minKf) < 3.2f);  // raw peak-to-peak was 4.5 bpm -> damped cleanly by Kalman

  // 4. Adaptive R under high IMU motion attenuates sudden +7 bpm drift far more than still hand
  asd::HrStabilityFilter calmFilter, movingFilter;
  uint64_t tc = 1000;
  for (int i = 0; i < 4; ++i) {
    tc += 1000;
    calmFilter.update(tc, true, true, 75.0f, tc, 0.0f);
    movingFilter.update(tc, true, true, 75.0f, tc, 0.0f);
  }
  for (int i = 0; i < 3; ++i) {
    tc += 1000;
    const float v = 79.0f + 1.5f * static_cast<float>(i);  // 79, 80.5, 82
    calmFilter.update(tc, true, true, v, tc, 0.0f);
    movingFilter.update(tc, true, true, v, tc, 0.90f);
  }
  assert(movingFilter.rawFilteredEstimate() < calmFilter.rawFilteredEstimate() - 1.5f);

  // 5. Brief 7s wrist contact loss after 65 bpm lock -> must NOT re-lock onto 150 bpm harmonic in 4 samples!
  asd::HrStabilityFilter wristMemFilter;
  uint64_t tw = 1000;
  for (int i = 0; i < 4; ++i) {
    tw += 1000;
    wristMemFilter.update(tw, true, true, 65.0f, tw, 0.0f, 0.8f);
  }
  assert(wristMemFilter.isFreshStable(tw));
  for (int i = 0; i < 7; ++i) {
    tw += 1000;
    wristMemFilter.update(tw, false, false, 0.0f, 0, 0.0f, 0.0f);
  }
  for (int i = 0; i < 6; ++i) {
    tw += 1000;
    wristMemFilter.update(tw, true, true, 150.0f, tw, 0.1f, 0.55f);
    assert(!wristMemFilter.isFreshStable(tw));
  }
  // True ~66 bpm returns -> locks quickly in 3 samples
  for (int i = 0; i < 3; ++i) {
    tw += 1000;
    wristMemFilter.update(tw, true, true, 66.0f + 0.1f * i, tw, 0.0f, 0.8f);
  }
  assert(wristMemFilter.isFreshStable(tw));
  assert(std::fabs(wristMemFilter.stableBpm() - 66.2f) < 1.5f);

  // 6. PpgBeatTracker must ignore brief wrist dicrotic/harmonic double peaks over 65 bpm baseline
  asd::PpgBeatTracker bt;
  uint64_t tb = 1000;
  // Simulate ~65 bpm (920 ms period) sine-like PPG @ 50 Hz (20 ms step) for 8s
  for (int i = 0; i < 400; ++i, tb += 20) {
    const float phase = 2.0f * 3.14159265f * (static_cast<float>(i * 20) / 920.0f);
    const uint32_t ir = static_cast<uint32_t>(100000.0f + 220.0f * std::sin(phase));
    bt.update(ir, tb);
  }
  assert(bt.estimate().valid && std::fabs(bt.estimate().bpm - 65.2f) < 4.0f);
  // Inject 2.5s of weak double-frequency wave (400 ms = 150 bpm, vpp ~ 26) -> must NOT unlock to 150 bpm!
  for (int i = 0; i < 125; ++i, tb += 20) {
    const float phase = 2.0f * 3.14159265f * (static_cast<float>(i * 20) / 400.0f);
    const uint32_t ir = static_cast<uint32_t>(100000.0f + 18.0f * std::sin(phase));
    bt.update(ir, tb);
  }
  assert(!bt.estimate().valid || bt.estimate().bpm < 110.0f);

  std::cout << "[PASS] testKalmanHarmonicSawtoothAndMotionGating (sawSpan=" << (maxKf - minKf)
            << ", calm=" << calmFilter.rawFilteredEstimate()
            << ", moving=" << movingFilter.rawFilteredEstimate() << ")\n";
}

void testImpactDetector() {
  asd::ImpactDetector det;
  uint64_t t = 1000;
  // Establish calm gravity baseline @ 50Hz (20ms step)
  for (int i = 0; i < 50; ++i, t += 20) {
    det.update(t, true, 0.0f, 0.0f, 9.80665f);
  }
  assert(det.countWithin(t, 30000) == 0);

  // Single desk slap + rebound within 120ms -> counted ONLY once!
  t += 20; det.update(t, true, 0.0f, 0.0f, 22.0f);
  t += 20; det.update(t, true, 0.0f, 0.0f, 17.0f);
  t += 20; det.update(t, true, 0.0f, 0.0f, 10.0f);
  assert(det.countWithin(t, 30000) == 1);
  assert(det.inSingleImpactTransient(t));
  assert(!det.hasRepeatedImpact(t));

  // Wait past transient and trigger 2 more bangs spaced 600ms apart -> total 3 -> repeatedImpact!
  for (int k = 0; k < 2; ++k) {
    for (int i = 0; i < 30; ++i, t += 20) det.update(t, true, 0.0f, 0.0f, 9.80665f);
    t += 20; det.update(t, true, 0.0f, 0.0f, 23.0f);
    t += 20; det.update(t, true, 0.0f, 0.0f, 9.80665f);
  }
  assert(det.countWithin(t, 30000) == 3);
  assert(det.hasRepeatedImpact(t));
  assert(!det.inSingleImpactTransient(t));

  // clearHistory resets only impact count while keeping IMU gravity baseline intact
  det.clearHistory();
  assert(det.countWithin(t, 30000) == 0);
  assert(!det.hasRepeatedImpact(t));
  t += 20; det.update(t, true, 0.0f, 0.0f, 9.80665f);
  assert(det.countWithin(t, 30000) == 0);
  std::cout << "[PASS] testImpactDetector\n";
}

void testSweatyHandsAndQuietStudyingVsRealStress() {
  asd::EdgeAiInference ai;
  uint64_t t = 1000;

  // Scenario A: Sweaty palms (9.5 uS constant) + quiet studying hand + steady resting HR (76 bpm) for 65s
  for (int sec = 0; sec < 65; ++sec) {
    for (int step = 0; step < 20; ++step) {
      t += 50;
      ai.update(t, makePpg(t, 76.0f), makeImu(t, 0.0f, 0.0f, 9.80665f), makeGsr(9.5f, 1400));
    }
  }
  const auto resCalm = ai.latest();
  assert(resCalm.hasProbability);
  assert(std::strcmp(resCalm.state, "NORMAL") == 0);
  assert(resCalm.tier == asd::EdgeAiInference::StressTier::NONE);
  assert(resCalm.probability <= 0.45f);
  assert(resCalm.edaBaselineUs > 9.0f);

  // Scenario B: Moderate stress (+12 bpm HR mean to ~88 + clear EDA phasic/tonic rise) -> ATTENTION MODERATE in 80%..89.9%
  for (int sec = 0; sec < 65; ++sec) {
    for (int step = 0; step < 20; ++step) {
      t += 50;
      const float wave = (step < 6) ? 1.1f : 0.0f;
      const float g = 9.5f + 0.06f * static_cast<float>(sec) + wave;
      const float hr = 85.0f + 0.12f * static_cast<float>(sec);
      ai.update(t, makePpg(t, hr), makeImu(t, 0.2f, -0.1f, 9.85f), makeGsr(g, 1180));
    }
  }
  const auto resModerate = ai.latest();
  assert(resModerate.hasProbability);
  assert(std::strcmp(resModerate.state, "ATTENTION") == 0);
  assert(resModerate.tier == asd::EdgeAiInference::StressTier::MODERATE);
  assert(!resModerate.teacherAlertTriggered);
  assert(resModerate.probability >= 0.80f && resModerate.probability < 0.90f);

  // Scenario C: Extreme stress (+26 bpm HR surge to 102 + strong EDA surge + phasic peaks) -> HIGH >= 93% + 10s hold triggers alert
  for (int sec = 0; sec < 65; ++sec) {
    for (int step = 0; step < 20; ++step) {
      t += 50;
      const float wave = (step % 6 == 0) ? 2.4f : 0.0f;
      const float g = 11.5f + 0.12f * static_cast<float>(sec) + wave;
      const float hr = 96.0f + 0.18f * static_cast<float>(sec);
      ai.update(t, makePpg(t, hr), makeImu(t, 0.35f, -0.25f, 9.90f), makeGsr(g, 950));
    }
  }
  const auto resExtreme = ai.latest();
  assert(resExtreme.hasProbability);
  assert(std::strcmp(resExtreme.state, "ATTENTION") == 0);
  assert(resExtreme.tier == asd::EdgeAiInference::StressTier::HIGH_STRESS);
  assert(resExtreme.probability >= 0.93f);
  assert(resExtreme.highHoldSeconds >= 10);
  assert(resExtreme.teacherAlertTriggered);
  std::cout << "[PASS] testSweatyHandsAndQuietStudyingVsRealStress (moderate="
            << resModerate.probability << ", extreme=" << resExtreme.probability << ")\n";
}

void testMildSingleChannelDoesNotTriggerAttention() {
  asd::EdgeAiInference ai;
  uint64_t t = 1000;
  for (int sec = 0; sec < 62; ++sec) {
    for (int step = 0; step < 20; ++step) {
      t += 50;
      ai.update(t, makePpg(t, 76.0f), makeImu(t, 0.0f, 0.0f, 9.80665f), makeGsr(2.0f));
    }
  }
  assert(std::strcmp(ai.latest().state, "NORMAL") == 0);

  // Only mild HR uptick (+7 bpm, < +10 bpm) while moving slightly and EDA flat -> capped <= 0.65f (NORMAL)
  for (int sec = 0; sec < 62; ++sec) {
    for (int step = 0; step < 20; ++step) {
      t += 50;
      const float ax = (step % 2 == 0) ? 0.5f : -0.5f;
      ai.update(t, makePpg(t, 83.0f), makeImu(t, ax, 0.0f, 9.80665f), makeGsr(2.05f));
    }
  }
  assert(std::strcmp(ai.latest().state, "NORMAL") == 0);
  assert(ai.latest().probability <= 0.65f);
  std::cout << "[PASS] testMildSingleChannelDoesNotTriggerAttention (prob=" << ai.latest().probability << ")\n";
}

void testRepeatedImpactTriggersAttention() {
  asd::EdgeAiInference ai;
  uint64_t t = 1000;
  for (int sec = 0; sec < 62; ++sec) {
    for (int step = 0; step < 20; ++step) {
      t += 50;
      ai.update(t, makePpg(t, 76.0f), makeImu(t, 0.0f, 0.0f, 9.80665f), makeGsr(2.0f), false, 0);
    }
  }
  assert(std::strcmp(ai.latest().state, "NORMAL") == 0);

  // Repeated desk banging (4 impacts in 30s) + mild arousal
  for (int sec = 0; sec < 12; ++sec) {
    for (int step = 0; step < 20; ++step) {
      t += 50;
      const float az = (step == 0 && sec % 3 == 0) ? 20.0f : 9.80665f;
      ai.update(t, makePpg(t, 82.0f), makeImu(t, 0.1f, 0.1f, az), makeGsr(2.4f), false, 4);
    }
  }
  assert(std::strcmp(ai.latest().state, "ATTENTION") == 0);
  assert(ai.latest().repeatedImpactTriggered);
  std::cout << "[PASS] testRepeatedImpactTriggersAttention\n";
}

}  // namespace

void testUncalibratedGroveGsrSeveritySpread() {
  asd::EdgeAiInference ai;
  uint64_t t = 1000;
  auto makeRawGsr = [](uint16_t rawAdc) {
    GSRData d{};
    d.valid = true;
    d.conductanceCalibrated = false;
    d.rawADC = rawAdc;
    d.status = GSRStatus::VALID;
    return d;
  };

  // Resting baseline around 1550 ADC, HR 84 bpm
  for (int sec = 0; sec < 62; ++sec) {
    for (int step = 0; step < 20; ++step) {
      t += 50;
      ai.update(t, makePpg(t, 84.0f), makeImu(t, 0.0f, 0.0f, 9.80665f), makeRawGsr(1550));
    }
  }
  assert(std::strcmp(ai.latest().state, "NORMAL") == 0);

  // Moderate real-world rise like screenshot: GSR 1550 -> 2250 ADC, HR 84 -> 102 bpm
  for (int sec = 0; sec < 62; ++sec) {
    for (int step = 0; step < 20; ++step) {
      t += 50;
      const uint16_t adc = static_cast<uint16_t>(1550 + (sec * 700) / 62);
      const float hr = 91.0f + 0.18f * static_cast<float>(sec);
      ai.update(t, makePpg(t, hr), makeImu(t, 0.15f, 0.0f, 9.80665f), makeRawGsr(adc));
    }
  }
  const auto res = ai.latest();
  assert(std::strcmp(res.state, "ATTENTION") == 0);
  assert(res.tier == asd::EdgeAiInference::StressTier::MODERATE);
  assert(res.probability >= 0.80f && res.probability < 0.90f);
  std::cout << "[PASS] testUncalibratedGroveGsrSeveritySpread (prob=" << res.probability << ")\n";
}

void testSmoothProbabilityAndCleanAttentionExit() {
  asd::EdgeAiInference ai;
  uint64_t t = 1000;

  // 1. Calm quiet sitting -> well below 0.45 wall (around ~12%-35%, not pinned flat at 0.45)
  for (int sec = 0; sec < 62; ++sec) {
    for (int step = 0; step < 20; ++step) {
      t += 50;
      ai.update(t, makePpg(t, 76.0f), makeImu(t, 0.0f, 0.0f, 9.80665f), makeGsr(2.0f));
    }
  }
  const float calmProb = ai.latest().probability;
  assert(std::strcmp(ai.latest().state, "NORMAL") == 0);
  assert(calmProb < 0.35f);

  // 2. Push into ATTENTION with multi-channel stress
  for (int sec = 0; sec < 62; ++sec) {
    for (int step = 0; step < 20; ++step) {
      t += 50;
      const float wave = (step % 6 == 0) ? 1.5f : 0.0f;
      ai.update(t, makePpg(t, 92.0f), makeImu(t, 0.25f, -0.15f, 9.85f), makeGsr(3.2f + wave));
    }
  }
  assert(std::strcmp(ai.latest().state, "ATTENTION") == 0);
  assert(ai.latest().probability >= 0.80f);

  // 3. Recovery phase: moving hand lightly while HR falls back near baseline -> must NOT stay stuck!
  //    It must drop smoothly <= 0.65 and exit ATTENTION cleanly back to NORMAL.
  for (int sec = 0; sec < 65; ++sec) {
    for (int step = 0; step < 20; ++step) {
      t += 50;
      const float ax = (step % 2 == 0) ? 0.35f : -0.35f;
      ai.update(t, makePpg(t, 78.0f), makeImu(t, ax, 0.1f, 9.80665f, 15.0f, 5.0f, 0.0f), makeGsr(2.05f));
    }
  }
  const auto resRecovered = ai.latest();
  assert(resRecovered.probability <= 0.65f);
  assert(resRecovered.tier == asd::EdgeAiInference::StressTier::NONE);
  assert(std::strcmp(resRecovered.state, "NORMAL") == 0);
  std::cout << "[PASS] testSmoothProbabilityAndCleanAttentionExit (calm=" << calmProb
            << ", recovered=" << resRecovered.probability << ")\n";
}

void testHrvAndGyroscopeIntelligence() {
  asd::EdgeAiInference ai;
  uint64_t t = 1000;

  // Baseline resting: HR 76, high sinusoidal HRV (~50ms RMSSD), strong PPG amp (~1200), low gyro
  for (int sec = 0; sec < 62; ++sec) {
    const uint32_t rr = (sec % 2 == 0) ? 815U : 765U;  // |diff| = 50ms -> RMSSD ~ 50ms
    for (int step = 0; step < 20; ++step) {
      t += 50;
      ai.update(t, makePpg(t, 76.0f, true, true, rr, 1200.0f),
                makeImu(t, 0.0f, 0.0f, 9.80665f, 2.0f, 1.0f, 1.0f), makeGsr(2.0f));
    }
  }
  assert(std::strcmp(ai.latest().state, "NORMAL") == 0);
  assert(ai.latest().rmssdMs > 40.0f);

  // Scenario A: Vigorous wrist movement / walking (gyro ~65 deg/s) raises HR +12 bpm cleanly,
  // HRV stays healthy (~42ms) and EDA stays steady -> stays NORMAL!
  for (int sec = 0; sec < 62; ++sec) {
    const uint32_t rr = (sec % 2 == 0) ? 700U : 658U;
    for (int step = 0; step < 20; ++step) {
      t += 50;
      const float ax = (step % 2 == 0) ? 1.5f : -1.5f;
      ai.update(t, makePpg(t, 88.0f, true, true, rr, 1180.0f),
                makeImu(t, ax, 0.8f, 9.80665f, 52.0f, 35.0f, 20.0f), makeGsr(2.10f));
    }
  }
  assert(std::strcmp(ai.latest().state, "NORMAL") == 0);
  assert(ai.latest().gyroRms >= 50.0f);

  // Scenario B: Real sympathetic stress: mild HR uptick (+8 bpm to 84), but HRV plunges (~14ms RMSSD),
  // vasoconstriction cuts PPG amplitude (1200 -> 650), and EDA shows phasic arousal -> confirms ATTENTION!
  for (int sec = 0; sec < 62; ++sec) {
    const uint32_t rr = (sec % 2 == 0) ? 721U : 707U;  // RMSSD ~ 14ms
    for (int step = 0; step < 20; ++step) {
      t += 50;
      const float wave = (step % 5 == 0) ? 0.55f : 0.0f;
      ai.update(t, makePpg(t, 84.0f, true, true, rr, 650.0f),
                makeImu(t, 0.1f, 0.0f, 9.80665f, 5.0f, 3.0f, 2.0f), makeGsr(2.45f + wave));
    }
  }
  const auto resHrv = ai.latest();
  assert(resHrv.rmssdMs > 0.0f && resHrv.rmssdMs < 20.0f);
  assert(resHrv.vasoRatio < 0.70f);
  assert(std::strcmp(resHrv.state, "ATTENTION") == 0);
  std::cout << "[PASS] testHrvAndGyroscopeIntelligence (hrv=" << resHrv.rmssdMs
            << "ms, vaso=" << resHrv.vasoRatio << ", prob=" << resHrv.probability << ")\n";
}

void testInPlaceResetRestoresCleanCalibrationWithoutStackTemporary() {
  asd::EdgeAiInference ai;
  uint64_t t = 1000;

  for (int sec = 0; sec < 62; ++sec) {
    for (int step = 0; step < 20; ++step) {
      t += 50;
      ai.update(t, makePpg(t, 92.0f, true, true, 650U, 700.0f),
                makeImu(t, 0.25f, -0.15f, 9.85f, 12.0f, 4.0f, 3.0f), makeGsr(3.5f, 1200), false, 3);
    }
  }
  assert(ai.latest().hasProbability);
  assert(ai.latest().windowSeconds == 60);

  ai.reset();
  assert(!ai.latest().hasProbability);
  assert(ai.latest().windowSeconds == 0);
  assert(ai.latest().impacts30s == 0);
  assert(std::strcmp(ai.latest().state, "UNCERTAIN") == 0);

  t += 1000;
  const auto afterOne = ai.update(t, makePpg(t, 76.0f), makeImu(t), makeGsr(2.0f), false, 0);
  assert(!afterOne.hasProbability);
  assert(afterOne.windowSeconds == 1);
  assert(std::strcmp(afterOne.state, "CALIBRATING") == 0);
  std::cout << "[PASS] testInPlaceResetRestoresCleanCalibrationWithoutStackTemporary\n";
}

void testNoFalseNormalOrCalibratingBeforeWristContact() {
  asd::EdgeAiInference ai;
  uint64_t t = 1000;

  // 1. At boot, never worn (even if exposureSettling momentarily true) -> must stay UNCERTAIN immediately!
  for (int sec = 0; sec < 8; ++sec) {
    t += 1000;
    auto noWear = makePpg(t, 0.0f, false, false);
    noWear.exposureSettling = (sec < 2);
    const auto res = ai.update(t, noWear, makeImu(t), makeGsr(2.0f));
    assert(std::strcmp(res.state, "UNCERTAIN") == 0);
    assert(res.windowSeconds == 0);
  }

  // 2. Grazing touch (fingerDetected=true, contactSettled=false, no HR) -> stays UNCERTAIN!
  t += 1000;
  auto graze = makePpg(t, 0.0f, false, true);
  graze.contactSettled = false;
  const auto resGraze = ai.update(t, graze, makeImu(t), makeGsr(2.0f));
  assert(std::strcmp(resGraze.state, "UNCERTAIN") == 0);
  assert(resGraze.windowSeconds == 0);

  // 3. Real settled contact -> starts CALIBRATING cleanly
  t += 1000;
  const auto resWear = ai.update(t, makePpg(t, 76.0f, true, true), makeImu(t), makeGsr(2.0f));
  assert(std::strcmp(resWear.state, "CALIBRATING") == 0);
  assert(resWear.windowSeconds == 1);
  std::cout << "[PASS] testNoFalseNormalOrCalibratingBeforeWristContact\n";
}

void testFiveSecondGracePreservesStateAndProbabilityThenResetsCleanly() {
  asd::EdgeAiInference ai;
  uint64_t t = 1000;

  // Reach active ATTENTION state
  for (int sec = 0; sec < 62; ++sec) {
    for (int step = 0; step < 20; ++step) {
      t += 50;
      const float wave = (step % 6 == 0) ? 1.5f : 0.0f;
      ai.update(t, makePpg(t, 94.0f), makeImu(t, 0.25f, -0.15f, 9.85f), makeGsr(3.4f + wave));
    }
  }
  const float activeProb = ai.latest().probability;
  assert(ai.latest().hasProbability && activeProb >= 0.70f);
  assert(std::strcmp(ai.latest().state, "ATTENTION") == 0);

  // Brief loose contact (3s < 5.2s) -> preserves ATTENTION and last valid probability (no flash to -1 or CALIBRATING)
  for (int sec = 0; sec < 3; ++sec) {
    t += 1000;
    const auto r = ai.update(t, makePpg(t, 0.0f, false, false), makeImu(t), makeGsr(2.0f));
    assert(std::strcmp(r.state, "ATTENTION") == 0);
    assert(r.hasProbability);
    assert(std::fabs(r.probability - activeProb) < 1e-4f);
  }

  // Re-establish contact within 5s -> stays ATTENTION seamlessly without recalibrating
  t += 1000;
  const auto rBack = ai.update(t, makePpg(t, 94.0f), makeImu(t, 0.25f, -0.15f, 9.85f), makeGsr(3.4f));
  assert(std::strcmp(rBack.state, "ATTENTION") == 0);
  assert(rBack.hasProbability);

  // Remove strap for >= 5.2s -> resets window cleanly to UNCERTAIN
  for (int sec = 0; sec < 7; ++sec) {
    t += 1000;
    ai.update(t, makePpg(t, 0.0f, false, false), makeImu(t), makeGsr(2.0f));
  }
  assert(std::strcmp(ai.latest().state, "UNCERTAIN") == 0);
  assert(!ai.latest().hasProbability);
  assert(ai.latest().windowSeconds == 0);
  std::cout << "[PASS] testFiveSecondGracePreservesStateAndProbabilityThenResetsCleanly\n";
}

void testThreeTierHysteresisAndTenSecondHold() {
  using Tier = asd::EdgeAiInference::StressTier;

  // 1. Exact boundary transition rules:
  Tier tier = Tier::NONE;
  tier = asd::EdgeAiInference::evaluateTierTransition(tier, 0.799f);
  assert(tier == Tier::NONE);
  tier = asd::EdgeAiInference::evaluateTierTransition(tier, 0.80f);
  assert(tier == Tier::MODERATE);
  // Hysteresis in MODERATE: 66%..89.9% stays MODERATE
  tier = asd::EdgeAiInference::evaluateTierTransition(tier, 0.72f);
  assert(tier == Tier::MODERATE);
  tier = asd::EdgeAiInference::evaluateTierTransition(tier, 0.651f);
  assert(tier == Tier::MODERATE);
  // <= 65% exits MODERATE -> NONE (NORMAL)
  tier = asd::EdgeAiInference::evaluateTierTransition(tier, 0.65f);
  assert(tier == Tier::NONE);

  // Direct jump NORMAL -> HIGH (>= 90%)
  tier = asd::EdgeAiInference::evaluateTierTransition(tier, 0.90f);
  assert(tier == Tier::HIGH_STRESS);
  // Hysteresis in HIGH: > 85% stays HIGH
  tier = asd::EdgeAiInference::evaluateTierTransition(tier, 0.86f);
  assert(tier == Tier::HIGH_STRESS);
  // HIGH -> MODERATE across 65.1%..85% (including 85% and 74%, no stuck gap!)
  tier = asd::EdgeAiInference::evaluateTierTransition(tier, 0.85f);
  assert(tier == Tier::MODERATE);
  tier = asd::EdgeAiInference::evaluateTierTransition(tier, 0.92f);
  assert(tier == Tier::HIGH_STRESS);
  tier = asd::EdgeAiInference::evaluateTierTransition(tier, 0.74f);
  assert(tier == Tier::MODERATE);
  // Direct drop HIGH -> NONE when <= 65%
  tier = asd::EdgeAiInference::evaluateTierTransition(Tier::HIGH_STRESS, 0.58f);
  assert(tier == Tier::NONE);

  // 2. 10-second continuous HIGH hold counter:
  asd::EdgeAiInference ai;
  uint64_t t = 1000;
  // Establish calm baseline for 60s
  for (int sec = 0; sec < 60; ++sec) {
    for (int step = 0; step < 20; ++step) {
      t += 50;
      ai.update(t, makePpg(t, 75.0f), makeImu(t, 0.0f, 0.0f, 9.80665f), makeGsr(2.0f));
    }
  }
  assert(ai.latest().tier == Tier::NONE);

  // Drive strong stress until tier first enters HIGH
  int enteredAtSec = -1;
  for (int sec = 0; sec < 65; ++sec) {
    for (int step = 0; step < 20; ++step) {
      t += 50;
      const float wave = (step < 6) ? 2.4f : 0.0f;
      ai.update(t, makePpg(t, 106.0f), makeImu(t, 0.35f, -0.25f, 9.90f), makeGsr(5.8f + wave));
    }
    if (ai.latest().tier == Tier::HIGH_STRESS) {
      enteredAtSec = sec;
      break;
    }
  }
  assert(enteredAtSec >= 0);
  assert(ai.latest().highHoldSeconds == 0);
  assert(!ai.latest().teacherAlertTriggered);

  // Hold HIGH for 9 seconds -> not yet triggered
  for (int sec = 1; sec <= 9; ++sec) {
    for (int step = 0; step < 20; ++step) {
      t += 50;
      const float wave = (step < 6) ? 2.4f : 0.0f;
      ai.update(t, makePpg(t, 106.0f), makeImu(t, 0.35f, -0.25f, 9.90f), makeGsr(5.8f + wave));
    }
    assert(ai.latest().tier == Tier::HIGH_STRESS);
    assert(ai.latest().highHoldSeconds == sec);
    assert(!ai.latest().teacherAlertTriggered);
  }

  // 10th second in HIGH -> teacherAlertTriggered becomes true!
  for (int step = 0; step < 20; ++step) {
    t += 50;
    const float wave = (step < 6) ? 2.4f : 0.0f;
    ai.update(t, makePpg(t, 106.0f), makeImu(t, 0.35f, -0.25f, 9.90f), makeGsr(5.8f + wave));
  }
  assert(ai.latest().tier == Tier::HIGH_STRESS);
  assert(ai.latest().highHoldSeconds == 10);
  assert(ai.latest().teacherAlertTriggered);
  std::cout << "[PASS] testThreeTierHysteresisAndTenSecondHold\n";
}

int main() {
  testHrStabilityFilter();
  testKalmanHarmonicSawtoothAndMotionGating();
  testImpactDetector();
  testSweatyHandsAndQuietStudyingVsRealStress();
  testMildSingleChannelDoesNotTriggerAttention();
  testRepeatedImpactTriggersAttention();
  testUncalibratedGroveGsrSeveritySpread();
  testSmoothProbabilityAndCleanAttentionExit();
  testHrvAndGyroscopeIntelligence();
  testInPlaceResetRestoresCleanCalibrationWithoutStackTemporary();
  testNoFalseNormalOrCalibratingBeforeWristContact();
  testFiveSecondGracePreservesStateAndProbabilityThenResetsCleanly();
  testThreeTierHysteresisAndTenSecondHold();
  std::cout << "ALL 13 NATIVE EDGE AI UPGRADE TESTS PASSED!\n";
  return 0;
}
