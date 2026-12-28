"""As portas citadas na documentação têm de ser as que o compose publica.

Um exemplo de compose embutido no README que diverge do arquivo real é pior que
exemplo nenhum: o leitor copia, sobe, e fica com duas verdades — a que está no
texto e a que está na stack. Foi o que aconteceu quando as portas mudaram e os
exemplos ficaram para trás.

Este teste lê as portas que os composes do repositório realmente publicam e
exige que todo bloco `- "<endereço>:X:Y"` citado na documentação seja um deles.

O padrão aceita qualquer endereço de bind, não só `127.0.0.1`: a página de
acesso remoto publica o gateway no endereço da tailnet, e enquanto o regex
exigia o loopback um `"100.101.102.103:20128:20128"` passava sem ser conferido
-- que foi exatamente como a porta 20128 do host, reservada à stack do artigo,
sobreviveu na documentação.
"""

import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RX_PORT = re.compile(r'-\s*"(?:\d{1,3}(?:\.\d{1,3}){3}:)?(\d+):(\d+)"')


def composes():
    for name in sorted(os.listdir(ROOT)):
        if name.startswith("docker-compose") and name.endswith((".yml", ".yaml")):
            yield os.path.join(ROOT, name)


def documentation():
    for base in (ROOT, os.path.join(ROOT, "docs", "wiki")):
        if not os.path.isdir(base):
            continue
        for name in sorted(os.listdir(base)):
            if name.endswith(".md"):
                yield os.path.join(base, name)


def port_mappings(path):
    with open(path, encoding="utf-8") as f:
        return set(RX_PORT.findall(f.read()))


class TestDocumentedPortsMatch(unittest.TestCase):
    def test_every_port_mapping_in_the_docs_matches_a_compose(self):
        actual = set()
        for c in composes():
            actual |= port_mappings(c)
        self.assertTrue(actual, "nenhum mapeamento de porta encontrado nos composes")

        mismatched = []
        for doc in documentation():
            for host, internal_port in port_mappings(doc):
                if (host, internal_port) not in actual:
                    mismatched.append(
                        f"{os.path.relpath(doc, ROOT)}: {host}:{internal_port} "
                        f"não corresponde a nenhum compose deste repositório"
                    )
        self.assertEqual(
            mismatched,
            [],
            "documentação e compose discordam:\n  " + "\n  ".join(mismatched),
        )


if __name__ == "__main__":
    unittest.main()
