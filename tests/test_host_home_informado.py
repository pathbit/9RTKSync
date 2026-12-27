"""Um HOST_HOME informado vale como está: se a pasta não existe, nada do host é lido.

Antes, a descoberta caía em silêncio para `/root/host`, `/host` ou a pasta
pessoal do processo: num volume não montado, ou que o usuário do container não
consegue atravessar, ela lia outra pasta no lugar da que o operador indicou.
"""

import json
import os
import tempfile
import unittest
from unittest.mock import patch

from nine_rtksync.config import Settings
from nine_rtksync.daemon import SyncEngine
from nine_rtksync.discovery import HostDiscoveryEngine
from nine_rtksync.providers.google import GoogleProvider

CAMINHO_FIXO = "/root/.gemini/jetski-standalone-oauth-token"


def grava_json(caminho, conteudo):
    os.makedirs(os.path.dirname(caminho), exist_ok=True)
    with open(caminho, "w", encoding="utf-8") as arquivo:
        json.dump(conteudo, arquivo)


class HostHomeInformadoQueNaoExiste(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        # A pasta pessoal do processo, com credencial: é ela que não pode ser lida.
        self.casa_do_processo = os.path.join(self.tmp.name, "casa-do-processo")
        grava_json(os.path.join(self.casa_do_processo, ".codex", "auth.json"),
                   {"tokens": {"access_token": "fake-access-da-casa"}})
        self.ausente = os.path.join(self.tmp.name, "host-que-nao-foi-montado")
        self.db = os.path.join(self.tmp.name, "data.sqlite")
        ambiente = patch.dict(os.environ, {"HOME": self.casa_do_processo, "HOST_HOME": self.ausente})
        ambiente.start()
        self.addCleanup(ambiente.stop)
        os.environ.pop("ANTIGRAVITY_TOKEN_PATH", None)

    def test_the_process_home_is_not_used_instead(self):
        for origem, motor in (("argumento", lambda: HostDiscoveryEngine(host_home=self.ausente)),
                              ("ambiente", HostDiscoveryEngine)):
            with self.subTest(origem=origem):
                descoberta = motor()
                self.assertEqual(descoberta.host_home, self.ausente)
                self.assertEqual(set(descoberta.discover_all().values()), {None})

    def test_an_existing_host_home_is_read(self):
        descoberta = HostDiscoveryEngine(host_home=self.casa_do_processo)
        self.assertEqual(descoberta.discover_codex_openai()["accessToken"], "fake-access-da-casa")

    def test_the_fixed_container_path_is_left_out(self):
        ajustes = Settings.from_env(env_file="")
        self.assertEqual(ajustes.host_home, self.ausente)
        self.assertNotIn(CAMINHO_FIXO, ajustes.credential_paths)

    def test_a_credential_file_named_explicitly_is_still_read(self):
        indicado = os.path.join(self.tmp.name, "indicado.json")
        grava_json(indicado, {"access_token": "fake-indicado", "refresh_token": "fake-indicado-r"})
        with patch.dict(os.environ, {"ANTIGRAVITY_TOKEN_PATH": indicado}):
            ajustes = Settings.from_env(env_file="")
        provedor = GoogleProvider(
            credential_paths=ajustes.credential_paths,
            discovery=HostDiscoveryEngine(host_home=ajustes.host_home, extra_paths=ajustes.credential_paths),
        )
        self.assertEqual(provedor.read_local_credential()["access_token"], "fake-indicado")

    def test_the_engine_says_why(self):
        with patch("nine_rtksync.daemon.log_msg") as registro:
            SyncEngine(Settings(db_path=self.db, host_home=self.ausente, enable_web=False))
        avisos = [c.args[1] for c in registro.call_args_list if c.args[0] == "WARNING"]
        self.assertEqual(len(avisos), 1, avisos)
        self.assertIn(self.ausente, avisos[0])


if __name__ == "__main__":
    unittest.main()
