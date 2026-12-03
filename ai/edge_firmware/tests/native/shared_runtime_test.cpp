#include <cassert>
#include <chrono>
#include <cstring>
#include <iostream>
#include <vector>
#include "processing/shared_edge_ai.h"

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

  const auto preserved=active.tick(265000).inferenceSequence;
  active.model.reset();
  r=active.tick(266000,false,false);
  assert(!r.hasProbability && r.inferenceSequence==preserved && r.windowSeconds==0);
  assert(sequence>0 && probability>=0);
  std::sort(durations.begin(),durations.end());
  std::cout<<"PASS shared measurement lifecycle: unworn, no-HR surface, 60s warmup, 10s stride, "
    <<"15s HR allowance, 5.2s grace, recovery, expiry, warmup pause, fresh-HR restart, reset\n"
    <<"host_update_ms_p95="<<durations[durations.size()*95/100]
    <<" host_update_ms_max="<<durations.back()<<" object_bytes="<<sizeof(active.model)<<"\n";
}
