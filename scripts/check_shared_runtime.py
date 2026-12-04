"""Exercise the actual SharedEdgeAiInference C++ wrapper without a board."""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile

ROOT=Path(__file__).resolve().parents[1]
FIRMWARE=ROOT/'ai/edge_firmware'

def main():
    compiler=shutil.which('g++') or shutil.which('clang++')
    if not compiler:raise RuntimeError('Native C++ compiler required')
    with tempfile.TemporaryDirectory(prefix='asd-shared-runtime-') as directory:
        exe=Path(directory)/('shared.exe' if os.name=='nt' else 'shared')
        subprocess.run([compiler,'-std=c++17','-O2','-Wall','-Wextra','-Werror',
            '-I',str(FIRMWARE/'tests/native/stubs'),'-I',str(FIRMWARE/'include'),
            str(FIRMWARE/'tests/native/shared_runtime_test.cpp'),'-o',str(exe)],check=True)
        subprocess.run([str(exe)],check=True)
        subprocess.run([compiler,'-std=c++17','-O2','-Wall','-Wextra','-Werror','-DASD_SHARED_MODEL_V1=1',
            '-I',str(FIRMWARE/'tests/native/stubs'),'-I',str(FIRMWARE/'include'),
            str(FIRMWARE/'tests/native/shared_runtime_test.cpp'),'-o',str(exe)],check=True)
        subprocess.run([str(exe)],check=True)
        print('PASS shared32 lifecycle with active selected model and explicit historical forest rollback')

if __name__=='__main__':main()
