#pragma once
#include "board_config.h"
#include "processing/measurement_quality.h"
#include "EMA.h"
#include "processing/sensor_math.h"
#include <array>
#include <esp_adc_cal.h>

// =============================================================================
// GSR — đọc ADC mô-đun điện da
// =============================================================================

struct GSRData {
  uint64_t sampleMonotonicMs = 0;
  uint32_t sampleUpdatedAtMs = 0;
  bool hasSampleTimestamp = false;
  bool voltageCalibrated = false;
  bool conductanceCalibrated = false;
  uint16_t  rawADC                 = 0;
  uint32_t  rawVoltage_mV          = 0;       // Điện áp thô quy đổi từ ADC (mV)
  float     rawVoltage             = 0.0f;    // Điện áp thô (V)
  float     rawConductance_uS      = 0.0f;    // Độ dẫn da thô chưa lọc (µS)

  uint32_t  voltage_mV             = 0;       // Điện áp sau lọc EMA (mV)
  float     voltage                = 0.0f;    // Điện áp sau lọc EMA (V)
  float     resistance             = 0.0f;    // Trở kháng da (Ω)
  float     conductance_uS         = 0.0f;    // Độ dẫn da Conductance sau lọc EMA (µS)
  float     baselineVoltage_mV     = 0.0f;    // Baseline điện áp phiên đo (mV)
  float     baselineConductance_uS = 0.0f;    // Baseline độ dẫn phiên đo (µS)
  float     deltaConductance_uS    = 0.0f;    // Độ lệch độ dẫn so với baseline (µS)
  float     percentChange          = 0.0f;    // % thay đổi so với baseline (%)
  GSRStatus status                 = GSRStatus::DISCONNECTED;
  bool      thresholdExceeded      = false;   // Ngưỡng kỹ thuật, không phải xác nhận SCR
  bool      valid                  = false;
};

class GSRSensor {
 public:
  Availability begin();
  GSRData      read();
  bool isReady() const { return ready_; }
  GSRStatus getStatus() const { return status_; }
  void resetBaseline();
  asd::MeasurementQuality signalQuality(uint64_t now) const { return quality_.evaluate(now, 20); }

 private:
  asd::QualityWindow quality_;
  bool          ready_               = false;
  int           pin_                 = PIN_GSR_ADC;
  GSRStatus     status_              = GSRStatus::DISCONNECTED;

  asd::VoltageBaseline baseline_{GSR_CALIBRATION_TIME_MS};
  esp_adc_cal_characteristics_t adcCalibration_{};
  bool voltageCalibrated_ = false;

  // Bộ lọc EMA & Trung vị 5 mẫu chống nhiễu ADC răng cưa và độ dẫn
  static constexpr size_t kAdcMedianWindow = 5;
  std::array<uint16_t, kAdcMedianWindow> adcMedianBuf_{};
  size_t        adcMedianHead_       = 0;
  size_t        adcMedianCount_      = 0;
  float         adcEma_              = 0.0f;
  bool          adcEmaInitialized_   = false;
  EMA           voltageFilter_{GSR_EMA_ALPHA_VOLTAGE};
  EMA           conductanceFilter_{GSR_EMA_ALPHA_CONDUCTANCE};
};
