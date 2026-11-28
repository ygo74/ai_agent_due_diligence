import ast
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parents[1] / "src" / "maf_due_diligence_agent"


def test_imports_have_no_application_creation_side_effect():
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import maf_due_diligence_agent; "
            "import maf_due_diligence_agent.app as app; assert not hasattr(app, 'app')",
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
        env=os.environ | {"SKILLS_PATH": "missing-on-purpose"},
    )
    assert result.returncode == 0, result.stderr


def test_core_layers_do_not_import_framework_or_outer_layers():
    forbidden = {
        "fastapi",
        "starlette",
        "agent_framework",
        "agent_framework_ag_ui",
        "pydantic",
        "httpx",
        "infrastructure",
        "presentation",
        "bootstrap",
    }
    for layer in ("domain", "application"):
        for source in (ROOT / layer).rglob("*.py"):
            tree = ast.parse(source.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    names = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom):
                    names = [node.module or ""]
                else:
                    continue
                assert not any(set(name.split(".")) & forbidden for name in names), source
