// Study-only prototype. Not included in PlatformIO or live inference.
#include <array>
#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <iomanip>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <string>
#include "processing/shared_features.h"

class ContinuationMean {
 public:
  struct Row { uint64_t end=0; double value=NAN, weight=0; };
  explicit ContinuationMean(int variant):variant_(variant) {}
  void reset() { head_=count_=0;last_=previous_=0;value_=NAN; }
  void add(uint64_t end,double observed) {
    if(previous_ && end<=previous_)throw std::runtime_error("nonmonotonic");
    previous_=end;
    double value=observed,weight=1.;
    if(std::isfinite(observed)){last_=end;value_=observed;}
    else {
      const double age=double(end-last_)/1000.;weight=0;
      if(last_ && age>0 && age<=12){
        if(variant_==1)weight=.25;
        if(variant_>=2)weight=.25*std::max(0.,1.-age/12.);
        if(variant_==3)weight/=5.5;
      }
      value=weight>0?value_:NAN;
    }
    rows_[head_]={end,value,weight};head_=(head_+1)%60;count_=std::min<size_t>(count_+1,60);
  }
  double mean(uint64_t start,uint64_t end)const {
    double sum=0,total=0;
    for(size_t i=0;i<count_;++i){const auto& row=rows_[i];
      if(row.end>start && row.end<=end && std::isfinite(row.value) && row.weight>0){
        sum+=row.weight*row.value;total+=row.weight;
      }
    }
    return total>0?sum/total:std::numeric_limits<double>::quiet_NaN();
  }
 private:
  std::array<Row,60> rows_{};
  size_t head_=0,count_=0;
  uint64_t last_=0,previous_=0;
  double value_=NAN;
  int variant_;
};

static volatile double sink=0;
static void benchmark(){
  // Same observed synthetic workload for all candidates. Host timing only.
  std::cout<<"{\"scope\":\"native host; not ESP32\",\"candidate_bytes\":"<<sizeof(ContinuationMean)
           <<",\"baseline_bytes\":"<<sizeof(asd::SharedFeatures)<<",\"timings\":[";
  for(int variant=0;variant<4;++variant){
    asd::SharedFeatures base;ContinuationMean extra(variant);std::array<double,2000> durations{};
    for(size_t step=1;step<=2100;++step){
      const uint64_t end=step*1000;const double hr=step%17<8?NAN:80.+5*std::sin(step*.07);
      const auto start=std::chrono::steady_clock::now();
      base.add(end-500,{{1800.,.1,.2,9.8,hr}});base.flush(end);
      if(variant)extra.add(end,hr);
      if(step%10==0){double out[32];base.extract(out);if(variant)out[25]=extra.mean(end>60000?end-60000:0,end);sink=out[25];}
      const double us=std::chrono::duration<double,std::micro>(std::chrono::steady_clock::now()-start).count();
      if(step>100)durations[step-101]=us;
    }
    std::sort(durations.begin(),durations.end());
    if(variant)std::cout<<',';
    std::cout<<"{\"variant\":"<<variant<<",\"all_tick_p50_us\":"<<durations[1000]
             <<",\"all_tick_p95_us\":"<<durations[1900]<<",\"max_us\":"<<durations.back()<<'}';
  }
  std::cout<<"]}\n";
}

int main(int argc,char** argv){
  std::cout<<std::setprecision(17);
  if(argc>1 && std::string(argv[1])=="bench"){benchmark();return 0;}
  const int variant=argc>1?std::stoi(argv[1]):0;ContinuationMean mean(variant);std::string command;
  while(std::cin>>command){
    if(command=="R"){mean.reset();continue;}
    if(command=="H"){uint64_t t;std::string h;std::cin>>t>>h;mean.add(t,h=="null"?NAN:std::stod(h));continue;}
    if(command=="Q"){uint64_t start,end;std::cin>>start>>end;double result=mean.mean(start,end);
      if(std::isfinite(result))std::cout<<result<<'\n';else std::cout<<"null\n";
    }
  }
}
