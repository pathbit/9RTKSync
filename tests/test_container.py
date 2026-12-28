"""Validação da imagem Docker do 9RTKSync usando Testcontainers.

Garante que a imagem Docker gerada:
1. Inicializa sem falhas com as configurações padrão.
2. Expõe o dashboard web na porta 9090.
3. Responde requisições HTTP em /login com código 200 e página HTML válida.
4. Responde no endpoint /healthz com o cabeçalho e corpo documentados.
5. Permite executar a CLI (9rtksync --help) com sucesso dentro do container.
"""

from contextlib import closing
import os
import time
import unittest
import urllib.request
import urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DOCKER_IMAGE = "9rtksync:test"


class Test9RTKSyncContainer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        requested_image = os.environ.get("TEST_DOCKER_IMAGE")
        cls.image = requested_image or DEFAULT_DOCKER_IMAGE
        try:
            import docker
            from testcontainers.core.container import DockerContainer

            cls.container_type = DockerContainer
            with closing(docker.from_env()) as client:
                client.ping()
                try:
                    client.images.get(cls.image)
                except docker.errors.ImageNotFound:
                    if requested_image:
                        raise
                    client.images.build(path=ROOT, tag=cls.image, rm=True)
        except Exception as error:
            message = f"Docker test setup failed for {cls.image}: {error}"
            if requested_image:
                raise RuntimeError(message) from error
            raise unittest.SkipTest(message) from error

    def test_container_web_dashboard_and_cli(self):
        container = self.container_type(self.image).with_exposed_ports(9090)
        container.with_env("DB_PATH", "/app/data/qa-missing/data.sqlite")
        with container:
            host = container.get_container_host_ip()
            port = container.get_exposed_port(9090)
            url_login = f"http://{host}:{port}/login"
            url_healthz = f"http://{host}:{port}/healthz"

            # 1. Aguarda o servidor web aceitar conexões (até 15s)
            connected = False
            last_error = None
            for _ in range(15):
                time.sleep(1)
                try:
                    with urllib.request.urlopen(url_login, timeout=2) as resp:
                        if resp.status == 200:
                            connected = True
                            break
                except Exception as e:
                    last_error = e

            self.assertTrue(connected, f"Não foi possível conectar ao dashboard web na porta {port}: {last_error}")

            # 2. Valida resposta do endpoint /login
            with urllib.request.urlopen(url_login, timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                headers = dict(resp.getheaders())
                self.assertIn("text/html", headers.get("Content-Type", ""))
                body = resp.read().decode("utf-8")
                self.assertIn("9RTKSync", body)
                self.assertIn("<!DOCTYPE html>", body)

            # The container has no gateway database mounted.
            with self.assertRaises(urllib.error.HTTPError) as error:
                with urllib.request.urlopen(url_healthz, timeout=5):
                    pass
            with error.exception as response:
                self.assertEqual(response.code, 503)
                self.assertEqual(response.headers.get("Server"), "9RTKSync")
                self.assertEqual(response.read(), b"DATABASE_NOT_READY")

            # 4. Valida execução da CLI dentro do container
            exit_code, output = container.exec(["9rtksync", "--help"])
            self.assertEqual(exit_code, 0, f"Comando 9rtksync --help falhou com código {exit_code}: {output}")
            output_text = output.decode("utf-8")
            self.assertIn("9RTKSync", output_text)
            self.assertIn("--daemon", output_text)


if __name__ == "__main__":
    unittest.main()
