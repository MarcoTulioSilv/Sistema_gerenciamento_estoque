"""
MOD-07 · Modulo_07_patrimonio · autorizacao.py
Checagem de permissão compartilhada por PatrimonioService e InventarioService.
"""
from contextlib import contextmanager
from contextvars import ContextVar

from Modulo_01_autenticacao import PermissionGuard
from Modulo_05_admin import UsuarioService

from .excecoes import PermissaoNegadaError

# Usuários já lidos dentro de um bloco mesma_autorizacao() (None = fora de bloco).
# ContextVar: cada thread (interface, cargas em segundo plano, serviço web) tem
# o seu; um bloco aberto numa não vale nas outras.
_lidos: ContextVar[dict | None] = ContextVar("_usuarios_lidos", default=None)


@contextmanager
def mesma_autorizacao():
    """
    Dentro do bloco, o usuário lido na primeira checagem é reaproveitado
    pelas seguintes (ex.: a ficha do bem faz 5 chamadas ao serviço ao abrir).
    A permissão continua conferida em cada chamada; só a leitura do usuário
    no banco não se repete. Fora de um bloco, toda checagem lê o banco, então
    uma revogação feita pelo TI vale na próxima ação. Blocos aninhados usam o
    do bloco de fora.
    """
    if _lidos.get() is not None:
        yield
        return
    token = _lidos.set({})
    try:
        yield
    finally:
        _lidos.reset(token)


def resolver_usuario_autorizado(usuario_id: int, recurso: str | None = None):
    """
    Checagem em duas camadas, nesta ordem:
      1. Acesso ao SUBSISTEMA (RF-39/RN-21) — TI sempre passa; demais
         perfis exigem acesso_patrimonio=True, concedido só pelo TI.
      2. Se `recurso` for informado, a permissão de PERFIL para essa ação
         específica dentro do subsistema (PermissionGuard).

    Devolve o DadosUsuario resolvido, para o chamador reaproveitar (ex.:
    perfil) sem uma segunda consulta.

    Raises:
        PermissaoNegadaError
    """
    lidos = _lidos.get()
    usuario = lidos.get(usuario_id) if lidos is not None else None
    if usuario is None:
        usuario = UsuarioService.buscar(usuario_id)
        if usuario is not None and lidos is not None:
            lidos[usuario_id] = usuario
    if not usuario:
        raise PermissaoNegadaError(f"Usuário {usuario_id} não encontrado.")
    if not usuario.pode_acessar_patrimonio:
        raise PermissaoNegadaError(
            "Você não tem permissão para acessar o módulo de Patrimônio. "
            "Solicite ao TI."
        )
    if recurso and not PermissionGuard.pode_acessar(usuario.perfil.value, recurso):
        raise PermissaoNegadaError(
            f"Perfil '{usuario.perfil.value}' não tem permissão para '{recurso}'."
        )
    return usuario
