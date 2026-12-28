"""The .env.example has to cover every variable the code really reads.

Outdated documentation is not a detail: whoever deploys copies the example, does
not read the code. A variable the program consults and the example does not
mention is an option that exists only for someone who read the source -- and that
is exactly what the user found when opening the file.

This test compares the two sets and fails naming the difference, so the drift
shows up in CI instead of showing up in production.
"""

import pathlib
import re
import unittest

import nine_rtksync

PACKAGE_ROOT = pathlib.Path(nine_rtksync.__file__).parent
REPO_ROOT = PACKAGE_ROOT.parent.parent
ENV_EXAMPLE = REPO_ROOT / ".env.example"

# Gateway variables, documented for the compose stack and read by the 9Router
# container -- not by this program.
GATEWAY_NAMES = {"INITIAL_PASSWORD", "JWT_SECRET"}

# Read by COMPOSE, not by the Python code: they feed the optional remote access
# services (profiles `tunnel` and `tailnet`). They have to be announced in the
# example -- that is where the operator finds out they exist -- but no os.environ
# here looks for them, and that is what the scan above measures.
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
        """A value published in an example file is a public credential."""
        text = ENV_EXAMPLE.read_text(encoding="utf-8")
        suspects = re.findall(
            r'^(?!#)\s*([A-Z0-9_]*(?:PASSWORD|SECRET|TOKEN|KEY)[A-Z0-9_]*)=(.+)$',
            text, re.M,
        )
        # A switch is not a secret: REQUIRE_API_KEY=false says what the gateway should
        # do, not what the key is.
        SWITCHES = {"true", "false", "0", "1", "yes", "no", "on", "off"}
        with_value = [
            f"{name}={value.strip()}"
            for name, value in suspects
            if value.strip() and value.strip().lower() not in SWITCHES
        ]
        self.assertEqual(with_value, [], "campo de segredo preenchido no exemplo: " + ", ".join(with_value))


if __name__ == "__main__":
    unittest.main()
