"""
Regression (PROJ-135): a local name in main.py must not shadow an imported module.

`... as steps:` in event_generator (PROJ-156) made `steps` local to the whole
function, so `steps.ha_fast_step(...)` on the HA fast path raised
UnboundLocalError after Home Assistant had already switched the device; the
request then fell through to the LLM.
"""
import ast
from pathlib import Path

MAIN = Path(__file__).parent.parent / "app" / "main.py"


def _imported_names(tree: ast.Module) -> set[str]:
    names: set[str] = set()
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                names.add((alias.asname or alias.name).split(".")[0])
    return names


def _local_bindings(func: ast.AST) -> set[str]:
    bound: set[str] = set()
    for node in ast.walk(func):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            bound.add(node.id)
        elif isinstance(node, ast.arg):
            bound.add(node.arg)
    return bound


def test_no_function_shadows_an_imported_module():
    tree = ast.parse(MAIN.read_text(encoding="utf-8"))
    imported = _imported_names(tree)
    clashes = {
        f"{func.name}: {name}"
        for func in ast.walk(tree)
        if isinstance(func, (ast.FunctionDef, ast.AsyncFunctionDef))
        for name in _local_bindings(func) & imported
    }
    assert not clashes, f"local names shadow imports: {sorted(clashes)}"
