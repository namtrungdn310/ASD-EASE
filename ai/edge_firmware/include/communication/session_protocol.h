#pragma once
// Logic giao thức độc lập Arduino để chạy đúng cùng mã trong native tests.
#include <ArduinoJson.h>
#include "processing/measurement_quality.h"
#include "processing/model_explanation.h"
#include <array>
#include <cstdint>
#include <deque>
#include <functional>
#include <string>

namespace asd {
constexpr size_t kMaxPayload = 4096;
constexpr uint64_t kMaxInteger = 9007199254740991ULL;
struct Profile {
  uint32_t ppg = 50, imu = 50, gsr = 20;
};
struct Outbound {
  std::string suffix, payload;
  int qos = 1;
  bool retain = false;
};
struct ReadingSnapshot {
  ModelExplanation explanation{};
  bool hasMetricQuality = false;
  MeasurementQuality hrQuality{}, gsrQuality{}, accelerationQuality{}, rotationQuality{};
  uint64_t capturedAtMs = 0;
  float heartRate = 0, gsrDeltaPercent = 0, baselineConductance = 0;
  float movementScore = 0;
  std::array<float, 3> acceleration{}, angularVelocity{};
  uint16_t gsrAdc = 0;
  uint32_t heartRateAgeMs = UINT32_MAX, ppgAgeMs = UINT32_MAX,
           gsrAgeMs = UINT32_MAX, imuAgeMs = UINT32_MAX;
  bool heartRateValid = false, gsrValid = false, gsrReadable = false;
  bool movementValid = false;
  bool imuValid = false;
  bool gsrCalibrating = false, imuCalibrating = false;
  bool hasModelPrediction = false;
  float predictionProbability = -1.0f;
  const char* predictionState = nullptr;
  const char* modelVersion = nullptr;
  uint64_t inferenceSequence = 0, inferenceAtBootMs = 0;
  float rawProbability = -1, calibratedProbability = -1;
  const char* inferenceReason = "NONE";
  const char* featureVersion = "edge-features-v1";
  const char* policyVersion = "edge-policy-v1";
  bool hasAiLifecycle = false;
  uint8_t aiWindowSeconds = 0;
  uint32_t aiNextInferenceMs = 0;
  uint16_t aiGraceRemainingMs = 0;
  uint64_t aiWindowEndBootMs = 0;
  const char* aiTier = "NONE";
  uint8_t aiLifecycleVersion = 2;
  uint64_t aiMeasurementId = 1, hrMeasuredAtBootMs = 0;
  const char* aiMeasurementState = "WAITING";
  const char* aiResetReason = "BOOT";
  int32_t policyProbabilityPpm = -1;
  int8_t modelClass = -1;
};
bool validId(const std::string& value);
bool parseObject(const std::string& wire, JsonDocument& document);
std::string telemetryJson(const ReadingSnapshot& snapshot, uint64_t now,
    uint64_t timestamp, const std::string& device, const std::string& origin,
    const std::string& firmware, const std::string& session);

class SessionProtocol {
 public:
  using IdFactory = std::function<std::string()>;
  using RawStart=std::function<bool(uint64_t,const char*)>;
  using RawStop=std::function<std::string(uint64_t)>;
  void setRawCallbacks(RawStart start,RawStop stop){rawStart_=start;rawStop_=stop;}
  SessionProtocol(std::string device, std::string origin, std::string firmware,
                  std::string boot, Profile profile, IdFactory ids);
  void connected(const std::string& connection, uint64_t now);
  void disconnected();
  void tick(uint64_t now);
  void requestSynchronization(uint64_t now) { nextSync_ = now; }
  void transportPending(size_t count, size_t bytes) { externalCount_ = count; externalBytes_ = bytes; }
  bool receive(const std::string& suffix, const std::string& payload,
               bool retained, uint64_t now);
  bool pop(Outbound& output);
  bool takeAiReset(){bool pending=resetRequested_;resetRequested_=false;return pending;}
  bool resetForNewSubject() const { return resetKind_ == "NEW_SUBJECT"; }
  void completeAiReset(uint64_t measurementId=0);
  bool telemetry(const ReadingSnapshot& snapshot, uint64_t now, Outbound& output) const;
  std::string presence(bool online) const;
  const std::string& state() const { return state_; }
  const std::string& session() const { return session_; }
  uint64_t generation() const { return generation_; }
  uint64_t epoch() const { return epoch_; }
  bool authorized(uint64_t now) const;
  uint32_t rejected() const { return rejected_; }
  uint32_t dropped() const { return dropped_; }
  uint32_t starts() const { return starts_; }
  const std::string& lastError() const { return error_; }
 private:
  struct Cached {
    std::string id, session, action, fingerprint, result, reason, rawSummary;
    uint64_t generation = 0, timestamp = 0;
  };
  void envelope(JsonDocument& document, const char* type) const;
  void appendAck(JsonObject target, const Cached& ack) const;
  void sendAck(const Cached& ack);
  bool command(JsonObjectConst document, uint64_t now);
  bool response(JsonObjectConst document, uint64_t now);
  bool emit(const std::string& suffix, const JsonDocument& document, bool retain = false);
  bool header(JsonObjectConst document) const;
  bool fail(const char* reason);
  bool resetCommand(JsonObjectConst document,uint64_t now);
  std::string resetId_, resetRequest_, appliedResetId_;
  std::string resetKind_="SAME_SUBJECT", appliedResetKind_="SAME_SUBJECT";
  uint64_t appliedMeasurementId_=0;
  bool resetV11_=false;
  bool resetRequested_=false;
  std::string device_, origin_, firmware_, boot_, connection_, request_;
  Profile profile_;
  IdFactory ids_;
  std::string state_ = "IDLE", session_, error_;
  uint64_t epoch_ = 0, generation_ = 0, sentAt_ = 0, confirmedAt_ = 0, nextSync_ = 0;
  bool connected_ = false, synced_ = false, confirmed_ = false, hasRequest_ = false;
  std::array<Cached, 8> cache_{};
  size_t cacheIndex_ = 0, lastIndex_ = 0;
  bool hasAck_ = false;
  uint32_t rejected_ = 0, dropped_ = 0, starts_ = 0;
  size_t outgoingBytes_ = 0;
  size_t externalCount_ = 0, externalBytes_ = 0;
  std::deque<Outbound> outgoing_;
  RawStart rawStart_;RawStop rawStop_;
};
}  // namespace asd
