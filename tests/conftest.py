from pathlib import Path

import pytest

SAMPLES = Path(__file__).resolve().parent.parent / "samples"


@pytest.fixture(scope="session")
def samples() -> Path:
    if not (SAMPLES / "meghna_dcf_clean.xlsx").exists():
        import subprocess
        import sys
        subprocess.run([sys.executable, str(SAMPLES / "make_samples.py")], check=True)
    return SAMPLES
