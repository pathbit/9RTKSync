"""Credencial que não conseguimos ler não é credencial inválida.

O gateway pode guardar a credencial cifrada em repouso (`enc:v1:<iv>:<cifra>:<tag>`).
Lendo o campo cru do banco, o sincronizador mandava o texto cifrado para o
provedor, levava a recusa esperada e concluía "inválida" -- gravando isso de
volta no banco do gateway, que passava a exibir em vermelho uma conta que
ninguém chegou a testar. Não saber ler é um estado diferente de saber que está
ruim, e só um dos dois justifica mandar o usuário reautenticar.
"""

import unittest

from nine_rtksync.credential_check import (
    STATE_INVALID,
    STATE_UNSUPPORTED,
    check_connection,
    looks_encrypted,
)

CIPHERTEXT = "enc:v1:00112233445566778899aabbccddeeff:00:00112233445566778899aabbccddeeff"


class FakeConnection:
    def __init__(self, **fields):
        self.provider = "gemini"
        self.is_local = False
        self.is_oauth = False
        self.has_api_key = False
        self.access_token = None
        self.api_key = None
        self.base_url = None
        for name, value in fields.items():
            setattr(self, name, value)


class EncryptedCredential(unittest.TestCase):
    def test_recognises_ciphertext(self):
        self.assertTrue(looks_encrypted(CIPHERTEXT))
        self.assertFalse(looks_encrypted("gsk_uma_chave_em_claro"))
        self.assertFalse(looks_encrypted(None))

    def test_encrypted_token_is_not_marked_invalid(self):
        r = check_connection(FakeConnection(is_oauth=True, access_token=CIPHERTEXT))
        self.assertEqual(r.state, STATE_UNSUPPORTED)
        self.assertNotEqual(r.state, STATE_INVALID)
        self.assertIn("encrypted at rest", r.detail)

    def test_encrypted_api_key_is_not_marked_invalid(self):
        r = check_connection(FakeConnection(has_api_key=True, api_key=CIPHERTEXT))
        self.assertEqual(r.state, STATE_UNSUPPORTED)
        self.assertIn("encrypted at rest", r.detail)

    def test_sends_no_request_with_an_encrypted_value(self):
        """A sonda não pode sequer sair: mandar o cifrado é o que sujava o painel."""
        was_called = []

        def opener(*a, **k):
            was_called.append(a)
            raise AssertionError("não deveria ter feito requisição")

        check_connection(FakeConnection(is_oauth=True, access_token=CIPHERTEXT), opener=opener)
        check_connection(FakeConnection(has_api_key=True, api_key=CIPHERTEXT), opener=opener)
        self.assertEqual(was_called, [])

    def test_plaintext_credential_is_still_probed(self):
        """A guarda não pode calar a validação de quem está legível."""
        was_sent = []

        def opener(req, timeout=None):
            was_sent.append(getattr(req, "full_url", str(req)))
            raise RuntimeError("corta aqui: o que importa é que a sonda saiu")

        check_connection(FakeConnection(has_api_key=True, api_key="gsk_em_claro"), opener=opener)
        self.assertEqual(len(was_sent), 1)


if __name__ == "__main__":
    unittest.main()
