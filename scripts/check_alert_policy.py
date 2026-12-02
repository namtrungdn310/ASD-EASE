"""The same boundary fixtures run through production C++ and Python policy."""
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
ROOT=Path(__file__).resolve().parents[1]

def main():
    sys.path.insert(0,str(ROOT/'backend'))
    from app.services.teacher_alert_service import evaluate_stress_tier
    cases=json.loads((ROOT/'docs/contracts/alert_policy_v2.json').read_text())['cases']
    tiers=['NONE','MODERATE','HIGH']
    with tempfile.TemporaryDirectory(prefix='asd-policy-') as directory:
        exe=Path(directory)/('policy.exe' if os.name=='nt' else 'policy')
        subprocess.run([shutil.which('g++') or 'clang++','-std=c++17','-O2','-Wall','-Wextra','-Werror',
            '-I',str(ROOT/'ai/edge_firmware/include'),str(ROOT/'ai/edge_firmware/tests/native/alert_policy_harness.cpp'),'-o',str(exe)],check=True)
        result=subprocess.run([str(exe)],input=''.join(f'{tiers.index(a)} {p}\n' for a,p,_ in cases),text=True,capture_output=True,check=True)
        assert len(result.stdout.splitlines())==len(cases)
        for (previous,p,expected),line in zip(cases,result.stdout.splitlines()):
            ppm,tier=map(int,line.split())
            assert ppm==math.floor(p*1000000+.5) and tiers[tier]==expected
            assert evaluate_stress_tier(previous,'ATTENTION',ppm/1000000)==expected
    print(f'PASS: {len(cases)} C++/Python canonical alert-policy boundaries')

if __name__=='__main__':main()
