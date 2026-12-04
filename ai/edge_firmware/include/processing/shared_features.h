#pragma once
// shared-stress-1hz-v1: completed second medians, causal GSR baseline,
// missing-preserving 60 second windows. No learned preprocessing here.
#include <array>
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <limits>

namespace asd {
class SharedFeatures {
 public:
  static constexpr double missing=std::numeric_limits<double>::quiet_NaN();
  struct Row { uint64_t end=0; std::array<double,5> value{{missing,missing,missing,missing,missing}}; };
  void reset() { head_=count_=0;pendingEnd_=first_=lastGsr_=lastInput_=0;haveInput_=false;initialCount_=0;baseline_=missing;counts_.fill(0); }
  bool add(uint64_t timestamp,const std::array<double,5>& values) {
    if(haveInput_ && timestamp<=lastInput_)return false;
    flush(timestamp);
    if(!first_)first_=(timestamp/1000+1)*1000;
    pendingEnd_=(timestamp/1000+1)*1000;
    lastInput_=timestamp;haveInput_=true;
    for(size_t c=0;c<5;++c) {
      double v=values[c];
      if(c==0 && (v<=0 || v>=4095))v=missing;
      if(std::isfinite(v) && counts_[c]<pending_[c].size())pending_[c][counts_[c]++]=v;
    }
    return true;
  }
  void flush(uint64_t now) {
    if(!pendingEnd_ || now<pendingEnd_)return;
    Row row;row.end=pendingEnd_;
    for(size_t c=0;c<5;++c)row.value[c]=quantile(pending_[c].data(),counts_[c],.5);
    counts_.fill(0);append(row);pendingEnd_+=1000;
    // Bound catch-up work after long sleep/disconnect; baseline still uses real age.
    if(now>=pendingEnd_+60000){head_=count_=0;pendingEnd_=(now/1000-59)*1000;}
    while(pendingEnd_<=now){Row empty;empty.end=pendingEnd_;append(empty);pendingEnd_+=1000;}
  }
  unsigned seconds(uint64_t now)const{return first_ && now>=first_?std::min<uint64_t>(60,(now-first_)/1000+1):0;}
  size_t size()const{return count_;}
  uint64_t end()const{return count_?rows_[(head_+59)%60].end:0;}
  bool observed()const {
    for(size_t i=0;i<count_;++i)for(double v:at(i).value)if(std::isfinite(v))return true;
    return false;
  }
  void extract(double* out)const {
    std::array<double,60> g{},h{},norm{},x{},y{},z{},time{};
    g.fill(missing);h.fill(missing);norm.fill(missing);x.fill(missing);y.fill(missing);z.fill(missing);
    const uint64_t start=end()>=60000?end()-60000:0;
    for(size_t i=0;i<count_;++i){const auto& r=at(i);g[i]=r.value[0];x[i]=r.value[1];y[i]=r.value[2];z[i]=r.value[3];h[i]=r.value[4];
      time[i]=double(r.end-start)/1000;norm[i]=std::sqrt(x[i]*x[i]+y[i]*y[i]+z[i]*z[i]);}
    stats(g,out);out[5]=slope(g,time);
    std::array<double,60> sorted{};size_t n=finite(g,sorted);
    out[6]=quantile(sorted.data(),n,.5);out[7]=quantile(sorted.data(),n,.25);out[8]=quantile(sorted.data(),n,.75);
    out[9]=out[8]-out[7];out[10]=energy(g);differences(g,out[11],out[12]);out[13]=double(n)/std::max<size_t>(1,count_);
    stats(norm,out+14);out[19]=energy(norm);double scratch[5];stats(x,scratch);out[20]=scratch[1];stats(y,scratch);out[21]=scratch[1];stats(z,scratch);out[22]=scratch[1];
    out[23]=finite(h,sorted);out[24]=out[23]/std::max<size_t>(1,count_);stats(h,out+25);out[30]=slope(h,time);double unused;differences(h,out[31],unused);
  }
 private:
  const Row& at(size_t i)const{return rows_[(head_+60-count_+i)%60];}
  void append(Row row){
    double value=row.value[0];
    if(std::isfinite(value)){
      if(lastGsr_ && row.end-lastGsr_>30000){initialCount_=0;baseline_=missing;}
      if(!std::isfinite(baseline_)){initial_[initialCount_++]=value;if(initialCount_==5)baseline_=quantile(initial_.data(),5,.5);}
      row.value[0]=std::isfinite(baseline_)?std::fabs(std::log(value/baseline_)):missing;lastGsr_=row.end;
    }
    rows_[head_]=row;head_=(head_+1)%60;count_=std::min<size_t>(60,count_+1);
  }
  static double quantile(double* data,size_t n,double q){if(!n)return missing;std::sort(data,data+n);double p=(n-1)*q;size_t lo=size_t(p),hi=std::min(n-1,lo+1);return data[lo]+(data[hi]-data[lo])*(p-lo);}
  size_t finite(const std::array<double,60>& x,std::array<double,60>& tmp)const{size_t n=0;for(size_t i=0;i<count_;++i)if(std::isfinite(x[i]))tmp[n++]=x[i];return n;}
  void stats(const std::array<double,60>& x,double* o)const {
    size_t n=0;double sum=0,lo=INFINITY,hi=-INFINITY;
    for(size_t i=0;i<count_;++i)if(std::isfinite(x[i])){++n;sum+=x[i];lo=std::min(lo,x[i]);hi=std::max(hi,x[i]);}
    if(!n){std::fill(o,o+5,missing);return;}o[0]=sum/n;double ss=0;
    for(size_t i=0;i<count_;++i)if(std::isfinite(x[i]))ss+=(x[i]-o[0])*(x[i]-o[0]);
    o[1]=std::sqrt(ss/n);o[2]=lo;o[3]=hi;o[4]=hi-lo;
  }
  double energy(const std::array<double,60>& x)const{double sum=0;size_t n=0;for(size_t i=0;i<count_;++i)if(std::isfinite(x[i])){sum+=x[i]*x[i];++n;}return n?sum/n:missing;}
  double slope(const std::array<double,60>& x,const std::array<double,60>& t)const {
    double sx=0,st=0;size_t n=0;for(size_t i=0;i<count_;++i)if(std::isfinite(x[i])){sx+=x[i];st+=t[i];++n;}
    if(n<2)return missing;
    double a=0,b=0;
    for(size_t i=0;i<count_;++i)if(std::isfinite(x[i])){a+=(x[i]-sx/n)*(t[i]-st/n);b+=(t[i]-st/n)*(t[i]-st/n);}
    return b>0?a/b:missing;
  }
  void differences(const std::array<double,60>& x,double& mean,double& max)const {
    double sum=0;max=0;size_t n=0;for(size_t i=1;i<count_;++i)if(at(i).end-at(i-1).end==1000 && std::isfinite(x[i]) && std::isfinite(x[i-1])){double d=std::fabs(x[i]-x[i-1]);sum+=d;max=std::max(max,d);++n;}
    mean=n?sum/n:missing;if(!n)max=missing;
  }
  std::array<Row,60> rows_{};
  std::array<std::array<double,64>,5> pending_{};
  std::array<size_t,5> counts_{};
  std::array<double,5> initial_{};
  size_t head_=0,count_=0,initialCount_=0;
  uint64_t pendingEnd_=0,first_=0,lastGsr_=0,lastInput_=0;
  bool haveInput_=false;
  double baseline_=missing;
};
} // namespace asd
