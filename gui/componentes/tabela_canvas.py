"""
gui.componentes.tabela_canvas.py

TabelaCanvas — lista longa desenhada num único tk.Canvas (texto, selos,
botões e caixas de seleção como itens do canvas, não como widgets).

POR QUE ISSO EXISTE
    No Windows cada widget (CTk ou Tk) é uma janela do sistema. Uma página de
    30 linhas × 9 células criava ~270 janelas: ~2 s com CTkLabel e ~0,3 s
    mesmo com tk.Label puro, e o A+/A- redesenhava os widgets CTk um a um
    (5 a 9 s de tela congelada, com linhas sobrepostas durante o desenho).
    Itens de canvas não são janelas: uma página sai em dezenas de ms e a
    troca de escala só redesenha o que já está em memória.

    Indicada para listas com rolagem infinita ou muitas linhas (T-23, T-28,
    T-30). Tabelas curtas com campos editáveis continuam em TabelaScroll.

USO
    tabela = TabelaCanvas(self, [
        Coluna("Tombo", 96), Coluna("Descrição", 136, peso=3),
        Coluna("Situação", 108, alinhar="center"), Coluna("", 80)])
    tabela.pack(fill="both", expand=True)
    tabela.adicionar_linhas([
        [Texto("PAT-0001", negrito=True, mono=True), Texto("Monitor"),
         Selo("Ativo", COR_VERDE_BG, COR_VERDE_T), Botoes([Botao("Abrir", abrir)])],
    ])
    tabela.limpar()                 # remove as linhas, mantém cabeçalho
    tabela.fracao_final_visivel()   # 0..1 — para o scroll infinito

    Seleção de linhas (para facilitar a leitura): clique seleciona uma linha
    (de novo, desmarca), Ctrl+clique acrescenta/retira, Shift+clique seleciona
    o intervalo. Ctrl+C copia as linhas selecionadas (com o cabeçalho),
    separadas por tabulação — cola direto no Excel. Clique em botão ou caixa
    de seleção da linha não mexe na seleção. É só visual: não muda dado.

    Colunas: (título, largura mínima, peso) em unidades da escala 1,0. As
    colunas com peso dividem a sobra da largura e quebram o texto; a rolagem
    lateral só aparece se nem as mínimas couberem. O cabeçalho fica fixo.
"""
from __future__ import annotations

import math
import tkinter as tk
import tkinter.font as tkfont
from dataclasses import dataclass, field
from typing import Callable

import customtkinter as ctk
from customtkinter import ThemeManager

import bisect

from gui.componentes.tema import (
    COR_AZUL_L, COR_AZUL_M, COR_BRANCO, COR_CINZA_B, COR_CINZA_E, COR_PETROLEO, COR_PETROLEO_L,
    COR_PETROLEO_T, COR_TEXTO, COR_TEXTO_AUX, COR_TEXTO_DESAB, FONTE_CORPO, FONTE_ROTULO,
    FONTE_MONO,
)

# Medidas na escala 1,0
_PAD_X = 8          # recuo do texto dentro da célula
_PAD_Y = 7          # respiro vertical da linha
_ALVO_MIN = 28      # altura mínima de botão/caixa de seleção (WCAG 2.5.8 pede 24)
_ESPACO_SCROLLBAR = 4
_RAIO = 6           # cantos de botão e selo, igual ao corner_radius dos CTkButton
_RAIO_CAIXA = 4     # cantos da caixa de seleção
_PASSOS = 6         # pontos por quarto de círculo nos cantos


def _retangulo_arredondado(canvas: tk.Canvas, x1, y1, x2, y2, raio, **kw) -> int:
    """
    Retângulo de cantos arredondados como polígono (o Canvas do Tk não tem
    raio nativo). Cada canto é um quarto de círculo amostrado em _PASSOS
    pontos; polígono com smooth=True fecharia a curva num raio bem menor
    que o pedido.
    """
    raio = max(0.0, min(raio, (x2 - x1) / 2, (y2 - y1) / 2))
    pontos = []
    # (centro do arco, ângulo inicial) — sentido horário a partir do canto superior direito
    for cx, cy, inicio in ((x2 - raio, y1 + raio, -90), (x2 - raio, y2 - raio, 0),
                           (x1 + raio, y2 - raio, 90), (x1 + raio, y1 + raio, 180)):
        for i in range(_PASSOS + 1):
            ang = math.radians(inicio + 90 * i / _PASSOS)
            pontos += [cx + raio * math.cos(ang), cy + raio * math.sin(ang)]
    return canvas.create_polygon(pontos, **kw)


# ── Especificação de colunas e células ─────────────────────────────────────

@dataclass
class Coluna:
    titulo: str
    minimo: int
    peso: int = 0
    alinhar: str = "w"          # "w" ou "center"


@dataclass
class Texto:
    texto: str
    cor: str = COR_TEXTO
    negrito: bool = False
    mono: bool = False
    tamanho: int = FONTE_CORPO
    ao_clicar: Callable[[], None] | None = None   # texto vira link (não mexe na seleção da linha)


@dataclass
class Selo:
    texto: str
    fundo: str
    cor: str


@dataclass
class Botao:
    texto: str
    comando: Callable[[], None]
    cor: str = COR_PETROLEO_T
    fundo: str = COR_BRANCO
    hover: str = COR_PETROLEO_L
    borda: str = COR_CINZA_B
    ativo: bool = True          # False: desenhado esmaecido, sem clique
    largura: int = 0            # largura mínima (escala 1,0); 0 = a do texto


@dataclass
class Botoes:
    botoes: list[Botao] = field(default_factory=list)


@dataclass
class Marcador:
    """Caixa de seleção. ao_alternar(novo_estado) é chamado a cada clique."""
    marcado: bool
    ao_alternar: Callable[[bool], None]


class TabelaCanvas(ctk.CTkFrame):
    """Lista desenhada num canvas — ver docstring do módulo."""

    def __init__(self, master, colunas: list[Coluna], fundo: str = COR_BRANCO,
                 zebra: str = COR_CINZA_E, marcador_cabecalho: Callable[[bool], None] | None = None,
                 copiavel: bool = False, cor_selecao: str = COR_AZUL_L,
                 cor_marca_selecao: str = COR_AZUL_M, altura: int | None = None, **kwargs):
        kwargs.setdefault("border_width", 1)
        kwargs.setdefault("border_color", COR_CINZA_B)
        kwargs.setdefault("corner_radius", 0)
        super().__init__(master, fg_color=fundo, **kwargs)
        self._colunas = colunas
        self._fundo, self._zebra = fundo, zebra
        self._marcador_cab = marcador_cabecalho
        self._marcado_cab = False

        self._linhas: list[list] = []
        self._fundos_linha: list[str | None] = []   # cor própria da linha (None = zebra)
        self._alturas: list[int] = []
        self._larguras: list[int] = [0] * len(colunas)
        self._mensagem: str | None = None
        self._fontes: dict[tuple, tkfont.Font] = {}
        self._familia = ThemeManager.theme["CTkFont"]["family"]
        self._timer = None
        self._ultimo_layout = None
        self._seq = 0
        self._rolagem_pendente: float | None = None
        self._meta: dict[int, dict] = {}   # item de texto -> dados para auditoria
        # Seleção de linhas (só visual) — ver docstring do módulo.
        self._cor_selecao, self._cor_marca = cor_selecao, cor_marca_selecao
        self._selecao: set[int] = set()
        self._ancora: int | None = None
        self._fundos: list[int] = []        # retângulo de fundo de cada linha
        self._inicios: list[int] = []       # y do topo de cada linha (para achar a linha clicada)
        self._embutido: tuple | None = None  # (widget, linha, coluna) — ver embutir_na_celula

        borda = kwargs["border_width"]
        self._cab = tk.Canvas(self, height=1, bg=fundo, highlightthickness=0, bd=0)
        # `altura` (escala 1,0) fixa a área das linhas — para a lista dentro de
        # um cartão numa tela com rolagem; sem ela, ocupa o espaço que receber.
        self._altura_fixa = altura
        self._corpo = tk.Canvas(self, bg=fundo, highlightthickness=0, bd=0,
                                height=self._esc(altura) if altura else 1)
        self._vsb = ctk.CTkScrollbar(self, orientation="vertical", command=self._corpo.yview)
        self._hsb = ctk.CTkScrollbar(self, orientation="horizontal", command=self._rolar_x)
        self._corpo.configure(yscrollcommand=self._vsb.set, xscrollcommand=self._hsb.set)

        self._cab.grid(row=0, column=0, sticky="ew", padx=(borda, 0), pady=(borda, 0))
        self._corpo.grid(row=1, column=0, sticky="nsew", padx=(borda, 0))
        self._vsb.grid(row=1, column=1, sticky="ns", padx=(0, borda))
        self._hsb.grid(row=2, column=0, sticky="ew", padx=(borda, 0), pady=(0, borda))
        self._hsb.grid_remove()
        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self._corpo.bind("<Configure>", lambda e: self._agendar_layout())
        if copiavel:
            # Substitui a seleção de texto que as células CTkEntry somente-
            # leitura davam (ex.: copiar EAN): duplo clique copia a célula.
            self._corpo.bind("<Double-Button-1>", self._copiar_celula)
        self._corpo.bind("<Button-1>", self._clique_linha, add="+")
        self._corpo.bind("<Control-c>", self._copiar_selecao)
        self._corpo.bind("<Control-C>", self._copiar_selecao)
        self._corpo.bind("<Enter>", self._ativar_roda)
        self._corpo.bind("<Leave>", self._desativar_roda)

    # ── API ────────────────────────────────────────────────────────────────

    def adicionar_linhas(self, linhas: list[list], fundos: list[str | None] | None = None):
        """
        Anexa linhas (listas de células, uma por coluna) e desenha só elas.
        `fundos`: cor de fundo própria de cada linha (ex.: destacar saída para
        manutenção) — None mantém a zebra. A seleção pinta por cima.
        """
        self._mensagem = None
        self._corpo.delete("mensagem")
        fundos = list(fundos) if fundos else [None] * len(linhas)
        if not self._larguras_validas():
            self._linhas.extend(linhas)
            self._fundos_linha.extend(fundos)
            self._agendar_layout()
            return
        for celulas, fundo in zip(linhas, fundos):
            self._linhas.append(celulas)
            self._fundos_linha.append(fundo)
            self._desenhar_linha(len(self._linhas) - 1)
        self._atualizar_regiao()

    def limpar(self):
        self.retirar_embutido()
        self._linhas.clear()
        self._fundos_linha.clear()
        self._alturas.clear()
        self._meta.clear()
        self._fundos.clear()
        self._inicios.clear()
        self._selecao.clear()
        self._ancora = None
        self._mensagem = None
        self._corpo.delete("all")
        self._corpo.yview_moveto(0)
        self._atualizar_regiao()

    def mostrar_mensagem(self, texto: str):
        """Estado vazio: texto centralizado no lugar das linhas."""
        self.limpar()
        self._mensagem = texto
        self._desenhar_mensagem()

    def fracao_final_visivel(self) -> float:
        return self._corpo.yview()[1]

    def posicao_rolagem(self) -> float:
        """Topo visível como fração (0..1) do conteúdo — para restaurar ao voltar."""
        return self._corpo.yview()[0]

    def rolar_para(self, fracao: float):
        """Rola para a fração dada; se o layout ainda não ocorreu, aplica ao terminar."""
        self._rolagem_pendente = fracao
        self.after_idle(self._aplicar_rolagem_pendente)

    def _aplicar_rolagem_pendente(self):
        if self._rolagem_pendente is None or not self._larguras_validas() or self._timer is not None:
            return   # o _layout aplica quando terminar
        # Lê antes do update_idletasks: ele pode rodar outra chamada agendada,
        # que zera o pendente (yview_moveto(None) é erro do Tcl).
        fracao, self._rolagem_pendente = self._rolagem_pendente, None
        self._corpo.update_idletasks()
        self._corpo.yview_moveto(fracao)

    def definir_marcador_cabecalho(self, marcado: bool):
        self._marcado_cab = marcado
        self._desenhar_cabecalho()

    def atualizar_linhas(self, linhas: list[list]):
        """Troca o conteúdo das linhas (mesma quantidade) e redesenha, mantendo a seleção."""
        self._linhas = list(linhas)
        self.redesenhar()

    def redesenhar(self):
        """Redesenha tudo a partir dos dados (ex.: depois de mudar o estado de marcadores)."""
        self._ultimo_layout = None
        self._layout()

    # ── Campo embutido numa célula (ex.: T-13 edita o estoque mínimo) ─────

    @property
    def superficie(self) -> tk.Canvas:
        """Canvas das linhas: pai do widget a embutir com embutir_na_celula()."""
        return self._corpo

    def embutir_na_celula(self, widget, linha: int, coluna: int):
        """
        Mostra `widget` (filho de `superficie`) sobre a célula, como janela do
        próprio canvas: rola junto com as linhas. Só um por vez. O redesenho
        (A+/A-, redimensionar) o recoloca na mesma célula; limpar() o retira.
        """
        self.retirar_embutido()
        self._embutido = (widget, linha, coluna)
        self._posicionar_embutido()

    def _posicionar_embutido(self):
        self._corpo.delete("embutido")
        if not self._embutido:
            return
        widget, linha, coluna = self._embutido
        if not widget.winfo_exists():
            self._embutido = None
            return
        if not (0 <= linha < len(self._alturas)) or not (0 <= coluna < len(self._larguras)):
            return   # linha ainda não desenhada: o _layout recoloca
        margem = self._esc(4)
        x0, larg = self._x_coluna(coluna), self._larguras[coluna]
        y0, alt = self._inicios[linha], self._alturas[linha]
        self._corpo.create_window(x0 + margem, y0 + margem, window=widget, anchor="nw",
                                  width=max(20, larg - 2 * margem),
                                  height=max(20, alt - 2 * margem), tags=("embutido",))

    def retirar_embutido(self):
        self._embutido = None
        self._corpo.delete("embutido")

    @property
    def total_linhas(self) -> int:
        return len(self._linhas)

    @property
    def linhas_selecionadas(self) -> list[int]:
        return sorted(self._selecao)

    # ── Escala e fontes ────────────────────────────────────────────────────

    def _set_scaling(self, new_widget_scaling, new_window_scaling):
        # ScalingTracker do CTk (A+/A- e escala automática): troca só o
        # tamanho das poucas fontes compartilhadas e redesenha os itens.
        super()._set_scaling(new_widget_scaling, new_window_scaling)
        for (tamanho, _, _), f in self._fontes.items():
            f.configure(size=-round(tamanho * new_widget_scaling))
        if self._altura_fixa:
            self._corpo.configure(height=round(self._altura_fixa * new_widget_scaling))
        self._ultimo_layout = None
        self._agendar_layout()

    def _esc(self, valor: float) -> int:
        return round(valor * self._get_widget_scaling())

    def _fonte(self, tamanho: int, negrito: bool = False, mono: bool = False) -> tkfont.Font:
        chave = (tamanho, negrito, mono)
        if chave not in self._fontes:
            self._fontes[chave] = tkfont.Font(
                root=self, family=FONTE_MONO if mono else self._familia,
                size=-round(tamanho * self._get_widget_scaling()),
                weight="bold" if negrito else "normal")
        return self._fontes[chave]

    # ── Layout ─────────────────────────────────────────────────────────────

    def _agendar_layout(self):
        if self._timer is not None:
            self.after_cancel(self._timer)
        self._timer = self.after(40, self._layout)

    def _larguras_validas(self) -> bool:
        return sum(self._larguras) > 0

    def _calcular_larguras(self) -> bool:
        escala = self._get_widget_scaling()
        disponivel = self._corpo.winfo_width() - _ESPACO_SCROLLBAR
        if disponivel <= 1:
            return False
        chave = (disponivel, escala)
        if chave == self._ultimo_layout and self._larguras_validas():
            return False
        self._ultimo_layout = chave
        # A coluna nunca fica mais estreita que a maior palavra do título (em
        # negrito, maiúsculas): o texto do canvas quebraria no meio dela.
        fonte_cab = self._fonte(FONTE_ROTULO, negrito=True)
        pad = 2 * self._esc(_PAD_X) + 2
        minimos = [max(c.minimo * escala,
                       max((fonte_cab.measure(p) for p in c.titulo.upper().split()), default=0) + pad)
                   for c in self._colunas]
        sobra = max(0.0, disponivel - sum(minimos))
        soma_pesos = sum(c.peso for c in self._colunas) or 1
        self._larguras = [int(m + (sobra * c.peso / soma_pesos if c.peso else 0))
                          for m, c in zip(minimos, self._colunas)]
        return True

    def _layout(self):
        self._timer = None
        if not self._calcular_larguras():
            return
        self._desenhar_cabecalho()
        self._corpo.delete("all")
        self._meta.clear()
        self._alturas.clear()
        self._fundos.clear()
        self._inicios.clear()
        for i in range(len(self._linhas)):
            self._desenhar_linha(i)
        if self._mensagem:
            self._desenhar_mensagem()
        self._posicionar_embutido()
        self._atualizar_regiao()
        self._aplicar_rolagem_pendente()

    def _atualizar_regiao(self):
        largura = sum(self._larguras)
        altura = sum(self._alturas)
        self._corpo.configure(scrollregion=(0, 0, largura, max(altura, 1)))
        visivel = self._corpo.winfo_width()
        if largura > visivel + 1:
            self._hsb.grid()
        else:
            self._hsb.grid_remove()
            self._corpo.xview_moveto(0)
            self._cab.xview_moveto(0)

    def _rolar_x(self, *args):
        self._corpo.xview(*args)
        self._cab.xview(*args)

    def _x_coluna(self, col: int) -> int:
        return sum(self._larguras[:col])

    # ── Desenho ────────────────────────────────────────────────────────────

    def _desenhar_cabecalho(self):
        cab = self._cab
        cab.delete("all")
        if not self._larguras_validas():
            return
        pad_x, pad_y = self._esc(_PAD_X), self._esc(_PAD_Y + 2)
        fonte = self._fonte(FONTE_ROTULO, negrito=True)
        altura = 0
        for col, coluna in enumerate(self._colunas):
            x0, larg = self._x_coluna(col), self._larguras[col]
            if col == 0 and self._marcador_cab:
                item = self._desenhar_glifo(cab, x0, larg, pad_y, self._marcado_cab, self._alternar_cabecalho)
            elif coluna.titulo:
                centro = coluna.alinhar == "center"
                item = cab.create_text(x0 + (larg / 2 if centro else pad_x), pad_y,
                                       text=coluna.titulo.upper(), font=fonte, fill=COR_TEXTO_AUX,
                                       anchor="n" if centro else "nw", justify="center" if centro else "left",
                                       width=max(20, larg - 2 * pad_x))
            else:
                continue
            caixa = cab.bbox(item)
            altura = max(altura, caixa[3] - caixa[1])
        total = altura + 2 * pad_y
        cab.create_line(0, total - 1, sum(self._larguras), total - 1, fill=COR_CINZA_B)
        cab.configure(height=total, scrollregion=(0, 0, sum(self._larguras), total))

    def _alternar_cabecalho(self, marcado: bool):
        self._marcado_cab = marcado
        if self._marcador_cab:
            self._marcador_cab(marcado)

    def _desenhar_mensagem(self):
        largura = max(sum(self._larguras), self._corpo.winfo_width())
        self._corpo.create_text(largura / 2, self._esc(32), text=self._mensagem, tags=("mensagem",),
                                font=self._fonte(FONTE_CORPO + 2, negrito=True), fill=COR_TEXTO_AUX,
                                anchor="n", width=max(100, largura - 40), justify="center")

    def _desenhar_linha(self, indice: int):
        c = self._corpo
        y = sum(self._alturas)
        pad_x, pad_y = self._esc(_PAD_X), self._esc(_PAD_Y)
        tag_linha = f"l{indice}"
        bg = self._fundo_da_linha(indice)
        celulas_tags = []
        altura_conteudo = 0

        for col, celula in enumerate(self._linhas[indice]):
            if celula is None or col >= len(self._colunas):
                continue
            coluna = self._colunas[col]
            x0, larg = self._x_coluna(col), self._larguras[col]
            tag = f"{tag_linha}c{col}"
            topo = y + pad_y
            centro = coluna.alinhar == "center" or isinstance(celula, (Selo, Botoes, Marcador))

            if isinstance(celula, Texto):
                fonte = self._fonte(celula.tamanho, celula.negrito, celula.mono)
                tags_item = (tag, tag_linha)
                if celula.ao_clicar:
                    self._seq += 1
                    tags_item += (f"b{self._seq}",)      # prefixo "b": o clique não seleciona a linha
                item = c.create_text(x0 + (larg / 2 if centro else pad_x), topo, text=celula.texto,
                                     font=fonte, fill=celula.cor, anchor="n" if centro else "nw",
                                     justify="center" if centro else "left",
                                     width=max(20, larg - 2 * pad_x) if coluna.peso else 0,
                                     tags=tags_item)
                if celula.ao_clicar:
                    tag_b = tags_item[-1]
                    c.tag_bind(tag_b, "<Button-1>", lambda e, cel=celula: cel.ao_clicar())
                    c.tag_bind(tag_b, "<Enter>", lambda e: c.configure(cursor="hand2"))
                    c.tag_bind(tag_b, "<Leave>", lambda e: c.configure(cursor=""))
                self._meta[item] = {"tipo": "texto", "texto": celula.texto, "fonte": fonte,
                                    "cor": celula.cor, "fundo": bg, "coluna": col}
            elif isinstance(celula, Selo):
                self._desenhar_selo(x0 + larg / 2, topo, celula, (tag, tag_linha), bg)
            elif isinstance(celula, Botoes):
                self._desenhar_botoes(x0, larg, topo, celula, (tag, tag_linha), bg)
            elif isinstance(celula, Marcador):
                self._desenhar_glifo(c, x0, larg, topo, celula.marcado,
                                     lambda v, cel=celula: self._alternar_marcador(cel, v),
                                     tags=(tag, tag_linha))
            caixa = c.bbox(tag)
            if caixa:
                altura_conteudo = max(altura_conteudo, caixa[3] - caixa[1])
                celulas_tags.append((tag, caixa[3] - caixa[1]))

        altura = altura_conteudo + 2 * pad_y
        # centraliza verticalmente cada célula na altura da linha
        for tag, h in celulas_tags:
            dy = (altura_conteudo - h) / 2
            if dy:
                c.move(tag, 0, dy)
        selecionada = indice in self._selecao
        fundo = c.create_rectangle(0, y, sum(self._larguras), y + altura,
                                   fill=self._cor_selecao if selecionada else bg, width=0,
                                   tags=(tag_linha,))
        c.tag_lower(fundo)
        self._fundos.append(fundo)
        self._inicios.append(y)
        self._alturas.append(altura)
        if selecionada:
            self._desenhar_marca(indice)

    def _desenhar_selo(self, cx, topo, selo: Selo, tags, bg):
        c = self._corpo
        px, py = self._esc(8), self._esc(3)
        fonte = self._fonte(FONTE_ROTULO, negrito=True)
        texto = c.create_text(cx, topo + py, text=selo.texto, font=fonte, fill=selo.cor,
                              anchor="n", tags=tags)
        x1, y1, x2, y2 = c.bbox(texto)
        fundo = _retangulo_arredondado(c, x1 - px, y1 - py, x2 + px, y2 + py, self._esc(_RAIO),
                                       fill=selo.fundo, width=0, tags=tags)
        c.tag_raise(texto, fundo)
        self._meta[texto] = {"tipo": "texto", "texto": selo.texto, "fonte": fonte,
                             "cor": selo.cor, "fundo": selo.fundo}

    def _desenhar_botoes(self, x0, larg, topo, botoes: Botoes, tags, bg):
        c = self._corpo
        px = self._esc(12)
        alvo = self._esc(_ALVO_MIN)
        fonte = self._fonte(FONTE_CORPO)
        espaco = self._esc(6)
        larguras = [max(fonte.measure(b.texto) + 2 * px, self._esc(b.largura)) for b in botoes.botoes]
        total = sum(larguras) + espaco * (len(larguras) - 1)
        x = x0 + (larg - total) / 2
        altura_texto = fonte.metrics("linespace")
        for botao, lb in zip(botoes.botoes, larguras):
            self._seq += 1
            tag_b = f"b{self._seq}"
            rect = _retangulo_arredondado(c, x, topo, x + lb, topo + alvo, self._esc(_RAIO),
                                          fill=botao.fundo, outline=botao.borda, width=1,
                                          tags=(*tags, tag_b))
            cor = botao.cor if botao.ativo else COR_TEXTO_DESAB
            texto = c.create_text(x + lb / 2, topo + (alvo - altura_texto) / 2, text=botao.texto,
                                  font=fonte, fill=cor, anchor="n", tags=(*tags, tag_b))
            self._meta[texto] = {"tipo": "botao" if botao.ativo else "desabilitado",
                                 "texto": botao.texto, "fonte": fonte,
                                 "cor": cor, "fundo": botao.fundo, "rect": rect}
            x += lb + espaco
            if not botao.ativo:
                continue
            c.tag_bind(tag_b, "<Button-1>", lambda e, b=botao: b.comando())
            c.tag_bind(tag_b, "<Enter>", lambda e, r=rect, b=botao: (
                c.itemconfigure(r, fill=b.hover), c.configure(cursor="hand2")))
            c.tag_bind(tag_b, "<Leave>", lambda e, r=rect, b=botao: (
                c.itemconfigure(r, fill=b.fundo), c.configure(cursor="")))

    def _desenhar_glifo(self, canvas, x0, larg, topo, marcado, ao_clicar, tags=()):
        """
        Caixa de seleção desenhada (quadrado + traço de check), centralizada
        numa área de clique de _ALVO_MIN px. Glifos ☐/☑ dependem da fonte de
        fallback e saem pequenos e desalinhados.
        """
        self._seq += 1
        tag_g = f"g{self._seq}"
        alvo = self._esc(_ALVO_MIN)
        lado = self._esc(18)
        traco = max(2, self._esc(2))
        cx, cy = x0 + larg / 2, topo + alvo / 2
        area = canvas.create_rectangle(cx - alvo / 2, topo, cx + alvo / 2, topo + alvo,
                                       fill="", outline="", tags=(*tags, tag_g))
        caixa = _retangulo_arredondado(canvas, cx - lado / 2, cy - lado / 2, cx + lado / 2,
                                       cy + lado / 2, self._esc(_RAIO_CAIXA), width=traco,
                                       tags=(*tags, tag_g))
        check = canvas.create_line(cx - lado * 0.28, cy, cx - lado * 0.06, cy + lado * 0.22,
                                   cx + lado * 0.3, cy - lado * 0.22, fill=COR_BRANCO,
                                   width=traco, capstyle="round", joinstyle="round",
                                   tags=(*tags, tag_g))
        estado = {"marcado": marcado}

        def pintar():
            if estado["marcado"]:
                canvas.itemconfigure(caixa, fill=COR_PETROLEO, outline=COR_PETROLEO)
                canvas.itemconfigure(check, state="normal")
            else:
                canvas.itemconfigure(caixa, fill=COR_BRANCO, outline=COR_TEXTO)
                canvas.itemconfigure(check, state="hidden")

        def clique(_e):
            estado["marcado"] = not estado["marcado"]
            pintar()
            ao_clicar(estado["marcado"])

        pintar()
        canvas.tag_bind(tag_g, "<Button-1>", clique)
        canvas.tag_bind(tag_g, "<Enter>", lambda e: canvas.configure(cursor="hand2"))
        canvas.tag_bind(tag_g, "<Leave>", lambda e: canvas.configure(cursor=""))
        if canvas is self._corpo:
            # contorno da caixa contra o fundo (WCAG 1.4.11 pede 3:1; COR_TEXTO dá ~10:1)
            self._meta[caixa] = {"tipo": "botao", "texto": "caixa de seleção",
                                 "fonte": self._fonte(FONTE_CORPO), "cor": COR_TEXTO,
                                 "fundo": self._fundo, "rect": area}
        return area

    def _alternar_marcador(self, celula: Marcador, valor: bool):
        celula.marcado = valor
        celula.ao_alternar(valor)

    # ── Seleção de linhas ──────────────────────────────────────────────────

    def _linha_em(self, y_canvas: float) -> int | None:
        i = bisect.bisect_right(self._inicios, y_canvas) - 1
        if 0 <= i < len(self._alturas) and y_canvas < self._inicios[i] + self._alturas[i]:
            return i
        return None

    def _clique_linha(self, e):
        c = self._corpo
        # Foco para o Ctrl+C chegar à lista — depois do clique terminar: o
        # SCEApp tira o foco de tudo que não é campo de texto num bind_all.
        self.after_idle(c.focus_set)
        # Botões ("b<n>") e caixas de seleção ("g<n>") têm ação própria.
        for item in c.find_withtag("current"):
            if any(t[0] in "bg" and t[1:].isdigit() for t in c.gettags(item)):
                return
        i = self._linha_em(c.canvasy(e.y))
        if i is None:
            return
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
        for j in self._selecao ^ nova:
            self._selecao.symmetric_difference_update({j})
            self._pintar_linha(j)

    def _pintar_linha(self, i: int):
        if i >= len(self._fundos):
            return
        c = self._corpo
        selecionada = i in self._selecao
        bg = self._fundo_da_linha(i)
        c.itemconfigure(self._fundos[i], fill=self._cor_selecao if selecionada else bg)
        c.delete(f"marca{i}")
        if selecionada:
            self._desenhar_marca(i)

    def _fundo_da_linha(self, i: int) -> str:
        proprio = self._fundos_linha[i] if i < len(self._fundos_linha) else None
        return proprio or (self._fundo if i % 2 == 0 else self._zebra)

    def _desenhar_marca(self, i: int):
        """Barra de cor à esquerda da linha selecionada (não depende só do tom do fundo)."""
        y = self._inicios[i]
        self._corpo.create_rectangle(0, y, self._esc(4), y + self._alturas[i], fill=self._cor_marca,
                                     width=0, tags=(f"marca{i}", f"l{i}"))

    @staticmethod
    def _texto_celula(celula) -> str:
        if isinstance(celula, (Texto, Selo)):
            return celula.texto.replace("\t", " ").replace("\n", " ")
        return ""

    def _copiar_selecao(self, _e=None):
        if not self._selecao:
            return
        cabecalho = [c.titulo for c in self._colunas]
        linhas = ["\t".join(cabecalho)]
        for i in sorted(self._selecao):
            linhas.append("\t".join(self._texto_celula(c) for c in self._linhas[i]))
        self.clipboard_clear()
        self.clipboard_append("\n".join(linhas))
        c = self._corpo
        y = self._inicios[min(self._selecao)] if self._inicios else 0
        self._mostrar_aviso(c.canvasx(c.winfo_width() / 2), max(y, c.canvasy(0)) + self._esc(30),
                            f"{len(self._selecao)} linha(s) copiada(s)")
        return "break"

    # ── Copiar (duplo clique) ──────────────────────────────────────────────

    def _copiar_celula(self, e):
        c = self._corpo
        x, y = c.canvasx(e.x), c.canvasy(e.y)
        for item in reversed(c.find_overlapping(x, y, x, y)):
            meta = self._meta.get(item)
            if meta and meta["tipo"] == "texto" and meta["texto"] not in ("", "—", "-"):
                self.clipboard_clear()
                self.clipboard_append(meta["texto"])
                self._mostrar_aviso(x, y, "Copiado")
                return

    def _mostrar_aviso(self, x, y, texto):
        c = self._corpo
        c.delete("aviso")
        fonte = self._fonte(FONTE_ROTULO, negrito=True)
        t = c.create_text(x, y - self._esc(14), text=texto, font=fonte, fill=COR_BRANCO,
                          anchor="s", tags=("aviso",))
        x1, y1, x2, y2 = c.bbox(t)
        r = _retangulo_arredondado(c, x1 - 8, y1 - 3, x2 + 8, y2 + 3, self._esc(_RAIO),
                                   fill=COR_TEXTO, width=0,
                                   tags=("aviso",))
        c.tag_raise(t, r)
        self.after(1200, lambda: c.delete("aviso") if c.winfo_exists() else None)

    # ── Roda do mouse (só com o cursor sobre a lista) ──────────────────────

    def _ativar_roda(self, _e=None):
        self._corpo.bind_all("<MouseWheel>", self._roda)
        self._corpo.bind_all("<Shift-MouseWheel>", self._roda_x)

    def _desativar_roda(self, _e=None):
        self._corpo.unbind_all("<MouseWheel>")
        self._corpo.unbind_all("<Shift-MouseWheel>")

    def _roda(self, e):
        self._corpo.yview_scroll(int(-e.delta / 120), "units")

    def _roda_x(self, e):
        self._rolar_x("scroll", int(-e.delta / 120), "units")

    # ── Auditoria (scripts/auditar_interface.py) ───────────────────────────

    def itens_auditaveis(self) -> list[dict]:
        """Itens de texto visíveis com fonte (px), cores e, nos clicáveis, a área de clique."""
        c = self._corpo
        y0, y1 = c.canvasy(0), c.canvasy(c.winfo_height())
        x_max = c.canvasx(c.winfo_width())
        saida = []
        for item, meta in self._meta.items():
            caixa = c.bbox(item)
            if not caixa or caixa[3] < y0 or caixa[1] > y1:
                continue
            d = dict(meta)
            d["px"] = abs(meta["fonte"].cget("size"))   # configurado em px (negativo); actual() dá pontos
            d["negrito"] = meta["fonte"].actual("weight") == "bold"
            d["fora"] = caixa[2] > x_max + 1 and not self._hsb.winfo_ismapped()
            if "rect" in meta:
                r = c.bbox(meta["rect"])
                d["alvo"] = (r[2] - r[0] - 1, r[3] - r[1] - 1) if r else (0, 0)
            saida.append(d)
        return saida

    def destroy(self):
        if self._timer is not None:
            self.after_cancel(self._timer)
            self._timer = None
        self._desativar_roda()
        super().destroy()
