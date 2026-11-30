"""Static checks of scene.py before the dry-run probe.

usage: python lint_manim.py <caseDir>   -> {"ok": bool, "errors": [...]}
"""
from __future__ import annotations

import ast
import json
import os
import sys


def main() -> int:
    case_dir = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else ".")
    path = os.path.join(case_dir, "scene.py")
    errors: list[str] = []
    try:
        src = open(path, encoding="utf-8").read()
        tree = ast.parse(src, filename="scene.py")
    except FileNotFoundError:
        errors.append("scene.py does not exist")
        tree = None
    except SyntaxError as err:
        errors.append(f"scene.py:{err.lineno}: syntax error: {err.msg}")
        tree = None
    if tree is not None:
        classes = {n.name: n for n in tree.body if isinstance(n, ast.ClassDef)}
        direct = classes.get("Direct")
        if direct is None:
            errors.append("scene.py must define class Direct(NarratedScene)")
        elif not any(getattr(b, "id", "") == "NarratedScene" for b in direct.bases):
            errors.append("class Direct must subclass NarratedScene (from runtime_manim import A, at, NarratedScene)")
        imports = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        if "runtime_manim" not in imports:
            errors.append("import the timing runtime: from runtime_manim import A, at, NarratedScene")
    print(json.dumps({"ok": not errors, "errors": errors}))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
