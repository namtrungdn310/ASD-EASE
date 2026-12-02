"""Local candidate export and host C++ parity; never writes production headers."""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import shutil
import subprocess

import numpy as np

from src.models import shared_stress_study as study


def effective_float32_cut(threshold):
    cut = np.float32(threshold)
    if float(cut) > threshold: cut = np.nextafter(cut, np.float32(-np.inf))
    return float(cut)


def compiler():
    configured = os.environ.get("CXX")
    if configured: return configured
    for candidate in ("g++", "clang++", "C:/msys64/ucrt64/bin/g++.exe"):
        found = shutil.which(candidate)
        if found: return found
        if Path(candidate).is_file(): return candidate
    raise RuntimeError("A C++17 compiler is required; do not replace native parity with Python-only fixtures")


def export_forest(bundle, output):
    pipe = bundle["pipeline"]
    if pipe.named_steps["scaler"] != "passthrough": raise ValueError("This export requires unscaled tree inputs")
    forest = pipe.named_steps["model"]
    if not hasattr(forest, "estimators_") or len(forest.classes_) != 2 or list(forest.classes_) != [0, 1]:
        raise ValueError("Expected a fitted binary sklearn forest")
    imputer = pipe.named_steps["imputer"]
    if len(imputer.statistics_) != 32 or not np.isfinite(imputer.statistics_).all():
        raise ValueError("Expected finite train medians for 32 features")
    indicators = [int(v) for v in imputer.indicator_.features_]
    nodes, roots, cutoff_checks = [], [], 0
    for estimator in forest.estimators_:
        tree = estimator.tree_
        offset = len(nodes)
        roots.append(offset)
        for index in range(tree.node_count):
            if tree.children_left[index] < 0:
                values = tree.value[index, 0]
                nodes.append((-1, -1, -1, 0., float(values[1] / values.sum())))
            else:
                raw_threshold = float(tree.threshold[index])
                cut = effective_float32_cut(raw_threshold)
                # sklearn converts tree inputs to float32 but stores float64 thresholds.
                # Nearest rounding up would route one representable value incorrectly.
                for value in (np.nextafter(np.float32(cut), np.float32(-np.inf)), np.float32(cut), np.nextafter(np.float32(cut), np.float32(np.inf))):
                    if (float(value) <= raw_threshold) != (float(value) <= cut):
                        raise ValueError("Effective float32 cut does not preserve the decision")
                    cutoff_checks += 1
                nodes.append((int(tree.feature[index]), offset + int(tree.children_left[index]),
                              offset + int(tree.children_right[index]), cut, 0.))
    if len(nodes) >= 32767: raise ValueError("Forest exceeds int16 index capacity")
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    def number(value): return format(float(value), ".17g")
    node_lines = ["  {%d,%d,%d,static_cast<float>(%s),%s}" % (feature, left, right, number(cut), number(value))
                  for feature, left, right, cut, value in nodes]
    calibration = bundle["calibration"]
    probability = ("p=std::max(1e-6,std::min(1.-1e-6,p)); p=1./(1.+std::exp(-(%s*std::log(p/(1.-p))+%s)));" %
                   (number(calibration["slope"]), number(calibration["intercept"]))) if calibration else ""
    header = '''#pragma once
// OFFLINE CANDIDATE ONLY. This is NOT the production 36-feature firmware model.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <limits>
namespace candidate {
struct Node { int16_t feature,left,right; float cut; double probability; };
static constexpr Node nodes[] = {
''' + ",\n".join(node_lines) + '''
};
static constexpr int16_t roots[] = {''' + ",".join(map(str, roots)) + '''};
static constexpr double medians[] = {''' + ",".join(number(v) for v in imputer.statistics_) + '''};
static constexpr int indicators[] = {''' + (",".join(map(str, indicators)) if indicators else "0") + '''};
static constexpr int indicator_count = ''' + str(len(indicators)) + ''';
inline double predict(const double* raw) {
  float x[32+indicator_count];
  for(int i=0;i<32;++i) {
    if(std::isinf(raw[i])) return std::numeric_limits<double>::quiet_NaN();
    x[i]=static_cast<float>(std::isnan(raw[i])?medians[i]:raw[i]);
  }
  for(int i=0;i<indicator_count;++i) x[32+i]=std::isnan(raw[indicators[i]])?1.f:0.f;
  double p=0.;
  for(auto root:roots) {
    int index=root;
    while(nodes[index].feature>=0) {
      const Node& n=nodes[index]; index=x[n.feature]<=n.cut?n.left:n.right;
    }
    p+=nodes[index].probability;
  }
  p/=sizeof(roots)/sizeof(roots[0]);
  ''' + probability + '''
  return p;
}
inline unsigned table_bytes() { return sizeof(nodes)+sizeof(roots)+sizeof(medians)+sizeof(indicators); }
}
'''
    main = r'''#include "candidate_forest.h"
#include <array>
#include <chrono>
#include <iomanip>
#include <iostream>
#include <sstream>
#include <string>
#include <vector>
int main() {
  std::vector<std::array<double,32>> rows;
  std::string line;
  while(std::getline(std::cin,line)) {
    if(line.empty()) continue;
    std::istringstream stream(line); std::array<double,32> row; std::string token;
    for(auto& value:row) { if(!(stream>>token)) return 2; value=std::stod(token); }
    if(stream>>token) return 3;
    rows.push_back(row);
  }
  if(rows.empty()) return 4;
  std::cout<<std::setprecision(17);
  for(const auto& row:rows) std::cout<<candidate::predict(row.data())<<"\n";
  volatile double sink=0.;
  const int count=100000;
  auto start=std::chrono::steady_clock::now();
  for(int i=0;i<count;++i) sink+=candidate::predict(rows[i%rows.size()].data());
  auto ns=std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now()-start).count();
  std::cerr<<std::setprecision(12)<<"{\"host_cpp_mean_us\":"<<double(ns)/count/1000.
    <<",\"iterations\":"<<count<<",\"readonly_table_bytes\":"<<candidate::table_bytes()<<"}\n";
  return 0;
}
'''
    (output / "candidate_forest.h").write_text(header, encoding="utf-8")
    (output / "parity_main.cpp").write_text(main, encoding="utf-8")
    return {"nodes": len(nodes), "trees": len(roots), "effective_features": 32 + len(indicators),
            "cutoff_boundary_checks": cutoff_checks, "production_header_written": False}


def run_parity(bundle, X, output):
    output = Path(output)
    structural = export_forest(bundle, output)
    cxx = compiler()
    binary = output / ("forest_probe.exe" if os.name == "nt" else "forest_probe")
    environment = dict(os.environ)
    environment["PATH"] = str(Path(cxx).resolve().parent) + os.pathsep + environment.get("PATH", "")
    built = subprocess.run([cxx, "-std=c++17", "-O2", str(output / "parity_main.cpp"), "-o", str(binary)],
                           capture_output=True, text=True, env=environment, timeout=90)
    if built.returncode: raise RuntimeError(built.stderr[-5000:])
    payload = "\n".join(" ".join("nan" if np.isnan(v) else format(float(v), ".17g") for v in row) for row in X) + "\n"
    executed = subprocess.run([str(binary.resolve())], input=payload, text=True, capture_output=True,
                              env=environment, timeout=90)
    if executed.returncode: raise RuntimeError(executed.stderr[-5000:])
    native = np.array([float(v) for v in executed.stdout.splitlines()])
    python = study.predict_bundle(bundle, X)
    if native.shape != python.shape: raise ValueError("Native prediction shape mismatch")
    error = float(np.max(np.abs(native-python)))
    mismatches = int(np.sum((native >= bundle["threshold"]) != (python >= bundle["threshold"])))
    if error > 2e-12 or mismatches: raise ValueError(f"Native parity failed: error={error}, classes={mismatches}")
    version = subprocess.run([cxx, "--version"], capture_output=True, text=True, env=environment).stdout.splitlines()[0]
    return {**structural, **json.loads(executed.stderr.strip()), "fixture_rows": len(X),
        "max_probability_error": error, "class_mismatches": mismatches,
        "compiler": version, "host_only": True, "esp_measured": False,
        "header_sha256": study.sha((output / "candidate_forest.h").read_bytes())}


def benchmark_selected(run=study.RUN):
    run = Path(run)
    lock = study.verify_lock(run)
    bundle = study.load_bundle(lock["selected"], run)
    X, _, _ = study.load_partition("validation", run)
    train, _, _ = study.load_partition("train", run)
    # Synthetic numeric/missing-value coverage; never presented as measured sensor data.
    rng = np.random.default_rng(study.SEED)
    median, spread = np.nanmedian(train, axis=0), np.nanstd(train, axis=0)
    synthetic = rng.normal(median, np.maximum(spread, 1e-6), size=(512, 32))
    synthetic[rng.random(synthetic.shape) < .08] = np.nan
    fixtures = np.vstack([X, synthetic, np.full((1,32), np.nan)])
    native = run_parity(bundle, fixtures, run / "native-candidate")
    single_thread = copy.deepcopy(bundle)
    single_thread["pipeline"].named_steps["model"].n_jobs = 1
    reference, optimized = study.predict_bundle(bundle, X), study.predict_bundle(single_thread, X)
    error = float(np.max(np.abs(reference-optimized)))
    if error > 2e-12: raise ValueError("Single-thread probability changed")
    report = {"selected": lock["selected"], "selection_lock_sha256": study.sha((run / "selection.lock.json").read_bytes()),
        "parity_input": "validation + 512 synthetic vectors + all-missing probe; no test-driven selection",
        "native": native, "python_n_jobs_1": study.latency_report(single_thread, X),
        "python_thread_change_max_error": error,
        "locked_model_modified": False, "production_unchanged": True, "deployment_ready": False,
        "limitation": "Standalone model evaluator only; shared 32-feature extractor is not ported or validated on ESP"}
    study.write_json(run / "native-candidate-report.json", report)
    return report
