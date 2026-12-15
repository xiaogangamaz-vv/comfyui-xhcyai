"""Run the in-repo mock unit tests (the merge gate).

No secrets, no live calls to the API origin, no registry publish.

The repository root is a ComfyUI package whose __init__.py uses relative
imports, so pytest must not import that file. This script copies the test
modules into a plain temp directory and runs them with the repo root on
PYTHONPATH -- the same arrangement CI uses, on Windows and Linux alike.

Excluded:
  test_api.py   -- manual live probe, needs a real key
  test_nodes.py -- imports a machine-local ComfyUI tree not in this repo

Usage:  python scripts/run_mock_tests.py [extra pytest args...]
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXCLUDED = {"test_api.py", "test_nodes.py"}


def main(argv: list[str]) -> int:
    work = Path(tempfile.mkdtemp(prefix="xhcy-mock-tests-"))
    try:
        copied = []
        for test_file in sorted(ROOT.glob("test_*.py")):
            if test_file.name in EXCLUDED:
                continue
            shutil.copy2(test_file, work / test_file.name)
            copied.append(test_file.name)
        if not copied:
            print("no mock test modules found", file=sys.stderr)
            return 2
        shutil.copytree(ROOT / "web", work / "web")
        env = dict(os.environ)
        env["PYTHONPATH"] = str(ROOT) + os.pathsep + env.get("PYTHONPATH", "")
        cmd = [
            sys.executable, "-m", "pytest", "-q", str(work),
            "--rootdir", str(work), "-c", os.devnull, *argv,
        ]
        print("+", " ".join(cmd), f"({len(copied)} test modules)")
        return subprocess.run(cmd, env=env).returncode
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
