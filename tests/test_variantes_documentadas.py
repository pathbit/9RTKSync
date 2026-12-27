"""A página de variantes de gateway tem de existir, estar ligada e bater com o código.

Quem chega com um fork ou uma reescrita do gateway procura uma resposta só:
funciona, e o que eu configuro? A resposta mora em
`docs/wiki/Gateway-Variants.md`. Se a página some, deixa de ser ligada pelo
índice, perde a linha de uma variante medida, deixa de citar uma das duas
configurações que ela explica ou deixa de nomear um gateway ou um tipo de
armazenamento que o sincronizador recusa pelo nome, nada mais quebra — e o
leitor fica sem ela.
"""

import os
import re
import sqlite3
import tempfile
import unittest

from nine_rtksync import gateway
from nine_rtksync.identidade import NOME_DO_GATEWAY, NOME_DO_PRODUTO

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WIKI = os.path.join(RAIZ, "docs", "wiki")
PAGINA = "Gateway-Variants.md"
DIVISOR_DE_IDIOMA = "# Em português"

# Uma linha da tabela por variante medida. O marcador é o que identifica a
# variante na primeira coluna, escrito igual nas duas metades da página.
VARIANTES = {
    "o original": "decolua/",
    "fork mibp": "9router-mibp-version",
    "fork VansRouter": "VansRouter",
    "fork 10router": "10router",
    "fork do vibecoder": "vibecoder11200/",
    "fork com credenciais cifradas (npm)": "9router-pro",
    "reescrita em Go (9RouterX)": "9routerx",
    "reescrita em Go (9router-go)": "9router-go",
    "reescrita em Rust": "9router-rs",
    "fork com estado em JSON": "n9router",
}

# As duas configurações que a página explica e a referência tem de listar.
CONFIGURACOES = ("ROUTER_API_KEY", "COMBOS_SYNC_ENABLED")


def ler(nome: str) -> str:
    with open(os.path.join(WIKI, nome), encoding="utf-8") as f:
        return f.read()


def metades() -> list:
    """A página em inglês e a mesma página em português."""
    texto = ler(PAGINA)
    assert DIVISOR_DE_IDIOMA in texto, f"{PAGINA} sem a metade em português"
    return texto.split(DIVISOR_DE_IDIOMA, 1)


def primeiras_colunas(texto: str) -> list:
    """A primeira célula de cada linha de tabela, fora a régua do cabeçalho."""
    return [
        linha.split("|")[1]
        for linha in texto.splitlines()
        if linha.startswith("|") and not linha.startswith("| :---")
    ]


def recusa_por_estado_em_json() -> str:
    """A mensagem que o código dá a um gateway sem SQLite e com estado em JSON."""
    with tempfile.TemporaryDirectory() as pasta:
        with open(os.path.join(pasta, gateway.ARQUIVO_DE_ESTADO_JSON), "w", encoding="utf-8") as f:
            f.write("{}")
        # Sem o caminho temporário: só o texto que o código escreve interessa.
        return gateway.banco_em_json(os.path.join(pasta, "data.sqlite")).replace(pasta, "")


def recusa_por_banco_alheio() -> str:
    """A mensagem que o código dá a um SQLite que não é o banco deste gateway."""
    with tempfile.TemporaryDirectory() as pasta:
        caminho = os.path.join(pasta, "data.sqlite")
        conexao = sqlite3.connect(caminho)
        conexao.execute("CREATE TABLE outra (id TEXT)")
        conexao.commit()
        conexao.close()
        utilizavel, motivo = gateway.banco_utilizavel(caminho)
        assert not utilizavel, "um banco sem a tabela de conexões foi aceito"
        return motivo.replace(caminho, "")


def recusas_como_a_pagina_as_cita() -> list:
    """As recusas que o código escreve, com caminhos e números trocados pelos marcadores da página."""
    with tempfile.TemporaryDirectory() as pasta:
        banco = os.path.join(pasta, "data.sqlite")
        with open(os.path.join(pasta, gateway.ARQUIVO_DE_ESTADO_JSON), "w", encoding="utf-8") as f:
            f.write("{}")
        em_json = gateway.banco_em_json(banco).replace(banco, "<DB_PATH>").replace(pasta, "<folder>")
        diretorio = gateway.banco_utilizavel(pasta)[1].replace(pasta, "<DB_PATH>")

        conexao = sqlite3.connect(banco)
        conexao.execute("CREATE TABLE outra (id TEXT)")
        conexao.commit()
        sem_tabela = gateway.banco_utilizavel(banco)[1].replace(banco, "<DB_PATH>")
        conexao.execute("CREATE TABLE providerConnections (id TEXT)")
        conexao.commit()
        conexao.close()
        sem_coluna = gateway.banco_utilizavel(banco)[1].replace(banco, "<DB_PATH>")
        sem_coluna = sem_coluna.split("has no column ")[0] + "has no column <names>"

        sem_acesso = gateway.banco_sem_permissao(banco, sqlite3.OperationalError("readonly database"))
        sem_acesso = sem_acesso.replace(banco, "<DB_PATH>", 1).replace(banco, "<path>")
        sem_acesso = sem_acesso.replace("(readonly database)", "(<cause>)")
        sem_acesso = re.sub(r"\d+:\d+", "<uid>:<gid>", sem_acesso)
    return [em_json, sem_tabela, sem_coluna, diretorio, sem_acesso]


class TestVariantesDocumentadas(unittest.TestCase):
    def test_the_page_exists_and_the_indexes_link_to_it(self):
        self.assertTrue(os.path.isfile(os.path.join(WIKI, PAGINA)), f"falta docs/wiki/{PAGINA}")
        for indice in ("_Sidebar.md", "Home.md"):
            self.assertIn(f"({PAGINA})", ler(indice), f"{indice} não liga {PAGINA}")

    def test_every_measured_variant_has_a_table_row_in_both_languages(self):
        for metade in metades():
            colunas = primeiras_colunas(metade)
            for variante, marcador in VARIANTES.items():
                self.assertTrue(
                    any(marcador in celula for celula in colunas),
                    f"nenhuma linha da tabela para a variante: {variante}",
                )

    def test_the_two_settings_are_on_the_page_and_in_the_reference(self):
        referencia = ler("Configuration.md")
        for nome in CONFIGURACOES:
            self.assertIn(f"`{nome}`", referencia, f"Configuration.md não lista {nome}")
            for metade in metades():
                self.assertIn(nome, metade, f"a página não cita a configuração: {nome}")

    def test_every_gateway_and_store_the_refusals_name_is_on_the_page(self):
        em_json = recusa_por_estado_em_json()
        alheio = recusa_por_banco_alheio()
        self.assertTrue(em_json, "o código deixou de recusar o estado em JSON")

        # Tudo o que as recusas nomeiam, lido das próprias mensagens: os
        # gateways, o produto, o arquivo de estado, o armazenamento aceito, a
        # frase que diz que o arquivo é de outro e a cura da falta de permissão.
        nomeados = set(re.findall(r"\bn?9[Rr]outer[\w-]*", em_json + " " + alheio))
        nomeados.update({NOME_DO_GATEWAY, NOME_DO_PRODUTO, gateway.ARQUIVO_DE_ESTADO_JSON})
        nomeados.update(re.findall(r"\bSQLite store\b|\bJSON file\b", em_json))
        nomeados.add(alheio.split(":", 1)[0].strip())
        nomeados.add(gateway.CURA_DE_PERMISSAO)
        self.assertGreaterEqual(len(nomeados), 7, f"as recusas nomeiam pouco: {sorted(nomeados)}")

        for metade in metades():
            for nome in sorted(nomeados):
                self.assertIn(nome, metade, f"a página não cita o que a recusa nomeia: {nome}")

    def test_the_refusals_are_quoted_exactly_as_the_code_writes_them(self):
        # A página cita as recusas por extenso, para o operador achar a dele com
        # uma busca. Mensagem que muda no código sem mudar na página deixa a
        # busca sem resultado.
        recusas = recusas_como_a_pagina_as_cita()
        for recusa in recusas:
            self.assertTrue(recusa, "o código deixou de dar uma das recusas")
        for metade in metades():
            for recusa in recusas:
                self.assertIn(recusa, metade, "a página não cita a recusa como o código a escreve")

    def test_the_key_shapes_the_catalogue_never_sends_are_on_the_page(self):
        for metade in metades():
            for marcador in gateway.MARCADORES_DE_HASH:
                self.assertIn(f"`{marcador}`", metade, f"a página não cita o hash: {marcador}")
            for campo in gateway.CHAVES_DO_ENVELOPE:
                self.assertIn(f"`{campo}`", metade, f"a página não cita o campo do envelope: {campo}")


if __name__ == "__main__":
    unittest.main()
