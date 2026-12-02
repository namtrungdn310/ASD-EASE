"""Execute production C++ raw batching/serializer and validate the runtime schemas."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import argparse

ROOT=Path(__file__).resolve().parents[1]
FIRMWARE=ROOT/'ai/edge_firmware'

def native_packets():
    compiler=shutil.which('g++') or shutil.which('clang++')
    if not compiler:raise RuntimeError('Native C++ compiler required')
    with tempfile.TemporaryDirectory(prefix='asd-raw-native-') as directory:
        exe=Path(directory)/('raw.exe' if os.name=='nt' else 'raw')
        subprocess.run([compiler,'-std=c++17','-O2','-Wall','-Wextra','-Werror',
            '-I',str(FIRMWARE/'include'),'-I',str(FIRMWARE/'.pio/libdeps/esp32s3_supermini/ArduinoJson/src'),
            str(FIRMWARE/'tests/native/raw_recorder_test.cpp'),
            str(FIRMWARE/'src/communication/raw_serializer.cpp'),'-o',str(exe)],check=True)
        result=subprocess.run([str(exe)],text=True,capture_output=True,check=True)
        return [json.loads(line) for line in result.stdout.splitlines()],result.stderr.strip()

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--write-fixtures',action='store_true');args=parser.parse_args()
    sys.path.insert(0,str(ROOT/'backend'))
    from app.schemas.raw_batch import RawBatch
    from app.schemas.control import FinalSummary
    packets,benchmark=native_packets()
    batches=[RawBatch.model_validate(p) for p in packets[:-1]]
    summary=FinalSummary.model_validate(packets[-1])
    assert [len(p.ppg.red) for p in batches]==[50,10]
    assert summary.cutoff_timestamp_ms==1200 and summary.total_generated_batches==2
    path=ROOT/'docs/contracts/raw_native_examples.json'
    if args.write_fixtures:path.write_text(json.dumps(packets,indent=2)+'\n',encoding='utf-8')
    assert packets==json.loads(path.read_text(encoding='utf-8')),'Native raw fixtures drifted'
    print(benchmark)
    print('PASS C++ raw -> Pydantic: 2 batches and frozen final summary; no hardware claim')

if __name__=='__main__':main()
