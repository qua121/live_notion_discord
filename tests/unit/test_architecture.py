"""依存の向き（外側から domain へ）のテスト"""

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(
    "layer, forbidden",
    [
        ("domain", {"application", "infrastructure", "presentation", "config"}),
        ("application", {"infrastructure", "presentation", "config"}),
    ],
)
def test_inner_layer_does_not_import_outer_layer(layer, forbidden):
    violations = []
    for path in (ROOT / layer).rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom):
                names = [node.module or ""]
            elif isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            else:
                continue
            violations += [f"{path.name}: {n}" for n in names if n.split(".")[0] in forbidden]
    assert violations == []
