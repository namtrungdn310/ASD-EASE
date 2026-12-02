"""Native HR recovery regression; synthetic references are not clinical accuracy."""
import argparse
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

root=Path(__file__).resolve().parents[1]

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline-ref',help='Optional immutable Git reference for before/after')
    args=parser.parse_args()
    compiler=shutil.which('g++') or shutil.which('clang++')
    if not compiler: raise RuntimeError('Need g++/clang++')
    with TemporaryDirectory(prefix='asd-hr-recovery-') as folder:
        temporary=Path(folder);flags=[]
        if args.baseline_ref:
            source=subprocess.check_output(['git','show',args.baseline_ref+':ai/edge_firmware/include/processing/hr_stability.h'],cwd=root).decode('utf-8')
            (temporary/'baseline_hr_stability.h').write_text(source.replace('HrStabilityFilter','HrBaseline'),encoding='utf-8')
            flags=['-DASD_HR_COMPARE_BASELINE=1']
        exe=temporary/'check.exe'
        subprocess.run([compiler,'-std=c++17','-O2','-Wall','-Wextra','-Werror',*flags,
            '-I',str(root/'ai/edge_firmware/include'),'-I',str(temporary),
            str(root/'ai/edge_firmware/tests/native/hr_filter_recovery_test.cpp'),'-o',str(exe)],check=True)
        subprocess.run([str(exe)],check=True)

if __name__=='__main__':main()
