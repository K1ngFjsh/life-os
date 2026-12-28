"""Run the candidate's standard-library tests on an isolated copy of its code."""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import url2pathname


def main() -> int:
    if not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
        print("Run: python -I -S -B tools/check_offline.py", file=sys.stderr)
        return 2
    root = Path(__file__).resolve().parents[1]
    original_directory = Path.cwd()
    forbidden_events: list[str] = []

    with tempfile.TemporaryDirectory(prefix="life-os-check-") as scratch:
        workspace = Path(scratch)
        copy = workspace / "source"
        for name in ("app", "tests"):
            for source in (root / name).rglob("*"):
                if source.is_symlink():
                    raise RuntimeError(f"Unexpected symlink in {name}")
                if source.is_file() and source.suffix in {".py", ".sql", ".json"}:
                    target = copy / source.relative_to(root)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(source, target)
        private = workspace / "other-instance"
        private.mkdir()
        sentinel = private / "central.sqlite3"
        sentinel.write_bytes(b"fictional instance sentinel")
        os.environ["LIFEOS_CENTRAL_DB"] = str(sentinel)
        os.environ["MULTIUSER"] = "1"
        sys.path.insert(0, str(copy))
        os.chdir(copy)

        enforcing = True

        def guard(event, args):
            if not enforcing:
                return
            if event.startswith("socket.") or event in {"subprocess.Popen", "os.system", "os.posix_spawn"}:
                forbidden_events.append(event)
                raise RuntimeError(f"External operation in offline tests: {event}")
            if event in {"open", "sqlite3.connect"} and isinstance(args[0], (str, bytes, os.PathLike)):
                name = os.fsdecode(args[0])
                if event == "sqlite3.connect" and name.startswith("file:"):
                    parsed = urlsplit(name)
                    raw_path = ("//" + parsed.netloc if parsed.netloc else "") + parsed.path
                    name = url2pathname(raw_path)
                if name == ":memory:":
                    return
                path = Path(name).resolve()
                if path == private or private in path.parents:
                    forbidden_events.append("other instance access")
                    raise RuntimeError("Attempted access to another instance")

        sys.addaudithook(guard)
        try:
            suite = unittest.defaultTestLoader.discover(str(copy / "tests"))
            result = unittest.TextTestRunner(verbosity=2).run(suite)
            if result.testsRun == 0 or not result.wasSuccessful() or forbidden_events:
                return 1
        finally:
            enforcing = False
            os.chdir(original_directory)
            sys.path.remove(str(copy))
        if sentinel.read_bytes() != b"fictional instance sentinel":
            raise RuntimeError("Another instance changed during the tests")
    print("PASS: isolated source copy, Python socket calls blocked, no third-party packages.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
