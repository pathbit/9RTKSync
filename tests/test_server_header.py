"""The Server header cannot announce the stack that serves the dashboard.

`BaseHTTPRequestHandler` answers, by default, `Server: BaseHTTP/0.6
Python/3.14.7` — the exact version of the interpreter, on the first line of EVERY
response, including the 401 that goes out before any authentication. It traveled
right above the CSP, the `X-Frame-Options: DENY` and the `nosniff` that the rest
of the header installs: the same response that closes the doors said which lock
it is.

An exact version is what a scanner needs to pick the right exploit, and nothing
in the product depends on publishing it.
"""

import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from nine_rtksync.web import DashboardHandler  # noqa: E402

HANDLER = ROOT / "src" / "nine_rtksync" / "web.py"

FORBIDDEN = ("python", "basehttp", "simplehttp", "wsgi")


class ServerHeaderLeaksNothing(unittest.TestCase):
    def test_the_handler_declares_its_own_name_and_an_empty_version(self):
        self.assertTrue(
            DashboardHandler.server_version,
            "without server_version the BaseHTTP default announces the Python version",
        )
        self.assertEqual(
            DashboardHandler.sys_version,
            "",
            "sys_version has to be empty: it is what carries 'Python/3.x.y'",
        )

    def test_version_string_returns_only_the_name(self):
        """Without overriding it, the value goes out with a spare space at the end."""
        source = HANDLER.read_text(encoding="utf-8")
        self.assertIn(
            "def version_string",
            source,
            "BaseHTTPRequestHandler concatenates server_version + ' ' + sys_version",
        )

    def test_the_announced_name_does_not_reveal_the_stack(self):
        announced = DashboardHandler.server_version
        for forbidden in FORBIDDEN:
            self.assertNotIn(
                forbidden,
                announced.lower(),
                f"the announced name ({announced!r}) gives away the stack",
            )


if __name__ == "__main__":
    unittest.main()
