// Python cung cấp đúng đầu vào driver; C++ chạy toàn bộ extractor/model/policy production.
#define ASD_AI_REPLAY 1
#include <iostream>
#include <sstream>
#include <string>
#include <vector>
#include <chrono>
#include <iomanip>
#include "processing/edge_ai_inference.h"
int main() {
  asd::EdgeAiInference ai;
  std::string line;
  std::cout << std::setprecision(10);
  while (std::getline(std::cin,line)) {
    if (line.empty() || line[0]=='#') continue;
    std::vector<double> v; std::stringstream row(line); std::string item;
    while(std::getline(row,item,',')) v.push_back(std::stod(item));
    if(v.size()!=23) {std::cerr<<"Expected 23 columns\n";return 2;}
    uint64_t t=static_cast<uint64_t>(v[0]);
    MAX30102Data p{}; p.fingerDetected=v[1];p.contactSettled=v[2];p.valid=std::isfinite(v[3]);
    p.heartRate=v[3];p.heartRateMonotonicMs=v[4];p.hasHeartRateTimestamp=v[22];p.exposureSettling=v[19];
    p.beatIntervalMs=v[15];p.beatPeakToPeak=v[16];
    MPU6050Data m{}; m.ax=v[5];m.ay=v[6];m.az=v[7];m.gx_deg=v[8];m.gy_deg=v[9];m.gz_deg=v[10];
    m.valid=v[14]==1;m.gyroCalibrated=v[21];m.status=v[14]==1?IMUStatus::VALID:v[14]==2?IMUStatus::CALIBRATING:IMUStatus::ERROR;
    GSRData g{};g.rawADC=v[11];g.valid=v[12]==1;g.conductanceCalibrated=std::isfinite(v[20]);g.conductance_uS=v[20];
    g.status=v[12]==1?GSRStatus::VALID:v[12]==2?GSRStatus::CALIBRATING:GSRStatus::ERROR;
    if(v[13]) {ai.reset();continue;}
    auto start=std::chrono::steady_clock::now();
    const auto& r=ai.update(t,p,m,g,v[18],static_cast<uint8_t>(v[17]));
    auto us=std::chrono::duration<double,std::micro>(std::chrono::steady_clock::now()-start).count();
    float features[36]={};ai.replayFeatures(features);
    std::cout<<t<<','<<r.inferenceSequence<<','<<r.state<<','<<r.hasProbability<<','<<r.probability<<','
      <<r.logit<<','<<r.rawProbability<<','<<r.calibratedProbability<<','<<r.reasonCode<<','<<us;
    for(float f:features)std::cout<<','<<f;
    std::cout<<'\n';
  }
}
