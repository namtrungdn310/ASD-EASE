"""Execute notebooks with the current Python, saving outputs after each cell.

Run from the repository venv. Existing cells are executed sequentially in one
kernel per notebook; on error save the error output and stop immediately.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys
import tempfile
import time

import nbformat
from nbclient import NotebookClient

ROOT = Path(__file__).resolve().parents[1]


def execute(path):
    path = path.resolve()
    notebook = nbformat.read(path, as_version=4)
    nbformat.validate(notebook)
    for cell in notebook.cells:
        if cell.cell_type == "code": cell.outputs, cell.execution_count = [], None
    for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
        os.environ[name] = "2"
    with tempfile.TemporaryDirectory(prefix="asd-notebook-kernel-") as runtime:
        kernel_dir = Path(runtime) / "kernels" / "asd-local"
        kernel_dir.mkdir(parents=True)
        import json
        (kernel_dir / "kernel.json").write_text(json.dumps({"argv": [sys.executable, "-m", "ipykernel_launcher", "-f", "{connection_file}"],
            "display_name": "ASD-EASE local venv", "language": "python"}), encoding="utf-8")
        prior = os.environ.get("JUPYTER_PATH")
        os.environ["JUPYTER_PATH"] = runtime + (os.pathsep + prior if prior else "")
        try:
            client = NotebookClient(notebook, timeout=1200, kernel_name="asd-local", allow_errors=False,
                resources={"metadata": {"path": str(ROOT)}})
            with client.setup_kernel():
                for index, cell in enumerate(notebook.cells):
                    if cell.cell_type != "code": continue
                    first = cell.source.splitlines()[0] if cell.source else ""
                    print(f"START {path.name} cell {index + 1}: {first[:100]}", flush=True)
                    start = time.perf_counter()
                    try:
                        client.execute_cell(cell, index)
                    finally:
                        notebook.metadata["asd_execution"] = {"python": sys.executable, "last_cell_index": index,
                            "saved_after_each_cell": True}
                        # Persist on success and failure so VS Code can show the actual outputs.
                        nbformat.write(notebook, path)
                    print(f"DONE  {path.name} cell {index + 1} ({time.perf_counter()-start:.1f}s)", flush=True)
                    for output in cell.get("outputs", []):
                        if output.output_type == "stream":
                            for line in output.text.strip().splitlines()[-4:]: print("  " + line[:180], flush=True)
                notebook.metadata["asd_execution"]["complete"] = True
                nbformat.write(notebook, path)
        finally:
            if prior is None: os.environ.pop("JUPYTER_PATH", None)
            else: os.environ["JUPYTER_PATH"] = prior


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("notebooks", nargs="+", type=Path)
    args = parser.parse_args()
    for path in args.notebooks: execute(path)


if __name__ == "__main__": main()
