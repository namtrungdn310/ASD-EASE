"""Public manifest -> independent Python arithmetic -> actual active C++ interface.

No participant data, sklearn artifact or credentials required in CI.
"""
from pathlib import Path
import hashlib
import json
import os
import shutil
import subprocess
import tempfile

import numpy as np
from scipy.special import expit, logit

ROOT=Path(__file__).resolve().parents[1]


def check():
    directory=ROOT/'ai/edge_firmware/include'
    m=json.loads((directory/'model_generated_shared_active.json').read_text())
    evidence=json.loads((ROOT/'docs/ml/20-MODEL-SELECTION-RESULTS.json').read_text())
    for relative,digest in evidence['protected_files_sha256_lf'].items():
        if hashlib.sha256((ROOT/relative).read_bytes().replace(b'\r\n',b'\n')).hexdigest()!=digest:
            raise ValueError('Historical model/notebook/sensor changed: '+relative)
    if hashlib.sha256((directory/'model_generated_shared_v2.h').read_bytes()).hexdigest()!=m['header_sha256']:
        raise ValueError('Active header hash differs')
    if m['family']!='logistic' or m['feature_version']!='shared-stress-1hz-v1':
        raise ValueError('This independent reference validates the selected logistic shared32 model')
    med=np.array(m['medians']);coef=np.array(m['linear']['coefficients']);mean=np.array(m['linear']['means']);scale=np.array(m['linear']['scales'])
    indicators=np.array(m['indicators'],dtype=int)
    def reference(X):
        valid=np.isfinite(X);filled=np.where(valid,X,med)
        z=np.column_stack((filled,~valid[:,indicators]))
        return expit(((z-mean)/scale)@coef+m['linear']['intercept'])
    rng=np.random.default_rng(491)
    X=rng.normal(med,np.maximum(np.abs(med),1),(1024,32));X[rng.random(X.shape)<.12]=np.nan
    probes=[np.full(32,np.nan),np.zeros(32),np.full(32,1e6),np.full(32,-1e6)]
    axis=int(np.argmax(np.abs(coef[:32]/scale[:32])));base=med.copy()
    base_z=float(((np.concatenate((base,np.zeros(len(indicators))))-mean)/scale)@coef+m['linear']['intercept'])
    for p in [m['class_threshold'],.65,.8,.85,.9]:
        for offset in [-1e-6,1e-6]:
            row=base.copy();row[axis]+=(float(logit(p+offset))-base_z)/(coef[axis]/scale[axis]);probes.append(row)
    X=np.vstack((X,probes));expected=reference(X)
    source='''#include "shared_model_active.h"
#include <iomanip>
#include <iostream>
#include <sstream>
#include <string>
int main(){
  std::cout<<active_shared_model::kModelVersion<<' '<<std::setprecision(17)<<active_shared_model::kClassThreshold<<' '<<active_shared_model::table_bytes()<<'\\n';
  std::string line,token;while(std::getline(std::cin,line)){
    std::istringstream stream(line);double x[32];for(auto& v:x){if(!(stream>>token))return 2;v=std::stod(token);}
    const double p=active_shared_model::predict(x);std::cout<<p<<' '<<(p>=active_shared_model::kClassThreshold?1:0)<<'\\n';
  }
}
'''
    with tempfile.TemporaryDirectory(prefix='asd-selected-model-') as temp:
        path=Path(temp);cpp=path/'probe.cpp';cpp.write_text(source);binary=path/('probe.exe' if os.name=='nt' else 'probe')
        compiler=shutil.which('g++') or shutil.which('clang++')
        if not compiler:raise RuntimeError('C++ compiler is required')
        subprocess.run([compiler,'-std=c++17','-O2','-Wall','-Wextra','-Werror','-I',str(directory),str(cpp),'-o',str(binary)],check=True)
        payload='\n'.join(' '.join('nan' if np.isnan(v) else format(v,'.17g') for v in row) for row in X)+'\n'
        result=subprocess.run([str(binary)],input=payload,text=True,capture_output=True,check=True)
    lines=result.stdout.splitlines();version,threshold,size=lines[0].split()
    if version!=m['model_version'] or float(threshold)!=m['class_threshold']:raise ValueError('Runtime metadata differs')
    native=np.array([[float(v) for v in line.split()] for line in lines[1:]])
    np.testing.assert_allclose(native[:,0],expected,atol=2e-12,rtol=0)
    if not np.array_equal(native[:,1],expected>=m['class_threshold']):raise ValueError('Binary threshold decision differs')
    if int(size)!=m['native_parity']['table_bytes']:raise ValueError('Model footprint differs')
    report={'status':'PASS','model_version':version,'class_threshold':float(threshold),
        'vectors':len(X),'max_probability_error':float(np.max(np.abs(native[:,0]-expected))),
        'class_mismatches':0,'static_table_bytes':int(size),'host_only':True,'esp_measured':False}
    print(json.dumps(report));return report


if __name__=='__main__':check()
