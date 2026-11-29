"""Make the Foundation tests runnable straight after a clean clone.

Generated outputs (normalized datasets, reports) are intentionally not tracked. When they are
missing, regenerate them once with the offline reproduction command; fail loudly if that fails.
"""
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
REQUIRED_OUTPUTS = ('normalized/rule_coverage.json', 'normalized/courses.json', 'reports/validation_report.json', 'reports/conflicts.json')


@pytest.fixture(scope='session', autouse=True)
def regenerated_outputs():
    if all((ROOT / rel).is_file() for rel in REQUIRED_OUTPUTS):
        return
    completed = subprocess.run([sys.executable, 'pipeline.py', 'repro'], cwd=ROOT, capture_output=True, text=True)
    if completed.returncode:
        pytest.fail(f'`python pipeline.py repro` failed:\n{completed.stdout[-1500:]}\n{completed.stderr[-1500:]}', pytrace=False)
