"""Kiểm điểm chất lượng C++ và gói serializer thực bằng schema backend."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import json
import argparse
from tempfile import TemporaryDirectory


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--write-fixtures',action='store_true');args=parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    firmware = root / "ai/edge_firmware"
    sys.path.insert(0, str(root / "backend"))
    from app.schemas.ingestion import InboundTelemetry

    compiler = shutil.which(os.environ.get("CXX", "g++")) or shutil.which("clang++")
    if not compiler:
        raise RuntimeError("Cần g++/clang++ để kiểm tra C++")
    with TemporaryDirectory(prefix="asd-quality-") as temporary:
        exe = Path(temporary) / ("quality.exe" if os.name == "nt" else "quality")
        subprocess.run([
            compiler, "-std=c++17", "-Wall", "-Wextra", "-Werror", "-O2",
            "-I", str(firmware / "tests/native/stubs"), "-I", str(firmware / "include"),
            "-I", str(firmware / ".pio/libdeps/esp32s3_supermini/ArduinoJson/src"),
            *(str(firmware / name) for name in ["tests/native/measurement_quality_test.cpp",
              "src/communication/telemetry_serializer.cpp", "src/communication/session_protocol.cpp"]),
            "-o", str(exe)], check=True)
        result = subprocess.run([str(exe)], capture_output=True, text=True)
        if result.returncode:
            raise RuntimeError(result.stdout + result.stderr)
        packets = 0
        modern=[];active=[]
        active_version=json.loads((firmware/'include/model_generated_shared_active.json').read_text())['model_version']
        for line in result.stdout.splitlines():
            if line.startswith("{"):
                packet = InboundTelemetry.model_validate_json(line)
                assert packet.telemetry().schema_version == "1.3"
                if packet.inference and packet.inference.lifecycle.version==3:
                    (active if packet.model_version==active_version else modern).append(json.loads(line))
                packets += 1
            else:
                print(line)
        assert packets == 11 and len(active)==1
        path=root/'docs/contracts/lifecycle_v3_examples.json'
        if args.write_fixtures:path.write_text(json.dumps(modern,indent=2)+'\n',encoding='utf-8')
        assert modern==json.loads(path.read_text(encoding='utf-8')),'C++ lifecycle examples drifted'
        path=root/'docs/contracts/lifecycle_v3_selected_example.json'
        if args.write_fixtures:path.write_text(json.dumps(active,indent=2)+'\n',encoding='utf-8')
        assert active==json.loads(path.read_text(encoding='utf-8')),'Selected C++ lifecycle example drifted'
        print(f"PASS: {packets} C++ quality packets through backend runtime schema")


if __name__ == "__main__":
    main()
