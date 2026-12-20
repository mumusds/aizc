"""Each of the backend's modules imports on its own, first in a fresh interpreter (T007 slice 13, review round 2,
R2-F02): an import cycle that one order of imports hides (the tests' and the worker's import extracting first) must not
break another (the api's routers, `import app.pipeline` alone). R4-F07: one interpreter per module, so that nothing
another module loaded (a library, a registry, a process's state) is there to lean on."""

import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2] / "backend"
FIRST = "import importlib, sys; importlib.import_module(sys.argv[1])"


def modules() -> list[str]:
    """Every module of app but Alembic's environment (it runs only under Alembic) and its revisions."""
    return sorted(
        ".".join(path.relative_to(BACKEND).with_suffix("").parts)
        for path in (BACKEND / "app").rglob("*.py")
        if path.name != "__init__.py" and "migrations" not in path.parts
    )


def imported_first(name: str) -> tuple[str, int, str]:
    """The module imported first in an interpreter of its own, within a time bound: its name, the exit code and the
    last line of what it wrote to stderr (the error's, when there is one)."""
    found = subprocess.run(
        [sys.executable, "-c", FIRST, name],
        cwd=BACKEND,
        env=os.environ | {"PYTHONDONTWRITEBYTECODE": "1"},
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    return name, found.returncode, (found.stderr.strip().splitlines() or [""])[-1]


def test_every_module_imports_on_its_own_first() -> None:
    names = modules()
    with ThreadPoolExecutor(max_workers=4) as pool:
        found = list(pool.map(imported_first, names))
    assert len(names) > 50
    assert [each for each in found if each[1:] != (0, "")] == []
