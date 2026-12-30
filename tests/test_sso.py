"""The happy path of SSO proves nothing. These tests exercise the bad path.

A federated flow is a sequence of checks, and every check that is missing is a
door. Testing only the successful sign-in measures whether the door opens — it
does not measure whether it closes, which is the only thing that matters here.

What each block covers:

- `DashboardPublicUrl`       the return address comes from the configuration, not
  from the `Host` header, which the caller chooses;
- `Allowlist`                an empty list never means "everyone";
- `Discovery`                the issuer of the document has to be the configured
  one;
- `IdTokenPayload`           `iss`, `aud`, `azp`, `exp`, `iat` and `nonce`, one
  by one;
- `StateCookie`              swapped signature, expired deadline and the swap
  between the state cookie and the session cookie;
- `ProviderReturn`           the whole flow against a fake provider, with a
  different failure per test;
- `RealDashboard`            a running dashboard and a running identity provider,
  with a replayed `code`, a swapped `state` and a hostile `Host` header;
- `SamlPending`              the set that gives `InResponseTo` its meaning and
  the cache that prevents the same assertion from counting twice;
- `SamlUrls`                 everything the IdP receives comes from
  `sso.base_url`, and never from the `Host` header.
"""

import base64
import http.client
import json
import os
import socket
import sqlite3
import tempfile
import threading
import time
import unittest
import urllib.parse
import zlib
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

from nine_rtksync import protection, session, sso
from nine_rtksync.config import Settings
from nine_rtksync.web import start_web_server

CLIENT_ID = "dashboard-client"
CLIENT_SECRET = "test-secret-that-never-leaves-here"


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def build_id_token(payload: dict) -> str:
    """A JWT with a decorative signature.

    The signature is NOT verified here or in production: the token arrives over the
    direct channel with the `token_endpoint`, over TLS and with the client
    authenticated, which is the case OIDC Core 3.1.3.7 exempts. That is why the test
    can build the token by hand without lying about what the code does.
    """
    header = _b64url(json.dumps({"alg": "RS256", "typ": "JWT"}).encode("utf-8"))
    body = _b64url(json.dumps(payload).encode("utf-8"))
    return f"{header}.{body}.decorative-signature"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def allowed(email: str, domains=(), emails=()) -> bool:
    """The core's list of authorized entries, in the short format these tests use."""
    return sso.email_allowed(
        email, sso.SSOConfig(domains=tuple(domains), emails=tuple(emails))
    )


# --------------------------------------------------------------------------
# Configuration and lists
# --------------------------------------------------------------------------


class DashboardPublicUrl(unittest.TestCase):
    """Deriving the return address from `Host` is the definition of an open redirect."""

    def test_accepts_https_origin_without_path(self):
        self.assertTrue(sso.valid_base_url("https://dashboard.example.com"))
        self.assertTrue(sso.valid_base_url("https://dashboard.example.com/"))
        self.assertTrue(sso.valid_base_url("https://dashboard.example.com:8443"))

    def test_refuses_path_query_and_fragment(self):
        """A path here becomes a return address the provider does not recognize."""
        for garbage in (
            "https://dashboard.example.com/sub",
            "https://dashboard.example.com/?x=1",
            "https://dashboard.example.com/#a",
        ):
            self.assertFalse(sso.valid_base_url(garbage), garbage)

    def test_http_so_no_loopback(self):
        self.assertTrue(sso.valid_base_url("http://127.0.0.1:9091"))
        self.assertTrue(sso.valid_base_url("http://localhost:9091"))
        self.assertFalse(sso.valid_base_url("http://dashboard.example.com"))

    def test_refuses_odd_scheme(self):
        self.assertFalse(sso.valid_base_url("javascript:alert(1)"))
        self.assertFalse(sso.valid_base_url(""))

    def test_callback_url_comes_from_configuration(self):
        config = {"base_url": "https://dashboard.example.com"}
        self.assertEqual(
            sso.redirect_uri(config), "https://dashboard.example.com/sso/oidc/callback"
        )


class Allowlist(unittest.TestCase):
    def test_empty_list_lets_no_one_in(self):
        """Without a filter, "sign in with provider X" means every X account gets in."""
        self.assertFalse(allowed("anyone@gmail.com", [], []))

    def test_authorized_domain(self):
        self.assertTrue(allowed("boss@company.com", ["company.com"], []))
        self.assertFalse(allowed("boss@other.com", ["company.com"], []))

    def test_exact_email(self):
        self.assertTrue(allowed("boss@company.com", [], ["boss@company.com"]))
        self.assertFalse(allowed("other@company.com", [], ["boss@company.com"]))

    def test_a_lookalike_domain_fails(self):
        """`company.com.br` is not `company.com`, and neither is `notcompany.com`."""
        self.assertFalse(allowed("a@company.com.br", ["company.com"], []))
        self.assertFalse(allowed("a@notcompany.com", ["company.com"], []))

    def test_without_at_sign_is_not_an_email(self):
        self.assertFalse(allowed("company.com", ["company.com"], []))

    def test_config_refuses_to_enable_without_allowlist(self):
        fields = {
            "base_url": "https://dashboard.example.com",
            "issuer": "https://accounts.example.com",
            "client_id": CLIENT_ID,
            "allowed_domains": "",
            "allowed_emails": "",
        }
        self.assertIn("sso.need_allowlist", sso.config_problems(fields, True))

    def test_config_refuses_to_enable_without_secret(self):
        fields = {
            "base_url": "https://dashboard.example.com",
            "issuer": "https://accounts.example.com",
            "client_id": CLIENT_ID,
            "allowed_domains": "company.com",
            "allowed_emails": "",
        }
        self.assertEqual(sso.config_problems(fields, True), ())
        self.assertIn("sso.need_secret", sso.config_problems(fields, False))


class Discovery(unittest.TestCase):
    """The fake provider takes the place of the ONLY network exit of the module.

    Replacing `sso._http_request` -- instead of passing a transport as an argument --
    is what exercises the same path that runs in production: whoever calls discovery
    in the dashboard chooses no transport at all.
    """

    def setUp(self):
        sso.clear_discovery_cache()
        self.real_request = sso._http_request
        self.call_log = []

    def tearDown(self):
        sso._http_request = self.real_request
        sso.clear_discovery_cache()

    def _discovery_document(self, **swap):
        base = {
            "issuer": "https://accounts.example.com",
            "authorization_endpoint": "https://accounts.example.com/auth",
            "token_endpoint": "https://accounts.example.com/token",
            "userinfo_endpoint": "https://accounts.example.com/userinfo",
        }
        base.update(swap)
        return base

    def _reply_once(self, response):
        """Installs the fake provider. `response` can be a document or an error."""
        def fake(url, data=None, headers=None, timeout=None):
            self.call_log.append(url)
            if isinstance(response, Exception):
                raise response
            return response

        sso._http_request = fake

    def test_issuer_other_than_configured_is_refused(self):
        """It is the defense against provider confusion: only one legitimate issuer."""
        self._reply_once(self._discovery_document(issuer="https://other.example.com"))
        self.assertIsNone(sso.try_discover("https://accounts.example.com"))

    def test_http_endpoint_is_refused(self):
        self._reply_once(self._discovery_document(token_endpoint="http://accounts.example.com/token"))
        self.assertIsNone(sso.try_discover("https://accounts.example.com"))

    def test_good_document_passes_and_is_cached(self):
        doc = self._discovery_document()
        self._reply_once(doc)
        self.assertEqual(sso.try_discover("https://accounts.example.com"), doc)
        self.assertEqual(sso.try_discover("https://accounts.example.com"), doc)
        self.assertEqual(len(self.call_log), 1, "discovery has to be cached")

    def test_failure_is_cached_too(self):
        """Without this, a provider that is down would make every login screen wait 5s."""
        self._reply_once(OSError("provider down"))
        self.assertIsNone(sso.try_discover("https://accounts.example.com"))
        self.assertIsNone(sso.try_discover("https://accounts.example.com"))
        self.assertEqual(len(self.call_log), 1)


class PkceChallenge(unittest.TestCase):
    def test_s256_matches_the_spec_example(self):
        """Vector from appendix B of RFC 7636: if the computation changes, the provider refuses."""
        verifier = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
        self.assertEqual(
            sso.challenge_for(verifier), "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"
        )

    def test_challenge_has_no_padding(self):
        self.assertNotIn("=", sso.challenge_for(sso.new_verifier()))


# --------------------------------------------------------------------------
# The id_token payload, field by field
# --------------------------------------------------------------------------


class IdTokenPayload(unittest.TestCase):
    ISSUER = "https://accounts.example.com"
    NONCE = "nonce-of-this-trip"

    def payload(self, **swap):
        now = 1_700_000_000
        base = {
            "iss": self.ISSUER,
            "aud": CLIENT_ID,
            "exp": now + 600,
            "iat": now,
            "nonce": self.NONCE,
            "sub": "account-123",
        }
        base.update(swap)
        return base

    def check_call(self, payload, now=1_700_000_000):
        """Returns the reason for the refusal, or "" when the whole payload passes."""
        config = sso.SSOConfig(issuer=self.ISSUER, client_id=CLIENT_ID)
        try:
            sso.verify_id_token(payload, config, self.NONCE, now=now)
        except sso.SSOFailure as error:
            return error.detail
        return ""

    def test_good_payload_passes(self):
        self.assertEqual(self.check_call(self.payload()), "")

    def test_different_issuer(self):
        self.assertIn("iss", self.check_call(self.payload(iss="https://impostor.example.com")))

    def test_audience_of_another_client(self):
        """A legitimate token issued for ANOTHER service is not valid here."""
        self.assertIn("aud", self.check_call(self.payload(aud="other-client")))

    def test_audience_list_including_our_client_passes(self):
        payload = self.payload(aud=[CLIENT_ID, "other"], azp=CLIENT_ID)
        self.assertEqual(self.check_call(payload), "")

    def test_many_audiences_without_our_azp_are_refused(self):
        payload = self.payload(aud=[CLIENT_ID, "other"], azp="other")
        self.assertIn("azp", self.check_call(payload))

    def test_expired_token(self):
        self.assertIn("expired", self.check_call(self.payload(), now=1_700_000_601))

    def test_issued_outside_clock_skew(self):
        """A container clock that is off has to say so, and not 'wrong password'."""
        problem = self.check_call(self.payload(iat=1_700_000_000 - 3600))
        self.assertIn("clock", problem)

    def test_nonce_differs_from_cookie(self):
        self.assertIn("nonce", self.check_call(self.payload(nonce="nonce-of-another-trip")))

    def test_without_exp_fails(self):
        payload = self.payload()
        del payload["exp"]
        self.assertIn("exp", self.check_call(payload))

    def test_unreadable_payload(self):
        """A body that is not a JWT does not become a silent `None`: it becomes a refusal."""
        for garbage in ("this-is-not-a-jwt", "a.b.c"):
            with self.assertRaises(sso.SSOFailure):
                sso.decode_payload(garbage)


# --------------------------------------------------------------------------
# The round trip cookie
# --------------------------------------------------------------------------


class StateCookie(unittest.TestCase):
    def test_what_was_stored_comes_back_whole(self):
        value = session.issue_sso_state("st", "no", "ve")
        self.assertEqual(
            session.read_sso_state(value),
            {"state": "st", "nonce": "no", "verifier": "ve"},
        )

    def test_tampered_signature_fails(self):
        value = session.issue_sso_state("st", "no", "ve")
        body, _, _signature = value.rpartition(".")
        self.assertIsNone(session.read_sso_state(f"{body}.{'0' * 64}"))

    def test_tampered_payload_fails(self):
        other = base64.urlsafe_b64encode(b"other|no|ve|99999999999").decode("ascii")
        value = session.issue_sso_state("st", "no", "ve")
        self.assertIsNone(session.read_sso_state(f"{other}.{value.rsplit('.', 1)[1]}"))

    def test_expired_deadline_fails(self):
        now = time.time()
        value = session.issue_sso_state("st", "no", "ve", now=now)
        self.assertIsNone(
            session.read_sso_state(
                value, now=now + session.STATE_TTL_SECONDS + 1
            )
        )

    def test_one_cookie_cannot_stand_in_for_another(self):
        """Without separating the signature domains, a forged state would become a session."""
        state = session.issue_sso_state("st", "no", "ve")
        self.assertIsNone(session.session_user(state))
        valid_session = session.issue_session("admin")
        self.assertIsNone(session.read_sso_state(valid_session))

    def test_state_cookie_is_not_strict(self):
        """`Strict` is not sent on the way back from the provider: the login would fail silently."""
        header = session.set_state_cookie_header("x")
        self.assertIn("SameSite=Lax", header)
        self.assertIn("Path=/sso/", header)
        self.assertIn("HttpOnly", header)

    def test_clearing_repeats_the_path(self):
        """Without the same `Path`, the browser keeps the cookie we believe was consumed."""
        self.assertIn("Path=/sso/", session.clear_state_cookie_header())
        self.assertIn("Max-Age=0", session.clear_state_cookie_header())


# --------------------------------------------------------------------------
# The whole flow against a fake provider
# --------------------------------------------------------------------------


class ProviderReturn(unittest.TestCase):
    ISSUER = "https://accounts.example.com"

    def setUp(self):
        sso.clear_discovery_cache()
        # The `state` counts only once per process, and all the tests in this class use
        # the same one: without resetting, the second would already arrive as a replay.
        sso.forget_flow_state()
        self.real_request = sso._http_request
        self.now = 1_700_000_000
        self.config = {
            "base_url": "https://dashboard.example.com",
            "issuer": self.ISSUER,
            "client_id": CLIENT_ID,
            "client_secret": CLIENT_SECRET,
            "scopes": "openid email profile",
            "allowed_domains": "company.com",
            "allowed_emails": "",
        }
        self.state = {"state": "st", "nonce": "no", "verifier": "ve"}
        self.params = {"state": "st", "code": "authorization-code"}
        self.payload = {
            "iss": self.ISSUER,
            "aud": CLIENT_ID,
            "exp": self.now + 600,
            "iat": self.now,
            "nonce": "no",
            "sub": "account-123",
        }
        self.profile = {
            "sub": "account-123",
            "email": "boss@company.com",
            "email_verified": True,
        }
        self.requests_seen = []
        sso._http_request = self.transport

    def tearDown(self):
        sso._http_request = self.real_request
        sso.clear_discovery_cache()

    def transport(self, url, data=None, headers=None, timeout=None):
        # The body arrives urlencoded in bytes, as the `token_endpoint` receives it.
        fields = urllib.parse.parse_qs((data or b"").decode("utf-8"))
        self.requests_seen.append({
            "url": url,
            "data": {key: value[0] for key, value in fields.items()},
            "headers": headers,
        })
        if url.endswith("/.well-known/openid-configuration"):
            return {
                "issuer": self.ISSUER,
                "authorization_endpoint": f"{self.ISSUER}/auth",
                "token_endpoint": f"{self.ISSUER}/token",
                "userinfo_endpoint": f"{self.ISSUER}/userinfo",
            }
        if url.endswith("/token"):
            return {
                "id_token": build_id_token(self.payload),
                "access_token": "access-token",
            }
        if url.endswith("/userinfo"):
            return self.profile
        raise AssertionError(f"unexpected request: {url}")

    def finish(self, **swap):
        args_list = {
            "config": self.config,
            "state": self.state,
            "params": self.params,
            "now": self.now,
        }
        args_list.update(swap)
        return sso.finish_login(**args_list)

    def test_happy_path(self):
        email, reason = self.finish()
        self.assertEqual(reason, "")
        self.assertEqual(email, "boss@company.com")

    def test_without_state_cookie_is_refused(self):
        """Accepting without a cookie is accepting a login request forged by a third party."""
        email, reason = self.finish(state=None)
        self.assertEqual(email, "")
        self.assertIn("state cookie", reason)

    def test_swapped_state_is_refused(self):
        email, reason = self.finish(
            params={"state": "attacker-state", "code": "c"}
        )
        self.assertEqual(email, "")
        self.assertIn("state", reason)

    def test_provider_error_is_refused(self):
        email, reason = self.finish(
            params={"state": "st", "error": "access_denied"}
        )
        self.assertEqual(email, "")

    def test_empty_code_is_refused(self):
        email, _ = self.finish(params={"state": "st", "code": ""})
        self.assertEqual(email, "")

    def test_callback_url_sent_to_provider_comes_from_config(self):
        """The `Host` of the request never enters this computation -- the caller chooses it."""
        self.finish()
        swap = [p for p in self.requests_seen if p["url"].endswith("/token")][0]
        self.assertEqual(
            swap["data"]["redirect_uri"], "https://dashboard.example.com/sso/oidc/callback"
        )
        self.assertEqual(swap["data"]["code_verifier"], "ve")
        self.assertEqual(swap["data"]["grant_type"], "authorization_code")

    def test_expired_id_token_is_refused(self):
        self.payload["exp"] = self.now - 1
        email, reason = self.finish()
        self.assertEqual(email, "")
        self.assertIn("expired", reason)

    def test_wrong_audience_is_refused(self):
        self.payload["aud"] = "other-client"
        email, reason = self.finish()
        self.assertEqual(email, "")
        self.assertIn("aud", reason)

    def test_nonce_from_another_attempt_is_refused(self):
        self.payload["nonce"] = "nonce-of-another-trip"
        email, reason = self.finish()
        self.assertEqual(email, "")
        self.assertIn("nonce", reason)

    def test_different_userinfo_sub_is_refused(self):
        """Anchoring the `sub` is what ties the profile read to the token received."""
        self.profile["sub"] = "other-account"
        email, reason = self.finish()
        self.assertEqual(email, "")
        self.assertIn("sub", reason)

    def test_unverified_email_is_refused(self):
        self.profile["email_verified"] = False
        email, reason = self.finish()
        self.assertEqual(email, "")
        self.assertIn("verified", reason)

    def test_email_outside_allowlist_is_refused(self):
        self.profile["email"] = "stranger@gmail.com"
        email, reason = self.finish()
        self.assertEqual(email, "")
        self.assertIn("allowlist", reason)

    def test_token_response_without_access_token_is_refused(self):
        def transport(url, data=None, headers=None, timeout=None):
            if url.endswith("/token"):
                return {"id_token": build_id_token(self.payload)}
            return self.transport(url, data, headers, timeout)

        sso._http_request = transport
        email, reason = self.finish()
        self.assertEqual(email, "")

    def test_client_authenticates_on_exchange(self):
        self.finish()
        swap = [p for p in self.requests_seen if p["url"].endswith("/token")][0]
        self.assertTrue(swap["headers"]["Authorization"].startswith("Basic "))

    def test_refusal_does_not_tell_where_the_attacker_stopped(self):
        """The detail goes to the log; the screen always gets the same sentence.

        This test measures the contract: `finish_login` returns the reason SEPARATELY
        from the e-mail, precisely so that whoever answers on the screen uses one
        sentence only.
        """
        for swap in ({"state": None}, {"params": {"state": "x", "code": "c"}}):
            email, reason = self.finish(**swap)
            self.assertEqual(email, "")
            self.assertTrue(reason)


# --------------------------------------------------------------------------
# A running dashboard, with a running identity provider
# --------------------------------------------------------------------------


class FakeProviderServer(BaseHTTPRequestHandler):
    """Minimal identity provider, on loopback, for the dashboard to really talk to."""

    issuer_url = ""
    nonce = ""
    spent_codes = set()
    received_redirect_uris = []

    def log_message(self, *a):
        pass

    def _json(self, body, status=200):
        data = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path.startswith("/.well-known/openid-configuration"):
            base = type(self).issuer_url
            self._json({
                "issuer": base,
                "authorization_endpoint": f"{base}/auth",
                "token_endpoint": f"{base}/token",
                "userinfo_endpoint": f"{base}/userinfo",
            })
            return
        if self.path.startswith("/userinfo"):
            self._json({
                "sub": "account-123",
                "email": "boss@company.com",
                "email_verified": True,
            })
            return
        self.send_error(404)

    def do_POST(self):
        if not self.path.startswith("/token"):
            self.send_error(404)
            return
        size = int(self.headers.get("Content-Length", 0))
        fields = urllib.parse.parse_qs(self.rfile.read(size).decode("utf-8"))
        code = (fields.get("code") or [""])[0]
        type(self).received_redirect_uris.append((fields.get("redirect_uri") or [""])[0])
        # The provider invalidates the code on the first exchange. That is the defense of
        # whoever issues it; ours is the single-use cookie, tested right below.
        if code in type(self).spent_codes:
            self._json({"error": "invalid_grant"}, status=400)
            return
        type(self).spent_codes.add(code)
        now = int(time.time())
        self._json({
            "access_token": "access-token",
            "id_token": build_id_token({
                "iss": type(self).issuer_url,
                "aud": CLIENT_ID,
                "exp": now + 600,
                "iat": now,
                "nonce": type(self).nonce,
                "sub": "account-123",
            }),
        })


class RealDashboard(unittest.TestCase):
    """Dashboard and identity provider running, talking over HTTP on loopback."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db_path = os.path.join(cls.tmp.name, "data.sqlite")
        with closing(sqlite3.connect(cls.db_path)) as conn, conn:
            conn.execute(
                "CREATE TABLE providerConnections (id TEXT PRIMARY KEY, provider TEXT, "
                "name TEXT, data TEXT, created_at TEXT, updated_at TEXT)"
            )
            conn.execute(
                "CREATE TABLE combos (id TEXT PRIMARY KEY, name TEXT, kind TEXT, "
                "models TEXT, created_at TEXT, updated_at TEXT)"
            )

        cls.idp_port = free_port()
        FakeProviderServer.issuer_url = f"http://127.0.0.1:{cls.idp_port}"
        cls.idp = ThreadingHTTPServer(("127.0.0.1", cls.idp_port), FakeProviderServer)
        cls.idp.daemon_threads = True
        threading.Thread(target=cls.idp.serve_forever, daemon=True).start()

        cls.port = free_port()
        # DATA_DIR wins over the database directory in `get_auth_file_path`: if the
        # variable is set in the environment of whoever runs the suite, the dashboard
        # would write the configuration somewhere else and the test would measure the
        # wrong thing.
        cls._previous_data_dir = os.environ.pop("DATA_DIR", None)
        cls.settings = Settings(
            db_path=cls.db_path,
            web_host="127.0.0.1",
            web_port=cls.port,
            dashboard_user="admin",
            dashboard_password="LocalPass1!",
        )
        cls.base_url = f"http://127.0.0.1:{cls.port}"
        cls.prefs = cls.settings.get_prefs_path()
        cls.base_dir = os.path.dirname(cls.settings.get_auth_file_path())

        cls.server = start_web_server(
            host="127.0.0.1",
            port=cls.port,
            db_path=cls.db_path,
            settings=cls.settings,
        )

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.idp.shutdown()
        cls.idp.server_close()
        cls.tmp.cleanup()
        if cls._previous_data_dir is not None:
            os.environ["DATA_DIR"] = cls._previous_data_dir

    def setUp(self):
        origins = mock.patch.dict(os.environ, {"OIDC_PRIVATE_ORIGINS": f"http://127.0.0.1:{self.idp.server_port}"})
        origins.start()
        self.addCleanup(origins.stop)
        # The per-address cap is global to the process, and each test makes several
        # attempts: without resetting, the eighth test would answer 429 and measure that.
        protection.clear_after_success("127.0.0.1")
        protection.clear_after_success(protection.sso_key("127.0.0.1"))
        sso.clear_discovery_cache()
        FakeProviderServer.spent_codes = set()
        FakeProviderServer.received_redirect_uris = []
        os.environ.pop("SSO_DISABLED", None)
        os.environ.pop("OIDC_CLIENT_SECRET", None)

    # -- helpers ---------------------------------------------------------

    def enable_sso(self):
        sso.save_config(self.prefs, {
            "enabled": "oidc",
            "base_url": self.base_url,
            "issuer": FakeProviderServer.issuer_url,
            "client_id": CLIENT_ID,
            "scopes": "openid email profile",
            "allowed_domains": "company.com",
            "allowed_emails": "",
        })
        sso.write_secret(self.base_dir, CLIENT_SECRET)

    def disable_sso(self):
        sso.save_config(self.prefs, {"enabled": ""})

    def request_page(self, path, *, headers=None, method="GET", body=None):
        """Returns (status, headers, body).

        The headers come out as the raw HTTP message, not as a dictionary: the response
        of the callback carries TWO `Set-Cookie` -- the session and the discard of the
        outbound cookie -- and a dictionary would keep only the last one, which is how a
        test starts measuring the wrong thing.
        """
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        try:
            connection.request(method, path, body=body, headers=headers or {})
            response = connection.getresponse()
            return response.status, response.headers, response.read().decode("utf-8")
        finally:
            connection.close()

    @staticmethod
    def cookies(headers):
        return headers.get_all("Set-Cookie") or []

    def session_cookie(self, headers):
        """The session cookie issued in the response, or "" when there was none."""
        for raw in self.cookies(headers):
            if raw.startswith(session.SESSION_COOKIE_NAME + "="):
                return raw.split(";")[0]
        return ""

    def start_flow(self):
        """Makes the outbound trip and returns (state_cookie, state)."""
        status, headers, _ = self.request_page("/sso/oidc/start")
        self.assertEqual(status, 302, "the redirect to the provider has to be a 302")
        cookie = self.cookies(headers)[0].split(";")[0]
        query = urllib.parse.parse_qs(
            urllib.parse.urlsplit(headers["Location"]).query
        )
        FakeProviderServer.nonce = query["nonce"][0]
        return cookie, query["state"][0]

    # -- without configuration, nothing changes --------------------------

    def test_without_config_the_routes_do_not_exist(self):
        """"Without configuration, nothing changes" has to hold for the new routes too."""
        self.disable_sso()
        for path in ("/sso/oidc/start", "/sso/oidc/callback?code=x&state=y"):
            status, _, _ = self.request_page(path)
            self.assertEqual(status, 404, path)

    def test_without_config_login_page_is_unchanged(self):
        self.disable_sso()
        status, _, body = self.request_page("/login", headers={"Accept": "text/html"})
        self.assertEqual(status, 200)
        self.assertNotIn("/sso/oidc/start", body)
        self.assertIn('name="password"', body, "the local form cannot leave the screen")

    def test_with_config_button_shows_next_to_form(self):
        self.enable_sso()
        status, _, body = self.request_page("/login", headers={"Accept": "text/html"})
        self.assertEqual(status, 200)
        self.assertIn('href="/sso/oidc/start"', body)
        self.assertIn('name="password"', body, "the local form never leaves the screen")
        self.assertNotIn(
            "<form", body.split('href="/sso/oidc/start"')[1][:200],
            "the SSO button is a link: `form-action 'self'` would block a form",
        )

    def test_kill_switch_beats_the_database(self):
        """It is what gives the dashboard back when the provider goes down and nobody gets in."""
        self.enable_sso()
        os.environ["SSO_DISABLED"] = "1"
        try:
            status, _, _ = self.request_page("/sso/oidc/start")
            self.assertEqual(status, 404)
            _, _, body = self.request_page("/login", headers={"Accept": "text/html"})
            self.assertNotIn("/sso/oidc/start", body)
            self.assertIn('name="password"', body)
        finally:
            os.environ.pop("SSO_DISABLED", None)

    # -- a ida -----------------------------------------------------------

    def test_outbound_request_uses_pkce_s256_and_configured_callback(self):
        self.enable_sso()
        status, headers, _ = self.request_page("/sso/oidc/start")
        self.assertEqual(status, 302)
        query = urllib.parse.parse_qs(
            urllib.parse.urlsplit(headers["Location"]).query
        )
        self.assertEqual(query["code_challenge_method"], ["S256"])
        state_cookie = session.state_from_header(headers["Set-Cookie"])
        state = session.read_sso_state(state_cookie)
        self.assertIsNotNone(state)
        self.assertEqual(query["code_challenge"], [sso.challenge_for(state["verifier"])])
        self.assertEqual(
            query["redirect_uri"], [f"{self.base_url}/sso/oidc/callback"]
        )
        self.assertEqual(query["client_id"], [CLIENT_ID])
        self.assertIn("state", query)
        self.assertIn("nonce", query)
        self.assertIn("SameSite=Lax", headers["Set-Cookie"])

    def test_outbound_cookie_has_no_plaintext_verifier(self):
        """Only the pending login identifier and its signature travel in the cookie."""
        self.enable_sso()
        _, headers, _ = self.request_page("/sso/oidc/start")
        query = urllib.parse.parse_qs(
            urllib.parse.urlsplit(headers["Location"]).query
        )
        self.assertNotIn(query["code_challenge"][0], headers["Set-Cookie"])
        cookie = session.state_from_header(headers["Set-Cookie"])
        self.assertRegex(cookie, r"^[0-9a-f]{64}\.[0-9a-f]{64}$")
        flow = session.read_sso_state(cookie)
        for value in flow.values():
            self.assertNotIn(value, headers["Set-Cookie"])

    # -- the way back ----------------------------------------------------

    def test_good_return_issues_the_same_session_as_the_form(self):
        self.enable_sso()
        cookie, state = self.start_flow()
        status, headers, body = self.request_page(
            f"/sso/oidc/callback?code=code-1&state={state}",
            headers={"Cookie": cookie},
        )
        self.assertEqual(status, 200, "the way back answers 200, never 302")
        self.assertIn('http-equiv="refresh"', body)
        self.assertIn('content="0;url=/"', body)

        issued_at = self.session_cookie(headers)
        self.assertTrue(issued_at, "the callback has to issue the session cookie")
        value = issued_at.split("=", 1)[1]
        # The SAME session as the local form, with the prefix that says which way it
        # came in -- not a second kind of session.
        self.assertEqual(session.session_user(value), "sso:boss@company.com")
        self.assertIn("HttpOnly", " ".join(self.cookies(headers)))

    def test_issued_session_opens_the_dashboard(self):
        self.enable_sso()
        cookie, state = self.start_flow()
        _, headers, _ = self.request_page(
            f"/sso/oidc/callback?code=code-2&state={state}",
            headers={"Cookie": cookie},
        )
        session_value = self.session_cookie(headers)
        self.assertTrue(session_value)
        status, _, body = self.request_page(
            "/", headers={"Cookie": session_value, "Accept": "text/html"}
        )
        self.assertEqual(status, 200)
        self.assertIn("9RTKSync", body)

    def test_swapped_state_on_return_is_refused(self):
        """It is the forged login request: the victim would sign in to the attacker's account."""
        self.enable_sso()
        cookie, _ = self.start_flow()
        status, _, body = self.request_page(
            "/sso/oidc/callback?code=code-3&state=attacker-state",
            headers={"Cookie": cookie, "Accept": "text/html"},
        )
        self.assertEqual(status, 200)
        self.assertIn('name="password"', body, "the refusal goes back to the local form")
        self.assertNotIn(session.SESSION_COOKIE_NAME + "=ey", body)

    def test_return_without_outbound_cookie_is_refused(self):
        self.enable_sso()
        _, state = self.start_flow()
        status, headers, _ = self.request_page(
            f"/sso/oidc/callback?code=code-4&state={state}",
            headers={"Accept": "text/html"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(self.session_cookie(headers), "")

    def test_replayed_code_creates_no_second_session(self):
        """The code stays in the address bar and in the history: replaying it is cheap."""
        self.enable_sso()
        cookie, state = self.start_flow()
        target = f"/sso/oidc/callback?code=repeated-code&state={state}"
        status, _, _ = self.request_page(target, headers={"Cookie": cookie})
        self.assertEqual(status, 200)

        # Second return, same code and same cookie: the provider has already spent the
        # code, and the answer is the generic refusal.
        status, headers, body = self.request_page(
            target, headers={"Cookie": cookie, "Accept": "text/html"}
        )
        self.assertEqual(status, 200)
        self.assertIn('name="password"', body)
        self.assertEqual(self.session_cookie(headers), "")

    def test_refusal_clears_the_outbound_cookie(self):
        """Single use: a second return cannot find anything to compare with."""
        self.enable_sso()
        cookie, _ = self.start_flow()
        _, headers, _ = self.request_page(
            "/sso/oidc/callback?code=c&state=wrong",
            headers={"Cookie": cookie, "Accept": "text/html"},
        )
        self.assertIn(
            session.STATE_COOKIE_NAME + "=;", " ".join(self.cookies(headers))
        )

    def test_hostile_host_header_does_not_change_callback_url(self):
        """`Host` is chosen by the caller: deriving the URL from it is the open redirect."""
        self.enable_sso()
        cookie, state = self.start_flow()
        self.request_page(
            f"/sso/oidc/callback?code=code-5&state={state}",
            headers={"Cookie": cookie, "Host": "attacker-dashboard"},
        )
        self.assertEqual(
            FakeProviderServer.received_redirect_uris,
            [f"{self.base_url}/sso/oidc/callback"],
        )

    def test_landing_target_is_always_the_root(self):
        """No parameter of the way back becomes a destination, or this becomes an open redirect."""
        self.enable_sso()
        cookie, state = self.start_flow()
        _, _, body = self.request_page(
            f"/sso/oidc/callback?code=code-6&state={state}&next=https://example.com",
            headers={"Cookie": cookie},
        )
        self.assertIn('content="0;url=/"', body)
        self.assertNotIn("example.com", body)

    # -- who can change the configuration --------------------------------

    def test_saving_config_requires_the_local_password(self):
        """A session alone is not enough: a stolen cookie would point the dashboard at a hostile IdP."""
        self.enable_sso()
        cookie = f"{session.SESSION_COOKIE_NAME}={session.issue_session('admin')}"
        body = urllib.parse.urlencode({
            "enabled": "oidc",
            "base_url": self.base_url,
            "issuer": FakeProviderServer.issuer_url,
            "client_id": "attacker-client",
            "allowed_domains": "attacker.com",
            "current_password": "wrong-password",
        })
        status, headers, _ = self.request_page(
            "/actions/sso",
            method="POST",
            body=body,
            headers={
                "Cookie": cookie,
                "Content-Type": "application/x-www-form-urlencoded",
                "Content-Length": str(len(body)),
                "Origin": f"http://127.0.0.1:{self.port}",
            },
        )
        self.assertEqual(status, 303)
        self.assertIn("tone=danger", headers["Location"])
        # And the configuration is still the one that was there.
        self.assertEqual(sso.read_config(self.prefs)["client_id"], CLIENT_ID)

    def test_saving_without_session_fails(self):
        body = urllib.parse.urlencode({"enabled": "", "current_password": "LocalPass1!"})
        status, _, _ = self.request_page(
            "/actions/sso",
            method="POST",
            body=body,
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Content-Length": str(len(body)),
                "Accept": "text/html",
            },
        )
        self.assertEqual(status, 302, "without a session, the action sends you to the form")

    def test_stored_secret_never_returns_to_the_screen(self):
        """A GET of the configuration never returns the value: only that there is one."""
        self.enable_sso()
        cookie = f"{session.SESSION_COOKIE_NAME}={session.issue_session('admin')}"
        status, _, body = self.request_page(
            "/", headers={"Cookie": cookie, "Accept": "text/html"}
        )
        self.assertEqual(status, 200)
        self.assertNotIn(CLIENT_SECRET, body)
        self.assertIn("modalSSO", body)

    def test_secret_file_is_0600(self):
        self.enable_sso()
        mode = os.stat(sso.secret_path(self.base_dir)).st_mode & 0o777
        self.assertEqual(mode, 0o600, "the client secret is readable only by the owner")

    def test_environment_beats_the_file(self):
        self.enable_sso()
        os.environ["OIDC_CLIENT_SECRET"] = "secret-from-environment"
        try:
            self.assertEqual(sso.read_secret(self.base_dir), "secret-from-environment")
            self.assertTrue(sso.secret_is_from_env())
        finally:
            os.environ.pop("OIDC_CLIENT_SECRET", None)

    def test_blank_secret_field_keeps_the_stored_value(self):
        """Reopening the screen to fix the list cannot silently switch SSO off."""
        self.enable_sso()
        cookie = f"{session.SESSION_COOKIE_NAME}={session.issue_session('admin')}"
        body = urllib.parse.urlencode({
            "enabled": "oidc",
            "base_url": self.base_url,
            "issuer": FakeProviderServer.issuer_url,
            "client_id": CLIENT_ID,
            "scopes": "openid email profile",
            "allowed_domains": "company.com,branch.com",
            "allowed_emails": "",
            "client_secret": "",
            "current_password": "LocalPass1!",
        })
        status, headers, _ = self.request_page(
            "/actions/sso",
            method="POST",
            body=body,
            headers={
                "Cookie": cookie,
                "Content-Type": "application/x-www-form-urlencoded",
                "Content-Length": str(len(body)),
                "Origin": f"http://127.0.0.1:{self.port}",
            },
        )
        self.assertEqual(status, 303)
        self.assertIn("tone=success", headers["Location"])
        self.assertEqual(sso.read_secret(self.base_dir), CLIENT_SECRET)
        self.assertEqual(
            sso.read_config(self.prefs)["allowed_domains"], "company.com,branch.com"
        )

    def test_enabling_without_allowlist_is_refused(self):
        self.enable_sso()
        cookie = f"{session.SESSION_COOKIE_NAME}={session.issue_session('admin')}"
        body = urllib.parse.urlencode({
            "enabled": "oidc",
            "base_url": self.base_url,
            "issuer": FakeProviderServer.issuer_url,
            "client_id": CLIENT_ID,
            "allowed_domains": "",
            "allowed_emails": "",
            "current_password": "LocalPass1!",
        })
        _, headers, _ = self.request_page(
            "/actions/sso",
            method="POST",
            body=body,
            headers={
                "Cookie": cookie,
                "Content-Type": "application/x-www-form-urlencoded",
                "Content-Length": str(len(body)),
                "Origin": f"http://127.0.0.1:{self.port}",
            },
        )
        self.assertIn("tone=danger", headers["Location"])
        self.assertEqual(
            sso.read_config(self.prefs)["allowed_domains"], "company.com",
            "the previous configuration is still in place",
        )


# --------------------------------------------------------------------------
# SAML2: what is OURS in the protocol
# --------------------------------------------------------------------------
#
# The validation of the assertion (XML signature, `Audience`, `NotOnOrAfter`,
# defense against XML Signature Wrapping) belongs to `python3-saml`, which is
# NOT installed in this image -- that is why the test that would depend on it
# skips instead of failing. What is ours, and is tested here: the pending set
# that gives `InResponseTo` its meaning, the assertion replay cache, the
# AuthnRequest built from `sso.base_url` and the configuration dictionary that
# takes away from the library the right to build the ACS address from the
# `Host` header.


class SamlPending(unittest.TestCase):
    """The pending set is what gives `InResponseTo` its meaning."""

    def setUp(self):
        sso.forget_flow_state()

    def test_registered_entry_is_consumed_only_once(self):
        sso.register_pending("_abc")
        self.assertTrue(sso.consume_pending("_abc"))
        self.assertFalse(sso.consume_pending("_abc"))

    def test_unregistered_id_fails(self):
        self.assertFalse(sso.consume_pending("_invented"))

    def test_stale_pending_entry_fails(self):
        sso.register_pending("_old", now=1000)
        self.assertFalse(
            sso.consume_pending("_old", now=1000 + sso.PENDING_TTL + 1)
        )

    def test_set_is_capped_and_drops_the_oldest(self):
        """The route is public: without a cap, it becomes unlimited memory consumption."""
        for number in range(sso.PENDING_LIMIT + 10):
            sso.register_pending(f"_{number}", now=1000 + number)
        self.assertLessEqual(len(sso._pending), sso.PENDING_LIMIT)
        self.assertFalse(sso.consume_pending("_0", now=1000))

    def test_same_assertion_is_not_valid_twice(self):
        self.assertFalse(sso.assertion_already_used("assertion-id"))
        self.assertTrue(sso.assertion_already_used("assertion-id"))

    def test_response_without_in_response_to_is_refused(self):
        """An IdP-initiated flow is the classic vector of login CSRF."""
        xml = b'<samlp:Response xmlns:samlp="urn:oasis:names:tc:SAML:2.0:protocol"/>'
        with self.assertRaises(sso.SSOFailure):
            sso.in_response_to(base64.b64encode(xml).decode())

    def test_in_response_to_is_read_from_the_response(self):
        xml = b'<samlp:Response InResponseTo="_pending-1"/>'
        self.assertEqual(sso.in_response_to(base64.b64encode(xml).decode()), "_pending-1")


class SamlUrls(unittest.TestCase):
    """Everything comes from `sso.base_url`, and nothing from the `Host` header."""

    def setUp(self):
        self.config = sso.SSOConfig(
            provider="saml", base_url="https://dashboard.example.com",
            idp_entity_id="https://idp.example.com/metadata",
            idp_sso_url="https://idp.example.com/sso",
            idp_cert="MIIC-fake", domains=("company.com",),
        )

    def test_authn_request_points_to_configured_acs(self):
        xml = sso.build_authn_request(self.config, "_id", now=1_700_000_000)
        self.assertIn('AssertionConsumerServiceURL="https://dashboard.example.com/sso/saml/acs"', xml)
        self.assertIn('Destination="https://idp.example.com/sso"', xml)
        self.assertIn("<saml:Issuer>https://dashboard.example.com/sso/saml/metadata</saml:Issuer>", xml)

    def test_outbound_binding_is_redirect(self):
        """The HTTP-POST binding would hit the CSP `form-action 'self'` and be blocked."""
        xml = sso.build_authn_request(self.config, "_id", now=1_700_000_000)
        target = sso.saml_redirect_url(self.config, xml)
        self.assertTrue(target.startswith("https://idp.example.com/sso?SAMLRequest="))
        param = urllib.parse.parse_qs(urllib.parse.urlsplit(target).query)["SAMLRequest"][0]
        recovered = zlib.decompress(base64.b64decode(param), -zlib.MAX_WBITS).decode("utf-8")
        self.assertEqual(recovered, xml)

    def test_library_gets_destination_from_config_not_request(self):
        """The `python3-saml` default builds the ACS URL from `http_host`."""
        saml_settings = sso.library_settings(self.config)
        self.assertTrue(saml_settings["strict"])
        self.assertTrue(saml_settings["security"]["wantAssertionsSigned"])
        self.assertTrue(saml_settings["security"]["wantMessagesSigned"])
        self.assertTrue(saml_settings["security"]["rejectUnsolicitedResponsesWithInResponseTo"])
        self.assertEqual(
            saml_settings["sp"]["assertionConsumerService"]["url"],
            "https://dashboard.example.com/sso/saml/acs",
        )
        data = sso.request_data(self.config, {"SAMLResponse": "x"})
        self.assertEqual(data["http_host"], "dashboard.example.com")
        self.assertEqual(data["https"], "on")

    def test_port_travels_inside_host_not_in_its_own_field(self):
        """The separate field, empty, built "https://host:/sso/saml/acs".

        With a colon and no number — and the library refused its own correct assertion,
        saying the destination did not match. Found on the test bench, with a really
        signed assertion; pinned here so that the defect does not come back on a machine
        where the library is not even installed.
        """
        with_port = sso.SSOConfig(base_url="http://127.0.0.1:9093")
        data = sso.request_data(with_port, {})
        self.assertEqual(data["http_host"], "127.0.0.1:9093")
        self.assertEqual(data["https"], "off")
        self.assertNotIn("server_port", data)

    @mock.patch.object(sso, "_saml_available", None)
    @mock.patch.dict("sys.modules", {"onelogin.saml2.auth": None})
    def test_without_library_dashboard_refuses_instead_of_crashing(self):
        with self.assertRaisesRegex(sso.SSOFailure, "SAML2 is not available"):
            sso.process_saml_response(self.config, "anything", "_id")

class SamlInModuleWithoutRoutes(unittest.TestCase):
    """SAML2 is already written here; what is missing is the route that exposes it.

    The library that checks the XML signature is not in this image, and the screen's
    tab still says so. What changed is that the module no longer pretends: the whole
    flow exists and is the SAME text as in the siblings.
    """

    def test_library_detection_does_not_blow_up(self):
        """`saml_available` decides which of the two sentences the tab shows, and nothing else.

        It is NOT an assertion about the environment: installing `python3-saml` is
        exactly the first step of the next phase, and a test that turned red at that
        moment would fail the suite for a reason the code did not cause.
        """
        self.assertIsInstance(sso.saml_available(), bool)

    def test_saml_tab_says_why_it_is_disabled(self):
        from nine_rtksync.render import render_sso_modal

        modal = render_sso_modal({"saml_available": sso.saml_available()}, "pt")
        self.assertIn("SAML 2.0", modal)
        # Fields drawn and translated, but locked: no accepting a configuration the
        # dashboard does not know how to use.
        self.assertIn("sso_saml_idp_cert", modal)
        self.assertIn("disabled", modal)

    def test_the_three_saml_routes_exist(self):
        """What was an intermediate state became the final state.

        This test once claimed the opposite -- that there was NO SAML route here -- and
        it was right while `web.py` did not have the doors: a route that exists and
        always refuses is worse than a route that does not exist. The three doors exist
        now in the three dashboards, so the claim is reversed.

        The SCREEN does not offer the provider in this dashboard yet: `read_config` does
        not read the IdP fields, and the layer the screen uses is the one that has not
        converged with LiteLlmRTKSync's yet. The core and the routes have.
        """
        source = (
            os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            + "/src/nine_rtksync/web.py"
        )
        with open(source, encoding="utf-8") as f:
            text = f.read()
        for route in ("/sso/saml/start", "/sso/saml/acs", "/sso/saml/metadata"):
            self.assertIn(
                route, text,
                f"{route} disappeared: the module has the whole federation and the dashboard "
                f"would again be left with code and no door",
            )


class NewSsoFeatures(unittest.TestCase):
    """Tests the OIDC/SAML connection, simultaneous mode (both), the anti-lockout safeguard and password deactivation."""

    def test_fields_of_both_protocols_stay_outside_tabs(self):
        from nine_rtksync.render import render_sso_modal

        modal = render_sso_modal({"saml_available": True}, "pt")
        before_tabs, _, tabs = modal.partition('<ul class="nav nav-tabs')
        for field_name in ("base_url", "allowed_domains", "allowed_emails"):
            selector = f'name="{field_name}"'
            self.assertIn(selector, before_tabs)
            self.assertNotIn(selector, tabs)

    def test_oidc_connection_test_without_issuer(self):
        ok, msg = sso.check_oidc_connection("")
        self.assertFalse(ok)
        self.assertIn("issuer", msg.lower())

    def test_oidc_connection_test_invalid_scheme(self):
        ok, msg = sso.check_oidc_connection("ftp://example.com")
        self.assertFalse(ok)

    def test_saml_connection_test_missing_fields(self):
        ok, msg = sso.check_saml_connection("", "", "")
        self.assertFalse(ok)

    def test_saml_connection_test_short_certificate_refused(self):
        ok, msg = sso.check_saml_connection("https://idp.com", "http://127.0.0.1:5000/sso", "short", "http://127.0.0.1:8080")
        self.assertFalse(ok)
        self.assertIn("truncated", msg.lower())

    def test_saml_connection_test_success(self):
        cert = base64.b64encode(b"A" * 64).decode()
        ok, msg = sso.check_saml_connection("https://idp.com", "http://127.0.0.1:5000/sso", cert, "http://127.0.0.1:8080")
        if not sso.saml_available():
            self.assertFalse(ok)
            self.assertIn("installed", msg.lower())
        else:
            self.assertTrue(ok)
            self.assertIn("certificate validated", msg.lower())

    def test_anti_lockout_prevents_disabling_every_method(self):
        cfg = sso.SSOConfig(provider="", oidc_enabled=False, saml_enabled=False, password_enabled=False)
        self.assertTrue(cfg.password_is_on())

    def test_provider_both_enables_both_and_shows_buttons(self):
        cert = base64.b64encode(b"A" * 64).decode()
        cfg = sso.SSOConfig(
            provider="both", oidc_enabled=True, saml_enabled=True, password_enabled=True,
            base_url="http://127.0.0.1:8080", issuer="http://127.0.0.1:5000", client_id="c",
            idp_entity_id="idp", idp_sso_url="http://127.0.0.1:5000/sso", idp_cert=cert,
            domains=("company.com",), has_secret=True,
        )
        self.assertTrue(cfg.oidc_is_on())
        if sso.saml_available():
            self.assertTrue(cfg.saml_is_on())
        else:
            self.assertFalse(cfg.saml_is_on())
        self.assertTrue(cfg.password_is_on())


if __name__ == "__main__":
    unittest.main()
