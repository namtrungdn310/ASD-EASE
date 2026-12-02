"""Kiểm C++ WESAD, Kalman, hybrid và độ khớp export mà không cần dữ liệu cá nhân."""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
import random
import shutil
import struct
import subprocess
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
FIRMWARE = ROOT / "ai/edge_firmware"


def float32(value: float) -> float:
    return struct.unpack("f", struct.pack("f", value))[0]


def write_parity_fixture(path: Path) -> None:
    report = json.loads((ROOT / "ai/models/device/real-p01-v1/report.json").read_text(encoding="utf-8"))
    candidate = report["candidate_artifact_noorient32_c005"]
    hybrid = report["hybrid_artifact_active_30_70"]
    wesad = json.loads((ROOT / "ai/models/production/wesad_logistic_regression_v1.json").read_text(encoding="utf-8"))
    names = list(wesad["folded_weights"])
    assert len(names) == 36 and set(names) == set(candidate["folded_weights"])
    rng = random.Random(2301)
    clamp = hybrid["branch_logit_clamp"]

    def clipped(value: float) -> float:
        return max(-clamp, min(clamp, value))

    with path.open("w", encoding="utf-8") as handle:
        handle.write("# Synthetic export parity vectors; not participant samples or accuracy validation.\n")
        for row in range(512):
            values = [float32(candidate["scaler_means"][name] + rng.uniform(-0.5, 0.5) * candidate["scaler_scales"][name]) for name in names]
            # Kiểm cả nhánh blend và hai điều kiện ngoài miền huấn luyện.
            values[0] = float32(2.0 if row % 3 != 1 else 5.0)
            values[8] = float32(0.1 if row % 3 != 2 else 0.7)
            z_device = candidate["folded_bias"] + sum(candidate["folded_weights"][name] * value for name, value in zip(names, values))
            z_wesad = wesad["folded_bias"] + sum(wesad["folded_weights"][name] * value for name, value in zip(names, values))
            z_platt = clipped(hybrid["platt_a"] * z_wesad + hybrid["platt_b"])
            z_hybrid = z_platt if values[0] > 4.5 or values[8] > 0.60 else hybrid["wesad_weight"] * z_platt + (1.0 - hybrid["wesad_weight"]) * clipped(z_device)
            probability = 1.0 / (1.0 + math.exp(-max(-700.0, min(700.0, z_device))))
            handle.write("\t".join(format(value, ".17g") for value in [z_device, probability, z_hybrid, *values]) + "\n")


def main() -> None:
    compiler = shutil.which(os.environ.get("CXX", "g++")) or shutil.which("clang++")
    if not compiler:
        raise RuntimeError("Cần g++/clang++; không thay kiểm C++ bằng fixture Python")
    with TemporaryDirectory(prefix="asd-edge-ai-integration-") as directory:
        temporary = Path(directory)
        parity = temporary / "synthetic-parity.tsv"
        write_parity_fixture(parity)
        for case in ("edge_ai_upgrade_test", "hybrid_inference_test", "candidate_parity_test"):
            output = temporary / (case + (".exe" if os.name == "nt" else ""))
            subprocess.run([compiler, "-std=c++17", "-O1", "-Wall", "-Wextra", "-Werror",
                            "-I", str(FIRMWARE / "tests/native/stubs"), "-I", str(FIRMWARE / "include"),
                            str(FIRMWARE / "tests/native" / f"{case}.cpp"), "-o", str(output)], check=True)
            print(f"Running {case}", flush=True)
            subprocess.run([str(output), *([str(parity)] if case == "candidate_parity_test" else [])], check=True)
    print("PASS: WESAD fallback, Kalman, default hybrid and 512 synthetic export parity vectors")


if __name__ == "__main__":
    main()
