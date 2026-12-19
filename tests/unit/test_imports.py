"""Each of the backend's modules imports on its own, first in a fresh interpreter (T007 slice 13, review round 2,
R2-F02): an import cycle that one order of imports hides (the tests' and the worker's import extracting first) must not
break another (the api's routers, `import app.pipeline` alone)."""

import os
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2] / "backend"
# For each module, in one interpreter: every module of app dropped, then this one imported first. A module that
# cannot is listed with its error's type; the list is the answer.
EACH_ALONE = """
import importlib, json, sys
failed = []
for name in json.loads(sys.argv[1]):
    for loaded in [m for m in sys.modules if m == "app" or m.startswith("app.")]:
        del sys.modules[loaded]
    try:
        importlib.import_module(name)
    except Exception as error:
        failed.append([name, type(error).__name__])
print(json.dumps(failed))
"""


def modules() -> list[str]:
    """Every module of app but Alembic's environment (it runs only under Alembic) and its revisions."""
    return sorted(
        ".".join(path.relative_to(BACKEND).with_suffix("").parts)
        for path in (BACKEND / "app").rglob("*.py")
        if path.name != "__init__.py" and "migrations" not in path.parts
    )


def test_every_module_imports_on_its_own_first() -> None:
    import json

    names = modules()
    found = subprocess.run(
        [sys.executable, "-c", EACH_ALONE, json.dumps(names)],
        cwd=BACKEND,
        env=os.environ | {"PYTHONDONTWRITEBYTECODE": "1"},
        capture_output=True,
        text=True,
        timeout=600,
        check=False,
    )
    assert (len(names) > 50, found.returncode, found.stdout.strip(), found.stderr) == (True, 0, "[]", "")
