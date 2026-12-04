"""Compile and verify study-only C++ prototype; never flash a board."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

import numpy as np

from src.feature_extraction import hr_continuation as hr

ROOT=Path(__file__).resolve().parents[2]


def verify():
    compiler=shutil.which('g++') or shutil.which('clang++')
    if not compiler:raise RuntimeError('Native C++ compiler is required')
    with tempfile.TemporaryDirectory(prefix='hr-continuation-') as directory:
        executable=Path(directory)/'hr-probe.exe'
        subprocess.run([compiler,'-std=c++17','-O2','-Wall','-Wextra','-Werror',
            '-I',str(ROOT/'edge_firmware/include'),
            str(ROOT/'edge_firmware/tests/native/hr_continuation_probe.cpp'),'-o',str(executable)],check=True,capture_output=True,text=True)
        tests=0
        for variant_index,variant in enumerate(hr.VARIANTS):
            commands=[];expected=[];rng=np.random.default_rng(20261203)
            for run in range(3):
                commands.append('R');rows=[];end=0
                for i in range(180):
                    end+=2000 if i==97 else 1000
                    value=None if i<4 or 35<=i<58 or rng.random()<.3 else float(rng.uniform(45,180))
                    rows.append({'end_ms':end,'hr':value})
                    commands.append(f'H {end} {"null" if value is None else value}')
                    if i%7==0:
                        start=max(0,end-60000)
                        annotated=hr.continue_rows(rows,variant)
                        selected=[r for r in annotated if start<r['end_ms']<=end][-60:]
                        weighted=[r for r in selected if r['hr_mean_weight']>0]
                        expected.append(float(np.average([r['hr_for_mean'] for r in weighted],
                            weights=[r['hr_mean_weight'] for r in weighted])) if weighted else np.nan)
                        commands.append(f'Q {start} {end}')
            actual=subprocess.run([str(executable),str(variant_index)],input='\n'.join(commands)+'\n',
                capture_output=True,text=True,check=True)
            values=[np.nan if s=='null' else float(s) for s in actual.stdout.splitlines()]
            np.testing.assert_allclose(values,expected,atol=1e-10,rtol=1e-10,equal_nan=True)
            tests+=len(expected)
        timing=json.loads(subprocess.run([str(executable),'bench'],capture_output=True,text=True,check=True).stdout)
    return {'parity':'PASS','window_comparisons':tests,'tolerance':1e-10,
        'cases':['first observation','12s expiry','owner reset','gaps','rolling 60s','nonuniform timestamp'],
        'compiler':compiler,'cost':timing,'board_run':False,'production_imports':False}
