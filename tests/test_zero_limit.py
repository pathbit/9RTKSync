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


class ZeroLimitIsALimit(unittest.TestCase):
    def test_a_zero_budget_is_a_budget_of_zero_and_the_key_is_over_it(self):
        key = VirtualKeyRecord({"id": "k", "spend": 0.0, "max_budget": 0})
        self.assertEqual(key.max_budget, 0)
        self.assertTrue(key.budget_exhausted)
        self.assertEqual(key.health(), HEALTH_OVER_BUDGET)

    def test_an_absent_or_unreadable_budget_is_still_not_declared(self):
        for value in (None, "", "sem-numero", -1):
            with self.subTest(value=value):
                key = VirtualKeyRecord({"id": "k", "spend": 3.0, "max_budget": value})
                self.assertIsNone(key.max_budget)
                self.assertFalse(key.budget_exhausted)
                self.assertEqual(key.health(), HEALTH_NO_EXPIRATION)

    def test_a_zero_rate_limit_shows_the_key_as_blocked(self):
        for field_name in ("rpm_limit", "tpm_limit", "max_parallel_requests"):
            for zero in (0, 0.0, "0"):
                with self.subTest(field_name=field_name, zero=zero):
                    key = VirtualKeyRecord({"id": "k", field_name: zero})
                    self.assertTrue(key.zero_limit)
                    self.assertEqual(key.health(), HEALTH_BLOCKED)

    def test_a_missing_or_positive_rate_limit_does_not_block_the_key(self):
        for value in (None, 5, False, "sem-numero"):
            with self.subTest(value=value):
                key = VirtualKeyRecord({"id": "k", "rpm_limit": value})
                self.assertFalse(key.zero_limit)
                self.assertEqual(key.health(), HEALTH_NO_EXPIRATION)

    def test_a_number_too_large_for_a_float_never_raises_and_is_not_a_limit(self):
        # float() de um inteiro de 400 dígitos levanta OverflowError: a leitura
        # de uma chave não cai por isso, e o número não vira teto nem bloqueio.
        huge = 10 ** 400
        key = VirtualKeyRecord({
            "id": "k", "spend": huge, "max_budget": huge,
            "rpm_limit": huge, "tpm_limit": huge, "max_parallel_requests": huge,
        })
        self.assertEqual(key.spend, 0.0)
        self.assertIsNone(key.max_budget)
        self.assertFalse(key.zero_limit)
        self.assertEqual(key.health(), HEALTH_NO_EXPIRATION)


if __name__ == "__main__":
    unittest.main()
