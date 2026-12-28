"""O .env.example precisa cobrir toda variavel que o codigo realmente le.

Documentacao defasada nao e detalhe: quem implanta copia o exemplo, nao le o
codigo. Uma variavel que o programa consulta e o exemplo nao cita e uma opcao
que so existe para quem leu a fonte -- e foi exatamente o que o usuario
encontrou ao abrir o arquivo.

Este teste compara os dois conjuntos e falha nomeando a diferenca, entao a
defasagem aparece no CI em vez de aparecer em producao.
"""

import pathlib
import re
import unittest

import nine_rtksync

PACKAGE_ROOT = pathlib.Path(nine_rtksync.__file__).parent
REPO_ROOT = PACKAGE_ROOT.parent.parent
ENV_EXAMPLE = REPO_ROOT / ".env.example"

# Variaveis do gateway, documentadas para a stack do compose e lidas pelo
# container do 9Router -- nao por este programa.
GATEWAY_NAMES = {"INITIAL_PASSWORD", "JWT_SECRET"}

# Lidas pelo COMPOSE, não pelo código Python: alimentam os serviços opcionais de
# acesso remoto (perfis `tunel` e `tailnet`). Precisam estar anunciadas no
# exemplo -- é lá que o operador descobre que existem -- mas nenhum os.environ
# daqui as procura, e é isso que a varredura acima mede.
COMPOSE_NAMES = {"ENABLE_SAML", "TUNNEL_TOKEN", "TS_AUTHKEY"}

# Read by the Google renewal under the tool's own name, f"{TOOL}_CLIENT_ID".
PER_TOOL = {"ANTIGRAVITY_CLIENT_ID", "ANTIGRAVITY_CLIENT_SECRET",
            "GEMINI_CLI_CLIENT_ID", "GEMINI_CLI_CLIENT_SECRET"}

ENV_READ = re.compile(r'os\.(?:environ\.get|getenv)\(\s*["\']([A-Z0-9_]+)["\']')
ENV_INDEX = re.compile(r'os\.environ\[\s*["\']([A-Z0-9_]+)["\']')
DECLARATION = re.compile(r'^#?\s*([A-Z0-9_]+)=', re.M)


def read_vars():
    found_vars = set()
    for path in PACKAGE_ROOT.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        found_vars |= set(ENV_READ.findall(text))
        found_vars |= set(ENV_INDEX.findall(text))
    return found_vars


def documented_vars():
    return set(DECLARATION.findall(ENV_EXAMPLE.read_text(encoding="utf-8")))


class TestEnvDocumentation(unittest.TestCase):
    def test_the_example_file_exists(self):
        self.assertTrue(ENV_EXAMPLE.is_file(), f"esperado em {ENV_EXAMPLE}")

    def test_every_variable_the_code_reads_is_documented(self):
        missing_vars = sorted(read_vars() - documented_vars())
        self.assertEqual(
            missing_vars, [],
            "variaveis lidas pelo codigo e ausentes do .env.example: " + ", ".join(missing_vars),
        )

    def test_the_example_documents_nothing_the_code_ignores(self):
        extra_vars = sorted(documented_vars() - read_vars() - GATEWAY_NAMES - COMPOSE_NAMES - PER_TOOL)
        self.assertEqual(
            extra_vars, [],
            "variaveis no .env.example que programa nenhum le: " + ", ".join(extra_vars),
        )

    def test_the_example_carries_no_credential_value(self):
        """Valor publicado em arquivo de exemplo e credencial publica."""
        text = ENV_EXAMPLE.read_text(encoding="utf-8")
        suspects = re.findall(
            r'^(?!#)\s*([A-Z0-9_]*(?:PASSWORD|SECRET|TOKEN|KEY)[A-Z0-9_]*)=(.+)$',
            text, re.M,
        )
        # Interruptor nao e segredo: REQUIRE_API_KEY=false diz o que o gateway
        # deve fazer, nao qual e a chave.
        SWITCHES = {"true", "false", "0", "1", "yes", "no", "on", "off"}
        with_value = [
            f"{name}={value.strip()}"
            for name, value in suspects
            if value.strip() and value.strip().lower() not in SWITCHES
        ]
        self.assertEqual(with_value, [], "campo de segredo preenchido no exemplo: " + ", ".join(with_value))


if __name__ == "__main__":
    unittest.main()
