#include <cassert>
#include <chrono>
#include <cstring>
#include <iostream>
#include <vector>
#include "processing/shared_edge_ai.h"
#include "communication/telemetry_schedule.h"

struct Fixture {
  asd::SharedEdgeAiInference model;
  MAX30102Data ppg{};
  MPU6050Data imu{};
  GSRData gsr{};
  const asd::SharedEdgeAiInference::Result& tick(uint64_t now, bool contact=true, bool hr=true) {
    imu.valid=imu.hasSampleTimestamp=true;imu.status=IMUStatus::VALID;
    imu.sampleMonotonicMs=now;imu.ax=.2f;imu.ay=-.1f;imu.az=9.81f;
    gsr.status=GSRStatus::VALID;gsr.hasSampleTimestamp=true;
    gsr.sampleMonotonicMs=now;gsr.rawADC=1800+static_cast<uint16_t>((now/1000)%20);
    ppg.fingerDetected=ppg.contactSettled=contact;
    ppg.hasSampleTimestamp=true;ppg.sampleMonotonicMs=now;
    ppg.hasHeartRateTimestamp=contact && hr;
    if(ppg.hasHeartRateTimestamp){ppg.heartRate=78;ppg.heartRateMonotonicMs=now;}
    return model.update(now,ppg,imu,gsr);
  }
  void warm(uint64_t start=1000) {
    for(uint64_t now=start;now<start+60000;now+=10){
      const auto& r=tick(now);
      assert(!r.hasProbability && std::strcmp(r.state,"CALIBRATING")==0);
    }
    assert(tick(start+60000).hasProbability);
  }
};

int main(){
  asd::TelemetrySchedule schedule;
  assert(schedule.due(1000,1000,1,0,true));
  schedule.sent(1000,1000,1,0);
  assert(!schedule.due(1100,1100,1,0,true));
  assert(schedule.due(1200,1200,1,5200,true)); // First 5s goes out immediately.
  schedule.sent(1200,1200,1,5200);
  assert(!schedule.due(1300,1300,1,5100,true)); // No flooding during same grace.
  assert(schedule.due(1350,1350,1,0,true)); // Recovery is immediate too.
  schedule.sent(1350,1350,1,0);
  assert(schedule.due(1400,1400,2,0,true)); // Reset/new measurement.
  schedule.sent(1400,1400,2,0);
  assert(!schedule.due(2399,2399,2,0,true));
  assert(schedule.due(2400,2400,2,0,true)); // Ordinary readings still 1 Hz.
  schedule.sent(2400,2400,2,4000);
  assert(!schedule.due(2450,2450,2,3950,true));
  assert(schedule.due(2500,2500,2,5200,true)); // Drop/recovery between frames.
  schedule.reconnect();
  assert(schedule.due(2501,2501,2,0,true));
  // The explanation must reconstruct the unchanged predictor over observed and
  // missing inputs, including missing-value indicators and train-only scaling.
  for (unsigned sample=0;sample<500;++sample) {
    double input[32];
    for (unsigned i=0;i<32;++i)
      input[i]=(sample+i)%11==0 ? asd::SharedFeatures::missing :
        (double((sample*7+i*13)%100)/9.-3.);
    const double before=active_shared_model::predict(input);
    const auto explanation=asd::explainSharedModel(input);
    assert(before==active_shared_model::predict(input));
#if ASD_SHARED_MODEL_V1
    assert(!explanation.available);
#else
    assert(explanation.available);
    double z=explanation.bias;
    for (double term:explanation.effects) z+=term;
    const double reconstructed=z>=0?1./(1.+std::exp(-z)):std::exp(z)/(1.+std::exp(z));
    assert(std::fabs(before-reconstructed)<1e-12);
#endif
  }
  using Tier=asd::AiStressTier;
  assert(asd::AlertPolicy::transition(Tier::NONE,799999)==Tier::NONE);
  assert(asd::AlertPolicy::transition(Tier::NONE,800000)==Tier::MODERATE);
  assert(asd::AlertPolicy::transition(Tier::MODERATE,900000)==Tier::HIGH_STRESS);
  assert(asd::AlertPolicy::transition(Tier::HIGH_STRESS,850001)==Tier::HIGH_STRESS);
  assert(asd::AlertPolicy::transition(Tier::HIGH_STRESS,850000)==Tier::MODERATE);
  assert(asd::AlertPolicy::transition(Tier::MODERATE,650001)==Tier::MODERATE);
  assert(asd::AlertPolicy::transition(Tier::HIGH_STRESS,650000)==Tier::NONE);
  std::vector<double> durations;
  Fixture unworn;
  for(uint64_t now=0;now<=180000;now+=10){
    const auto& r=unworn.tick(now,false,false);
    assert(!r.hasProbability && r.windowSeconds==0 && r.inferenceSequence==0);
    assert(std::strcmp(r.state,"UNCERTAIN")==0 && r.graceRemainingMs==0);
  }
  // A reflective surface may look like contact, but no HR has validated it.
  Fixture reflection;
  for(uint64_t now=1000;now<=90000;now+=10)assert(!reflection.tick(now,true,false).hasProbability);

  Fixture active;
  active.warm();
  assert(std::strcmp(active.tick(61000).modelVersion,active_shared_model::kModelVersion)==0);
  assert(active.tick(61000).modelClass==(active.tick(61000).rawProbability>=active_shared_model::kClassThreshold?1:0));
  for(uint64_t now=61000;now<=180000;now+=10){
    const auto start=std::chrono::steady_clock::now();
    const auto& r=active.tick(now);
    durations.push_back(std::chrono::duration<double,std::milli>(std::chrono::steady_clock::now()-start).count());
    assert(r.hasProbability && std::isfinite(r.probability));
    assert(r.inferenceSequence==(now-61000)/10000+1 && r.windowSeconds==60);
#if !ASD_SHARED_MODEL_V1
    assert(r.explanation.available);
    double z=r.explanation.bias;
    for(double term:r.explanation.effects)z+=term;
    const double explained=z>=0?1./(1.+std::exp(-z)):std::exp(z)/(1.+std::exp(z));
    assert(std::fabs(explained-r.rawProbability)<1e-7);
#endif
  }
  const auto sequence=active.tick(180000).inferenceSequence;
  const auto probability=active.tick(180000).probability;
  auto r=active.tick(190000,true,false);
  assert(r.hasProbability && r.graceRemainingMs==0 && r.windowSeconds==60);
  const auto beforeGrace=r.inferenceSequence;
  r=active.tick(195001,true,false);
  assert(r.hasProbability && r.graceRemainingMs==5200 && r.inferenceSequence==beforeGrace);
  r=active.tick(197001,true,false);
  assert(r.graceRemainingMs==3200 && r.inferenceSequence==beforeGrace);
  assert(active.tick(198000).hasProbability);

  const auto beforeRemoval=active.tick(198000).inferenceSequence;
  const auto held=active.tick(198000).probability;
  r=active.tick(199000,false,false);
  assert(r.hasProbability && r.graceRemainingMs==5200 && r.probability==held);
  r=active.tick(203000,false,false);
  assert(r.graceRemainingMs==1200 && r.inferenceSequence==beforeRemoval);
  r=active.tick(204200,false,false);
  assert(!r.hasProbability && r.windowSeconds==0 && r.graceRemainingMs==0);
  assert(std::strcmp(r.state,"UNCERTAIN")==0);
  active.warm(205000);

  Fixture startupPause;
  for(uint64_t now=1000;now<=31000;now+=10)startupPause.tick(now);
  const auto progress=startupPause.tick(31000).windowSeconds;
  startupPause.tick(32000,false,false);
  r=startupPause.tick(35000,false,false);
  assert(!r.hasProbability && r.windowSeconds>=progress && r.windowSeconds<=progress+1);
  for(uint64_t now=36000;now<65000;now+=10)assert(!startupPause.tick(now).hasProbability);
  assert(startupPause.tick(65000).hasProbability); // 4s pause excluded from warmup

  Fixture expiredHr;
  expiredHr.warm();
  expiredHr.tick(76001,true,false);
  r=expiredHr.tick(81201,true,false);
  assert(!r.hasProbability && r.windowSeconds==0);
  for(uint64_t now=82000;now<=90000;now+=1000){
    r=expiredHr.tick(now,true,false);assert(!r.hasProbability && r.windowSeconds==0);
  }
  expiredHr.warm(91000);

  // Once acquired, HR has the same 15s lease during warmup and READY.
  // Never enter an endless grace cycle while still looking for the first beat.
  Fixture warmupHr;
  warmupHr.tick(1000);
  r=warmupHr.tick(16000,true,false);
  assert(r.graceRemainingMs==0 && !r.hasProbability);
  r=warmupHr.tick(16001,true,false);
  assert(r.graceRemainingMs==5200 && std::strcmp(r.measurementState,"GRACE")==0);
  const auto warmupMeasurement=r.measurementId;
  r=warmupHr.tick(18001,true,false);
  assert(r.graceRemainingMs==3200);
  r=warmupHr.tick(19000);
  assert(r.graceRemainingMs==0 && r.measurementId==warmupMeasurement);
  warmupHr.tick(34001,true,false);
  r=warmupHr.tick(39201,true,false);
  assert(r.windowSeconds==0 && r.measurementId!=warmupMeasurement);
  assert(std::strcmp(r.resetReason,"HR_EXPIRED")==0);
  for(uint64_t now=40000;now<60000;now+=1000){
    r=warmupHr.tick(now,true,false);
    assert(r.windowSeconds==0 && r.graceRemainingMs==0);
  }

  const auto preserved=active.tick(265000).inferenceSequence;
  active.model.reset();
  r=active.tick(266000,false,false);
  assert(!r.hasProbability && r.inferenceSequence==preserved && r.windowSeconds==0);
  assert(!r.explanation.available);
  assert(sequence>0 && probability>=0);
  std::sort(durations.begin(),durations.end());
  std::cout<<"PASS shared measurement lifecycle: unworn, no-HR surface, 60s warmup, 10s stride, "
    <<"15s HR allowance, 5.2s grace, recovery, expiry, warmup pause, fresh-HR restart, reset\n"
    <<"host_update_ms_p95="<<durations[durations.size()*95/100]
    <<" host_update_ms_max="<<durations.back()<<" object_bytes="<<sizeof(active.model)<<"\n";
}
