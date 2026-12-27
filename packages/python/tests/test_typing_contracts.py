"""Run the repository's type checker over code that uses the public API as a caller would."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
CONTRACTS = Path(__file__).parent / "typing_contracts.py"


def pyrefly(path: Path) -> subprocess.CompletedProcess[str]:
    command = [sys.executable, "-m", "pyrefly", "check", "--config", str(REPO_ROOT / "pyproject.toml"), str(path)]
    return subprocess.run(command, cwd=REPO_ROOT, capture_output=True, text=True, check=False)


def test_public_api_type_checks() -> None:
    result = pyrefly(CONTRACTS)

    assert result.returncode == 0, result.stdout + result.stderr


def test_the_type_checker_reports_a_wrong_call(tmp_path: Path) -> None:
    wrong = tmp_path / "wrong.py"
    wrong.write_text(CONTRACTS.read_text(encoding="utf-8").replace("preset_id: UUID", "preset_id: int"))

    result = pyrefly(wrong)

    assert result.returncode != 0
    assert result.stdout.count("bad-argument-type") == 8, result.stdout + result.stderr
