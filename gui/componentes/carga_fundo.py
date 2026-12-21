"""
gui.componentes.carga_fundo.py

CargaFundo — leitura do banco fora da thread da interface.

POR QUE ISSO EXISTE
    O Tk só redesenha e só responde a clique na thread principal. Consulta ao
    MySQL feita ali congela a janela inteira enquanto a rede responde — com o
    servidor longe ou a rede lenta, abrir uma lista ou o refresh automático
    do painel travavam o SCE por segundos.

COMO FUNCIONA
    `buscar` roda numa thread do pool (só banco/serviço: NUNCA tocar em
    widget ali — o Tk não é thread-safe). A thread principal confere o
    resultado a cada _INTERVALO_MS com `after` (na raiz do Tk) e chama
    `ao_concluir(dados)` ou `ao_falhar(exc)` já na thread do Tk.

    Cada tarefa tem uma chave. Iniciar outra com a mesma chave descarta o
    resultado da anterior (ex.: o usuário clicou "Atualizar" duas vezes ou
    trocou o período) — só a última chega à tela. Se o widget dono foi
    destruído (o usuário saiu da tela), o resultado é descartado.

USO
    self._carga = CargaFundo(self)
    self._carga.executar("lista", EstoqueService.listar_view_produtos,
                         self._ao_carregar, self._ao_falhar)
    self._carga.ocupada("lista")      # há tarefa pendente com essa chave?
    self._carga.cancelar()            # descarta todas (ex.: troca de estágio)

TESTES E AUDITORIA
    `tarefas_pendentes()` conta as tarefas ainda sem resposta no processo —
    scripts/auditar_interface.py e os testes esperam chegar a zero antes de
    medir a tela.
"""
from __future__ import annotations

import gc
import logging
import threading
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any, Callable

logger = logging.getLogger(__name__)

_INTERVALO_MS = 30
# Poucas threads: as consultas da GUI são leves e o pool do SQLAlchemy tem
# 5 conexões fixas (+10 extras) para o processo todo, scheduler incluído.
_executor = ThreadPoolExecutor(max_workers=3, thread_name_prefix="sce-carga")

_pendentes = 0
_trava = threading.Lock()
_gc_desligado_aqui = False


def tarefas_pendentes() -> int:
    """Tarefas iniciadas e ainda não entregues (nem descartadas) no processo."""
    with _trava:
        return _pendentes


def _contar(delta: int) -> None:
    """
    Conta as tarefas pendentes e, enquanto houver alguma, deixa a coleta
    automática de lixo (ciclos) desligada. Motivo: o coletor roda na thread
    que estiver alocando memória — se for uma thread de carga, ele finaliza
    ali objetos do Tk de telas já fechadas (tkinter.font.Font, imagens...), e
    cada __del__ vira uma chamada ao Tcl fora da thread da interface (fora do
    mainloop, ela espera 1 s e falha; com centenas de fontes, a carga parava).
    Religada quando a última tarefa termina — sempre na thread do Tk, que é
    onde _contar é chamada. A contagem por referência continua liberando o
    resto na hora; só os ciclos esperam esse momento.
    """
    global _pendentes, _gc_desligado_aqui
    with _trava:
        antes = _pendentes
        _pendentes += delta
        if antes == 0 and _pendentes > 0 and gc.isenabled():
            gc.disable()
            _gc_desligado_aqui = True
        elif _pendentes == 0 and _gc_desligado_aqui:
            gc.enable()
            _gc_desligado_aqui = False


class _Tarefa:
    def __init__(self, futuro: Future):
        self.futuro = futuro
        self.descartada = False
        self.encerrada = False


class CargaFundo:

    def __init__(self, dono):
        self._dono = dono
        # As conferências são agendadas na raiz do Tk, não no dono: ao
        # destruir um widget o Tkinter apaga os callbacks agendados nele, e a
        # tarefa ficaria pendente para sempre (nunca descartada).
        self._raiz = dono._root()
        self._tarefas: dict[str, _Tarefa] = {}

    def executar(self, chave: str, buscar: Callable[[], Any],
                 ao_concluir: Callable[[Any], None],
                 ao_falhar: Callable[[Exception], None] | None = None) -> None:
        anterior = self._tarefas.get(chave)
        if anterior is not None:
            self._descartar(anterior)
        tarefa = _Tarefa(_executor.submit(buscar))
        self._tarefas[chave] = tarefa
        _contar(+1)
        self._agendar(chave, tarefa, ao_concluir, ao_falhar)

    def ocupada(self, chave: str) -> bool:
        tarefa = self._tarefas.get(chave)
        return tarefa is not None and not tarefa.encerrada

    def cancelar(self, chave: str | None = None) -> None:
        """Descarta o resultado da tarefa `chave` (ou de todas) — a consulta
        em andamento termina na thread, mas nada chega à tela."""
        chaves = [chave] if chave is not None else list(self._tarefas)
        for c in chaves:
            tarefa = self._tarefas.pop(c, None)
            if tarefa is not None:
                self._descartar(tarefa)

    # ── Interno ────────────────────────────────────────────────────────────

    def _descartar(self, tarefa: _Tarefa) -> None:
        if not tarefa.encerrada:
            tarefa.descartada = True
            tarefa.encerrada = True
            _contar(-1)

    def _agendar(self, chave, tarefa, ao_concluir, ao_falhar):
        try:
            self._raiz.after(_INTERVALO_MS, lambda: self._conferir(chave, tarefa, ao_concluir, ao_falhar))
        except Exception:
            # Aplicação encerrada: ninguém vai receber o resultado.
            self._descartar(tarefa)

    def _conferir(self, chave, tarefa, ao_concluir, ao_falhar):
        if tarefa.descartada:
            return
        try:
            vivo = bool(self._dono.winfo_exists())
        except Exception:
            vivo = False
        if not vivo:
            self._descartar(tarefa)
            return
        if not tarefa.futuro.done():
            self._agendar(chave, tarefa, ao_concluir, ao_falhar)
            return

        tarefa.encerrada = True
        _contar(-1)
        if self._tarefas.get(chave) is tarefa:
            del self._tarefas[chave]
        erro = tarefa.futuro.exception()
        if erro is None:
            ao_concluir(tarefa.futuro.result())
        elif ao_falhar is not None:
            ao_falhar(erro)
        else:
            logger.error("Falha na carga em segundo plano '%s': %s", chave, erro,
                         exc_info=(type(erro), erro, erro.__traceback__))
