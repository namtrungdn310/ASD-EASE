#include <cassert>
#include <chrono>
#include <cstring>
#include <iostream>
#include <vector>
#include "processing/shared_edge_ai.h"

int main(){
  asd::SharedEdgeAiInference model;
  MAX30102Data ppg{}; MPU6050Data imu{}; GSRData gsr{};
  std::vector<double> durations;
  for(uint64_t now=0;now<=180000;now+=10){
    imu.valid=imu.hasSampleTimestamp=true;imu.status=IMUStatus::VALID;
    imu.sampleMonotonicMs=now;imu.ax=.2f;imu.ay=-.1f;imu.az=9.81f;
    gsr.status=GSRStatus::VALID;gsr.hasSampleTimestamp=true;
    gsr.sampleMonotonicMs=now;gsr.rawADC=1800+static_cast<uint16_t>((now/1000)%20);
    // Deliberately no HR: it must not prevent using real GSR/IMU information.
    const auto start=std::chrono::steady_clock::now();
    const auto& result=model.update(now,ppg,imu,gsr);
    durations.push_back(std::chrono::duration<double,std::milli>(std::chrono::steady_clock::now()-start).count());
    assert(std::strcmp(result.featureVersion,"shared-stress-1hz-v1")==0);
    if(now<60000){assert(!result.hasProbability);assert(std::strcmp(result.state,"CALIBRATING")==0);}
    else{assert(result.hasProbability);assert(std::isfinite(result.probability));assert(result.inferenceSequence==(now-60000)/10000+1);}
    assert(result.windowSeconds<=60);
  }
  const auto sequence=model.update(180000,ppg,imu,gsr).inferenceSequence;
  model.reset();
  auto result=model.update(181000,ppg,imu,gsr);
  assert(!result.hasProbability && result.inferenceSequence==sequence && result.windowSeconds==0);
  // No valid samples after reset: never call imputation-only output a prediction.
  imu.valid=false;gsr.hasSampleTimestamp=false;
  result=model.update(242000,ppg,imu,gsr);
  assert(!result.hasProbability && std::strcmp(result.state,"UNCERTAIN")==0);
  std::sort(durations.begin(),durations.end());
  std::cout<<"PASS shared runtime: 60s warmup, 10s stride, missing HR, reset, no-data\n"
           <<"host_update_ms_p95="<<durations[durations.size()*95/100]
           <<" host_update_ms_max="<<durations.back()<<" object_bytes="<<sizeof(model)<<"\n";
}
