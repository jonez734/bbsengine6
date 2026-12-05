"""util.load_template: read a package-data template file from a nested subdirectory (for example skin/tmpl).

It reuses bbsengine6's package-data resolution (module.files) rather than importing importlib directly, and raises
a clear error when the file is missing.
"""

import pytest

from bbsengine6 import util


def test_loads_a_shipped_template_from_a_nested_subdirectory():
    text = util.load_template("bbsengine6", "tpl", "confirm.tpl")
    assert isinstance(text, str) and text.strip()


def test_a_missing_template_raises_a_clear_error():
    with pytest.raises(FileNotFoundError) as e:
        util.load_template("bbsengine6", "tpl", "does-not-exist.tmpl")
    assert "does-not-exist.tmpl" in str(e.value)


def test_the_subdirectory_is_a_path_of_segments():
    # Passing the segments separately and as one path gives the same file.
    a = util.load_template("bbsengine6", "tpl", "confirm.tpl")
    b = util.load_template("bbsengine6", "tpl/confirm.tpl")
    assert a == b


def test_the_loader_does_not_import_importlib_directly():
    import inspect

    src = inspect.getsource(util.load_template)
    assert "importlib" not in src
