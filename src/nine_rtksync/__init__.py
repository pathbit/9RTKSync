"""Sincronizador universal de tokens e conexoes de um gateway de IA.

Universal credential keeper, auto-healer and connection synchronization
service for the AI gateway it is paired with.
"""

import re
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from .identidade import NOME_DO_PRODUTO


def _versao_do_pyproject() -> str:
    """Para a árvore de fontes que não foi instalada: a versão escrita no pyproject.toml."""
    try:
        texto = (Path(__file__).resolve().parents[2] / "pyproject.toml").read_text(encoding="utf-8")
    except OSError:
        return "0+desconhecida"
    achado = re.search(r'(?m)^version\s*=\s*"([^"]+)"', texto)
    return achado.group(1) if achado else "0+desconhecida"


# A fonte da versão é uma só, o pyproject.toml: lido pelos metadados do pacote
# instalado ou, sem instalar, do próprio arquivo.
try:
    __version__ = version(NOME_DO_PRODUTO)
except PackageNotFoundError:
    __version__ = _versao_do_pyproject()

__author__ = "Eliel Sousa"
__email__ = "eliel@pathbit.co"

__all__ = ["__version__", "__author__", "__email__"]
