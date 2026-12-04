"""Versioned final refit and portable evaluator for the selected shared32 family."""
from __future__ import annotations

import importlib.metadata
import json
import os
from pathlib import Path
import subprocess
import time

import joblib
import numpy as np

from src.models import family_selection_v2 as selection
from src.models import portable_forest, shared_stress_study as study


def export_linear(bundle, output):
    pipe = bundle['pipeline']; imputer = pipe.named_steps['imputer']; scaler = pipe.named_steps['scaler']
    model = pipe.named_steps['model']; indicators = np.asarray(imputer.indicator_.features_, dtype=int)
    if list(model.classes_) != [0,1] or len(imputer.statistics_) != 32:
        raise ValueError('Expected fitted shared32 binary logistic model')
    if model.coef_.shape != (1,32+len(indicators)):
        raise ValueError('Coefficient/imputer shape differs')
    numbers = [imputer.statistics_, model.coef_[0], model.intercept_, scaler.mean_, scaler.scale_]
    if not all(np.isfinite(v).all() for v in numbers) or np.any(scaler.scale_ <= 0):
        raise ValueError('Non-finite linear export parameters')
    output = Path(output); output.mkdir(parents=True, exist_ok=True)
    def array(name, values, kind='double'):
        values = list(values)
        # A no-missing fit still uses a legal C++ array; count remains zero.
        body = ','.join(format(float(v),'.17g') if kind=='double' else str(int(v)) for v in values) or '0'
        return f'static constexpr {kind} {name}[] = {{{body}}};\n'
    text = '#pragma once\n// Shared32 logistic evaluator; train-only preprocessing exported at full precision.\n'
    text += '#include <cmath>\n#include <array>\nnamespace candidate {\n'
    text += array('medians', imputer.statistics_)+array('indicators', indicators,'unsigned')
    text += array('coefficients',model.coef_[0])+array('means',scaler.mean_)+array('scales',scaler.scale_)
    text += f'static constexpr unsigned indicator_count={len(indicators)};\n'
    text += f'static constexpr double intercept={format(float(model.intercept_[0]),".17g")};\n'
    text += '''inline double predict(const double* input) {
  std::array<double,32+indicator_count> x{};
  for(unsigned i=0;i<32;++i)x[i]=std::isfinite(input[i])?input[i]:medians[i];
  for(unsigned i=0;i<indicator_count;++i)x[32+i]=std::isfinite(input[indicators[i]])?0.:1.;
  double z=intercept;
  for(unsigned i=0;i<x.size();++i)z+=coefficients[i]*((x[i]-means[i])/scales[i]);
  if(z>=0)return 1./(1.+std::exp(-z));
  const double e=std::exp(z);return e/(1.+e);
}
inline unsigned table_bytes(){return sizeof(medians)+sizeof(indicators)+sizeof(coefficients)+sizeof(means)+sizeof(scales)+sizeof(intercept);}
}
'''
    path = output/'candidate_linear.h'; path.write_text(text, encoding='utf-8', newline='\n')
    return path, {'family':'logistic','effective_inputs':32+len(indicators),'quantized':False,'scaler_exported':True}


def parity(bundle, X, output):
    output = Path(output)
    if bundle['spec']['family']=='logistic':
        header, structural = export_linear(bundle,output)
    else:
        structural=portable_forest.export_forest(bundle,output)
        header=output/'candidate_forest.h';structural['family']='extra'
    main = '''#include "HEADER"
#include <array>
#include <chrono>
#include <iomanip>
#include <iostream>
#include <sstream>
#include <string>
#include <vector>
int main(){
  std::vector<std::array<double,32>> rows;std::string line,token;
  while(std::getline(std::cin,line)){
    if(line.empty())continue;std::istringstream stream(line);std::array<double,32> row;
    for(auto& v:row){if(!(stream>>token))return 2;v=std::stod(token);}
    if(stream>>token)return 3;rows.push_back(row);
  }
  if(rows.empty())return 4;std::cout<<std::setprecision(17);
  for(const auto& row:rows)std::cout<<candidate::predict(row.data())<<'\\n';
  volatile double sink=0;const unsigned count=100000;
  auto start=std::chrono::steady_clock::now();
  for(unsigned i=0;i<count;++i)sink+=candidate::predict(rows[i%rows.size()].data());
  const auto elapsed=std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now()-start).count();
  std::cerr<<"{\\"iterations\\":"<<count<<",\\"host_mean_us\\":"<<double(elapsed)/count/1000.
           <<",\\"table_bytes\\":"<<candidate::table_bytes()<<"}\\n";
}
'''.replace('HEADER',header.name)
    source=output/'selected_parity.cpp';source.write_text(main,encoding='utf-8')
    binary=output/('selected_probe.exe' if os.name=='nt' else 'selected_probe')
    compiler=portable_forest.compiler();environment=dict(os.environ)
    environment['PATH']=str(Path(compiler).resolve().parent)+os.pathsep+environment.get('PATH','')
    built=subprocess.run([compiler,'-std=c++17','-O2',str(source),'-o',str(binary)],capture_output=True,text=True,env=environment,timeout=90)
    if built.returncode:raise RuntimeError(built.stderr[-5000:])
    inputs=np.asarray(X,dtype=float).copy();inputs[~np.isfinite(inputs)]=np.nan
    payload='\n'.join(' '.join('nan' if np.isnan(v) else format(float(v),'.17g') for v in row) for row in inputs)+'\n'
    result=subprocess.run([str(binary.resolve())],input=payload,text=True,capture_output=True,env=environment,timeout=90)
    if result.returncode:raise RuntimeError(result.stderr[-3000:])
    native=np.array([float(v) for v in result.stdout.splitlines()]);expected=selection.predict(bundle['pipeline'],inputs)
    if native.shape!=expected.shape:raise ValueError('Native shape differs')
    error=float(np.max(np.abs(native-expected))); mismatches=int(np.sum((native>=bundle['threshold'])!=(expected>=bundle['threshold'])))
    # Values essentially on a class boundary may round to adjacent doubles.
    # Never waive those decisions in the released data/probe parity set.
    if error>2e-12 or mismatches:raise ValueError(f'Native mismatch: error={error} classes={mismatches}')
    return {**structural,**json.loads(result.stderr),'vectors':len(inputs),'max_probability_error':error,
            'class_mismatches':mismatches,'header':header.name,'header_sha256':selection.sha(header.read_bytes()),
            'host_only':True,'esp_measured':False}


def refit(run=selection.RUN):
    run=Path(run); X,y,rows,groups=selection.begin(run)
    lock=json.loads((run/'selection.lock.json').read_text());choice=json.loads((run/'final-choice.json').read_text())
    if (selection.sha((run/'comparison.json').read_bytes())!=lock['comparison_sha256'] or
        selection.sha((run/'selection.lock.json').read_bytes())!=choice['family_selection_sha256']):
        raise ValueError('Selection evidence differs')
    directory=run/'final';directory.mkdir(exist_ok=True)
    if (directory/'refit.lock.json').exists():return verify(run)
    if (directory/'model.joblib').exists():raise ValueError('Interrupted refit; preserve evidence before retry')
    chosen=choice['chosen'];pipe=selection.fit(chosen['spec'],X,y,rows,selection.protocol()['final_seed'])
    if chosen['spec']['family']=='extra':pipe.set_params(model__n_jobs=1)
    version='shared_'+('lr' if chosen['spec']['family']=='logistic' else 'extra')+'_all15_wesad_v2'
    bundle={'pipeline':pipe,'spec':chosen['spec'],'threshold':chosen['threshold'],'calibration':None,
            'feature_names':list(study.FEATURES),'feature_version':study.VERSION,'model_version':version,
            'independent_test_available':False,'historical_test_consumed_for_fit':True}
    joblib.dump(bundle,directory/'model.joblib',compress=3)
    report={'format':'selected-shared-refit-v2','model_version':version,'spec':chosen['spec'],
            'threshold':chosen['threshold'],'fit_rows':len(y),'independent_accuracy_claim':False,
            'source_plan_sha256':selection.sha((run/'plan.json').read_bytes()),
            'selection_sha256':selection.sha((run/'selection.lock.json').read_bytes()),
            'final_choice_sha256':selection.sha((run/'final-choice.json').read_bytes()),
            'export_recipe_sha256':selection.sha(Path(__file__).read_bytes()),
            'packages':{p:importlib.metadata.version(p) for p in ('numpy','scikit-learn','joblib')}}
    selection.write(directory/'refit-report.json',report)
    frozen={'model_version':version,'model_sha256':selection.sha((directory/'model.joblib').read_bytes()),
            'report_sha256':selection.sha((directory/'refit-report.json').read_bytes()),
            'independent_test_claim':False}
    selection.write(directory/'refit.lock.json',frozen);return verify(run)


def verify(run=selection.RUN):
    run=Path(run);directory=run/'final';lock=json.loads((directory/'refit.lock.json').read_text())
    for name,key in [('model.joblib','model_sha256'),('refit-report.json','report_sha256')]:
        if selection.sha((directory/name).read_bytes())!=lock[key]:raise ValueError('Final artifact differs: '+name)
    report=json.loads((directory/'refit-report.json').read_text())
    for name,key in [('selection.lock.json','selection_sha256'),('final-choice.json','final_choice_sha256'),('plan.json','source_plan_sha256')]:
        if selection.sha((run/name).read_bytes())!=report[key]:raise ValueError('Refit parent differs: '+name)
    if selection.sha(Path(__file__).read_bytes())!=report['export_recipe_sha256']:raise ValueError('Frozen export recipe differs')
    return lock


def benchmark(run=selection.RUN):
    run=Path(run);refit(run);X,_,_,_=selection.begin(run)
    bundle=joblib.load(run/'final/model.joblib')  # Hash checked by refit/verify above.
    rng=np.random.default_rng(723);median=np.nanmedian(X,axis=0);spread=np.maximum(np.nanstd(X,axis=0),1e-6)
    probes=rng.normal(median,spread,(512,32));probes[rng.random(probes.shape)<.15]=np.nan
    probes=np.vstack((probes,np.full((1,32),np.nan),np.zeros((1,32)),np.full((1,32),1e6),np.full((1,32),-1e6)))
    native=parity(bundle,np.vstack((X,probes)),run/'final/native')
    measurements=[]
    for i in range(220):
        started=time.perf_counter_ns();selection.predict(bundle['pipeline'],X[i%len(X):i%len(X)+1])
        if i>=20:measurements.append((time.perf_counter_ns()-started)/1e6)
    report={'model_version':bundle['model_version'],'native':native,'model_sha256':verify(run)['model_sha256'],
            'python_single_row_ms_p50':float(np.median(measurements)),'python_single_row_ms_p95':float(np.percentile(measurements,95)),
            'historical_vectors':len(X),'synthetic_probes':len(probes),'esp_flashed':False,'independent_accuracy_claim':False}
    selection.write(run/'final/parity.json',report);return report


def benchmark_alternative(run=selection.RUN):
    """Cost comparison only. Cannot change the already locked winning family."""
    run=Path(run);X,y,rows,groups=selection.begin(run)
    lock=json.loads((run/'selection.lock.json').read_text())
    family='extra' if lock['selected_family']=='logistic' else 'logistic'
    chosen,_=selection.tune(family,X,y,rows,groups,selection.protocol()['final_seed'],5)
    pipe=selection.fit(chosen['spec'],X,y,rows,selection.protocol()['final_seed'])
    if family=='extra':pipe.set_params(model__n_jobs=1)
    bundle={'pipeline':pipe,'spec':chosen['spec'],'threshold':chosen['threshold'],'calibration':None}
    native=parity(bundle,np.vstack((X,np.full((1,32),np.nan))),run/'alternative/native')
    latencies=[]
    for i in range(220):
        start=time.perf_counter_ns();selection.predict(pipe,X[i%len(X):i%len(X)+1])
        if i>=20:latencies.append((time.perf_counter_ns()-start)/1e6)
    report={'family':family,'spec':chosen['spec'],'threshold':chosen['threshold'],'native':native,
            'python_single_row_ms_p50':float(np.median(latencies)),
            'python_single_row_ms_p95':float(np.percentile(latencies,95)),
            'selection_changed':False,'training_accuracy_reported':False}
    selection.write(run/'alternative/cost.json',report);return report
