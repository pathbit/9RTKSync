"""Every page served declares the tab icon.

`/favicon.ico` answers 401 behind Basic Auth, so the browser cannot fetch it:
without an embedded `<link rel="icon">`, the tab is left with the generic
square. The dashboard is a tab the operator keeps open all day, and three
generic tabs side by side cannot be told apart.

The icon goes as a data URI for exactly that reason — it depends on no request,
and so it also works on the error page, which is served before any
authentication.
"""

import pathlib
import re
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from nine_rtksync import render  # noqa: E402

RENDER = ROOT / "src" / "nine_rtksync" / "render.py"


class EveryPageHasAnIcon(unittest.TestCase):
    def setUp(self):
        self.source = RENDER.read_text(encoding="utf-8")

    def test_the_icon_is_a_single_constant(self):
        """Duplicating the SVG on each page is how the two copies drift apart."""
        self.assertIsNotNone(
            re.search(r"^FAVICON = ", self.source, re.M),
            "the icon has to be a constant at the top of the module",
        )
        self.assertEqual(
            self.source.count("data:image/svg+xml"),
            1,
            "the icon SVG appears more than once: that is how copies drift apart",
        )

    def test_every_served_document_declares_the_icon(self):
        """Counts the <head> tags and requires a <link rel=icon> for each one."""
        heads = self.source.count("<head>")
        icons = len(re.findall(r'<link rel="icon" href="\{FAVICON\}">', self.source))
        self.assertEqual(
            icons,
            heads,
            f"{heads} documents served and {icons} icon declarations: "
            "the tab of one of them is left with the generic icon",
        )

    def test_the_icon_needs_no_request(self):
        """An href to a file would be fetched, and /favicon.ico answers 401."""
        self.assertTrue(
            render.FAVICON.startswith("data:"),
            "the icon has to be a data URI: any URL would be fetched and get a 401",
        )


if __name__ == "__main__":
    unittest.main()
