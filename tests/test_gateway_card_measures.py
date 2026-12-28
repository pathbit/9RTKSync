"""The gateway card shows a measured status and latency, not the time of a cache read."""

import time
import unittest
from unittest.mock import patch

from nine_rtksync import web as web_server


class Answer:
    status = 204

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


class GatewayCard(unittest.TestCase):
    def setUp(self):
        web_server._gateway_probe_cache.clear()
        self.addCleanup(web_server._gateway_probe_cache.clear)

    def handler(self):
        handler = web_server.DashboardHandler.__new__(web_server.DashboardHandler)
        handler.router_url = "http://gateway.invalid:1"
        handler.db_path = ""
        handler.settings = None
        handler.cron_scheduler = None
        return handler

    def test_the_card_shows_what_the_last_probe_measured(self):
        def urlopen(request, timeout=None):
            time.sleep(0.05)
            return Answer()

        handler = self.handler()
        with patch("urllib.request.urlopen", urlopen):
            first = handler.collect_dashboard_state()["gateway"]
            cached = handler.collect_dashboard_state()["gateway"]
        for card in (first, cached):
            self.assertEqual(card["statusCode"], 204)
            self.assertGreaterEqual(card["latencyMs"], 40)


if __name__ == "__main__":
    unittest.main()
