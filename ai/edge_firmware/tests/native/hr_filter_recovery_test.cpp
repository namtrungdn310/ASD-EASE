#include <cassert>
#include <cmath>
#include <iostream>
#include "processing/hr_stability.h"
#ifdef ASD_HR_COMPARE_BASELINE
#include "baseline_hr_stability.h"
#endif

template<class Filter> void benchmark(const char* name, bool verify) {
  Filter f;
  uint64_t now=1000;
  int levels=0,worst=0,valid=0;
  double error=0;
  for(float target : {60.f,80.f,100.f,140.f,180.f,120.f,80.f,45.f,75.f}) {
    int recovery=-1;
    for(int i=0;i<45;++i) {
      now+=1000;
      f.update(now,true,true,target,now,0,.85f);
      if(f.isFreshStable(now)) {
        ++valid; error+=std::fabs(f.stableBpm()-target);
        if(recovery<0 && std::fabs(f.stableBpm()-target)<5) recovery=i+1;
      }
    }
    if(verify) assert(recovery>0 && recovery<=16);
    worst=std::max(worst,recovery<0?45:recovery);++levels;
  }
  const auto last=f.lastStableAtMs();
  f.update(now+100,true,true,150,now-1000); // out-of-order cannot become fresh
  assert(f.lastStableAtMs()==last);
  now+=4000; f.update(now,true,false,0,0);
  assert(!f.isFreshStable(now)); // no invented measurement during outage
  f.update(now,false,false,0,0);
  assert(!f.isFreshStable(now));
  std::cout<<name<<" levels="<<levels<<" fresh="<<valid<<"/405 worst_recovery_s="<<worst
           <<" synthetic_measured_mae="<<(valid?error/valid:0)<<"\n";
}

int main(){
  benchmark<asd::HrStabilityFilter>("candidate",true);
#ifdef ASD_HR_COMPARE_BASELINE
  benchmark<asd::HrBaseline>("baseline",false);
#endif
  std::cout<<"PASS: range transitions, real timestamps, missing/no-contact safety\n";
}
