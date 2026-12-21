"""
gui.componentes.grafico_canvas.py

Gráficos desenhados num tk.Canvas (sem biblioteca de gráficos): colunas
verticais e barras horizontais, dentro de um cartão com título, subtítulo e
botão "Tabela" (a mesma informação em lista — os valores nunca dependem só
da cor nem da dica).

Especificação visual (diretrizes de visualização do projeto):
  - marcas finas: coluna/barra de no máximo 24 px, ponta do dado arredondada
    (4 px) e base reta, saindo de uma única linha de base;
  - grade e eixo em linhas finas, sólidas e discretas;
  - rótulos seletivos (o máximo e o último nas colunas; a ponta nas barras),
    sempre na cor de texto — a cor da série fica só na marca;
  - legenda quando há mais de uma cor com significado;
  - linha de referência tracejada com nome (ex.: "7 dias");
  - dica ao passar o mouse sobre a coluna/linha inteira (alvo maior que a marca).

Cores vêm de gui/componentes/tema.py e foram validadas (contraste e
daltonismo) para o fundo branco do cartão.

USO
    g = GraficoColunas(master, "Consumo", on_tabela=abrir_tabela)
    g.definir(itens=[ItemColuna("jul", 17047, COR_AZUL_M, "Julho: 17.047 unid.")],
              subtitulo="saídas por mês")
    g.mostrar_mensagem("Carregando...")
"""
from __future__ import annotations

import math
import tkinter as tk
import tkinter.font as tkfont
from dataclasses import dataclass
from typing import Callable

import customtkinter as ctk
from customtkinter import ThemeManager

from gui.componentes.tema import (
    COR_AZUL, COR_AZUL_BG, COR_BRANCO, COR_CINZA_B, COR_GRAFICO_EIXO as COR_EIXO,
    COR_GRAFICO_GRADE as COR_GRADE, COR_TEXTO, COR_TEXTO_AUX, COR_TEXTO_FORTE,
    FONTE_AUX, FONTE_CORPO, fonte,
)
_LARGURA_MAX = 24        # espessura máxima de coluna/barra (escala 1,0)
_RAIO = 4                # ponta do dado


@dataclass
class ItemColuna:
    rotulo: str          # eixo x
    valor: float
    cor: str
    dica: str
    texto_valor: str | None = None   # rótulo sobre a coluna (None = número formatado)


@dataclass
class ItemBarra:
    nome: str            # à esquerda
    valor: float
    cor: str
    texto: str           # na ponta da barra
    dica: str


def numero(v: float) -> str:
    """1234567 → 1.234.567 (separador brasileiro)."""
    return f"{int(round(v)):,}".replace(",", ".")


def _passo_limpo(maximo: float) -> float:
    bruto = max(maximo / 4, 1)
    mag = 10 ** math.floor(math.log10(bruto))
    for m in (1, 2, 2.5, 5, 10):
        if m * mag >= bruto:
            return m * mag
    return 10 * mag


def _poligono_coluna(x1, y1, x2, y2, raio) -> list[float]:
    """Topo arredondado (ponta do dado), base reta."""
    raio = max(0.0, min(raio, (x2 - x1) / 2, y2 - y1))
    pts = [x1, y2, x1, y1 + raio]
    for i in range(7):
        a = math.radians(180 + 15 * i)
        pts += [x1 + raio + raio * math.cos(a), y1 + raio + raio * math.sin(a)]
    for i in range(7):
        a = math.radians(270 + 15 * i)
        pts += [x2 - raio + raio * math.cos(a), y1 + raio + raio * math.sin(a)]
    return pts + [x2, y2]


def _poligono_barra(x1, y1, x2, y2, raio) -> list[float]:
    """Ponta direita arredondada, base (esquerda) reta."""
    raio = max(0.0, min(raio, (y2 - y1) / 2, x2 - x1))
    pts = [x1, y1, x2 - raio, y1]
    for i in range(7):
        a = math.radians(-90 + 15 * i)
        pts += [x2 - raio + raio * math.cos(a), y1 + raio + raio * math.sin(a)]
    for i in range(7):
        a = math.radians(15 * i)
        pts += [x2 - raio + raio * math.cos(a), y2 - raio + raio * math.sin(a)]
    return pts + [x1, y2]


class _CartaoGrafico(ctk.CTkFrame):
    """Cartão com cabeçalho (título, subtítulo, botão Tabela) e o canvas do gráfico."""

    def __init__(self, master, titulo: str, on_tabela: Callable[[], None] | None = None,
                 cor_botao: str = COR_AZUL, **kwargs):
        super().__init__(master, fg_color=COR_BRANCO, corner_radius=8, border_width=1,
                         border_color=COR_CINZA_B, **kwargs)
        cab = ctk.CTkFrame(self, fg_color="transparent")
        cab.pack(fill="x", padx=14, pady=(10, 0))
        ctk.CTkLabel(cab, text=titulo, font=fonte(FONTE_CORPO, negrito=True),
                     text_color=COR_TEXTO_FORTE, anchor="w").pack(side="left")
        if on_tabela:
            ctk.CTkButton(cab, text="Tabela", width=64, height=28, fg_color=COR_BRANCO,
                          text_color=cor_botao, border_width=1, border_color=COR_CINZA_B,
                          hover_color=COR_AZUL_BG, font=fonte(FONTE_AUX),
                          command=on_tabela).pack(side="right")
        self._lbl_sub = ctk.CTkLabel(cab, text="", font=fonte(FONTE_AUX), text_color=COR_TEXTO_AUX,
                                     anchor="w")
        self._lbl_sub.pack(side="left", padx=(8, 0), fill="x", expand=True)

        self._canvas = tk.Canvas(self, bg=COR_BRANCO, highlightthickness=0, bd=0, height=10)
        self._canvas.pack(fill="both", expand=True, padx=10, pady=(4, 10))
        familia = ThemeManager.theme["CTkFont"]["family"]
        self._f_aux = tkfont.Font(root=self, family=familia)
        self._f_val = tkfont.Font(root=self, family=familia, weight="bold")
        self._f_msg = tkfont.Font(root=self, family=familia, weight="bold")
        self._ajustar_fontes()
        self._meta: dict[int, dict] = {}     # item de texto → dados para a auditoria
        self._mensagem: str | None = "Carregando..."
        self._assinatura = None              # conteúdo desenhado (redesenha só se mudar)
        self._timer = None
        self._canvas.bind("<Configure>", lambda e: self._agendar())
        self._canvas.bind("<Leave>", lambda e: self._esconder_dica())

    # ── API ────────────────────────────────────────────────────────────────

    def definir_subtitulo(self, texto: str):
        if self._lbl_sub.cget("text") != texto:
            self._lbl_sub.configure(text=texto)

    def mostrar_mensagem(self, texto: str):
        self._mensagem = texto
        self._assinatura = None
        self._agendar()

    # ── Escala e desenho ───────────────────────────────────────────────────

    def _esc(self, v: float) -> int:
        return round(v * self._get_widget_scaling())

    def _ajustar_fontes(self):
        esc = self._get_widget_scaling()
        self._f_aux.configure(size=-round(FONTE_AUX * esc))
        self._f_val.configure(size=-round(FONTE_AUX * esc))
        self._f_msg.configure(size=-round(FONTE_CORPO * esc))

    def _set_scaling(self, new_widget_scaling, new_window_scaling):
        super()._set_scaling(new_widget_scaling, new_window_scaling)
        self._ajustar_fontes()
        self._agendar()

    def _agendar(self):
        if self._timer is not None:
            self.after_cancel(self._timer)
        self._timer = self.after(30, self._redesenhar)

    def _redesenhar(self):
        self._timer = None
        c = self._canvas
        c.delete("all")
        self._meta.clear()
        w, h = c.winfo_width(), c.winfo_height()
        if w < 40 or h < 40:
            return
        if self._mensagem:
            self._texto(w / 2, h / 2, self._mensagem, self._f_msg, COR_TEXTO_AUX, anchor="center")
            return
        self._desenhar(c, w, h)

    def _desenhar(self, c: tk.Canvas, w: int, h: int):
        raise NotImplementedError

    def _texto(self, x, y, texto, f, cor=COR_TEXTO, **kw) -> int:
        item = self._canvas.create_text(x, y, text=texto, font=f, fill=cor, **kw)
        self._meta[item] = {"tipo": "texto", "texto": texto, "fonte": f, "cor": cor, "fundo": COR_BRANCO}
        return item

    # ── Dica ───────────────────────────────────────────────────────────────

    def _mostrar_dica(self, x, y, texto):
        c = self._canvas
        c.delete("dica")
        pad_x, pad_y = self._esc(8), self._esc(4)
        # Quebra a linha se o texto for mais largo que o gráfico (nome longo).
        largura_max = max(self._esc(80), c.winfo_width() - 2 * pad_x - self._esc(8))
        # state="disabled": a dica não entra na escolha do item sob o cursor.
        # Sem isso, a dica desenhada sob o mouse "tirava" o cursor da coluna
        # (<Leave>), sumia, o cursor "voltava" (<Enter>) e ela reaparecia —
        # ciclo infinito de eventos que travava a janela.
        t = c.create_text(x, y - self._esc(8), text=texto, font=self._f_aux, fill=COR_BRANCO,
                          anchor="s", justify="left", width=largura_max, tags="dica", state="disabled")
        x1, y1, x2, y2 = c.bbox(t)
        dx = max(0, pad_x + 2 - x1) - max(0, x2 + pad_x + 2 - c.winfo_width())
        dy = max(0, pad_y + 2 - y1)
        c.move(t, dx, dy)
        x1, y1, x2, y2 = c.bbox(t)
        fundo = c.create_rectangle(x1 - pad_x, y1 - pad_y, x2 + pad_x, y2 + pad_y,
                                   fill=COR_TEXTO, width=0, tags="dica", state="disabled")
        c.tag_raise(t, fundo)

    def _esconder_dica(self):
        self._canvas.delete("dica")

    def _alvo(self, x1, y1, x2, y2, dica_x, dica_y, dica):
        c = self._canvas
        alvo = c.create_rectangle(x1, y1, x2, y2, fill="", outline="")
        estado = {"aberta": False}

        def entrar(_e):
            if not estado["aberta"]:
                estado["aberta"] = True
                self._mostrar_dica(dica_x, dica_y, dica)

        def sair(e):
            # Segunda defesa contra o ciclo: só esconde se o cursor saiu mesmo da área.
            if x1 <= c.canvasx(e.x) <= x2 and y1 <= c.canvasy(e.y) <= y2:
                return
            estado["aberta"] = False
            self._esconder_dica()

        c.tag_bind(alvo, "<Enter>", entrar)
        c.tag_bind(alvo, "<Leave>", sair)

    # ── Auditoria (scripts/auditar_interface.py) ───────────────────────────

    def itens_auditaveis(self) -> list[dict]:
        saida = []
        largura = self._canvas.winfo_width()
        for item, meta in self._meta.items():
            caixa = self._canvas.bbox(item)
            if not caixa:
                continue
            d = dict(meta)
            d["px"] = abs(meta["fonte"].cget("size"))
            d["negrito"] = meta["fonte"].actual("weight") == "bold"
            d["fora"] = caixa[0] < -1 or caixa[2] > largura + 1
            saida.append(d)
        return saida

    def destroy(self):
        if self._timer is not None:
            self.after_cancel(self._timer)
            self._timer = None
        super().destroy()


class GraficoColunas(_CartaoGrafico):
    """Colunas verticais; cor por coluna (ex.: urgência) com legenda opcional."""

    def __init__(self, master, titulo: str, on_tabela=None, **kwargs):
        self._itens: list[ItemColuna] = []
        self._legenda: list[tuple[str, str]] = []
        self._rotular_todos = False
        super().__init__(master, titulo, on_tabela, **kwargs)

    def definir(self, itens: list[ItemColuna], subtitulo: str | None = None,
                legenda: list[tuple[str, str]] | None = None, rotular_todos: bool = False):
        """rotular_todos=False: número só sobre a maior e a última coluna (o resto na dica)."""
        if subtitulo is not None:
            self.definir_subtitulo(subtitulo)
        assinatura = (tuple((i.rotulo, i.valor, i.cor, i.dica, i.texto_valor) for i in itens),
                      tuple(legenda or ()), rotular_todos)
        if assinatura == self._assinatura and not self._mensagem:
            return
        self._assinatura = assinatura
        self._itens, self._legenda, self._rotular_todos = list(itens), list(legenda or []), rotular_todos
        self._mensagem = None if itens else "Sem dados."
        self._agendar()

    def _desenhar(self, c, w, h):
        topo = self._esc(6)
        if self._legenda:
            x = self._esc(4)
            for nome, cor in self._legenda:
                c.create_rectangle(x, self._esc(4), x + self._esc(10), self._esc(14), fill=cor, width=0)
                t = self._texto(x + self._esc(14), self._esc(9), nome, self._f_aux, COR_TEXTO_AUX, anchor="w")
                x = c.bbox(t)[2] + self._esc(16)
            topo = self._esc(24)
        maximo = max([i.valor for i in self._itens] + [1])
        passo = _passo_limpo(maximo)
        topo_escala = passo * math.ceil(maximo / passo)
        base_y = h - self._esc(22)
        esq = self._f_aux.measure(numero(topo_escala)) + self._esc(12)
        dir_ = w - self._esc(6)
        util = base_y - topo - self._esc(16)
        for k in range(int(round(topo_escala / passo)) + 1):
            y = base_y - util * (k * passo) / topo_escala
            if k:
                c.create_line(esq, y, dir_, y, fill=COR_GRADE)
            self._texto(esq - self._esc(6), y, numero(k * passo), self._f_aux, COR_TEXTO_AUX, anchor="e")
        n = len(self._itens)
        banda = (dir_ - esq) / n
        larg = min(self._esc(_LARGURA_MAX), banda * 0.62)
        a_cada = max(1, math.ceil(n / max(1, (dir_ - esq) / self._esc(46))))
        i_max = max(range(n), key=lambda k: self._itens[k].valor)
        for i, it in enumerate(self._itens):
            cx = esq + banda * (i + 0.5)
            y = base_y - util * it.valor / topo_escala
            if it.valor > 0:
                c.create_polygon(_poligono_coluna(cx - larg / 2, y, cx + larg / 2, base_y, self._esc(_RAIO)),
                                 fill=it.cor, outline="")
                if self._rotular_todos or i in (i_max, n - 1):
                    self._texto(cx, y - self._esc(3), it.texto_valor or numero(it.valor), self._f_val,
                                COR_TEXTO, anchor="s")
            if i % a_cada == 0:
                self._texto(cx, base_y + self._esc(5), it.rotulo, self._f_aux, COR_TEXTO_AUX, anchor="n")
            self._alvo(cx - banda / 2, topo, cx + banda / 2, base_y, cx, max(y, topo + self._esc(30)), it.dica)
        c.create_line(esq, base_y, dir_, base_y, fill=COR_EIXO)


class GraficoBarras(_CartaoGrafico):
    """Barras horizontais ranqueadas: nome à esquerda, valor na ponta, referência opcional."""

    def __init__(self, master, titulo: str, on_tabela=None, **kwargs):
        self._itens: list[ItemBarra] = []
        self._referencia: tuple[float, str] | None = None
        self._vazio = "Sem dados."
        super().__init__(master, titulo, on_tabela, **kwargs)

    def definir(self, itens: list[ItemBarra], subtitulo: str | None = None,
                referencia: tuple[float, str] | None = None, vazio: str = "Sem dados."):
        if subtitulo is not None:
            self.definir_subtitulo(subtitulo)
        assinatura = (tuple((i.nome, i.valor, i.cor, i.texto, i.dica) for i in itens), referencia, vazio)
        if assinatura == self._assinatura and not (self._mensagem and itens):
            return
        self._assinatura = assinatura
        self._itens, self._referencia, self._vazio = list(itens), referencia, vazio
        self._mensagem = None if itens else vazio
        self._agendar()

    def _desenhar(self, c, w, h):
        col_nome = min(self._esc(230), w * 0.42)
        dir_ = w - self._esc(56)
        maximo = max(i.valor for i in self._itens) or 1
        if self._referencia:
            maximo = max(maximo, self._referencia[0])
        faixa = self._esc(18) if self._referencia else 0
        linha = (h - self._esc(4) - faixa) / len(self._itens)
        esp = min(self._esc(16), linha * 0.6)
        for i, it in enumerate(self._itens):
            cy = faixa + self._esc(2) + linha * (i + 0.5)
            nome = it.nome
            limite = col_nome - self._esc(10)
            if self._f_aux.measure(nome) > limite:
                while nome and self._f_aux.measure(nome + "…") > limite:
                    nome = nome[:-1]
                nome += "…"
            self._texto(col_nome - self._esc(8), cy, nome, self._f_aux, COR_TEXTO, anchor="e")
            x2 = max(col_nome + (dir_ - col_nome) * it.valor / maximo, col_nome + self._esc(3))
            c.create_polygon(_poligono_barra(col_nome, cy - esp / 2, x2, cy + esp / 2, self._esc(_RAIO)),
                             fill=it.cor, outline="")
            self._texto(x2 + self._esc(6), cy, it.texto, self._f_val, COR_TEXTO, anchor="w")
            self._alvo(0, cy - linha / 2, w, cy + linha / 2, min(x2, w - self._esc(80)), cy - esp / 2,
                       f"{it.nome}: {it.dica}" if it.dica else it.nome)
        c.create_line(col_nome, faixa, col_nome, h, fill=COR_EIXO)
        if self._referencia:
            valor, nome = self._referencia
            x = col_nome + (dir_ - col_nome) * valor / maximo
            ref = c.create_line(x, faixa, x, h, fill=COR_TEXTO_AUX, dash=(6, 4), width=1.5)
            c.tag_lower(ref)
            self._texto(x, self._esc(1), nome, self._f_aux, COR_TEXTO_AUX, anchor="n")
