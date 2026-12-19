"""inputfilename and the file verifiers copied from bbsengine5 work with bbsengine6's inputstring.

inputstring calls verify(buffer, **kwargs); the verifiers take (filename, **kw). inputfilename must not change the
process working directory, and the deprecated verifyFile* names must stay the deprecated aliases, not copies.
"""

import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from bbsengine6 import util


class TestVerifiers(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp()
        os.close(fd)
        self.addCleanup(os.unlink, self.path)

    def test_a_readable_file_passes_the_readable_verifier(self):
        self.assertTrue(util.verifyFileExistsReadable(self.path))

    def test_a_missing_file_fails_the_readable_verifier(self):
        self.assertFalse(util.verifyFileExistsReadable(self.path + ".missing"))

    def test_the_readable_writable_verifier_passes_for_a_writable_file(self):
        self.assertTrue(util.verifyFileExistsReadableWritable(self.path))

    def test_the_verifier_accepts_the_args_keyword_inputstring_passes(self):
        self.assertTrue(util.verifyFileExistsReadable(self.path, args=SimpleNamespace(debug=False)))

    def test_the_deprecated_names_are_the_deprecated_aliases_not_copies(self):
        self.assertTrue(util.verifyFileExistsReadable.__module__ == util.__name__)
        self.assertEqual(util.verifyFileExistsReadable.__name__, "verifyFileExistsReadable")
        self.assertEqual(
            [n for n in dir(util) if n == "verifyFileExistsReadable"].count("verifyFileExistsReadable"), 1)


class TestInputfilename(unittest.TestCase):
    def test_the_working_directory_is_not_changed(self):
        before = os.getcwd()
        with patch.object(util.io, "inputstring", return_value="x"):
            util.inputfilename(None, "name: ", os.path.join(tempfile.gettempdir(), "f.txt"))
        self.assertEqual(os.getcwd(), before)

    def test_inputstring_gets_the_verifier_and_the_default(self):
        seen = {}

        def fake(prompt, default, **kw):
            seen.update(
                prompt=prompt,
                default=default,
                verify=kw.get("verify"),
                completer=kw.get("completer"),
            )
            return "typed"

        with tempfile.TemporaryDirectory() as tmp:
            readable = os.path.join(tmp, "readable.txt")
            with open(readable, "w") as stream:
                stream.write("data")
            with patch.object(util.io, "inputstring", side_effect=fake):
                result = util.inputfilename(
                    None,
                    "name: ",
                    "/tmp/a.txt",
                    verify=util.verify_file_exists_readable,
                )
                self.assertEqual(result, "typed")
                self.assertTrue(callable(seen["verify"]))
                self.assertIsNot(seen["verify"], util.verify_file_exists_readable)
                self.assertTrue(seen["verify"](readable))
                self.assertFalse(seen["verify"](readable + ".missing"))
                self.assertTrue(callable(seen["completer"]))
        self.assertEqual(seen["default"], "/tmp/a.txt")

    def test_inputfilename_tab_completes_and_expands_home(self):
        with tempfile.TemporaryDirectory() as home:
            os.mkdir(os.path.join(home, "Documents"))
            with patch.dict(os.environ, {"HOME": home}):
                def fake(prompt, default, **kw):
                    matches = kw["completer"](
                        "Doc",
                        curpos=9,
                        full_buffer="$HOME/Doc",
                        word_start=6,
                        word_end=9,
                    )
                    self.assertEqual(matches, ["Documents/"])
                    return "$HOME/" + matches[0]

                with patch.object(util.io, "inputstring", side_effect=fake):
                    result = util.inputfilename(None, "name: ", "")
            self.assertEqual(result, os.path.join(home, "Documents") + os.sep)

    def test_middle_path_variable_expands_and_completes(self):
        with tempfile.TemporaryDirectory() as root:
            home = os.path.join(root, "home")
            os.makedirs(home)
            typed_directory = os.path.join(root, "outer", "$HOME") + os.sep
            typed_path = typed_directory + "bl"
            word_start = typed_path.rfind("bl")

            with patch.dict(os.environ, {"HOME": home}):
                expanded_directory = os.path.normpath(
                    util._expand_inputfilename_path(typed_directory)
                )
                os.makedirs(os.path.join(expanded_directory, "blah"))

                def fake(prompt, default, **kw):
                    matches = kw["completer"](
                        "bl",
                        curpos=len(typed_path),
                        full_buffer=typed_path,
                        word_start=word_start,
                        word_end=len(typed_path),
                    )
                    self.assertEqual(matches, ["blah/"])
                    return typed_path[:word_start] + matches[0]

                with patch.object(util.io, "inputstring", side_effect=fake):
                    result = util.inputfilename(None, "name: ", "")

            self.assertEqual(
                os.path.normpath(result), os.path.join(expanded_directory, "blah")
            )
            self.assertTrue(result.endswith(os.sep))

    def test_expanded_filename_is_passed_to_verifier(self):
        with tempfile.TemporaryDirectory() as home:
            readable = os.path.join(home, "readable.txt")
            with open(readable, "w") as stream:
                stream.write("data")
            with patch.dict(os.environ, {"HOME": home}):
                def fake(prompt, default, **kw):
                    self.assertTrue(kw["verify"]("$HOME/readable.txt"))
                    return "$HOME/readable.txt"

                with patch.object(util.io, "inputstring", side_effect=fake):
                    result = util.inputfilename(
                        None,
                        "name: ",
                        "",
                        verify=util.verify_file_exists_readable,
                    )
            self.assertEqual(result, readable)

    def test_default_completer_handles_named_tilde_directories(self):
        with tempfile.TemporaryDirectory() as home:
            os.mkdir(os.path.join(home, "Documents"))
            expanduser = os.path.expanduser

            def fake_expanduser(path):
                if path.startswith("~jam"):
                    return home + path[len("~jam") :]
                return expanduser(path)

            with patch.object(util.os.path, "expanduser", side_effect=fake_expanduser):
                matches = util._inputfilename_matches("~jam/Doc")
            self.assertEqual(matches, ["~jam/Documents/"])

    def test_returned_filename_expands_environment_and_named_tilde(self):
        with tempfile.TemporaryDirectory() as home:
            with patch.dict(os.environ, {"HOME": home}):
                with patch.object(util.io, "inputstring", return_value="$HOME/file.txt"):
                    env_result = util.inputfilename(None, "name: ", "")
            self.assertEqual(env_result, os.path.join(home, "file.txt"))

            expanduser = os.path.expanduser

            def fake_expanduser(path):
                if path.startswith("~jam"):
                    return home + path[len("~jam") :]
                return expanduser(path)

            with patch.object(util.os.path, "expanduser", side_effect=fake_expanduser):
                with patch.object(util.io, "inputstring", return_value="~jam/file.txt"):
                    tilde_result = util.inputfilename(None, "name: ", "")
            self.assertEqual(tilde_result, os.path.join(home, "file.txt"))

            with patch.object(util.os.path, "expanduser", side_effect=fake_expanduser):
                with patch.object(util.io, "inputstring", return_value="~jam"):
                    home_result = util.inputfilename(None, "name: ", "")
            self.assertEqual(home_result, home + os.sep)


if __name__ == "__main__":
    unittest.main()
