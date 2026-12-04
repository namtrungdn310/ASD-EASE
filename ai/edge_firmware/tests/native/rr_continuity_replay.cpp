// Full RR -> contact -> stability -> 1 Hz publication replay, without hardware.
// auditAcceptedAtMs is injected ONLY into benchmark copies of the tracker.
#include "processing/ppg_beat_tracker.h"
#include "processing/ppg_contact.h"
#include "processing/hr_stability.h"
#include <iostream>
#include <sstream>
#include <string>
#include <iomanip>

int main(){
  asd::PpgBeatTracker tracker;asd::PpgContact contact(4500,3200,1000);asd::HrStabilityFilter filter;
  std::string line;uint64_t outputAt=0,stableProof=0,lastFiltered=0,lastEvidence=0;
  uint64_t latestAt=0;float latestBpm=0;
  std::cout<<std::setprecision(10);
  while(std::getline(std::cin,line)){
    std::replace(line.begin(),line.end(),',',' ');
    std::istringstream input(line);uint64_t t;uint32_t red,ir;
    if(!(input>>t>>red>>ir))continue;
    const auto state=contact.update(ir,t);
    if(state.restart){tracker.reset();latestAt=0;latestBpm=0;lastEvidence=0;}
    if(state.usable)tracker.update(ir,t);
    const auto& e=tracker.estimate();
    if(e.valid && e.auditAcceptedAtMs)lastEvidence=e.auditAcceptedAtMs;
    if(e.valid && e.measuredAtMs && t>=e.measuredAtMs && t-e.measuredAtMs<=3000 && state.present && state.settled){
      latestAt=e.measuredAtMs;latestBpm=e.bpm;
    }
    const bool recent=latestAt && state.present && t>=latestAt && t-latestAt<=3000 && latestBpm>=40 && latestBpm<=200;
    const float quality=recent?e.quality:std::min(.45f,e.quality);
#ifdef RR_CONTINUITY_CANDIDATE
    filter.update(t,state.present,recent && state.settled,latestBpm,latestAt,0,quality,true);
#else
    filter.update(t,state.present,recent && state.settled,latestBpm,latestAt,0,quality);
#endif
    if(filter.lastStableAtMs()!=lastFiltered && filter.isFreshStable(t))stableProof=lastEvidence;
    lastFiltered=filter.lastStableAtMs();
    const bool published=state.present && filter.isFreshStable(t);
    if(!outputAt)outputAt=t;
    if(t>=outputAt){
      std::cout<<t<<','<<published<<','<<(published?filter.stableBpm():0)<<','<<stableProof
               <<','<<state.present<<','<<state.settled<<','<<recent<<','<<latestAt<<','<<e.quality
               <<','<<filter.lastStableAtMs()<<','<<filter.stableBpm()<<'\n';
      outputAt=t+1000;
    }
  }
}
