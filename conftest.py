"""Load the same subprocess guard for repository-wide pytest runs."""

from pathlib import Path
from runpy import run_path


pytest_addoption = run_path(str(Path(__file__).parent / "bridge" / "tests" / "conftest.py"))["pytest_addoption"]
