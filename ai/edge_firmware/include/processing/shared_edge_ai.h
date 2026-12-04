#pragma once
#include "processing/ai_result.h"
#include "GSRSensor.h"
#include "MAX30102Sensor.h"
#include "MPU6050Sensor.h"
#include "processing/shared_features.h"
#include "shared_model_active.h"
#include "processing/shared_model_explanation.h"
#include "processing/alert_policy.h"

namespace asd {
// Keep the existing wear/HR lifecycle around the shared32 numerical pipeline.
// Missing HR samples stay missing; UI grace never becomes a fresh observation.
class SharedEdgeAiInference {
 public:
  using Result=AiInferenceResult;
  static constexpr uint16_t kGraceMs=5200;
  void recordTiming(uint32_t elapsedUs){
    result_.lastUpdateUs=elapsedUs;
    result_.maxUpdateUs=std::max(result_.maxUpdateUs,elapsedUs);
  }
  void reset(const char* reason="OPERATOR"){clearWindow(false,reason);}

  const Result& update(uint64_t now,const MAX30102Data& ppg,const MPU6050Data& imu,
                       const GSRData& gsr,bool=false,uint8_t=0){
    configure();
    result_.hrMeasuredAtBootMs=ppg.hasHeartRateTimestamp?ppg.heartRateMonotonicMs:0;
    const auto fresh=[now](bool has,uint64_t measured,uint64_t ttl){
      return has && now>=measured && now-measured<=ttl;
    };
    const bool ppgFresh=fresh(ppg.hasSampleTimestamp,ppg.sampleMonotonicMs,1000);
    const bool contact=ppgFresh && (ppg.fingerDetected || (started_ && ppg.exposureSettling));
    const bool hr=ppgFresh && ppg.fingerDetected &&
      fresh(ppg.hasHeartRateTimestamp,ppg.heartRateMonotonicMs,3000) &&
      std::isfinite(ppg.heartRate) && ppg.heartRate>=20 && ppg.heartRate<=240;
    if(hr){haveHr_=true;lastHrMs_=ppg.heartRateMonotonicMs;}
    const bool activeHr=haveHr_ && now>=lastHrMs_ && now-lastHrMs_<=15000;
    const bool sensorsCalibrating=imu.status==IMUStatus::CALIBRATING || gsr.status==GSRStatus::CALIBRATING;

    // Contact/grace is authoritative even when no browser is connected.
    // Check expiry before accepting recovery, so a late poll cannot reuse a
    // previous person's window after the full grace duration elapsed.
    if(gracing_ && now>=graceSinceMs_ && now-graceSinceMs_>=kGraceMs){
      const bool waitFresh=graceNeedsFreshHr_ || (haveHr_ && !activeHr);
      clearWindow(waitFresh,graceNeedsFreshHr_?"HR_EXPIRED":"WEAR_LOST");
      return result_;
    }
    if(!started_){
      if(!contact || (waitFreshHr_ && !hr) || (!ppg.contactSettled && !hr))return result_;
      started_=true;startedAtMs_=now;waitFreshHr_=false;
    }
    if(!contact || (haveHr_ && !activeHr) || (completed_ && sensorsCalibrating)){
      if(!gracing_){gracing_=true;graceSinceMs_=now;graceNeedsFreshHr_=haveHr_ && !activeHr;}
      result_.graceRemainingMs=static_cast<uint16_t>(kGraceMs-(now-graceSinceMs_));
      result_.measurementState="GRACE";
      // Preserve the existing result/window and inference identity during grace.
      // Do not count table readings or produce new inferences while unworn.
      return result_;
    }
    if(gracing_){
      pausedMs_+=now-graceSinceMs_;
      gracing_=false;graceNeedsFreshHr_=false;
    }
    result_.graceRemainingMs=0;

    // Preserve actual boot timestamps. A short contact gap becomes missing bins,
    // never compressed time, duplicated HR or observations shifted into the past.
    features_.flush(now);
    if(!sampled_ || now/1000!=lastSecond_){
      sampled_=true;lastSecond_=now/1000;
      const bool g=(gsr.status==GSRStatus::VALID || gsr.status==GSRStatus::CALIBRATING) &&
        fresh(gsr.hasSampleTimestamp,gsr.sampleMonotonicMs,1000);
      const bool a=imu.valid && imu.status==IMUStatus::VALID &&
        fresh(imu.hasSampleTimestamp,imu.sampleMonotonicMs,1000) &&
        std::isfinite(imu.ax) && std::isfinite(imu.ay) && std::isfinite(imu.az) &&
        std::fabs(imu.ax)<=20 && std::fabs(imu.ay)<=20 && std::fabs(imu.az)<=20;
      const auto round=[](double value,double scale){return std::round(value*scale)/scale;};
      features_.add(now,{{g?double(gsr.rawADC):SharedFeatures::missing,
        a?round(imu.ax,1000):SharedFeatures::missing,
        a?round(imu.ay,1000):SharedFeatures::missing,
        a?round(imu.az,1000):SharedFeatures::missing,
        hr?round(ppg.heartRate,10):SharedFeatures::missing}});
    }
    const uint64_t activeMs=now>=startedAtMs_+pausedMs_?now-startedAtMs_-pausedMs_:0;
    result_.windowSeconds=static_cast<uint8_t>(std::min<uint64_t>(features_.seconds(now),activeMs/1000));
    result_.nextInferenceMs=result_.windowSeconds<60 ? (60-result_.windowSeconds)*1000 :
      static_cast<uint32_t>(lastEvaluation_+10000>now ? lastEvaluation_+10000-now : 0);
    if(result_.windowSeconds<60 || !activeHr || sensorsCalibrating){
      result_.measurementState=result_.windowSeconds>=60?"WAITING_HR":"WARMING";
      result_.state="CALIBRATING";result_.hasProbability=false;
      result_.probability=result_.rawProbability=-1;
      result_.reasonCode="INSUFFICIENT_HR";result_.tier=AiStressTier::NONE;
      result_.policyProbabilityPpm=-1;result_.modelClass=-1;
      return result_;
    }
    if(!features_.observed()){
      result_.measurementState="WAITING_HR";
      result_.state="UNCERTAIN";result_.hasProbability=false;
      result_.probability=result_.rawProbability=-1;
      result_.reasonCode="PARTIAL_EVIDENCE";result_.tier=AiStressTier::NONE;
      result_.policyProbabilityPpm=-1;result_.modelClass=-1;
      return result_;
    }
    if(!result_.hasProbability || features_.end()>=lastEvaluation_+10000){
      double values[32];features_.extract(values);
      const double probability=active_shared_model::predict(values);
      if(!std::isfinite(probability))return result_;
      completed_=true;lastEvaluation_=features_.end();++result_.inferenceSequence;
      result_.windowEndBootMs=features_.end();result_.nextInferenceMs=10000;
      result_.evaluatedAtBootMs=now;
      result_.rawProbability=static_cast<float>(probability);
      result_.explanation=explainSharedModel(values);
      result_.policyProbabilityPpm=AlertPolicy::ppm(probability);
      result_.probability=float(result_.policyProbabilityPpm)/1000000.f;
      result_.modelClass=probability>=active_shared_model::kClassThreshold?1:0;
      result_.hasProbability=true;result_.calibratedProbability=-1;
      result_.tier=AlertPolicy::transition(result_.tier,result_.policyProbabilityPpm);
      result_.state=result_.tier==AiStressTier::NONE?"NORMAL":"ATTENTION";
      result_.reasonCode=values[24]<1 || values[13]<1?"PARTIAL_EVIDENCE":"MULTISENSOR_EVIDENCE";
    }
    result_.measurementState="READY";
    return result_;
  }
 private:
  void clearWindow(bool waitFresh,const char* reason){
    const auto sequence=result_.inferenceSequence;
    const auto maxUs=result_.maxUpdateUs;
    const auto measurement=result_.measurementId+1;
    features_.reset();sampled_=started_=completed_=gracing_=haveHr_=false;
    waitFreshHr_=waitFresh;graceNeedsFreshHr_=false;
    lastSecond_=lastEvaluation_=startedAtMs_=pausedMs_=graceSinceMs_=lastHrMs_=0;
    result_=Result{};result_.inferenceSequence=sequence;result_.maxUpdateUs=maxUs;
    result_.measurementId=measurement;result_.resetReason=reason;
    configure();
  }
  void configure(){result_.available=true;result_.modelVersion=active_shared_model::kModelVersion;
    result_.featureVersion="shared-stress-1hz-v1";result_.policyVersion="shared-alert-v2";}
  SharedFeatures features_;
  Result result_{};
  bool sampled_=false,started_=false,completed_=false,gracing_=false,haveHr_=false;
  bool waitFreshHr_=false,graceNeedsFreshHr_=false;
  uint64_t lastSecond_=0,lastEvaluation_=0,startedAtMs_=0,pausedMs_=0,graceSinceMs_=0,lastHrMs_=0;
};
} // namespace asd
