"""O armazenamento do painel precisa nascer no startup, dentro do volume de dados.

Antes disto, quando o diretorio do DB_PATH ainda nao existia -- que e o estado
do primeiro boot, porque quem cria esse diretorio e o gateway -- a resolucao do
caminho caia silenciosamente para $HOME. O banco de preferencias, onde mora a
senha do painel, era gravado fora do volume: a senha sumia ao recriar o
container e o painel voltava a exigir a credencial de recuperacao.
"""

import os
import tempfile
import unittest.mock

from nine_rtksync import cli
from nine_rtksync.auth import read_db_credentials, write_db_credentials
from nine_rtksync.config import Settings
from nine_rtksync.daemon import run_daemon


class TestArmazenamentoNoStartup(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        # Caminho que ainda NAO existe, de proposito.
        self.data_dir = os.path.join(self.tmp.name, "app", "data", "db")
        self.db_path = os.path.join(self.data_dir, "data.sqlite")
        self.assertFalse(os.path.exists(self.data_dir))

    def settings(self):
        with unittest.mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("DATA_DIR", None)
            return Settings(db_path=self.db_path, validate_credentials=False)

    def test_the_gateway_folder_is_neither_created_nor_bypassed(self):
        ajustes = self.settings()
        caminho = ajustes.get_auth_file_path()
        self.assertEqual(os.path.dirname(caminho), self.data_dir)
        self.assertEqual(ajustes.ensure_recovery_hash(), ("", False))
        self.assertFalse(os.path.exists(self.data_dir), "quem cria a pasta do banco é o gateway")

    def test_the_recovery_credential_is_written_once_the_gateway_creates_the_folder(self):
        ajustes = self.settings()
        ajustes.ensure_recovery_hash()
        os.makedirs(self.data_dir)

        valor, gerado = ajustes.ensure_recovery_hash()

        self.assertTrue(gerado)
        with open(ajustes.get_recovery_file_path(), encoding="utf-8") as arquivo:
            self.assertEqual(arquivo.read(), valor)

    def test_an_explicit_data_dir_is_created(self):
        nosso = os.path.join(self.tmp.name, "painel")
        with unittest.mock.patch.dict(os.environ, {"DATA_DIR": nosso}):
            caminho = Settings(db_path=self.db_path, validate_credentials=False).get_auth_file_path()
        self.assertTrue(os.path.isdir(nosso))
        self.assertEqual(os.path.dirname(caminho), nosso)

    def test_the_preferences_database_lives_beside_the_gateway_database(self):
        prefs = self.settings().get_prefs_path()
        self.assertEqual(os.path.dirname(prefs), self.data_dir)
        self.assertNotEqual(
            os.path.dirname(prefs),
            os.path.expanduser("~"),
            "a senha do painel nao pode ser gravada fora do volume de dados",
        )

    def test_the_password_survives_a_second_resolution(self):
        """Simula recriar o container: resolver de novo tem de achar a mesma senha."""
        prefs = self.settings().get_prefs_path()
        self.assertTrue(write_db_credentials(prefs, "admin", "Sample1!"))

        # Segunda resolucao, com o diretorio agora existindo.
        prefs_de_novo = self.settings().get_prefs_path()
        self.assertEqual(prefs, prefs_de_novo)
        self.assertIsNotNone(read_db_credentials(prefs_de_novo))

    def test_a_path_that_cannot_be_created_does_not_crash(self):
        settings = Settings(db_path="/proc/nao-pode-criar/data.sqlite", validate_credentials=False)
        caminho = settings.get_auth_file_path()
        # Nao levanta.
        self.assertTrue(caminho.endswith(".dashboard_auth.json"))


class TestRecuperacaoDepoisDoGateway(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data_dir = os.path.join(self.tmp.name, "data", "db")
        self.db_path = os.path.join(self.data_dir, "data.sqlite")
        ambiente = unittest.mock.patch.dict(os.environ, {"LOG_DIR": os.path.join(self.tmp.name, "logs")})
        ambiente.start()
        self.addCleanup(ambiente.stop)
        os.environ.pop("DATA_DIR", None)

    def test_the_daemon_waits_for_the_folder_and_then_writes_the_credential(self):
        ganchos = []
        argv = ["9rtksync", "--daemon", "--db-path", self.db_path]
        with unittest.mock.patch("sys.argv", argv), \
             unittest.mock.patch.object(cli, "run_daemon", lambda ajustes, gancho=None: ganchos.append(gancho)):
            cli.main()
        self.assertFalse(os.path.exists(self.data_dir))
        (gancho,) = ganchos
        self.assertFalse(gancho())

        os.makedirs(self.data_dir)

        self.assertTrue(gancho())
        self.assertTrue(os.path.isfile(os.path.join(self.data_dir, ".dashboard_recovery")))

    def test_the_loop_calls_the_hook_until_it_succeeds(self):
        respostas, chamadas, voltas = iter([False, False, True]), [], []

        def gancho():
            chamadas.append(1)
            return next(respostas)

        def dormir(_):
            voltas.append(1)
            if len(voltas) == 6:
                raise KeyboardInterrupt

        ajustes = Settings(db_path=self.db_path, enable_web=False, cron_enabled=False)
        with unittest.mock.patch("nine_rtksync.daemon.time.sleep", dormir), \
             unittest.mock.patch("nine_rtksync.daemon.signal.signal"), \
             unittest.mock.patch("builtins.print"), self.assertRaises(KeyboardInterrupt):
            run_daemon(ajustes, gancho)
        self.assertEqual(len(chamadas), 3)


if __name__ == "__main__":
    unittest.main()
