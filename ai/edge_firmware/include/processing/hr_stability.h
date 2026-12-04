#pragma once

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>

namespace asd {

// =============================================================================
// Bộ lọc HR đa tầng: Median(5) + Gated Adaptive 1D Kalman + EMA + Wrist Memory
// dùng chung cho biểu đồ Web ("Nhịp tim ước tính") và đầu vào AI 36 đặc trưng:
// - Lưu nhớ mốc nhịp nghỉ (savedAnchorBpm_) qua các đợt hở tay/tín hiệu yếu < 30s
//   trên cổ tay để khi có xung lại không khóa nhầm ngay lên harmonic 150-175 bpm.
// - Bội/nửa nhịp cần bằng chứng liên tục theo thời gian, không đếm số lần poll.
// - Kết hợp Trung vị 5 mẫu sạch + Kalman 1D thích nghi cả IMU motion và PPG SQI.
// - Khi tạm ẩn nhịp nhiễu (vẫn đeo tay), giữ mốc lastStableAtMs_ <= 15s
//   để biểu đồ Frontend nối liền bằng nét vàng đứt đoạn.
// =============================================================================
class HrStabilityFilter {
 public:
  void reset() { *this = HrStabilityFilter{}; }

  void update(uint64_t nowMs, bool fingerDetected, bool rawValid, float rawBpm,
              uint64_t rawMeasuredAtMs, float motionLevel = 0.0f, float signalQuality = 1.0f) {
    if (!fingerDetected) {
      if (noFingerSinceMs_ == 0) {
        noFingerSinceMs_ = nowMs;
      }
      const uint64_t lostMs = (nowMs >= noFingerSinceMs_) ? (nowMs - noFingerSinceMs_) : 0;
      if (lostMs >= kAnchorMemoryMs) {
        reset();
      } else if (lostMs >= kNoContactResetMs) {
        // Mất tiếp xúc ngắn trên cổ tay (5..30s): xóa trạng thái hiện thời nhưng giữ nhớ priorAnchorBpm_
        const float remembered = hasAnchor_ ? kfX_ : (hasPriorAnchor_ ? priorAnchorBpm_ : 0.0f);
        const bool hadMemory = hasAnchor_ || hasPriorAnchor_;
        const uint64_t memSince = hasAnchor_ ? noFingerSinceMs_ : priorAnchorSinceMs_;
        reset();
        if (hadMemory && remembered >= 45.0f && remembered <= 120.0f) {
          hasPriorAnchor_ = true;
          priorAnchorBpm_ = remembered;
          priorAnchorSinceMs_ = memSince;
        }
      } else {
        freshStable_ = false;
      }
      return;
    }
    noFingerSinceMs_ = 0;
    if (hasPriorAnchor_ && nowMs >= priorAnchorSinceMs_ && (nowMs - priorAnchorSinceMs_) >= kAnchorMemoryMs) {
      hasPriorAnchor_ = false;
    }

    if (!rawValid || !std::isfinite(rawBpm) || rawBpm < 40.0f || rawBpm > 200.0f ||
        rawMeasuredAtMs == 0) {
      freshStable_ = false;
      return;
    }

    if (rawMeasuredAtMs > nowMs || rawMeasuredAtMs < lastProcessedRawMs_) return;
    if (rawMeasuredAtMs == lastProcessedRawMs_) {
      // Không có mẫu mới từ driver: giữ trạng thái freshStable_ trong hạn 3s
      if (freshStable_ && (nowMs < lastStableAtMs_ || (nowMs - lastStableAtMs_) > kFreshMaxAgeMs)) {
        freshStable_ = false;
      }
      return;
    }

    const float dtSec = (lastProcessedRawMs_ > 0 && rawMeasuredAtMs > lastProcessedRawMs_)
                            ? std::max(0.05f, std::min(30.0f, static_cast<float>(rawMeasuredAtMs - lastProcessedRawMs_) / 1000.0f))
                            : 1.0f;
    lastProcessedRawMs_ = rawMeasuredAtMs;

    if (!hasAnchor_) {
      // Nếu vừa tái tiếp xúc cổ tay < 30s mà tín hiệu nhảy thẳng lên vùng harmonic cao (>=120 & >=1.55x nền cũ),
      // bắt buộc giữ ổn định >= 10 mẫu hẹp thay vì 3 mẫu để tránh khóa nhầm 150-175 bpm.
      const bool suspiciousRestartHarmonic =
          hasPriorAnchor_ && rawBpm >= 120.0f && (rawBpm >= 1.55f * priorAnchorBpm_);
      const size_t reqLockCount = suspiciousRestartHarmonic ? 10U : 3U;

      if (candCount_ == 0 ||
          (std::fabs(rawBpm - prevRawBpm_) <= 6.0f * dtSec && std::fabs(rawBpm - prevRawBpm_) <= 8.0f)) {
        pushCandidate(rawBpm);
      } else {
        candCount_ = 0;
        pushCandidate(rawBpm);
      }
      prevRawBpm_ = rawBpm;

      if (candCount_ >= reqLockCount && candidateSpan(reqLockCount) <= (suspiciousRestartHarmonic ? 6.0f : 10.0f)) {
        hasAnchor_ = true;
        hasPriorAnchor_ = false;
        anchorBpm_ = candidateMean(reqLockCount);
        kfX_ = rawBpm;
        kfP_ = 4.0f;
        pushRawHistory(rawBpm);
        stableBpm_ = kfX_;
        lastStableAtMs_ = rawMeasuredAtMs;
        freshStable_ = true;
        harmonicRejectStreak_ = 0;
        shiftStreak_ = 0;
      } else {
        freshStable_ = false;
      }
      return;
    }

    // Bước dự báo Kalman (Predict) & thích nghi phương sai đo R theo cả IMU motion và PPG SQI
    const float pPred = std::min(kKalmanMaxVar, kfP_ + kKalmanProcessVarPerSec * dtSec);
    // Predict advances uncertainty even when a measurement is rejected. Advancing
    // the clock without P froze recovery confidence after a noisy interval.
    kfP_ = pPred;
    const float clampedMotion = std::max(0.0f, std::min(1.0f, motionLevel));
    const float clampedSqi = std::max(0.35f, std::min(1.0f, signalQuality));
    const float motionMult = 1.0f + 8.0f * clampedMotion * clampedMotion;
    const float sqiMult = 1.0f / (clampedSqi * clampedSqi);
    const float rMeas = kKalmanBaseMeasVar * motionMult * sqiMult;
    const float innovStd = std::sqrt(pPred + rMeas);

    const float stepDiff = std::fabs(rawBpm - prevRawBpm_);
    const float ratePerSec = stepDiff / dtSec;
    const float kfDiff = std::fabs(rawBpm - kfX_);
    const float ratio = (kfX_ >= 40.0f) ? (rawBpm / kfX_) : 1.0f;
    prevRawBpm_ = rawBpm;

    // 1. Cổng Harmonic: khóa chặn nhảy bội đôi trên cổ tay (kể cả khi lệch 1.6x..2.4x ở vùng >= 120 bpm)
    const bool highHarmonicBand = (rawBpm >= 120.0f && kfX_ <= 105.0f && ratio >= 1.60f && ratio <= 2.40f);
    const bool classicHarmonicBand = (ratio >= 1.72f && ratio <= 2.30f) || (ratio >= 0.43f && ratio <= 0.58f);
    const bool isHarmonicOutlier = (highHarmonicBand || classicHarmonicBand) && (kfDiff > 22.0f);
    if (isHarmonicOutlier) {
      if (!harmonicRejectStreak_) harmonicSinceMs_ = rawMeasuredAtMs;
      if (harmonicRejectStreak_ < 65535) ++harmonicRejectStreak_;
      // Reject brief harmonic bursts; sustained evidence has a bounded recovery
      // time regardless of RR cadence. No range prior forces a resting HR.
      if (rawMeasuredAtMs - harmonicSinceMs_ >= 12000 && harmonicRejectStreak_ >= 4 &&
          candCount_ >= 4 && candidateSpan(4) <= 4.0f && stepDiff <= 2.5f) {
        reanchorKalman(rawBpm, rawMeasuredAtMs);
        pushRawHistory(rawBpm);
        return;
      }
      if (stepDiff <= 5.0f) {
        pushCandidate(rawBpm);
      } else {
        candCount_ = 0;
        shiftStreak_ = 0;
        harmonicSinceMs_ = rawMeasuredAtMs;
      }
      freshStable_ = false;
      return;
    }
    harmonicRejectStreak_ = 0;
    harmonicSinceMs_ = 0;

    // 2. Chặn bước nhảy tốc độ phi sinh lý hoặc gai lệch hẳn khỏi Kalman + trung vị sạch
    const float medClean = rawMedian();
    const float medDiff = std::fabs(rawBpm - medClean);
    const bool stepTooFast = (ratePerSec > 5.0f) || (stepDiff > 9.0f);
    const float gateThreshold = std::max(14.0f, 3.8f * innovStd);
    const bool innovationTooLarge = (kfDiff > gateThreshold) && (medDiff > 10.0f || kfDiff > 20.0f);

    if (stepTooFast || innovationTooLarge) {
      if (!stepTooFast && candCount_ > 0 && std::fabs(rawBpm - candVals_[candCount_ - 1]) <= 4.0f) {
        pushCandidate(rawBpm);
        if (shiftStreak_ < 65535) ++shiftStreak_;
        if (shiftStreak_ >= 4 && rawMeasuredAtMs - shiftSinceMs_ >= 4000 &&
            candCount_ >= 4 && candidateSpan(4) <= 6.0f) {
          reanchorKalman(candidateMean(4), rawMeasuredAtMs);
          pushRawHistory(rawBpm);
          return;
        }
      } else {
        candCount_ = 0;
        shiftStreak_ = 0;
        shiftSinceMs_ = rawMeasuredAtMs;
        // Keep the first candidate of a coherent new level. Previously a large
        // innovation with an empty candidate set could never build recovery.
        pushCandidate(rawBpm);
      }
      freshStable_ = false;
      return;
    }

    // 3. Mẫu hợp lệ -> lọc Trung vị (5 mẫu sạch) + Kalman 1D + EMA
    pushRawHistory(rawBpm);
    pushCandidate(rawBpm);
    shiftStreak_ = 0;
    shiftSinceMs_ = 0;

    const bool nearCurrentEstimate = (kfDiff <= 14.0f) && (candCount_ >= 2) && (candidateSpan(2) <= 8.0f);
    const bool sustainedSmoothShift = (candCount_ >= 4) && (candidateSpan(4) <= 8.0f);
    if (nearCurrentEstimate || sustainedSmoothShift) {
      const float med5 = recentCleanMedian(5);
      // Pha 70% mẫu mới + 30% trung vị sạch (tuy nhiên vẫn giữ bám xu hướng mượt khi stress tăng dần)
      const float fusedMeas = (medCount() >= 3) ? (0.70f * rawBpm + 0.30f * med5) : rawBpm;
      const float kGain = pPred / (pPred + rMeas);
      kfX_ = kfX_ + kGain * (fusedMeas - kfX_);
      kfP_ = std::max(1.0f, (1.0f - kGain) * pPred);

      anchorBpm_ = 0.85f * anchorBpm_ + 0.15f * kfX_;
      stableBpm_ = kfX_;
      lastStableAtMs_ = rawMeasuredAtMs;
      freshStable_ = true;
      return;
    }

    // Đang quá độ hồi phục sau gai/tụt -> tạm ẩn nét xanh chờ ổn định 2 nhịp
    freshStable_ = false;
  }

  bool isFreshStable(uint64_t nowMs) const {
    return freshStable_ && lastStableAtMs_ > 0 && nowMs >= lastStableAtMs_ &&
           (nowMs - lastStableAtMs_) <= kFreshMaxAgeMs;
  }

  float stableBpm() const { return stableBpm_; }
  float rawFilteredEstimate() const { return kfX_; }
  uint64_t lastStableAtMs() const { return lastStableAtMs_; }
  float anchorBpm() const { return anchorBpm_; }
  bool hasAnchor() const { return hasAnchor_; }

 private:
  static constexpr uint64_t kFreshMaxAgeMs = 3000ULL;
  static constexpr uint64_t kNoContactResetMs = 5000ULL;
  static constexpr uint64_t kAnchorMemoryMs = 30000ULL;
  static constexpr size_t kRawHistMax = 7;
  static constexpr size_t kCandMax = 10;

  // Tham số Kalman 1D mượt hơn cho cổ tay: Q = (1.6 bpm/s)^2, R_base = (2.7 bpm)^2
  static constexpr float kKalmanProcessVarPerSec = 2.56f;
  static constexpr float kKalmanBaseMeasVar = 7.29f;
  static constexpr float kKalmanMaxVar = 36.0f;

  void reanchorKalman(float bpm, uint64_t measuredAtMs) {
    kfX_ = bpm;
    kfP_ = 6.25f;
    anchorBpm_ = bpm;
    stableBpm_ = kfX_;
    lastStableAtMs_ = measuredAtMs;
    freshStable_ = true;
    harmonicRejectStreak_ = 0;
    shiftStreak_ = 0;
  }

  void pushRawHistory(float v) {
    rawHist_[rawHead_] = v;
    rawHead_ = (rawHead_ + 1) % kRawHistMax;
    if (rawCount_ < kRawHistMax) ++rawCount_;
  }

  size_t medCount() const { return rawCount_; }

  float rawMedian() const { return recentCleanMedian(kRawHistMax); }

  float recentCleanMedian(size_t maxSamples) const {
    const size_t n = std::min(rawCount_, maxSamples);
    if (n == 0) return kfX_;
    std::array<float, kRawHistMax> tmp{};
    for (size_t i = 0; i < n; ++i) {
      const size_t idx = (rawHead_ + kRawHistMax - 1 - i) % kRawHistMax;
      tmp[i] = rawHist_[idx];
    }
    std::sort(tmp.begin(), tmp.begin() + n);
    return tmp[n / 2];
  }

  void pushCandidate(float v) {
    if (candCount_ < kCandMax) {
      candVals_[candCount_++] = v;
    } else {
      for (size_t i = 1; i < kCandMax; ++i) candVals_[i - 1] = candVals_[i];
      candVals_[kCandMax - 1] = v;
    }
  }

  float candidateSpan(size_t count) const {
    const size_t n = std::min(count, candCount_);
    if (n == 0) return 0.0f;
    float lo = candVals_[candCount_ - n], hi = lo;
    for (size_t i = candCount_ - n + 1; i < candCount_; ++i) {
      if (candVals_[i] < lo) lo = candVals_[i];
      if (candVals_[i] > hi) hi = candVals_[i];
    }
    return hi - lo;
  }

  float candidateMean(size_t count) const {
    const size_t n = std::min(count, candCount_);
    if (n == 0) return kfX_;
    float sum = 0.0f;
    for (size_t i = candCount_ - n; i < candCount_; ++i) sum += candVals_[i];
    return sum / static_cast<float>(n);
  }

  std::array<float, kRawHistMax> rawHist_{};
  size_t rawHead_ = 0, rawCount_ = 0;
  std::array<float, kCandMax> candVals_{};
  size_t candCount_ = 0;

  bool hasAnchor_ = false;
  bool hasPriorAnchor_ = false;
  bool freshStable_ = false;
  float anchorBpm_ = 75.0f;
  float priorAnchorBpm_ = 75.0f;
  float kfX_ = 75.0f;
  float kfP_ = 6.25f;
  float stableBpm_ = 0.0f;
  float prevRawBpm_ = 0.0f;
  uint16_t harmonicRejectStreak_ = 0;
  uint16_t shiftStreak_ = 0;
  uint64_t harmonicSinceMs_ = 0;
  uint64_t shiftSinceMs_ = 0;
  uint64_t lastProcessedRawMs_ = 0;
  uint64_t lastStableAtMs_ = 0;
  uint64_t noFingerSinceMs_ = 0;
  uint64_t priorAnchorSinceMs_ = 0;
};

}  // namespace asd
