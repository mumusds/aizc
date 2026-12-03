"""The end-to-end API's worker holds (tests/e2e/backend.py): a test holds the worker back with a file named by its
process; a hold whose process is gone is dropped, so a test killed before it let go cannot hold the worker for the rest
of the run, while another test's hold still holds it."""

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

_spec = importlib.util.spec_from_file_location("e2e_backend", Path(__file__).parents[1] / "e2e" / "backend.py")
assert _spec and _spec.loader
backend = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(backend)


def test_a_hold_of_a_process_that_is_gone_is_dropped_and_another_s_still_holds(tmp_path: Path) -> None:
    gone = subprocess.Popen([sys.executable, "-c", "pass"])
    gone.wait()  # its pid names no process now
    (tmp_path / f"{gone.pid}-killed.hold").touch()
    (tmp_path / f"{os.getpid()}-mine.hold").touch()
    assert backend.holding(tmp_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == [f"{os.getpid()}-mine.held", f"{os.getpid()}-mine.hold"]
    (tmp_path / f"{os.getpid()}-mine.hold").unlink()  # let go
    assert not backend.holding(tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_a_hold_not_named_by_a_process_holds_nothing(tmp_path: Path) -> None:
    (tmp_path / "anything.hold").touch()
    assert not backend.holding(tmp_path)
    assert list(tmp_path.iterdir()) == []
