#include "processing/shared_features.h"
#include "shared_model_active.h"
#include <iostream>
#include <iomanip>
#include <sstream>
#include <string>

int main(){
  asd::SharedFeatures features;
  std::string line;
  std::cout<<std::setprecision(17);
  while(std::getline(std::cin,line)){
    std::istringstream row(line);std::string op;uint64_t time;row>>op>>time;
    if(op=="reset"){features.reset();continue;}
    if(op=="add"){
      std::array<double,5> x;
      for(auto& v:x){std::string token;row>>token;v=std::stod(token);}
      features.add(time,x);
    }else if(op=="flush")features.flush(time);
    else if(op=="probe"){
      double output[32];features.extract(output);
      for(double v:output)std::cout<<v<<' ';
      std::cout<<active_shared_model::predict(output)<<'\n';
    }
  }
}
