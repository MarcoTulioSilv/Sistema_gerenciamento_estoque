"""
gui.componentes.selecao_linhas.py

SelecaoLinhas — a mesma seleção de linhas da TabelaCanvas para listas que
precisam de widgets por linha (ex.: campo editável na T-13). Clique
seleciona uma linha (de novo, desmarca), Ctrl+clique acrescenta/retira,
Shift+clique seleciona o intervalo, Ctrl+C copia as linhas selecionadas
separadas por tabulação. Clique em campo ou botão da linha não seleciona.

USO
    self._selecao = SelecaoLinhas(container, cabecalho=["Produto", "Saldo"])
    self._selecao.limpar()                       # antes de redesenhar a lista
    linha = ctk.CTkFrame(container, fg_color=bg) # um quadro por linha
    ... rótulos e campos dentro de `linha` ...
    self._selecao.registrar(linha, bg, ["Dipirona", "12"])

Prefira TabelaCanvas para listas só de leitura: cada widget é uma janela do
Windows e listas longas de widgets ficam lentas.
"""
from __future__ import annotations

import customtkinter as ctk

from gui.componentes.tema import COR_AZUL_L, COR_AZUL_M


class SelecaoLinhas:
    def __init__(self, container, cabecalho: list[str], cor_selecao: str = COR_AZUL_L,
                 cor_marca: str = COR_AZUL_M):
        self._container = container
        self._cabecalho = cabecalho
        self._cor_selecao, self._cor_marca = cor_selecao, cor_marca
        self._linhas: list[tuple] = []          # (quadro, fundo, textos, marca)
        self._selecao: set[int] = set()
        self._ancora: int | None = None
        container.bind("<Control-c>", self._copiar, add="+")
        container.bind("<Control-C>", self._copiar, add="+")

    @property
    def selecionadas(self) -> list[int]:
        return sorted(self._selecao)

    def limpar(self):
        self._linhas.clear()
        self._selecao.clear()
        self._ancora = None

    def registrar(self, quadro: ctk.CTkFrame, fundo: str, textos: list[str]) -> int:
        """Torna `quadro` (a linha) selecionável; `textos` vão para o Ctrl+C."""
        indice = len(self._linhas)
        marca = ctk.CTkFrame(quadro, width=4, fg_color=self._cor_marca, corner_radius=0)
        self._linhas.append((quadro, fundo, textos, marca))
        alvos = [quadro] + [w for w in quadro.winfo_children() if isinstance(w, ctk.CTkLabel)]
        for w in alvos:
            w.bind("<Button-1>", lambda e, i=indice: self._clique(e, i), add="+")
        return indice

    # ── interação ──────────────────────────────────────────────────────────

    def _clique(self, e, i: int):
        # Foco depois do clique: o SCEApp tira o foco de tudo que não é campo
        # de texto num bind_all, e o Ctrl+C precisa chegar ao container.
        self._container.after_idle(self._container.focus_set)
        ctrl, shift = bool(e.state & 0x0004), bool(e.state & 0x0001)
        if shift and self._ancora is not None:
            a, b = sorted((self._ancora, i))
            nova = set(range(a, b + 1)) | (self._selecao if ctrl else set())
        elif ctrl:
            nova = self._selecao ^ {i}
            self._ancora = i
        else:
            nova = set() if self._selecao == {i} else {i}
            self._ancora = i
        mudaram = self._selecao ^ nova
        self._selecao = nova
        for j in mudaram:
            self._pintar(j)

    def _pintar(self, i: int):
        quadro, fundo, _, marca = self._linhas[i]
        try:
            selecionada = i in self._selecao
            # CTkFrame repassa a nova cor como bg_color aos rótulos transparentes.
            quadro.configure(fg_color=self._cor_selecao if selecionada else fundo)
            if selecionada:
                marca.place(x=0, y=0, relheight=1)
                marca.lift()
            else:
                marca.place_forget()
        except Exception:
            pass    # linha já destruída

    def _copiar(self, _e=None):
        if not self._selecao:
            return None
        linhas = ["\t".join(self._cabecalho)]
        for i in sorted(self._selecao):
            linhas.append("\t".join(str(t).replace("\t", " ").replace("\n", " ") for t in self._linhas[i][2]))
        self._container.clipboard_clear()
        self._container.clipboard_append("\n".join(linhas))
        return "break"
