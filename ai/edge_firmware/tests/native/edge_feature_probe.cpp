// Native access to production formulas; no copied feature implementation in C++.
#define ASD_AI_REPLAY 1
#include <iostream>
#include <sstream>
#include <string>
#include <vector>
#include <iomanip>
#include "processing/edge_ai_inference.h"
int main(int argc,char**argv) {
  asd::EdgeAiInference ai;std::string line;std::cout<<std::setprecision(10);
  const bool edaMode=argc==2 && std::string(argv[1])=="--eda";
  while(std::getline(std::cin,line)) {
    if(line.empty() || line[0]=='#')continue;
    std::vector<float> v;std::string part;std::stringstream row(line);
    try {while(std::getline(row,part,','))v.push_back(std::stof(part));}
    catch(const std::exception&){return 2;}
    if(edaMode) {
      if(v.size()!=8)return 2;
      GSRData g{};g.rawADC=v[0];g.conductanceCalibrated=std::isfinite(v[2]);g.conductance_uS=v[2];
      g.status=v[1]==1?GSRStatus::VALID:v[1]==2?GSRStatus::CALIBRATING:GSRStatus::ERROR;
      if(v[7])ai.reset();
      std::cout<<ai.replayMapEda(g,v[3],v[4],v[5],v[6])<<'\n';
    } else {
      if(v.size()<4)return 2;
      const size_t ne=static_cast<size_t>(v[0]),na=static_cast<size_t>(v[1]),nh=static_cast<size_t>(v[2]);
      if(!ne||ne>240||!na||na>600||!nh||nh>60||v.size()!=4+ne+na*3+nh)return 2;
      ai.reset();ai.replayLoadBuffers(v.data()+4,ne,v.data()+4+ne,na,v.data()+4+ne+na*3,nh,v[3]);
      float features[36]={};ai.replayFeatures(features);
      for(int i=0;i<36;++i){if(i)std::cout<<',';std::cout<<features[i];}std::cout<<'\n';
    }
  }
}
