"""The CMS is a standalone Django app: no import of any host project's packages."""

from __future__ import annotations

import ast
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1] / "cms"
FORBIDDEN = {"core", "workspace", "studio", "contrib", "website", "apps", "utils", "primitives", "config",
             "cortex_site", "piicrypt"}


def test_no_host_project_imports():
    offenders = []
    for path in PACKAGE.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module]
            offenders += [f"{path.relative_to(PACKAGE)}: {name}" for name in names if name.split(".")[0] in FORBIDDEN]
    assert offenders == []
