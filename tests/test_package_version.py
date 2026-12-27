"""The package says which version it is from one source: its own metadata.

``__version__`` was a literal that nobody remembered to change: it said 1.0.3
while pyproject.toml said 1.0.4. It is now read from the installed package or,
in a source tree that was never installed, from pyproject.toml itself.
"""

import importlib
import importlib.metadata
import importlib.util
import re
import unittest
from pathlib import Path
from unittest.mock import patch

import nine_rtksync

PYPROJECT = (Path(__file__).resolve().parents[1] / "pyproject.toml").read_text(encoding="utf-8")


def declared(key):
    """Value of `key` in the [project] table of pyproject.toml."""
    return re.search(rf'^{key}\s*=\s*"([^"]+)"', PYPROJECT, re.MULTILINE).group(1)


class TestVersion(unittest.TestCase):
    def reload_with(self, **behaviour):
        self.addCleanup(importlib.reload, nine_rtksync)
        with patch("importlib.metadata.version", **behaviour) as asked:
            importlib.reload(nine_rtksync)
        return asked

    def test_it_is_the_version_of_the_installed_package(self):
        asked = self.reload_with(return_value="9.9.9")

        self.assertEqual(nine_rtksync.__version__, "9.9.9")
        asked.assert_called_once_with(declared("name"))

    def test_a_source_tree_that_was_never_installed_reports_what_pyproject_declares(self):
        self.reload_with(side_effect=importlib.metadata.PackageNotFoundError(declared("name")))

        self.assertEqual(nine_rtksync.__version__, declared("version"))

    def test_as_it_runs_here_it_is_what_pyproject_declares_or_what_is_installed(self):
        try:
            expected = importlib.metadata.version(declared("name"))
        except importlib.metadata.PackageNotFoundError:
            expected = declared("version")

        self.assertEqual(importlib.reload(nine_rtksync).__version__, expected)


class TestEntryPoint(unittest.TestCase):
    def test_the_module_its_docstring_tells_people_to_run_exists(self):
        entry = importlib.import_module("nine_rtksync.__main__")

        named = re.search(r"python3 -m ([A-Za-z0-9_.]+)", entry.__doc__).group(1)

        self.assertEqual(named, "nine_rtksync")
        self.assertIsNotNone(importlib.util.find_spec(named))


if __name__ == "__main__":
    unittest.main()
