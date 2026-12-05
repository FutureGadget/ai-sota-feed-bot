"""Collect plain module-level `def test_*` functions under `unittest discover`.

A test file with plain functions ends with:

    load_tests = function_tests.load_tests_for(__name__)

`tests/test_function_tests_collected.py` fails for any file that forgets it.
"""

from __future__ import annotations

import inspect
import sys
import unittest


def load_tests_for(module_name: str):
    def load_tests(loader, standard_tests, pattern):
        module = sys.modules[module_name]
        for name, obj in vars(module).items():
            if name.startswith("test_") and inspect.isfunction(obj) and obj.__module__ == module_name:
                standard_tests.addTest(unittest.FunctionTestCase(obj, description=name))
        return standard_tests

    return load_tests
