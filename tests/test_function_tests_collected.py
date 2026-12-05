"""Every module-level `def test_*` in tests/ must be collected by the CI runner.

`unittest discover` silently skips plain functions in a file without a
`load_tests` hook, so this test runs discovery exactly as CI does and compares
the collected cases with the functions each file defines.
"""

from __future__ import annotations

import ast
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS))

import function_tests  # noqa: E402


def _cases(suite):
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from _cases(test)
        else:
            yield test


def uncollected_functions(tests_dir: Path) -> list[str]:
    collected: set[tuple[str, str]] = set()
    suite = unittest.TestLoader().discover(str(tests_dir), pattern="test_*.py", top_level_dir=str(tests_dir))
    for case in _cases(suite):
        if isinstance(case, unittest.FunctionTestCase):
            func = case._testFunc
            collected.add((func.__module__.rpartition(".")[2], func.__name__))

    missing = []
    for path in sorted(tests_dir.glob("test_*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
                if (path.stem, node.name) not in collected:
                    missing.append(f"{path.name}::{node.name}")
    return missing


class FunctionTestsCollectedTest(unittest.TestCase):
    def test_every_module_level_test_function_is_collected(self):
        self.assertEqual(
            uncollected_functions(TESTS),
            [],
            "add `load_tests = function_tests.load_tests_for(__name__)` to these files",
        )

    def test_guard_reports_a_file_without_the_hook(self):
        source = """
            def test_plain():
                assert True
        """
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "test_guard_probe_without_hook.py").write_text(textwrap.dedent(source), encoding="utf-8")
            self.assertEqual(uncollected_functions(Path(tmp)), ["test_guard_probe_without_hook.py::test_plain"])

    def test_guard_accepts_a_file_with_the_hook(self):
        source = f"""
            import sys
            sys.path.insert(0, {str(Path(function_tests.__file__).parent)!r})
            import function_tests

            def test_plain():
                assert True

            load_tests = function_tests.load_tests_for(__name__)
        """
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "test_guard_probe_with_hook.py").write_text(textwrap.dedent(source), encoding="utf-8")
            self.assertEqual(uncollected_functions(Path(tmp)), [])


if __name__ == "__main__":
    unittest.main()
