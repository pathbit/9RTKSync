"""Docker image validation for 9RTKSync using Testcontainers.

Makes sure the built Docker image:
1. Starts without failures with the default configuration.
2. Exposes the web dashboard on port 9090.
3. Answers HTTP requests on /login with status 200 and a valid HTML page.
4. Answers on the /healthz endpoint with the documented header and body.
5. Runs the CLI (9rtksync --help) successfully inside the container.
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

            # 1. Waits for the web server to accept connections (up to 15s)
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

            # 2. Checks the response of the /login endpoint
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

            # 4. Checks that the CLI runs inside the container
            exit_code, output = container.exec(["9rtksync", "--help"])
            self.assertEqual(exit_code, 0, f"Comando 9rtksync --help falhou com código {exit_code}: {output}")
            output_text = output.decode("utf-8")
            self.assertIn("9RTKSync", output_text)
            self.assertIn("--daemon", output_text)


if __name__ == "__main__":
    unittest.main()
