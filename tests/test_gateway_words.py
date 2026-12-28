"""O `testStatus` gravado no banco do gateway, e o que o 9Router faz com ele.

O 9Router conta como ativa `active` ou `success` e como com erro `error`,
`expired` ou `unavailable`. `error` é o que o teste de conexão dele grava, e
serve à chave que o provedor recusou. `unavailable` não serve: sem um cooldown
em curso, o painel dele a mostra como ativa. O resultado da sonda fica em
`credentialState`, que é campo deste programa.

Measured on 9Router 0.6.5: an account in `error`, `expired`, `failed` or
`invalid` is left out of live model discovery, so its models leave
`/v1/models`. The local probe runs from the synchronizer's network, not the
gateway's, so an instance it cannot reach keeps the word `unreachable`.
"""

import unittest
import unittest.mock

from nine_rtksync.credential_check import STATE_INVALID, CheckResult
from nine_rtksync.models import ConnectionRecord
from nine_rtksync.providers.api_keys import ApiKeyProvider
from nine_rtksync.providers.local import LocalProvider
from nine_rtksync.render import render_refresh_reason

# The words 9Router 0.6.5 excludes from model discovery.
OUT_OF_DISCOVERY = ("error", "expired", "failed", "invalid")


def local(**data):
    return ConnectionRecord(id="c1", provider="openai-compatible-local", name="fake",
                            data={"baseUrl": "http://127.0.0.1:11434/v1", **data})


def probe_local(connection, response):
    with unittest.mock.patch.object(LocalProvider, "discover_models", return_value=response):
        _, data, _ = LocalProvider().check_and_refresh(connection)
    return data


class GatewayWords(unittest.TestCase):
    def test_a_local_instance_that_does_not_answer_stays_in_the_gateway_model_list(self):
        data = probe_local(local(testStatus="active"), ([], "Connection refused"))
        self.assertNotIn(data["testStatus"], OUT_OF_DISCOVERY)
        self.assertEqual(data["testStatus"], "unreachable")
        record = ConnectionRecord(id="c1", provider="openai-compatible-local", name="fake", data=data)
        self.assertEqual(record.health_status, "unreachable")
        self.assertIn("did not answer", render_refresh_reason(record, 900, "en"))

    def test_when_it_answers_again_the_mark_and_the_error_are_removed(self):
        down = probe_local(local(testStatus="active"), ([], "Connection refused"))
        data = probe_local(local(**down), (["llama3"], ""))
        self.assertEqual(data["testStatus"], "active")
        self.assertNotIn("credentialState", data)
        self.assertNotIn("lastError", data)

    def test_a_row_written_by_an_earlier_version_gets_the_probe_field(self):
        data = probe_local(local(testStatus="unreachable", lastError="x"), ([], "Connection refused"))
        self.assertEqual(data["testStatus"], "unreachable")
        self.assertEqual(data["credentialState"], "unreachable")

    def test_a_rejected_api_key_is_an_error(self):
        connection = ConnectionRecord(id="c2", provider="groq", name="fake", data={"apiKey": "gsk_fake"})
        refusal = CheckResult(state=STATE_INVALID, detail="HTTP 401", checked_at="2026-01-01T00:00:00Z")
        with unittest.mock.patch("nine_rtksync.providers.api_keys.check_api_key", return_value=refusal):
            _, data, _ = ApiKeyProvider(validate_credentials=True).check_and_refresh(connection)
        self.assertEqual(data["testStatus"], "error")
        self.assertEqual(data["credentialState"], "invalid")


if __name__ == "__main__":
    unittest.main()
