"""Check the exact filesystem receipt and run maintained checks on a disposable copy."""

import ast
import json
import os
import re
import shutil
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

from mirror import LABELS, need
from payload import tree


def checker(directory):
    files = {"restore_common.py": "require", "check_restore.py": "check_data"}
    scope = {"re": re, "closing": closing, "sqlite3": sqlite3}
    for file, name in files.items():
        # Ship precisely the functions used by the existing CSI proof, without its CLI.
        source = Path(__file__).with_name(file).read_text()
        functions = [
            n
            for n in ast.parse(source).body
            if isinstance(n, ast.FunctionDef) and n.name == name
        ]
        need(len(functions) == 1, "Checker definition missing")
        exec(ast.get_source_segment(source, functions[0]), scope)
    receipt = scope["check_data"](directory)
    need(
        receipt["sqlite_integrity"] == receipt["foreign_keys"] == "ok"
        and receipt["users"] > 0
        and receipt["encrypted_records"] > 0,
        "Application receipt incomplete",
    )
    return {
        k: receipt[k] for k in ("users", "encrypted_records", "encrypted_attachments")
    }


def verify(source, destination):
    evidence = tree(source)
    need(evidence == {k: LABELS[k] for k in evidence}, "Frozen tree differs")
    shutil.copytree(
        source,
        destination,
        ignore=lambda p, names: ["lost+found"] if Path(p) == source else [],
    )
    result = checker(destination)
    for path in [destination, *destination.rglob("*")]:
        os.chown(path, 1000, 1000)
    print(json.dumps({**evidence, **result}, sort_keys=True))


if __name__ == "__main__":
    try:
        verify(Path(sys.argv[1]), Path(sys.argv[2]))
    except Exception as error:
        print(
            "Filesystem/application check failed:",
            type(error).__name__,
            file=sys.stderr,
        )
        raise SystemExit(1) from None
