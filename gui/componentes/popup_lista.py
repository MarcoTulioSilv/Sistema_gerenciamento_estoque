"""
gui.componentes.popup_lista.py

PopupLista — janela modal com uma lista (TabelaCanvas), usada pelos cards do
Painel de situação (T-02): lotes vencidos e produtos abaixo do estoque mínimo.

TAMANHO E POSIÇÃO
    Abre centralizada sobre a janela do SCE e proporcional a ela: a largura e
    a altura ideais (na escala 1,0, multiplicadas pela escala atual da
    interface) são limitadas a _FRACAO_MAX da janela, e a altura ideal cresce
    com o número de linhas — lista curta abre pequena. Continua
    redimensionável; a lista ocupa o espaço que sobrar.

SEM CORTAR INFORMAÇÃO
    Rodapé (botões) e cabeçalho são empacotados antes da lista, então são os
    últimos a perder espaço; a lista rola na vertical e as colunas com peso
    quebram o texto (TabelaCanvas). A soma das larguras mínimas das colunas
    cabe na largura mínima da janela, sem rolagem lateral.

USO
    PopupLista(self, "Lotes vencidos", COR_VERM, colunas, linhas,
               texto="Os seguintes lotes...", rodape="Favor realizar...",
               vazio="Nenhum lote vencido.",
               acoes=[("Dar baixa", COR_VERM, COR_VERM_H, self._abrir_baixa)])
    Cada ação fecha o pop-up antes de executar o comando. Esc fecha.
"""
from __future__ import annotations

import logging
import tkinter as tk
from typing import Callable

import customtkinter as ctk

from gui.componentes.tabela_canvas import TabelaCanvas, Coluna
from gui.componentes.tema import (
    ALTURA_CONTROLE, COR_BRANCO, COR_CINZA_B, COR_CINZA_E, COR_TEXTO, COR_TEXTO_AUX,
    FONTE_AUX, FONTE_CORPO, FONTE_SECAO, fonte,
)

logger = logging.getLogger(__name__)

_FRACAO_MAX = 0.85        # fração máxima da janela do SCE ocupada pelo pop-up
_LARGURA_MIN = 600        # escala 1,0 — cabe a soma das mínimas das colunas (até ~550) + margens
_ALTURA_MIN = 300
_ALTURA_FIXA = 200        # título, texto, rodapé e botões (escala 1,0)
_ALTURA_LINHA = 34        # linha de uma quebra de texto (estimativa para o tamanho ideal)
_LINHAS_IDEAIS_MAX = 14   # acima disso a lista rola


class PopupLista(ctk.CTkToplevel):

    def __init__(self, master, titulo: str, cor_titulo: str, colunas: list[Coluna],
                 linhas: list[list], texto: str = "", rodape: str = "", vazio: str = "Nenhum item.",
                 acoes: list[tuple[str, str, str, Callable[[], None]]] | None = None,
                 largura_ideal: int = 760):
        super().__init__(master, fg_color=COR_BRANCO)
        self.title(titulo)
        self._app = master.winfo_toplevel()
        self.transient(self._app)

        # Rodapé primeiro (side="bottom"): é o último a perder espaço.
        barra = ctk.CTkFrame(self, fg_color="transparent")
        barra.pack(side="bottom", fill="x", padx=20, pady=(8, 16))
        ctk.CTkButton(barra, text="Fechar", width=100, height=ALTURA_CONTROLE,
                      fg_color="transparent", border_width=1, border_color=COR_CINZA_B,
                      text_color=COR_TEXTO, hover_color=COR_CINZA_E, font=fonte(FONTE_CORPO),
                      command=self.destroy).pack(side="right")
        if linhas:
            for rotulo, cor, hover, comando in reversed(acoes or []):
                ctk.CTkButton(barra, text=rotulo, width=120, height=ALTURA_CONTROLE,
                              fg_color=cor, hover_color=hover, text_color=COR_BRANCO,
                              font=fonte(FONTE_CORPO, negrito=True),
                              command=lambda c=comando: self._executar(c)).pack(side="right", padx=(0, 10))
            if rodape:
                ctk.CTkLabel(barra, text=rodape, text_color=COR_TEXTO_AUX, font=fonte(FONTE_AUX),
                             anchor="w", justify="left").pack(side="left", fill="x", expand=True)

        ctk.CTkLabel(self, text=f"{titulo} ({len(linhas)})", text_color=cor_titulo,
                     font=fonte(FONTE_SECAO, negrito=True), anchor="w"
                     ).pack(fill="x", padx=20, pady=(18, 4))
        if texto:
            self._lbl_texto = ctk.CTkLabel(self, text=texto, text_color=COR_TEXTO,
                                           font=fonte(FONTE_CORPO), anchor="w", justify="left")
            self._lbl_texto.pack(fill="x", padx=20, pady=(0, 8))
            # O texto quebra na largura da janela em vez de empurrá-la.
            self.bind("<Configure>", self._ajustar_quebra, add="+")

        self.tabela = TabelaCanvas(self, colunas, copiavel=True)
        self.tabela.pack(fill="both", expand=True, padx=20)
        if linhas:
            self.tabela.adicionar_linhas(linhas)
        else:
            self.tabela.mostrar_mensagem(vazio)

        self._posicionar(largura_ideal, len(linhas))
        self.bind("<Escape>", lambda e: self.destroy())
        self.after(100, self._tornar_modal)

    # ── Tamanho e posição ──────────────────────────────────────────────────

    def _posicionar(self, largura_ideal: int, n_linhas: int):
        """
        Centraliza sobre a janela do SCE com tamanho proporcional a ela. Contas
        em pixels físicos (winfo_*); a geometria do CTkToplevel multiplica
        largura e altura pela escala de DPI, mas não a posição.
        """
        self._app.update_idletasks()
        esc_widget = ctk.ScalingTracker.get_widget_scaling(self)     # DPI × escala do SCE
        esc_janela = ctk.ScalingTracker.get_window_scaling(self)     # DPI
        app_w, app_h = self._app.winfo_width(), self._app.winfo_height()
        app_x, app_y = self._app.winfo_rootx(), self._app.winfo_rooty()

        linhas_ideais = min(max(n_linhas, 3), _LINHAS_IDEAIS_MAX)
        altura_ideal = _ALTURA_FIXA + 40 + linhas_ideais * _ALTURA_LINHA

        max_w, max_h = app_w * _FRACAO_MAX, app_h * _FRACAO_MAX
        min_w = min(_LARGURA_MIN * esc_widget, max_w)
        min_h = min(_ALTURA_MIN * esc_widget, max_h)
        w = max(min_w, min(largura_ideal * esc_widget, max_w))
        h = max(min_h, min(altura_ideal * esc_widget, max_h))
        x = app_x + (app_w - w) / 2
        y = app_y + (app_h - h) / 2

        self.minsize(int(min_w / esc_janela), int(min_h / esc_janela))
        self.geometry(f"{int(w / esc_janela)}x{int(h / esc_janela)}+{int(x)}+{int(y)}")

    def _ajustar_quebra(self, event):
        if event.widget is self:
            largura = max(100, event.width - 40)
            esc = ctk.ScalingTracker.get_widget_scaling(self)
            self._lbl_texto.configure(wraplength=int(largura / esc))

    # ── Comportamento modal ────────────────────────────────────────────────

    def _tornar_modal(self):
        # Na CTkToplevel recém-criada o grab_set imediato falha ("window not
        # viewable") no Windows: espera a janela aparecer.
        try:
            self.lift()
            self.focus_force()
            self.grab_set()
        except tk.TclError as exc:
            logger.debug("Pop-up sem grab: %s", exc)

    def _executar(self, comando: Callable[[], None]):
        self.destroy()
        comando()
