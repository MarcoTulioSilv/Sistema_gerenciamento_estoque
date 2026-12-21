"""
gui.componentes.preferencias.py

Preferências de interface guardadas NA ESTAÇÃO, por usuário, num JSON na
pasta local do SCE (a mesma do log: %LOCALAPPDATA%\\SCE_Urofrologia). Não é
dado de negócio: perder o arquivo só volta ao padrão.

Uso:
    ocultar = preferencias.ler(usuario.id, "dashboard.ocultar_valores", False)
    preferencias.gravar(usuario.id, "dashboard.ocultar_valores", True)
"""
from __future__ import annotations

import json
import logging
import os
import tempfile

logger = logging.getLogger(__name__)


def _arquivo() -> str:
    base = os.getenv("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
    return os.path.join(base, "SCE_Urofrologia", "preferencias.json")


def _carregar() -> dict:
    try:
        with open(_arquivo(), encoding="utf-8") as f:
            dados = json.load(f)
        return dados if isinstance(dados, dict) else {}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        logger.warning("Preferências ilegíveis; usando o padrão: %s", type(exc).__name__)
        return {}


def ler(usuario_id: int, chave: str, padrao=None):
    return _carregar().get(str(usuario_id), {}).get(chave, padrao)


def gravar(usuario_id: int, chave: str, valor) -> None:
    dados = _carregar()
    dados.setdefault(str(usuario_id), {})[chave] = valor
    caminho = _arquivo()
    try:
        os.makedirs(os.path.dirname(caminho), exist_ok=True)
        # Grava num temporário e troca: o arquivo nunca fica pela metade.
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(caminho), suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(dados, f, ensure_ascii=False, indent=1)
        os.replace(tmp, caminho)
    except OSError as exc:
        logger.warning("Não foi possível gravar a preferência '%s': %s", chave, exc)
