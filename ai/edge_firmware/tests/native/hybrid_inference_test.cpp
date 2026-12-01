#include <cassert>
#include <cmath>
#include <cstring>
#include <iostream>

#include "processing/edge_ai_inference.h"

namespace {

MAX30102Data makePpg(uint64_t ts, float hr, bool valid = true, bool finger = true,
                     uint32_t rrMs = 0, float amp = 1000.0f) {
  MAX30102Data d{};
  d.valid = true;
  d.fingerDetected = finger;
  d.contactSettled = finger;
  d.wristMotionAllowed = true;
  d.hasSampleTimestamp = true;
  d.sampleMonotonicMs = ts;
  if (valid && hr > 0.0f) {
    d.hasHeartRateTimestamp = true;
    d.heartRateMonotonicMs = ts;
    d.heartRate = hr;
    d.beatIntervalMs = rrMs > 0 ? rrMs : static_cast<uint32_t>(60000.0f / hr);
    d.beatPeakToPeak = amp;
  }
  return d;
}

MPU6050Data makeImu(uint64_t ts, float ax = 0.0f, float ay = 0.0f, float az = 9.80665f,
                    float gx = 0.0f, float gy = 0.0f, float gz = 0.0f) {
  MPU6050Data d{};
  d.valid = true;
  d.status = IMUStatus::VALID;
  d.hasSampleTimestamp = true;
  d.sampleMonotonicMs = ts;
  d.ax = ax;
  d.ay = ay;
  d.az = az;
  d.gyroCalibrated = true;
  d.gx_deg = gx;
  d.gy_deg = gy;
  d.gz_deg = gz;
  return d;
}

GSRData makeRawGsr(uint16_t rawAdc) {
  GSRData d{};
  d.valid = true;
  d.conductanceCalibrated = false;
  d.rawADC = rawAdc;
  d.status = GSRStatus::VALID;
  return d;
}

}  // namespace

int main() {
  static_assert(ASD_ENABLE_DEVICE_HYBRID == 1, "Hybrid mode must be enabled by default");
  asd::EdgeAiInference ai;
  uint64_t t = 1000;

  // 1. Calm resting with uncalibrated Grove GSR (~1550 ADC), HR 76 bpm, minimal motion
  for (int sec = 0; sec < 62; ++sec) {
    for (int step = 0; step < 20; ++step) {
      t += 50;
      ai.update(t, makePpg(t, 76.0f), makeImu(t), makeRawGsr(1550));
    }
  }
  const auto calm = ai.latest();
  assert(calm.hasProbability);
  assert(std::strcmp(calm.modelVersion, "wesad_v1_plus_real_p01_hybrid30_70") == 0);
  assert(std::strcmp(calm.state, "NORMAL") == 0);
  assert(calm.probability < 0.30f);

  // Verify 10-second sliding cadence (must hold before 10s, then update at +10s)
  const float probBeforeStep = calm.probability;
  for (int sec = 0; sec < 5; ++sec) {
    for (int step = 0; step < 20; ++step) {
      t += 50;
      ai.update(t, makePpg(t, 82.0f), makeImu(t, 0.3f, -0.2f, 9.85f), makeRawGsr(1720));
    }
  }
  assert(std::fabs(ai.latest().probability - probBeforeStep) < 1e-6f);
  for (int sec = 0; sec < 5; ++sec) {
    for (int step = 0; step < 20; ++step) {
      t += 50;
      ai.update(t, makePpg(t, 82.0f), makeImu(t, 0.3f, -0.2f, 9.85f), makeRawGsr(1720));
    }
  }
  assert(std::fabs(ai.latest().probability - probBeforeStep) > 1e-4f);

  // 2. Vigorous wrist motion (gyro ~65 deg/s) with healthy HRV -> stays NORMAL (no motion false alert)
  for (int sec = 0; sec < 62; ++sec) {
    const uint32_t rr = (sec % 2 == 0) ? 700U : 658U;
    for (int step = 0; step < 20; ++step) {
      t += 50;
      const float ax = (step % 2 == 0) ? 1.5f : -1.5f;
      ai.update(t, makePpg(t, 88.0f, true, true, rr, 1180.0f),
                makeImu(t, ax, 0.8f, 9.80665f, 52.0f, 35.0f, 20.0f), makeRawGsr(1570));
    }
  }
  const auto activeRes = ai.latest();
  assert(std::strcmp(activeRes.state, "NORMAL") == 0);

  // 3. Multi-channel uncalibrated Grove GSR + HR elevation -> triggers ATTENTION
  for (int sec = 0; sec < 62; ++sec) {
    for (int step = 0; step < 20; ++step) {
      t += 50;
      const uint16_t adc = static_cast<uint16_t>(1550 + (sec * 700) / 62);
      const float hr = 91.0f + 0.18f * static_cast<float>(sec);
      ai.update(t, makePpg(t, hr), makeImu(t, 0.15f, 0.0f, 9.80665f), makeRawGsr(adc));
    }
  }
  const auto stressRes = ai.latest();
  assert(std::strcmp(stressRes.state, "ATTENTION") == 0);
  assert(stressRes.probability >= 0.70f);

  // 4. Clean recovery back to NORMAL below hysteresis exit (< 0.55)
  for (int sec = 0; sec < 65; ++sec) {
    for (int step = 0; step < 20; ++step) {
      t += 50;
      ai.update(t, makePpg(t, 76.0f), makeImu(t), makeRawGsr(1560));
    }
  }
  const auto recovered = ai.latest();
  assert(std::strcmp(recovered.state, "NORMAL") == 0);
  assert(recovered.probability < 0.55f);

  std::cout << "[PASS] hybrid_inference_test (calm=" << calm.probability
            << ", active=" << activeRes.probability
            << ", stress=" << stressRes.probability
            << ", recovered=" << recovered.probability << ")\n";
  return 0;
}
