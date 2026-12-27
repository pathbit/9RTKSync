"""Limite zero é limite, não ausência de limite.

A regra mora em `models.py`, que é o mesmo texto nos três irmãos, e chegou aqui
sem teste: a suíte inteira passava com ela desfeita. Num gateway que declara
orçamento ou limite de requisições por chave, zero recusa toda requisição; o
painel dizia "sem limite declarado" e pintava a chave de saudável.
"""

import unittest

from nine_rtksync.models import (
    HEALTH_BLOCKED,
    HEALTH_NO_EXPIRATION,
    HEALTH_OVER_BUDGET,
    VirtualKeyRecord,
)


class LimiteZeroELimite(unittest.TestCase):
    def test_a_zero_budget_is_a_budget_of_zero_and_the_key_is_over_it(self):
        chave = VirtualKeyRecord({"id": "k", "spend": 0.0, "max_budget": 0})
        self.assertEqual(chave.max_budget, 0)
        self.assertTrue(chave.budget_exhausted)
        self.assertEqual(chave.health(), HEALTH_OVER_BUDGET)

    def test_an_absent_or_unreadable_budget_is_still_not_declared(self):
        for valor in (None, "", "sem-numero", -1):
            with self.subTest(valor=valor):
                chave = VirtualKeyRecord({"id": "k", "spend": 3.0, "max_budget": valor})
                self.assertIsNone(chave.max_budget)
                self.assertFalse(chave.budget_exhausted)
                self.assertEqual(chave.health(), HEALTH_NO_EXPIRATION)

    def test_a_zero_rate_limit_shows_the_key_as_blocked(self):
        for campo in ("rpm_limit", "tpm_limit", "max_parallel_requests"):
            for zero in (0, 0.0, "0"):
                with self.subTest(campo=campo, zero=zero):
                    chave = VirtualKeyRecord({"id": "k", campo: zero})
                    self.assertTrue(chave.zero_limit)
                    self.assertEqual(chave.health(), HEALTH_BLOCKED)

    def test_a_missing_or_positive_rate_limit_does_not_block_the_key(self):
        for valor in (None, 5, False, "sem-numero"):
            with self.subTest(valor=valor):
                chave = VirtualKeyRecord({"id": "k", "rpm_limit": valor})
                self.assertFalse(chave.zero_limit)
                self.assertEqual(chave.health(), HEALTH_NO_EXPIRATION)

    def test_a_number_too_large_for_a_float_never_raises_and_is_not_a_limit(self):
        # float() de um inteiro de 400 dígitos levanta OverflowError: a leitura
        # de uma chave não cai por isso, e o número não vira teto nem bloqueio.
        enorme = 10 ** 400
        chave = VirtualKeyRecord({
            "id": "k", "spend": enorme, "max_budget": enorme,
            "rpm_limit": enorme, "tpm_limit": enorme, "max_parallel_requests": enorme,
        })
        self.assertEqual(chave.spend, 0.0)
        self.assertIsNone(chave.max_budget)
        self.assertFalse(chave.zero_limit)
        self.assertEqual(chave.health(), HEALTH_NO_EXPIRATION)


if __name__ == "__main__":
    unittest.main()
