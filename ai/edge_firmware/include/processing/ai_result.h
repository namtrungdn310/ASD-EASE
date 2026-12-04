#pragma once
#include <cstdint>
#include "processing/model_explanation.h"
namespace asd {
enum class AiStressTier : uint8_t { NONE=0, MODERATE=1, HIGH_STRESS=2 };
inline const char* stressTierName(AiStressTier tier){
  return tier==AiStressTier::HIGH_STRESS?"HIGH":tier==AiStressTier::MODERATE?"MODERATE":"NONE";
}
struct AiInferenceResult {
    ModelExplanation explanation{};
    uint64_t inferenceSequence = 0;
    uint64_t evaluatedAtBootMs = 0;
    float calibratedProbability = -1.0f;
    const char* featureVersion = "edge-features-v1";
    const char* policyVersion = "edge-policy-v1";
    const char* reasonCode = "NONE";
    bool available = false;
    bool hasProbability = false;
    float probability = -1.0f;
    float logit = 0.0f;
    uint8_t windowSeconds = 0;
    uint32_t nextInferenceMs = 0;
    uint16_t graceRemainingMs = 0;
    uint64_t windowEndBootMs = 0;
    uint64_t measurementId = 1, hrMeasuredAtBootMs = 0;
    const char* measurementState = "WAITING";
    const char* resetReason = "BOOT";
    int32_t policyProbabilityPpm = -1;
    int8_t modelClass = -1;
    uint32_t lastUpdateUs = 0, maxUpdateUs = 0;
    const char* state = "UNCERTAIN";
    AiStressTier tier = AiStressTier::NONE;
    uint8_t highHoldSeconds = 0;
    bool teacherAlertTriggered = false;
    const char* modelVersion = "none";
    float rawProbability = -1.0f;
    float edaBaselineUs = 1.9574f;
    float restingHrBpm = 75.0f;
    float rmssdMs = -1.0f;
    float restingRmssdMs = -1.0f;
    float gyroRms = 0.0f;
    float vasoRatio = 1.0f;
    bool quietHandGuarded = false;
    bool repeatedImpactTriggered = false;
    uint8_t impacts30s = 0;
  };

} // namespace asd
