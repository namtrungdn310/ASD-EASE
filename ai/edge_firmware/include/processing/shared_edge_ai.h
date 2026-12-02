#pragma once
#include "processing/edge_ai_inference.h"
#include "processing/shared_features.h"
#include "model_generated_shared_v1.h"

namespace asd {
// Snapshot projection matches the training source: one observed snapshot/second,
// not an upsampled waveform. Missing HR does not discard GSR/IMU observations.
class SharedEdgeAiInference {
 public:
  using Result=EdgeAiInference::Result;
  void recordTiming(uint32_t elapsedUs){
    result_.lastUpdateUs=elapsedUs;
    result_.maxUpdateUs=std::max(result_.maxUpdateUs,elapsedUs);
  }
  void reset(){
    const auto sequence=result_.inferenceSequence;
    features_.reset();sampled_=false;lastSecond_=lastEvaluation_=0;
    result_=Result{};result_.inferenceSequence=sequence;
    configure();
  }
  const Result& update(uint64_t now,const MAX30102Data& ppg,const MPU6050Data& imu,
                       const GSRData& gsr,bool=false,uint8_t=0){
    configure();
    features_.flush(now);
    if(!sampled_ || now/1000!=lastSecond_){
      sampled_=true;lastSecond_=now/1000;
      const auto fresh=[now](bool has,uint64_t measured,uint64_t ttl){return has && now>=measured && now-measured<=ttl;};
      const bool hr=ppg.fingerDetected && ppg.hasHeartRateTimestamp &&
        fresh(ppg.hasSampleTimestamp,ppg.sampleMonotonicMs,1000) &&
        fresh(ppg.hasHeartRateTimestamp,ppg.heartRateMonotonicMs,3000);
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
        hr && std::isfinite(ppg.heartRate) && ppg.heartRate>=20 && ppg.heartRate<=240?
          round(ppg.heartRate,10):SharedFeatures::missing}});
    }
    result_.windowSeconds=features_.seconds(now);
    result_.nextInferenceMs=result_.windowSeconds<60 ? (60-result_.windowSeconds)*1000 :
      static_cast<uint32_t>(lastEvaluation_+10000>now ? lastEvaluation_+10000-now : 0);
    if(result_.windowSeconds<60){result_.state="CALIBRATING";result_.hasProbability=false;return result_;}
    if(!features_.observed()){
      result_.state="UNCERTAIN";result_.hasProbability=false;result_.probability=-1;result_.rawProbability=-1;
      result_.reasonCode="PARTIAL_EVIDENCE";result_.tier=EdgeAiInference::StressTier::NONE;
      return result_;
    }
    if(!result_.hasProbability || features_.end()>=lastEvaluation_+10000){
      double values[32];features_.extract(values);
      const double probability=shared_model::predict(values);
      if(!std::isfinite(probability))return result_;
      lastEvaluation_=features_.end();++result_.inferenceSequence;
      result_.windowEndBootMs=features_.end();
      result_.nextInferenceMs=10000;
      result_.evaluatedAtBootMs=now;
      result_.rawProbability=result_.probability=static_cast<float>(probability);
      result_.hasProbability=true;result_.calibratedProbability=-1;
      result_.state=probability>=.44?"ATTENTION":"NORMAL";
      result_.tier=EdgeAiInference::evaluateTierTransition(result_.tier,result_.probability);
      result_.reasonCode=values[24]<1 || values[13]<1?"PARTIAL_EVIDENCE":"MULTISENSOR_EVIDENCE";
    }
    return result_;
  }
 private:
  void configure(){result_.available=true;result_.modelVersion="shared_stress_all15_wesad_refit_v1";
    result_.featureVersion="shared-stress-1hz-v1";result_.policyVersion="shared-model-v1";}
  SharedFeatures features_;
  Result result_{};
  bool sampled_=false;
  uint64_t lastSecond_=0,lastEvaluation_=0;
};
} // namespace asd
