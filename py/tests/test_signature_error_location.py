"""A signature mismatch names where the offending function is defined: the module path and the source file.

Before this, check() printed "init() signature invalid" with no location, so the operator had to find the module
by hand. The location is the module the function belongs to (its __module__) and the file it is defined in.
"""

import argparse
import importlib
import inspect
import sys
import types
import unittest
from unittest.mock import patch

module = importlib.import_module("bbsengine6.module")


def _bad_init(args):  # missing **kwargs: fails the init contract
    return True


def _good_access(args, op, **kwargs):
    return True


def _good_buildargs(args, **kwargs):
    return None


def _good_main(args, **kwargs):
    return True


class TestCheckNamesTheLocation(unittest.TestCase):
    def setUp(self):
        self.args = argparse.Namespace(debug=False)
        self.messages = []
        patcher = patch.object(
            module.io, "echo",
            side_effect=lambda t="", *a, level=None, **k: self.messages.append((str(t), level)))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.modname = "_loc_probe_mod"
        self.addCleanup(lambda: sys.modules.pop(self.modname, None))

    def _run(self):
        mod = types.ModuleType(self.modname)
        mod.init = _bad_init
        mod.access = _good_access
        mod.buildargs = _good_buildargs
        mod.main = _good_main
        mod.__file__ = "/path/to/probe_mod.py"
        sys.modules[self.modname] = mod
        with patch.object(module, "get", side_effect=lambda mp, args, package=None: sys.modules[mp]), \
                patch.object(module, "get_require_registration", return_value=False):
            return module.check(self.args, self.modname, "run", silent=False)

    def test_the_signature_error_names_the_module(self):
        self.assertFalse(self._run())
        text = " ".join(t for t, _ in self.messages)
        self.assertIn(self.modname, text, self.messages)

    def test_the_signature_error_names_the_source_file(self):
        self.assertFalse(self._run())
        text = " ".join(t for t, _ in self.messages)
        # _bad_init is defined in this test file, so that is the file the error must name.
        self.assertIn(__file__, text, self.messages)


if __name__ == "__main__":
    unittest.main()
