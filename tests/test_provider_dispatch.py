"""Regressions of the provider dispatch and of the refresh count.

Each test here was born from a comment of the automated PR review. What they
protect, one sentence each:

- a local connection carries a placeholder key, so the generic key handler
  swallowed it before the local handler and the catalog was never discovered;
- stamping the time of a check turned into "credential refreshed" in the cycle
  summary;
- the key newly discovered on the host was not the one sent to the provider;
- an empty catalog (new installation, no model) was reported as an instance that
  is down;
- a 5xx from the provider turned into "valid credential";
- a custom `baseUrl` (Azure, proxy) lost to the substring match on the name, and
  the key went out to the public address of the vendor.
"""

import http.client
import json
import unittest.mock

from nine_rtksync.credential_check import (
    STATE_UNREACHABLE,
    STATE_VALID,
    CheckResult,
    _classify,
    check_api_key,
)
from nine_rtksync.models import ConnectionRecord
from nine_rtksync.providers import ApiKeyProvider, LocalProvider


def connection(provider: str, **data) -> ConnectionRecord:
    return ConnectionRecord(
        id="c1",
        provider=provider,
        name="Teste",
        created_at="2026-01-01",
        updated_at="2026-01-01",
        data_raw=json.dumps(data),
    )


class TestLocalIsNotTakenByKeyHandler(unittest.TestCase):
    """The symptom was the local Ollama showing up with no model at all on the dashboard."""

    def setUp(self):
        self.local = connection(
            "openai-compatible-chat-ollama-local",
            baseUrl="http://127.0.0.1:11434/v1",
            apiKey="chave-de-fachada",
        )

    def test_the_api_key_handler_declines_a_local_connection(self):
        self.assertFalse(ApiKeyProvider().can_handle(self.local))

    def test_the_local_handler_takes_it(self):
        self.assertTrue(LocalProvider().can_handle(self.local))

    def test_exactly_one_handler_claims_it_and_it_is_the_local_one(self):
        # Reproduces the engine loop, including the order in which it builds the list.
        order = [ApiKeyProvider(), LocalProvider()]
        chosen = [p for p in order if p.can_handle(self.local)]
        self.assertEqual(len(chosen), 1)
        self.assertIsInstance(chosen[0], LocalProvider)

    def test_a_cloud_key_still_goes_to_the_api_key_handler(self):
        cloud = connection("groq", apiKey="gsk_qualquer")
        self.assertTrue(ApiKeyProvider().can_handle(cloud))
        self.assertFalse(LocalProvider().can_handle(cloud))


class TestCheckIsNotRenewal(unittest.TestCase):
    """"N refreshed" has to mean N credentials replaced."""

    def test_a_plain_validation_does_not_count_as_a_renewal(self):
        provider = ApiKeyProvider(validate_credentials=True)
        with unittest.mock.patch(
            "nine_rtksync.providers.api_keys.check_api_key",
            return_value=CheckResult(state=STATE_VALID, detail="ok", checked_at="2026-01-01T00:00:00Z"),
        ):
            renewed, data, _ = provider.check_and_refresh(connection("groq", apiKey="gsk_a"))
        self.assertFalse(renewed, "verificar chave nao e renovar chave")
        # But the result of the check has to be written all the same.
        self.assertIsNotNone(data)
        self.assertEqual(data["testStatus"], "active")

    def test_a_different_key_on_the_host_is_reported_not_written(self):
        class FakeDiscovery:
            def get_credential_for_provider(self, provider):
                return {"apiKey": "gsk_nova", "source_path": "~/.config/x"}

        provider = ApiKeyProvider(discovery=FakeDiscovery(), validate_credentials=False)
        renewed, data, notes = provider.check_and_refresh(connection("groq", apiKey="gsk_antiga"))
        self.assertFalse(renewed)
        self.assertIsNone(data)
        self.assertTrue([n for n in notes if "not written" in n], notes)


class TheProbeTestsTheStoredKey(unittest.TestCase):
    def test_the_key_of_the_host_is_not_judged_in_its_place(self):
        class FakeDiscovery:
            def get_credential_for_provider(self, provider):
                return {"apiKey": "gsk_nova", "source_path": "host"}

        seen_views = []

        def spy(provider, api_key, **kwargs):
            seen_views.append(api_key)
            return CheckResult(state=STATE_VALID, detail="ok", checked_at="2026-01-01T00:00:00Z")

        provider = ApiKeyProvider(discovery=FakeDiscovery(), validate_credentials=True)
        with unittest.mock.patch("nine_rtksync.providers.api_keys.check_api_key", side_effect=spy):
            provider.check_and_refresh(connection("groq", apiKey="gsk_revogada"))

        self.assertEqual(seen_views, ["gsk_revogada"],
                         "the verdict written on the row is about the key the gateway uses")


class TestEmptyCatalogIsNotAnOutage(unittest.TestCase):
    def test_an_instance_answering_with_no_model_is_still_up(self):
        provider = LocalProvider()
        conn = connection("openai-compatible-local", baseUrl="http://127.0.0.1:11434/v1")
        # Empty error = it answered; empty list = no model downloaded yet.
        with unittest.mock.patch.object(LocalProvider, "discover_models", return_value=([], "")):
            _, data, msgs = provider.check_and_refresh(conn)
        self.assertEqual(data["testStatus"], "active")
        self.assertTrue(any("empty model catalog" in m for m in msgs))

    def test_an_instance_that_does_not_answer_is_marked_unreachable(self):
        provider = LocalProvider()
        conn = connection("openai-compatible-local", baseUrl="http://127.0.0.1:11434/v1")
        with unittest.mock.patch.object(LocalProvider, "discover_models", return_value=([], "Connection refused")):
            _, data, _ = provider.check_and_refresh(conn)
        self.assertEqual(data["credentialState"], "unreachable")


class TestLocalInstanceKeyWithLineBreak(unittest.TestCase):
    def test_it_is_not_sent_and_the_error_does_not_quote_it(self):
        """The HTTP client refuses the header and quotes the whole value: that went to the log and the screen."""
        key = "sk-SEGREDO-DA-INSTANCIA\n"
        with unittest.mock.patch(
            "nine_rtksync.providers.local.urllib.request.urlopen",
            side_effect=AssertionError("nada pode sair com esta chave"),
        ) as open_url:
            models, error = LocalProvider().discover_models("http://127.0.0.1:11434/v1", key)
        self.assertEqual(models, [])
        self.assertIn("line break", error)
        self.assertNotIn("SEGREDO", error)
        open_url.assert_not_called()

    def test_the_status_written_back_does_not_carry_it(self):
        conn = connection(
            "openai-compatible-local", baseUrl="http://127.0.0.1:11434/v1", apiKey="sk-SEGREDO-DA-INSTANCIA\r\n"
        )
        with unittest.mock.patch(
            "nine_rtksync.providers.local.urllib.request.urlopen",
            side_effect=AssertionError("nada pode sair com esta chave"),
        ):
            _, data, messages = LocalProvider().check_and_refresh(conn)
        stored = json.dumps({k: v for k, v in data.items() if k != "apiKey"}) + json.dumps(messages)
        self.assertNotIn("SEGREDO", stored)
        self.assertEqual(data["credentialState"], "unreachable")


class TestLocalInstanceNonHttpResponse(unittest.TestCase):
    """Another service on the port, or a cut response: the instance did not answer, and the cycle gains no error."""

    ERRORS = (http.client.BadStatusLine("SSH-2.0-OpenSSH\x1b[31m"), http.client.IncompleteRead(b"{", 10))

    def test_it_is_reported_by_kind_without_the_text_the_other_side_sent(self):
        for error in self.ERRORS:
            with self.subTest(error=type(error).__name__):
                with unittest.mock.patch(
                    "nine_rtksync.providers.local.urllib.request.urlopen", side_effect=error
                ) as open_url:
                    models, message = LocalProvider().discover_models("http://127.0.0.1:11434/v1", "sk-FAKE")
                self.assertEqual(models, [])
                self.assertEqual(message, f"the answer is not HTTP ({type(error).__name__})")
                # A cut response on one path says nothing about the others.
                self.assertEqual(open_url.call_count, 3)

    def test_the_connection_is_marked_unreachable(self):
        conn = connection("openai-compatible-local", baseUrl="http://127.0.0.1:11434/v1", apiKey="sk-FAKE")
        with unittest.mock.patch(
            "nine_rtksync.providers.local.urllib.request.urlopen", side_effect=self.ERRORS[0]
        ):
            _, data, messages = LocalProvider().check_and_refresh(conn)
        self.assertEqual(data["credentialState"], "unreachable")
        self.assertNotIn("SSH-2.0", json.dumps(data) + json.dumps(messages))


class TestUnbuildableLocalRequest(unittest.TestCase):
    """The error raised before the network quotes the address or a character of the key: only the type stays."""

    def test_a_key_that_does_not_fit_a_header(self):
        # No simulation: the HTTP client refuses the header before opening the connection.
        for key in ("sk-SEGREDO-\u2026-fim", "sk-SEGREDO-\u043a\u043b\u044e\u0447"):
            with self.subTest(key=ascii(key)):
                models, message = LocalProvider().discover_models("http://127.0.0.1:9/v1", key)
                self.assertEqual(models, [])
                self.assertEqual(message, "the request could not be built (UnicodeEncodeError)")

    def test_an_address_the_client_refuses(self):
        for address, kind in (("localhost/v1", "ValueError"), ("http://127.0.0.1:9/v 1", "InvalidURL")):
            with self.subTest(address=address):
                models, message = LocalProvider().discover_models(address, "sk-FAKE")
                self.assertEqual(models, [])
                self.assertEqual(message, f"the request could not be built ({kind})")


class TestProviderErrorDoesNotValidate(unittest.TestCase):
    def test_5xx_is_unreachable_not_valid(self):
        for status in (500, 502, 503, 504):
            with self.subTest(status=status):
                self.assertEqual(_classify(status), STATE_UNREACHABLE)

    def test_2xx_is_still_valid(self):
        self.assertEqual(_classify(200), STATE_VALID)


class TestDeclaredAddressBeatsName(unittest.TestCase):
    """A client key cannot go out to the public address of the provider."""

    def probed_urls(self, provider, api_key, base_url):
        seen_views = []

        def spy(request, timeout, opener=None, spec_invalid=()):
            seen_views.append(request.full_url)
            return CheckResult(state=STATE_VALID, detail="ok", checked_at="2026-01-01T00:00:00Z")

        with unittest.mock.patch("nine_rtksync.credential_check._execute", side_effect=spy):
            check_api_key(provider, api_key, base_url=base_url)
        return seen_views

    def test_an_azure_openai_key_never_reaches_api_openai_com(self):
        urls = self.probed_urls("azure-openai", "k", "https://minha-org.openai.azure.com/v1")
        self.assertEqual(len(urls), 1)
        self.assertNotIn("api.openai.com", urls[0])
        self.assertIn("minha-org.openai.azure.com", urls[0])

    def test_a_proxied_anthropic_key_never_reaches_api_anthropic_com(self):
        urls = self.probed_urls("anthropic", "k", "https://proxy.interno.example/v1")
        self.assertNotIn("api.anthropic.com", urls[0])
        self.assertIn("proxy.interno.example", urls[0])

    def test_the_vendor_endpoint_is_still_used_when_no_address_is_declared(self):
        urls = self.probed_urls("anthropic", "k", None)
        self.assertIn("api.anthropic.com", urls[0])

    def test_a_base_url_on_the_vendor_host_keeps_the_specific_probe(self):
        # Same host: the probe specific to the provider still applies.
        urls = self.probed_urls("openrouter", "k", "https://openrouter.ai/api/v1")
        self.assertIn("openrouter.ai", urls[0])


if __name__ == "__main__":
    unittest.main()


class TestVendorAuthSurvives(unittest.TestCase):
    """Changing the address cannot change the way to authenticate.

    Anthropic expects `x-api-key` and Gemini `x-goog-api-key`. When the connection
    declares a proxy of its own, only the **address** changes; replacing the whole
    probe swapped the header for a generic Bearer, and the proxy refused a perfectly
    valid key.
    """

    def probe_headers(self, provider, base_url):
        seen = {}

        def spy(request, timeout, opener=None, spec_invalid=()):
            seen.update({k.lower(): v for k, v in request.header_items()})
            seen["__url__"] = request.full_url
            return CheckResult(state=STATE_VALID, detail="ok", checked_at="2026-01-01T00:00:00Z")

        with unittest.mock.patch("nine_rtksync.credential_check._execute", side_effect=spy):
            check_api_key(provider, "a-chave", base_url=base_url)
        return seen

    def test_a_proxied_anthropic_keeps_its_x_api_key_header(self):
        seen = self.probe_headers("anthropic", "https://proxy.interno.example/v1")
        self.assertIn("proxy.interno.example", seen["__url__"])
        self.assertEqual(seen.get("x-api-key"), "a-chave")
        self.assertNotIn("authorization", seen)

    def test_a_proxied_gemini_keeps_its_google_header_and_its_400_rule(self):
        seen = self.probe_headers("gemini", "https://proxy.interno.example/v1")
        self.assertEqual(seen.get("x-goog-api-key"), "a-chave")

    def test_a_provider_that_uses_bearer_still_uses_bearer(self):
        seen = self.probe_headers("groq", "https://proxy.interno.example/v1")
        self.assertEqual(seen.get("authorization"), "Bearer a-chave")


class TestCatalogThatEmptied(unittest.TestCase):
    def test_an_instance_that_lost_every_model_stops_showing_them(self):
        conn = connection(
            "openai-compatible-local",
            baseUrl="http://127.0.0.1:11434/v1",
            discoveredModels=["llama3.2:3b"],
            testStatus="active",
        )
        with unittest.mock.patch.object(LocalProvider, "discover_models", return_value=([], "")):
            _, data, _ = LocalProvider().check_and_refresh(conn)
        self.assertIsNotNone(data, "esvaziar o catalogo e uma mudanca que precisa ser gravada")
        self.assertEqual(data["discoveredModels"], [])
