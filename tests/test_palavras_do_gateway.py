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


def local(**dados):
    return ConnectionRecord(id="c1", provider="openai-compatible-local", name="fake",
                            data={"baseUrl": "http://127.0.0.1:11434/v1", **dados})


def sonda_local(conexao, resposta):
    with unittest.mock.patch.object(LocalProvider, "discover_models", return_value=resposta):
        _, dados, _ = LocalProvider().check_and_refresh(conexao)
    return dados


class PalavrasDoGateway(unittest.TestCase):
    def test_a_local_instance_that_does_not_answer_stays_in_the_gateway_model_list(self):
        dados = sonda_local(local(testStatus="active"), ([], "Connection refused"))
        self.assertNotIn(dados["testStatus"], OUT_OF_DISCOVERY)
        self.assertEqual(dados["testStatus"], "unreachable")
        registro = ConnectionRecord(id="c1", provider="openai-compatible-local", name="fake", data=dados)
        self.assertEqual(registro.health_status, "unreachable")
        self.assertIn("did not answer", render_refresh_reason(registro, 900, "en"))

    def test_when_it_answers_again_the_mark_and_the_error_are_removed(self):
        caido = sonda_local(local(testStatus="active"), ([], "Connection refused"))
        dados = sonda_local(local(**caido), (["llama3"], ""))
        self.assertEqual(dados["testStatus"], "active")
        self.assertNotIn("credentialState", dados)
        self.assertNotIn("lastError", dados)

    def test_a_row_written_by_an_earlier_version_gets_the_probe_field(self):
        dados = sonda_local(local(testStatus="unreachable", lastError="x"), ([], "Connection refused"))
        self.assertEqual(dados["testStatus"], "unreachable")
        self.assertEqual(dados["credentialState"], "unreachable")

    def test_a_rejected_api_key_is_an_error(self):
        conexao = ConnectionRecord(id="c2", provider="groq", name="fake", data={"apiKey": "gsk_fake"})
        recusa = CheckResult(state=STATE_INVALID, detail="HTTP 401", checked_at="2026-01-01T00:00:00Z")
        with unittest.mock.patch("nine_rtksync.providers.api_keys.check_api_key", return_value=recusa):
            _, dados, _ = ApiKeyProvider(validate_credentials=True).check_and_refresh(conexao)
        self.assertEqual(dados["testStatus"], "error")
        self.assertEqual(dados["credentialState"], "invalid")


if __name__ == "__main__":
    unittest.main()
