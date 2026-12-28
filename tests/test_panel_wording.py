"""The dashboard says what happened, in the words of this gateway."""

import unittest

from nine_rtksync import web as web_server
from nine_rtksync.i18n import translate
from nine_rtksync.render import render_cron_history


class Scheduler:
    def __init__(self, entry):
        self.entry = entry

    def trigger_now(self):
        return self.entry


class WhatThePanelSays(unittest.TestCase):
    def run_now(self, entry):
        handler = web_server.DashboardHandler.__new__(web_server.DashboardHandler)
        notices = []
        handler.cron_scheduler = Scheduler(entry)
        handler.resolve_language = lambda: "en"
        handler.invalidate_caches = lambda: None
        handler.redirect_to_dashboard = lambda tone, text: notices.append((tone, text))
        handler.handle_cron_action()
        return notices[0]

    def test_a_failed_run_says_why_instead_of_counting_zero(self):
        tone, text = self.run_now({"success": False, "error": "list_keys: HTTP 401", "durationMs": 9})
        self.assertEqual(tone, "warning")
        self.assertIn("HTTP 401", text)
        self.assertNotIn("0 inspected", text)

    def test_a_cycle_with_nothing_to_report_is_not_called_no_cycle(self):
        entry = {"timestamp": "2026-12-26T10:00:00Z", "success": True, "log": []}
        history = render_cron_history([entry], "en")
        self.assertNotIn(translate("cron.no_runs", "en"), history)
        self.assertIn(translate("cron.nothing_logged", "en"), history)

    def test_the_empty_cards_describe_this_gateway(self):
        for lang in ("en", "pt", "es"):
            self.assertNotIn("router_settings", translate("combos.empty_hint", lang))
        ran = translate("action.cron_ran", "en", duration=1, inspected=4, findings=2)
        self.assertIn("2 renewed", ran)


if __name__ == "__main__":
    unittest.main()
