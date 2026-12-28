"""Responses raised as HTTPError must be closed without waiting for garbage collection."""

import io
import json
import unittest.mock
import urllib.error

from nine_rtksync import gateway, web
from nine_rtksync.models import ConnectionRecord
from nine_rtksync.providers.google import GoogleProvider
from nine_rtksync.providers.local import LocalProvider
from nine_rtksync.providers.oauth import GenericOAuthProvider

URL = "https://gateway.invalid"


class HTTPErrorCleanup(unittest.TestCase):
    def setUp(self):
        self.responses = []

    def refuse(self, request, timeout=None):
        error = urllib.error.HTTPError(request.full_url, 401, "Unauthorized", {}, io.BytesIO(b"denied"))
        self.responses.append(error)
        self.addCleanup(error.close)
        raise error

    def tearDown(self):
        self.assertTrue(self.responses)
        self.assertTrue(all(error.closed for error in self.responses))

    def test_gateway_probe_preserves_the_status(self):
        with unittest.mock.patch("urllib.request.urlopen", self.refuse):
            self.assertEqual(gateway.probe_models(URL)["statusCode"], 401)

    def test_dashboard_diagnostics_preserve_the_status(self):
        handler = unittest.mock.Mock(db_path="")
        handler.gateway_url.return_value = URL
        with unittest.mock.patch("urllib.request.urlopen", self.refuse):
            web.DashboardHandler.handle_test_gateway(handler)
        result = json.loads(handler.respond_json.call_args.args[0])
        self.assertEqual(result["httpStatusCode"], 401)

    def test_each_local_catalogue_attempt_closes_its_response(self):
        with unittest.mock.patch("urllib.request.urlopen", self.refuse):
            models, error = LocalProvider().discover_models(URL)
        self.assertEqual(models, [])
        self.assertIn("401", error)

    def test_google_refresh_reads_the_error_body_before_closing(self):
        with unittest.mock.patch("urllib.request.OpenerDirector.open", side_effect=self.refuse):
            result = GoogleProvider().refresh_oauth_token("refresh", "client", "secret")
        self.assertEqual(result, (False, None, "HTTP 401: denied"))

    def test_generic_refresh_closes_the_refusal(self):
        data = {"refreshToken": "old", "expiresAt": "2020-01-01T00:00:00Z"}
        data.update(clientId="client", tokenUrl=URL)
        conn = ConnectionRecord(id="1", provider="other", name="Fake", created_at="", updated_at="",
                                data_raw=json.dumps(data))
        with unittest.mock.patch("urllib.request.OpenerDirector.open", side_effect=self.refuse):
            self.assertFalse(GenericOAuthProvider().check_and_refresh(conn)[0])

    def test_gateway_catalogue_remains_unreachable(self):
        result = gateway.fetch_gateway_models(URL, "fake-key", opener=self.refuse)
        self.assertEqual(result, (gateway.CATALOG_UNREACHABLE, []))
