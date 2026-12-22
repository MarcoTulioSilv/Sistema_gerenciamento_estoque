"""
gui · telas · t22_dashboard.py
Tela T-22 — Dashboard de monitoramento (RF-24). Somente leitura.

  - Indicadores: valor em estoque (admin/TI), lotes vencidos, vencem em até
    30 dias, sem estoque, estoque parado, saídas no mês. Os que têm lista
    abrem um pop-up ao clicar.
  - Gráficos: vencimentos nas próximas 12 semanas, consumo, mais consumidos
    e cobertura de estoque — cada um com botão "Tabela" (os valores em lista).
  - Período (30 dias / 90 dias / 6 meses) para o que depende de consumo.
  - Olho "Ocultar valores" (admin/TI): troca os R$ por "R$ •••••"; a escolha
    fica salva por usuário nesta estação.
  - Dados em segundo plano (CargaFundo): indicadores a cada 30 s, consumo a
    cada 5 min; "Atualizar" força os dois.
"""
from __future__ import annotations

import logging
import os
from decimal import Decimal

import tkinter as tk
import tkinter.font as tkfont

import customtkinter as ctk
from customtkinter import ThemeManager
from PIL import Image, ImageDraw

from Modulo_02_estoque import CadastroService, DashboardService
from Modulo_02_estoque.dashboard_service import (
    COBERTURA_LIMITE_DIAS, COBERTURA_REFERENCIA_DIAS, SEMANAS_VENCIMENTO,
)
from gui.componentes import preferencias
from gui.componentes.carga_fundo import CargaFundo
from gui.componentes.grafico_canvas import GraficoBarras, GraficoColunas, ItemBarra, ItemColuna, numero
from gui.componentes.popup_lista import PopupLista
from gui.componentes.tabela_canvas import Coluna, Texto
from gui.componentes.tema import (
    ALTURA_TOPBAR, COR_AMBER, COR_AMBER_BG, COR_AMBER_BORDA, COR_AMBER_H, COR_AMBER_T, COR_AZUL, COR_AZUL_BG, COR_AZUL_H, COR_AZUL_M, COR_BRANCO,
    COR_CINZA_B, COR_CINZA_E, COR_TEXTO, COR_TEXTO_AUX, COR_TEXTO_FORTE, COR_VERDE_E, COR_VERM,
    FONTE_AUX, FONTE_CORPO, FONTE_DESTAQUE, FONTE_TITULO, fonte,
)

logger = logging.getLogger(__name__)

_PERIODOS = [(30, "30 dias"), (90, "90 dias"), (180, "6 meses")]
_PERIODO_PADRAO = 90
_PREF_OCULTAR = "dashboard.ocultar_valores"
_PREF_PERIODO = "dashboard.periodo"
_CONSUMO_MS = 5 * 60 * 1000
_OCULTO = "R$ •••••"
_FAIXAS = {"ate7": ("até 7 dias", COR_VERM), "ate30": ("8 a 30 dias", COR_AMBER),
           "depois": ("mais de 30 dias", COR_AZUL_M)}


def _icone_olho(aberto: bool) -> ctk.CTkImage:
    """Olho desenhado (a fonte do tema não tem emoji); riscado = valores ocultos."""
    lado, traco = 96, 7
    img = Image.new("RGBA", (lado, lado), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.arc((6, 22, lado - 6, lado + 34), 200, 340, fill=COR_AZUL, width=traco)
    d.arc((6, -34, lado - 6, lado - 22), 20, 160, fill=COR_AZUL, width=traco)
    d.ellipse((lado / 2 - 14, lado / 2 - 14, lado / 2 + 14, lado / 2 + 14), fill=COR_AZUL)
    if not aberto:
        d.line((14, lado - 14, lado - 14, 14), fill=COR_BRANCO, width=traco + 8)
        d.line((14, lado - 14, lado - 14, 14), fill=COR_AZUL, width=traco)
    return ctk.CTkImage(light_image=img, dark_image=img, size=(20, 20))


class _Indicador(ctk.CTkFrame):
    """
    Cartão de número; com `ao_clicar`, o cartão inteiro abre a lista.
    Rótulo, número, detalhe e "Ver lista ›" são desenhados num único canvas:
    com um CTkLabel/CTkFrame por pedaço, os 6 cartões somavam ~48 janelas do
    Windows e a primeira abertura da tela parava ~0,25-0,35 s.
    """

    _ALTURA = 96

    def __init__(self, master, rotulo: str, cor_marca: str | None = None, ao_clicar=None):
        super().__init__(master, fg_color=COR_BRANCO, corner_radius=8, border_width=1,
                         border_color=COR_CINZA_B, height=self._ALTURA)
        self.pack_propagate(False)
        self._rotulo, self._cor_marca, self._ao_clicar = rotulo, cor_marca, ao_clicar
        self._valor, self._detalhe = "—", ""
        self._canvas = tk.Canvas(self, bg=COR_BRANCO, highlightthickness=0, bd=0)
        self._canvas.pack(fill="both", expand=True, padx=3, pady=3)
        familia = ThemeManager.theme["CTkFont"]["family"]
        self._f_aux = tkfont.Font(root=self, family=familia)
        self._f_link = tkfont.Font(root=self, family=familia, weight="bold")
        self._f_valor = tkfont.Font(root=self, family=familia, weight="bold")
        self._ajustar_fontes()
        self._meta: dict[int, dict] = {}
        self._canvas.bind("<Configure>", lambda e: self._desenhar())
        if ao_clicar:
            self._canvas.configure(cursor="hand2")
            self._canvas.bind("<Button-1>", lambda e: ao_clicar())
            self._canvas.bind("<Enter>", lambda e: self.configure(border_color=COR_AZUL_M))
            self._canvas.bind("<Leave>", lambda e: self.configure(border_color=COR_CINZA_B))

    def _esc(self, v: float) -> int:
        return round(v * self._get_widget_scaling())

    def _ajustar_fontes(self):
        esc = self._get_widget_scaling()
        self._f_aux.configure(size=-round(FONTE_AUX * esc))
        self._f_link.configure(size=-round(FONTE_AUX * esc))
        self._f_valor.configure(size=-round(FONTE_DESTAQUE * esc))

    def _set_scaling(self, new_widget_scaling, new_window_scaling):
        super()._set_scaling(new_widget_scaling, new_window_scaling)
        self._ajustar_fontes()
        self._desenhar()

    def atualizar(self, valor: str, detalhe: str):
        if (valor, detalhe) != (self._valor, self._detalhe):
            self._valor, self._detalhe = valor, detalhe
            self._desenhar()

    def _texto(self, x, y, texto, f, cor, largura, **kw):
        if f.measure(texto) > largura:   # nunca cortado pela borda: reticências
            while texto and f.measure(texto + "…") > largura:
                texto = texto[:-1]
            texto += "…"
        item = self._canvas.create_text(x, y, text=texto, font=f, fill=cor, **kw)
        self._meta[item] = {"tipo": "texto", "texto": texto, "fonte": f, "cor": cor, "fundo": COR_BRANCO}
        return item

    def _desenhar(self):
        c = self._canvas
        c.delete("all")
        self._meta.clear()
        w, h = c.winfo_width(), c.winfo_height()
        if w < 20 or h < 20:
            return
        x = self._esc(12)
        if self._cor_marca:
            c.create_rectangle(self._esc(4), self._esc(8), self._esc(8), h - self._esc(8),
                               fill=self._cor_marca, width=0)
            x = self._esc(20)
        util = w - x - self._esc(8)
        self._texto(x, self._esc(6), self._rotulo, self._f_aux, COR_TEXTO_AUX, util, anchor="nw")
        y_valor = self._esc(24)
        largura_valor = util
        if self._ao_clicar:
            link = self._texto(w - self._esc(8), y_valor + self._f_valor.metrics("ascent"), "Ver lista ›",
                               self._f_link, COR_AZUL, util, anchor="se")
            largura_valor = c.bbox(link)[0] - x - self._esc(8)
        self._texto(x, y_valor, self._valor, self._f_valor, COR_TEXTO_FORTE, largura_valor, anchor="nw")
        self._texto(x, h - self._esc(6), self._detalhe, self._f_aux, COR_TEXTO_AUX, util, anchor="sw")

    def itens_auditaveis(self) -> list[dict]:
        """Textos do canvas para scripts/auditar_interface.py (mesmo formato dos gráficos)."""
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


class TelaDashboard(ctk.CTkFrame):
    """Dashboard de monitoramento — somente leitura (RF-24)."""

    def __init__(self, master, usuario, on_navigate):
        super().__init__(master, fg_color=COR_CINZA_E, corner_radius=0)
        self._usuario = usuario
        self._on_navigate = on_navigate
        perfil = getattr(getattr(usuario, "perfil", None), "value", getattr(usuario, "perfil", ""))
        self._ver_valores = perfil in ("admin", "ti")
        self._ocultar = bool(preferencias.ler(usuario.id, _PREF_OCULTAR, False)) if self._ver_valores else False
        periodo = preferencias.ler(usuario.id, _PREF_PERIODO, _PERIODO_PADRAO)
        self._periodo = periodo if periodo in dict(_PERIODOS) else _PERIODO_PADRAO
        self._refresh_ms = int(os.getenv("DASHBOARD_REFRESH_SEC", 30)) * 1000
        self._dados = None        # DadosIndicadores
        self._consumo = None      # list[PontoConsumo]
        self._timer_ind = None
        self._timer_cons = None
        self._carga = CargaFundo(self)
        self._construir()
        self._atualizar_indicadores()
        self._atualizar_consumo()

    # ── Construção ────────────────────────────────────────────────────────────

    def _construir(self):
        top = ctk.CTkFrame(self, fg_color=COR_BRANCO, height=ALTURA_TOPBAR, corner_radius=0)
        top.pack(fill="x")
        top.pack_propagate(False)
        ctk.CTkLabel(top, text="Dashboard de monitoramento", font=fonte(FONTE_TITULO, negrito=True),
                     text_color=COR_AZUL).pack(side="left", padx=16)
        self._lbl_conexao = ctk.CTkLabel(top, text="● Conectado", text_color=COR_VERDE_E,
                                         font=fonte(FONTE_AUX))
        self._lbl_conexao.pack(side="left", padx=(0, 8))

        ctk.CTkButton(top, text="Atualizar", width=86, height=30, fg_color=COR_BRANCO,
                      text_color=COR_TEXTO_FORTE, border_width=1, border_color=COR_CINZA_B,
                      hover_color=COR_CINZA_E, font=fonte(FONTE_AUX),
                      command=self._atualizar_tudo).pack(side="right", padx=(4, 16))
        self._lbl_ts = ctk.CTkLabel(top, text="Carregando...", text_color=COR_TEXTO_AUX,
                                    font=fonte(FONTE_AUX))
        self._lbl_ts.pack(side="right", padx=8)
        if self._ver_valores:
            self._btn_olho = ctk.CTkButton(top, text="", width=150, height=30, compound="left",
                                           fg_color=COR_BRANCO, text_color=COR_AZUL, border_width=1,
                                           border_color=COR_CINZA_B, hover_color=COR_AZUL_BG,
                                           font=fonte(FONTE_AUX), command=self._alternar_valores)
            self._btn_olho.pack(side="right", padx=4)
            self._pintar_olho()
        periodos = ctk.CTkFrame(top, fg_color="transparent")
        periodos.pack(side="right", padx=8)
        self._btns_periodo = {}
        for dias, texto in _PERIODOS:
            b = ctk.CTkButton(periodos, text=texto, width=70, height=30, border_width=1,
                              border_color=COR_CINZA_B, font=fonte(FONTE_AUX),
                              command=lambda d=dias: self._mudar_periodo(d))
            b.pack(side="left", padx=1)
            self._btns_periodo[dias] = b
        self._pintar_periodo()

        # Faixa "em revisão" (cadastro incerto pode mudar os números por produto). Oculta sem pendentes.
        self._faixa_revisao = ctk.CTkFrame(self, fg_color=COR_AMBER_BG, corner_radius=6, border_width=1,
                                           border_color=COR_AMBER_BORDA, height=36)
        self._faixa_revisao.pack_propagate(False)
        if self._ver_valores:   # admin/TI revisam
            ctk.CTkButton(self._faixa_revisao, text="Revisar ›", width=96, height=26, fg_color=COR_AMBER_T,
                          hover_color=COR_AMBER_H, text_color=COR_BRANCO, font=fonte(FONTE_AUX, negrito=True),
                          command=lambda: self._on_navigate("revisao_cadastro")).pack(side="right", padx=6)
        self._lbl_faixa_revisao = ctk.CTkLabel(self._faixa_revisao, text="", font=fonte(FONTE_AUX, negrito=True),
                                               text_color=COR_AMBER_T, anchor="w")
        self._lbl_faixa_revisao.pack(side="left", padx=12, fill="x", expand=True)

        corpo = ctk.CTkFrame(self, fg_color="transparent")
        self._corpo = corpo
        corpo.pack(fill="both", expand=True, padx=12, pady=10)

        # Indicadores
        faixa = ctk.CTkFrame(corpo, fg_color="transparent")
        faixa.pack(fill="x")
        specs = []
        if self._ver_valores:
            specs.append(("valor", "Valor em estoque", None, None))
        specs += [
            ("vencidos", "Lotes vencidos", COR_VERM, self._lista_vencidos),
            ("vence_30", "Vencem em 30 dias", COR_AMBER, self._lista_vence_30),
            ("sem_estoque", "Sem estoque", COR_VERM, self._lista_sem_estoque),
            ("parado", "Estoque parado", COR_TEXTO_AUX, self._lista_parado),
            ("saidas", "Saídas no mês", None, None),
        ]
        self._ind: dict[str, _Indicador] = {}
        for i, (chave, rotulo, cor, acao) in enumerate(specs):
            ind = _Indicador(faixa, rotulo, cor, acao)
            ind.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else 8, 0))
            faixa.grid_columnconfigure(i, weight=1, uniform="ind")
            self._ind[chave] = ind

        # Gráficos 2×2
        grade = ctk.CTkFrame(corpo, fg_color="transparent")
        grade.pack(fill="both", expand=True, pady=(10, 0))
        grade.grid_columnconfigure((0, 1), weight=1, uniform="g")
        grade.grid_rowconfigure((0, 1), weight=1, uniform="r")
        self._g_venc = GraficoColunas(grade, f"Vencimentos nas próximas {SEMANAS_VENCIMENTO} semanas",
                                      on_tabela=self._tabela_vencimentos)
        self._g_venc.grid(row=0, column=0, sticky="nsew", padx=(0, 5), pady=(0, 5))
        self._g_cons = GraficoColunas(grade, "Consumo", on_tabela=self._tabela_consumo)
        self._g_cons.grid(row=0, column=1, sticky="nsew", padx=(5, 0), pady=(0, 5))
        self._g_top = GraficoBarras(grade, "Mais consumidos", on_tabela=self._tabela_mais_consumidos)
        self._g_top.grid(row=1, column=0, sticky="nsew", padx=(0, 5), pady=(5, 0))
        self._g_cob = GraficoBarras(grade, "Cobertura de estoque", on_tabela=self._tabela_cobertura)
        self._g_cob.grid(row=1, column=1, sticky="nsew", padx=(5, 0), pady=(5, 0))

    def _pintar_periodo(self):
        for dias, b in self._btns_periodo.items():
            if dias == self._periodo:
                b.configure(fg_color=COR_AZUL_M, text_color=COR_BRANCO, hover_color=COR_AZUL_H,
                            border_color=COR_AZUL_M)
            else:
                b.configure(fg_color=COR_BRANCO, text_color=COR_AZUL, hover_color=COR_AZUL_BG,
                            border_color=COR_CINZA_B)

    def _pintar_olho(self):
        self._btn_olho.configure(text="Mostrar valores" if self._ocultar else "Ocultar valores",
                                 image=_icone_olho(not self._ocultar))

    # ── Ações ─────────────────────────────────────────────────────────────────

    def _mudar_periodo(self, dias: int):
        if dias == self._periodo:
            return
        self._periodo = dias
        preferencias.gravar(self._usuario.id, _PREF_PERIODO, dias)
        self._pintar_periodo()
        for g in (self._g_cons, self._g_top, self._g_cob):
            g.mostrar_mensagem("Carregando...")
        self._atualizar_tudo()

    def _alternar_valores(self):
        self._ocultar = not self._ocultar
        preferencias.gravar(self._usuario.id, _PREF_OCULTAR, self._ocultar)
        self._pintar_olho()
        if self._dados:
            self._aplicar_indicadores(self._dados, reagendar=False)

    def _atualizar_tudo(self):
        self._atualizar_indicadores()
        self._atualizar_consumo()

    # ── Dados ─────────────────────────────────────────────────────────────────

    def _aplicar_revisao(self, resumo):
        if resumo.pendentes > 0:
            self._lbl_faixa_revisao.configure(
                text=f"⚠  {resumo.pendentes} produto(s) em revisão de cadastro: os números desses itens "
                     f"podem mudar quando forem unidos ao produto certo.")
            if not self._faixa_revisao.winfo_manager():
                self._faixa_revisao.pack(fill="x", padx=12, pady=(8, 0), before=self._corpo)
        else:
            self._faixa_revisao.pack_forget()

    def _atualizar_indicadores(self):
        if self._timer_ind:
            self.after_cancel(self._timer_ind)
        self._timer_ind = None
        periodo = self._periodo
        self._carga.executar("indicadores", lambda: DashboardService.indicadores(periodo),
                             self._aplicar_indicadores, self._falha)
        self._carga.executar("revisao", CadastroService.resumo_revisao, self._aplicar_revisao,
                             lambda exc: logger.error("Falha ao contar produtos em revisão: %s", exc))

    def _atualizar_consumo(self):
        if self._timer_cons:
            self.after_cancel(self._timer_cons)
        self._timer_cons = None
        periodo = self._periodo
        self._carga.executar("consumo", lambda: DashboardService.consumo(periodo),
                             self._aplicar_consumo, self._falha_consumo)

    def _falha(self, exc: Exception):
        logger.error("Erro ao carregar o dashboard: %s", exc)
        self._lbl_conexao.configure(text="● Desconectado", text_color=COR_VERM)
        if self._dados is None:
            for g in (self._g_venc, self._g_top, self._g_cob):
                g.mostrar_mensagem("Não foi possível carregar os dados.")
        self._agendar_indicadores()

    def _falha_consumo(self, exc: Exception):
        logger.error("Erro ao carregar o consumo do dashboard: %s", exc)
        if self._consumo is None:
            self._g_cons.mostrar_mensagem("Não foi possível carregar os dados.")
        self._agendar_consumo()

    def _agendar_indicadores(self):
        if self._refresh_ms > 0 and self.winfo_exists():
            self._timer_ind = self.after(self._refresh_ms, self._atualizar_indicadores)

    def _agendar_consumo(self):
        if self.winfo_exists():
            self._timer_cons = self.after(_CONSUMO_MS, self._atualizar_consumo)

    def _reais(self, valor) -> str:
        if self._ocultar:
            return _OCULTO
        v = float(valor or 0)
        if v >= 1_000_000:
            return f"R$ {v / 1_000_000:.1f} mi".replace(".", ",")
        if v >= 10_000:
            return f"R$ {v / 1_000:.0f} mil"
        return f"R$ {numero(v)}"

    def _aplicar_indicadores(self, d, reagendar: bool = True):
        self._dados = d
        self._lbl_conexao.configure(text="● Conectado", text_color=COR_VERDE_E)
        self._lbl_ts.configure(text=f"Atualizado {d.atualizado_em:%H:%M}")
        v = self._ver_valores
        p = d.periodo_dias
        if v:
            self._ind["valor"].atualizar(self._reais(d.valor_estoque), "sem vencidos")
        self._ind["vencidos"].atualizar(numero(len(d.vencidos)),
                                        self._reais(d.valor_vencidos) if v else "com saldo")
        self._ind["vence_30"].atualizar(numero(len(d.vence_30)),
                                        self._reais(d.valor_vence_30) if v else "com saldo")
        self._ind["sem_estoque"].atualizar(numero(len(d.sem_estoque)), f"usados em {p} d")
        self._ind["parado"].atualizar(numero(len(d.parado)),
                                      f"{self._reais(d.valor_parado)} · {p} d" if v else f"sem saída em {p} d")
        if d.saidas_mes_anterior:
            var = (d.saidas_mes - d.saidas_mes_anterior) / d.saidas_mes_anterior * 100
            comp = f"{var:+.0f}% vs. {d.mes_anterior}".replace("-", "−")
        else:
            comp = "sem comparação"
        self._ind["saidas"].atualizar(numero(d.saidas_mes), comp)

        # Vencimentos por semana
        itens = []
        for s in d.semanas:
            dica = f"{s.inicio:%d/%m} a {s.fim:%d/%m}: {s.lotes} lote(s)"
            if v:
                dica += f" · {self._reais(s.valor)}"
            itens.append(ItemColuna(f"{s.inicio:%d/%m}", s.lotes, _FAIXAS[s.faixa][1], dica))
        self._g_venc.definir(itens, "lotes por semana",
                             legenda=[_FAIXAS[k] for k in ("ate7", "ate30", "depois")], rotular_todos=True)

        # Mais consumidos
        self._g_top.definir(
            [ItemBarra(x.nome, x.consumo, COR_AZUL_M, numero(x.consumo), f"{numero(x.consumo)} em {p} dias")
             for x in d.mais_consumidos],
            f"{len(d.mais_consumidos)} produtos · últimos {p} dias", vazio="Nenhuma saída no período.")

        # Cobertura
        ref = COBERTURA_REFERENCIA_DIAS
        self._g_cob.definir(
            [ItemBarra(x.nome, x.cobertura_dias, COR_VERM if x.cobertura_dias < ref else COR_AZUL_M,
                       "< 1 d" if x.cobertura_dias < 1 else f"{x.cobertura_dias:.0f} d",
                       f"acaba em ~{x.cobertura_dias:.0f} dia(s) no ritmo dos últimos {p} dias")
             for x in d.cobertura[:10]],
            f"{len(d.cobertura)} em < {COBERTURA_LIMITE_DIAS} dias · {len(d.sem_estoque)} sem estoque",
            referencia=(ref, f"{ref} dias"),
            vazio=f"Nenhum produto acaba em menos de {COBERTURA_LIMITE_DIAS} dias.")
        if reagendar:
            self._agendar_indicadores()

    def _aplicar_consumo(self, pontos):
        self._consumo = pontos
        mensal = self._periodo >= 180
        itens = [ItemColuna(pt.rotulo, pt.quantidade, COR_AZUL_M,
                            f"{'Mês' if mensal else 'Semana de'} {pt.rotulo}: {numero(pt.quantidade)} unid."
                            + (" (parcial)" if pt.parcial else ""))
                 for pt in pontos]
        self._g_cons.definir(itens, f"saídas por {'mês' if mensal else 'semana'} · último período parcial")
        self._agendar_consumo()

    # ── Listas (pop-ups) ──────────────────────────────────────────────────────

    def _col_valor(self) -> list[Coluna]:
        return [Coluna("Valor", 90, alinhar="center")] if self._ver_valores else []

    def _txt_valor(self, valor) -> list[Texto]:
        return [Texto(self._reais(valor))] if self._ver_valores else []

    def _popup_lotes(self, titulo, cor, lotes, ult_titulo, ult_texto, vazio):
        colunas = [Coluna("Produto", 110, peso=4), Coluna("Lote", 64, peso=1), Coluna("Centro", 80),
                   Coluna("Qtd", 50, alinhar="center"), Coluna("Vencimento", 92, alinhar="center"),
                   Coluna(ult_titulo, 80, alinhar="center")] + self._col_valor()
        linhas = [[Texto(l.produto), Texto(l.lote), Texto(l.centro.capitalize()), Texto(numero(l.quantidade)),
                   Texto(f"{l.vencimento:%d/%m/%Y}"), Texto(ult_texto(l))] + self._txt_valor(l.valor)
                  for l in lotes]
        PopupLista(self, titulo, cor, colunas, linhas, vazio=vazio, largura_ideal=860)

    def _lista_vencidos(self):
        if self._dados:
            self._popup_lotes("Lotes vencidos", COR_VERM, self._dados.vencidos, "Vencido há",
                              lambda l: f"{-l.dias} dia(s)", "Nenhum lote vencido com saldo.")

    def _lista_vence_30(self):
        if self._dados:
            self._popup_lotes("Vencem em até 30 dias", COR_AMBER_T, self._dados.vence_30, "Faltam",
                              lambda l: "hoje" if l.dias == 0 else f"{l.dias} dia(s)",
                              "Nenhum lote vence nos próximos 30 dias.")

    def _lista_sem_estoque(self):
        if not self._dados:
            return
        p = self._dados.periodo_dias
        colunas = [Coluna("Produto", 220, peso=1), Coluna(f"Saídas em {p} dias", 120, alinhar="center"),
                   Coluna("Última saída", 110, alinhar="center")]
        linhas = [[Texto(x.nome), Texto(numero(x.consumo)),
                   Texto(f"{x.ultima_saida:%d/%m/%Y}" if x.ultima_saida else "—")]
                  for x in self._dados.sem_estoque]
        PopupLista(self, "Sem estoque", COR_VERM, colunas, linhas,
                   texto=f"Produtos com saída nos últimos {p} dias e saldo zero (lotes vencidos não contam):",
                   vazio="Nenhum produto sem estoque.", largura_ideal=700)

    def _lista_parado(self):
        if not self._dados:
            return
        p = self._dados.periodo_dias
        colunas = [Coluna("Produto", 200, peso=1), Coluna("Saldo", 70, alinhar="center"),
                   Coluna("Última saída", 110, alinhar="center")] + self._col_valor()
        linhas = [[Texto(x.nome), Texto(numero(x.saldo)),
                   Texto(f"{x.ultima_saida:%d/%m/%Y}" if x.ultima_saida else "nunca")] + self._txt_valor(x.valor)
                  for x in self._dados.parado]
        PopupLista(self, "Estoque parado", COR_TEXTO, colunas, linhas,
                   texto=f"Produtos com saldo e nenhuma saída nos últimos {p} dias:",
                   vazio="Nenhum produto parado.", largura_ideal=720)

    # ── Tabelas dos gráficos ──────────────────────────────────────────────────

    def _tabela_vencimentos(self):
        if not self._dados:
            return
        colunas = [Coluna("Semana", 150, peso=1), Coluna("Faixa", 120), Coluna("Lotes", 70, alinhar="center")
                   ] + self._col_valor()
        linhas = [[Texto(f"{s.inicio:%d/%m} a {s.fim:%d/%m}"), Texto(_FAIXAS[s.faixa][0]),
                   Texto(str(s.lotes))] + self._txt_valor(s.valor) for s in self._dados.semanas]
        PopupLista(self, f"Vencimentos nas próximas {SEMANAS_VENCIMENTO} semanas", COR_AZUL,
                   colunas, linhas, largura_ideal=620)

    def _tabela_consumo(self):
        if not self._consumo:
            return
        colunas = [Coluna("Período", 200, peso=1), Coluna("Saídas", 100, alinhar="center"),
                   Coluna("Situação", 100, alinhar="center")]
        linhas = [[Texto(f"{pt.inicio:%d/%m/%Y} a {pt.fim:%d/%m/%Y}"), Texto(numero(pt.quantidade)),
                   Texto("parcial" if pt.parcial else "completo")] for pt in self._consumo]
        PopupLista(self, "Consumo", COR_AZUL, colunas, linhas, largura_ideal=620)

    def _tabela_mais_consumidos(self):
        if not self._dados:
            return
        p = self._dados.periodo_dias
        colunas = [Coluna("Produto", 260, peso=1), Coluna(f"Saídas em {p} dias", 130, alinhar="center")]
        linhas = [[Texto(x.nome), Texto(numero(x.consumo))] for x in self._dados.mais_consumidos]
        PopupLista(self, "Mais consumidos", COR_AZUL, colunas, linhas, largura_ideal=620)

    def _tabela_cobertura(self):
        if not self._dados:
            return
        p = self._dados.periodo_dias
        colunas = [Coluna("Produto", 200, peso=1), Coluna("Saldo", 70, alinhar="center"),
                   Coluna("Consumo/dia", 100, alinhar="center"), Coluna("Acaba em", 90, alinhar="center")]
        linhas = [[Texto(x.nome), Texto(numero(x.saldo)), Texto(f"{x.consumo / p:.1f}".replace(".", ",")),
                   Texto("< 1 dia" if x.cobertura_dias < 1 else f"{x.cobertura_dias:.0f} dias")]
                  for x in self._dados.cobertura]
        PopupLista(self, "Cobertura de estoque", COR_AZUL, colunas, linhas,
                   texto=f"Produtos que acabam em menos de {COBERTURA_LIMITE_DIAS} dias no ritmo de consumo "
                         f"dos últimos {p} dias:",
                   vazio=f"Nenhum produto acaba em menos de {COBERTURA_LIMITE_DIAS} dias.", largura_ideal=720)

    # ── Ciclo de vida ─────────────────────────────────────────────────────────

    def destroy(self):
        for t in (self._timer_ind, self._timer_cons):
            if t:
                self.after_cancel(t)
        self._timer_ind = self._timer_cons = None
        self._carga.cancelar()
        super().destroy()
