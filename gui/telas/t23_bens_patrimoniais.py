"""
gui.telas.t23_bens_patrimoniais.py
Tela T-23 — Listagem de bens patrimoniais, filtros e seleção (MOD-07).
Padrão de scroll infinito de t10_posicao_estoque.py; tabela com colunas
proporcionais (TabelaScroll.definir_colunas) — cabe em 1280×720 sem rolagem lateral.
"""
import logging
import os
import shutil
import customtkinter as ctk

from datetime import date
from tkinter import filedialog

from gui.componentes.form_widgets import FeedbackBanner
from gui.componentes.seletor_impressora import SeletorImpressora
from gui.componentes.tabela_scroll import TabelaScroll
from Modulo_07_patrimonio import (
    PatrimonioService, FiltroBens, ModeloEtiqueta, PatrimonioError, SaidaEtiqueta,
)

logger = logging.getLogger(__name__)

from gui.componentes.tema import (
    COR_PETROLEO, COR_PETROLEO_M, COR_PETROLEO_L, COR_PETROLEO_T, COR_PETROLEO_BORDA,
    COR_CINZA_E, COR_CINZA_B, COR_BRANCO, COR_NEUTRO_BG,
    COR_TEXTO, COR_TEXTO_FORTE, COR_TEXTO_SEC, COR_TEXTO_AUX,
    COR_VERDE_BG, COR_VERDE_T, COR_AMBER_BG, COR_AMBER_T, COR_VERM_BG, COR_VERM,
    FONTE_TITULO, FONTE_SECAO, FONTE_CORPO, FONTE_ROTULO, FONTE_AUX,
    ALTURA_TOPBAR, ALTURA_CONTROLE, ALTURA_BOTAO_LINHA, fonte,
)

_SITUACAO_LABEL = {
    "ativo": "Ativo",
    "em_apuracao": "Em apuração",
    "baixado": "Baixado",
}
_SITUACAO_COR = {
    "Ativo":        (COR_VERDE_BG, COR_VERDE_T),
    "Em apuração":  (COR_AMBER_BG, COR_AMBER_T),
    "Baixado":      (COR_VERM_BG, COR_VERM),
}

# (título, largura mínima, peso) — larguras na escala 1,0. As colunas com
# peso dividem a sobra e quebram o texto (TabelaScroll.definir_colunas);
# a soma das mínimas cabe em 1280×720 sem rolagem lateral.
_COL_CHECK = (36, 0)
_COLUNAS = [
    ("Tombo",           96, 0),
    ("Descrição",      136, 3),
    ("Marca / modelo", 100, 2),
    ("Localização",    136, 3),
    ("Situação",       108, 0),
    ("Etiqueta",        92, 0),
    ("Manutenção",     112, 0),
]
_COL_ACAO = (80, 0)

_FILTRO_SITUACAO = {
    "Ativos": ("ativo", True),
    "Em apuração": ("em_apuracao", False),
    "Baixados": ("baixado", False),
    "Todas": (None, False),
}

_FILTRO_MANUTENCAO = ["Todas", "Sem registro", "até 3 meses", "até 6 meses", "mais de um ano"]
_FILTRO_ETIQUETA = ["Todas", "Nunca impressa"]


class TelaBensPatrimoniais(ctk.CTkFrame):
    """T-23 — listagem de bens com filtros e seleção múltipla (RF-28)."""

    def __init__(self, master, usuario, on_navigate):
        super().__init__(master, fg_color=COR_CINZA_E, corner_radius=0)
        self._usuario = usuario
        self._on_navigate = on_navigate
        self._servico = PatrimonioService()
        self._bens = []
        self._localizacoes = []
        self._selecionados: set[int] = set()
        self._timer_busca = None
        self._pagina_atual = 0
        self._itens_por_pagina = 30
        self._lista_filtrada_atual = []
        self._carregando_pagina = False
        self._timer_scroll = None
        self._painel_impressora = None
        self._pode_visualizar_layout = usuario.perfil.value == "ti"
        self._construir()
        self._carregar()
        self._monitorar_scroll()

    # ── Construção ────────────────────────────────────────────────────────────

    def _construir(self):
        self._topbar = ctk.CTkFrame(self, fg_color=COR_BRANCO, height=ALTURA_TOPBAR, corner_radius=0)
        self._topbar.pack(fill="x")
        self._topbar.pack_propagate(False)
        ctk.CTkLabel(self._topbar, text="Bens patrimoniais",
                     font=fonte(FONTE_TITULO, negrito=True),
                     text_color=COR_PETROLEO).pack(side="left", padx=16)
        ctk.CTkButton(self._topbar, text="+ Cadastrar bem", height=ALTURA_CONTROLE,
                      fg_color=COR_PETROLEO_M, hover_color=COR_PETROLEO, text_color=COR_BRANCO,
                      font=fonte(FONTE_CORPO, negrito=True),
                      command=lambda: self._on_navigate("novo_bem")).pack(side="right", padx=16)

        # Filtros — rótulo em cima, controle embaixo; as colunas dividem a
        # largura por peso, então nenhum filtro some em telas estreitas.
        filt = ctk.CTkFrame(self, fg_color="transparent")
        filt.pack(fill="x", padx=16, pady=(12, 10))
        pesos = [(0, 3, 170), (1, 3, 160), (2, 2, 110), (3, 2, 120), (4, 2, 110)]
        for col, peso, minimo in pesos:
            filt.grid_columnconfigure(col, weight=peso, minsize=minimo, uniform=None)

        def rotulo(col, texto):
            ctk.CTkLabel(filt, text=texto, text_color=COR_TEXTO_SEC, anchor="w",
                         font=fonte(FONTE_ROTULO, negrito=True)
                         ).grid(row=0, column=col, sticky="w", padx=(0, 8), pady=(0, 2))

        def combo(col, valores):
            opt = ctk.CTkOptionMenu(
                filt, values=valores, width=60, height=ALTURA_CONTROLE, corner_radius=6,
                fg_color=COR_BRANCO, button_color=COR_PETROLEO_M, button_hover_color=COR_PETROLEO,
                text_color=COR_TEXTO_FORTE, font=fonte(FONTE_CORPO),
                dropdown_font=fonte(FONTE_CORPO), dynamic_resizing=False,
                command=lambda _: self._filtrar())
            opt.grid(row=1, column=col, sticky="ew", padx=(0, 8))
            return opt

        rotulo(0, "Buscar")
        self._entry_busca = ctk.CTkEntry(
            filt, placeholder_text="Tombo ou descrição", width=60,
            height=ALTURA_CONTROLE, corner_radius=6, font=fonte(FONTE_CORPO))
        self._entry_busca.grid(row=1, column=0, sticky="ew", padx=(0, 8))
        self._entry_busca.bind("<KeyRelease>", self._agendar_filtro)

        rotulo(1, "Localização")
        self._opt_localizacao = combo(1, ["Todas as localizações"])
        rotulo(2, "Situação")
        self._opt_situacao = combo(2, list(_FILTRO_SITUACAO.keys()))
        rotulo(3, "Manutenção")
        self._opt_manutencao = combo(3, _FILTRO_MANUTENCAO)
        rotulo(4, "Etiqueta")
        self._opt_etiqueta = combo(4, _FILTRO_ETIQUETA)

        ctk.CTkButton(filt, text="Limpar", width=80, height=ALTURA_CONTROLE,
                      fg_color=COR_BRANCO, text_color=COR_TEXTO_FORTE,
                      border_width=1, border_color=COR_CINZA_B,
                      hover_color=COR_CINZA_E, font=fonte(FONTE_CORPO),
                      command=self._limpar_filtros).grid(row=1, column=5, sticky="e")

        self._banner = FeedbackBanner(self)
        self._banner.pack(fill="x", padx=16)

        # Barra de seleção (some quando não há seleção)
        self._barra_selecao = ctk.CTkFrame(self, fg_color=COR_PETROLEO_L, corner_radius=6)
        self._barra_selecao.grid_columnconfigure(0, weight=1)
        self._lbl_selecao = ctk.CTkLabel(self._barra_selecao, text="", text_color=COR_PETROLEO_T,
                                         font=fonte(FONTE_CORPO, negrito=True), anchor="w")
        self._lbl_selecao.grid(row=0, column=0, sticky="ew", padx=12, pady=8)
        self._opt_modelo = ctk.CTkOptionMenu(
            self._barra_selecao, values=["Padrão (100×50mm)", "Compacta (50×30mm)"],
            height=ALTURA_BOTAO_LINHA, corner_radius=6,
            fg_color=COR_BRANCO, button_color=COR_PETROLEO_M, button_hover_color=COR_PETROLEO,
            text_color=COR_TEXTO_FORTE, font=fonte(FONTE_CORPO), dropdown_font=fonte(FONTE_CORPO))
        self._opt_modelo.set("Padrão (100×50mm)")
        self._opt_modelo.grid(row=0, column=1, padx=(0, 10), pady=8)

        acoes = [
            ("Imprimir na térmica", self._imprimir_termica),
            ("Arquivo individual", lambda: self._gerar_arquivo(SaidaEtiqueta.arquivo_unitario)),
            ("Folha A4", lambda: self._gerar_arquivo(SaidaEtiqueta.arquivo_folha)),
        ]
        if self._pode_visualizar_layout:
            acoes.append(("Prévia do layout (TI)", self._visualizar_layout))
        for i, (texto, comando) in enumerate(acoes, start=2):
            ctk.CTkButton(self._barra_selecao, text=texto, width=0, height=ALTURA_BOTAO_LINHA,
                          fg_color=COR_BRANCO, text_color=COR_PETROLEO_T, hover_color=COR_CINZA_E,
                          border_width=1, border_color=COR_PETROLEO_BORDA, font=fonte(FONTE_CORPO),
                          command=comando).grid(row=0, column=i, padx=(0, 6), pady=8)
        ctk.CTkButton(self._barra_selecao, text="Limpar seleção", width=0, height=ALTURA_BOTAO_LINHA,
                      fg_color=COR_BRANCO, text_color=COR_TEXTO_FORTE, hover_color=COR_CINZA_E,
                      border_width=1, border_color=COR_CINZA_B, font=fonte(FONTE_CORPO),
                      command=self._limpar_selecao).grid(row=0, column=len(acoes) + 2, padx=(0, 12), pady=8)

        # Tabela: cabeçalho (row 0) e linhas de dados (row 1+) compartilham a
        # MESMA grade (self._tabela.grade) — garante alinhamento de coluna
        # de verdade, e dá scroll vertical + horizontal juntos (ver
        # gui/componentes/tabela_scroll.py).
        self._tabela = TabelaScroll(self, fg_color_grade=COR_BRANCO,
                                    border_width=1, border_color=COR_CINZA_B, corner_radius=0)
        self._tabela.pack(fill="both", expand=True, padx=16, pady=(0, 0))
        self._tabela.definir_colunas(
            [_COL_CHECK] + [(m, p) for _, m, p in _COLUNAS] + [_COL_ACAO], padx=0)

        grade = self._tabela.grade
        self._chk_todos = ctk.CTkCheckBox(grade, text="", width=28, height=28,
                                          checkbox_width=20, checkbox_height=20,
                                          onvalue=True, offvalue=False,
                                          command=self._alternar_selecao_pagina)
        self._chk_todos.grid(row=0, column=0, padx=(8, 0), pady=8, sticky="w")

        for col, (txt, _, _) in enumerate(_COLUNAS, start=1):
            ancora = "center" if col >= 5 else "w"
            ctk.CTkLabel(grade, text=txt.upper(), text_color=COR_TEXTO_AUX,
                         font=fonte(FONTE_ROTULO, negrito=True), padx=8,
                         anchor=ancora, justify="left",
                         wraplength=self._tabela.largura_texto(col),
                         ).grid(row=0, column=col, pady=8, sticky="ew")
        ctk.CTkLabel(grade, text="AÇÃO", text_color=COR_TEXTO_AUX,
                     font=fonte(FONTE_ROTULO, negrito=True),
                     ).grid(row=0, column=len(_COLUNAS) + 1, pady=8)

        self._lbl_rodape = ctk.CTkLabel(
            self, text="", text_color=COR_TEXTO_AUX, font=fonte(FONTE_AUX))
        self._lbl_rodape.pack(anchor="w", padx=18, pady=(4, 8))

    # ── Dados ─────────────────────────────────────────────────────────────────

    def _carregar(self):
        try:
            self._localizacoes = self._servico.listar_localizacoes(self._usuario.id)
            labels = ["Todas as localizações"] + [loc.nome_completo for loc in self._localizacoes]
            self._opt_localizacao.configure(values=labels)

            self._bens = self._servico.listar_bens_com_manutencao(
                self._usuario.id, FiltroBens(apenas_ativos=False))
        except PatrimonioError as exc:
            logger.error("Erro ao carregar bens patrimoniais: %s", exc)
            self._banner.erro(str(exc))
            return
        except Exception as exc:
            logger.error("Erro ao carregar bens patrimoniais: %s", exc)
            self._banner.erro(f"Erro ao carregar bens: {exc}")
            return

        self._opt_situacao.set("Ativos")
        self._filtrar()

    def _filtrar(self):
        busca = self._entry_busca.get().lower().strip()
        loc_label = self._opt_localizacao.get()
        situacao_opt = self._opt_situacao.get()
        situacao_alvo, _ = _FILTRO_SITUACAO.get(situacao_opt, (None, False))
        manutencao_opt = self._opt_manutencao.get()
        etiqueta_opt = self._opt_etiqueta.get()
        hoje = date.today()

        filtrados = []
        for bem, ultima_manutencao in self._bens:
            if busca and busca not in bem.tombo.lower() and busca not in bem.descricao.lower():
                continue
            if loc_label != "Todas as localizações" and (not bem.localizacao or bem.localizacao.nome_completo != loc_label):
                continue
            if situacao_alvo and bem.situacao.value != situacao_alvo:
                continue
            if etiqueta_opt == "Nunca impressa" and bem.etiqueta_impressa_em is not None:
                continue
            if manutencao_opt == "Sem registro" and ultima_manutencao is not None:
                continue
            if manutencao_opt in ("até 3 meses", "até 6 meses", "mais de um ano"):
                if ultima_manutencao is None:
                    continue
                meses_desde = (hoje.year - ultima_manutencao.year) * 12 + (hoje.month - ultima_manutencao.month)
                if manutencao_opt == "até 3 meses" and meses_desde > 3:
                    continue
                if manutencao_opt == "até 6 meses" and meses_desde > 6:
                    continue
                if manutencao_opt == "mais de um ano" and meses_desde <= 12:
                    continue
            filtrados.append((bem, ultima_manutencao))

        self._lista_filtrada_atual = filtrados
        self._pagina_atual = 0
        self._tabela.limpar_linhas(a_partir_da_row=1)
        self._renderizar_proxima_pagina()

    def _renderizar_proxima_pagina(self):
        self._carregando_pagina = True

        inicio = self._pagina_atual * self._itens_por_pagina
        fim = inicio + self._itens_por_pagina
        bens_pagina = self._lista_filtrada_atual[inicio:fim]
        self._renderizar(bens_pagina, inicio)

        self._pagina_atual += 1
        self.after(100, lambda: setattr(self, '_carregando_pagina', False))

    def _monitorar_scroll(self):
        inicio_proxima = self._pagina_atual * self._itens_por_pagina

        if not self._carregando_pagina and inicio_proxima < len(self._lista_filtrada_atual):
            try:
                _, bottom = self._tabela._canvas.yview()
                if bottom >= 0.95:
                    self._renderizar_proxima_pagina()
            except Exception:
                pass

        self._timer_scroll = self.after(200, self._monitorar_scroll)

    def _limpar_filtros(self):
        self._entry_busca.delete(0, "end")
        self._opt_localizacao.set("Todas as localizações")
        self._opt_situacao.set("Ativos")
        self._opt_manutencao.set("Todas")
        self._opt_etiqueta.set("Todas")
        self._filtrar()

    def _agendar_filtro(self, event=None):
        if self._timer_busca is not None:
            self.after_cancel(self._timer_busca)
        self._timer_busca = self.after(400, self._filtrar)

    # ── Seleção ───────────────────────────────────────────────────────────────

    def _alternar_bem(self, bem_id: int, marcado: bool):
        if marcado:
            self._selecionados.add(bem_id)
        else:
            self._selecionados.discard(bem_id)
        self._atualizar_barra_selecao()

    def _alternar_selecao_pagina(self):
        marcar = bool(self._chk_todos.get())
        visiveis = self._lista_filtrada_atual[:self._pagina_atual * self._itens_por_pagina]
        for bem, _ in visiveis:
            self._alternar_bem(bem.id, marcar)
        self._filtrar_sem_resetar_pagina()

    def _filtrar_sem_resetar_pagina(self):
        pagina_atual = self._pagina_atual
        self._tabela.limpar_linhas(a_partir_da_row=1)
        self._pagina_atual = 0
        while self._pagina_atual < pagina_atual:
            self._renderizar_proxima_pagina()

    def _limpar_selecao(self):
        self._selecionados.clear()
        self._atualizar_barra_selecao()
        self._filtrar_sem_resetar_pagina()

    def _atualizar_barra_selecao(self):
        n = len(self._selecionados)
        if n > 0:
            self._lbl_selecao.configure(text=f"{n} selecionado(s)")
            if not self._barra_selecao.winfo_ismapped():
                self._barra_selecao.pack(fill="x", padx=16, pady=(0, 10), after=self._banner)
        else:
            self._barra_selecao.pack_forget()
        self._lbl_rodape.configure(
            text=self._lbl_rodape.cget("text").split(" · ")[0] +
                 (f" · {n} selecionado(s)" if n else ""))

    # ── Renderização ──────────────────────────────────────────────────────────

    def _renderizar(self, bens, indice_inicial: int):
        grade = self._tabela.grade

        if not bens and indice_inicial == 0:
            ctk.CTkLabel(grade, text="Nenhum bem encontrado com esses filtros.",
                         text_color=COR_TEXTO_AUX, font=fonte(FONTE_SECAO, negrito=True),
                         ).grid(row=1, column=0, columnspan=len(_COLUNAS) + 2, pady=24)
            self._lbl_rodape.configure(text="")
            return

        # Linha zebrada contínua: cada célula pinta o fundo e não há padx
        # entre colunas (o recuo do texto é interno ao rótulo).
        for offset, (bem, ultima_manutencao) in enumerate(bens):
            i = indice_inicial + offset
            row_idx = i + 1  # row 0 é o cabeçalho, na mesma grade
            bg = COR_BRANCO if i % 2 == 0 else COR_CINZA_E

            celula_chk = ctk.CTkFrame(grade, fg_color=bg, corner_radius=0)
            celula_chk.grid(row=row_idx, column=0, sticky="nsew")
            var = ctk.BooleanVar(value=bem.id in self._selecionados)
            ctk.CTkCheckBox(celula_chk, text="", width=28, height=28,
                            checkbox_width=20, checkbox_height=20, variable=var,
                            command=lambda b=bem.id, v=var: self._alternar_bem(b, v.get())
                            ).pack(padx=(8, 0), pady=4, anchor="w")

            situacao_label = _SITUACAO_LABEL.get(bem.situacao.value, bem.situacao.value)
            valores = [
                bem.tombo,
                bem.descricao,
                bem.marca_modelo or "—",
                bem.localizacao.nome_completo if bem.localizacao else "—",
            ]
            for col, val in enumerate(valores, start=1):
                tombo = col == 1
                ctk.CTkLabel(grade, text=val,
                             text_color=COR_PETROLEO if tombo else COR_TEXTO,
                             font=fonte(FONTE_CORPO, negrito=tombo, mono=tombo),
                             fg_color="transparent", bg_color=bg, anchor="w", justify="left",
                             padx=8, height=ALTURA_CONTROLE,
                             wraplength=self._tabela.largura_texto(col),
                             ).grid(row=row_idx, column=col, sticky="nsew")

            if bem.etiqueta_impressa_em:
                etiqueta = ("Impressa", COR_NEUTRO_BG, COR_TEXTO_SEC)
            else:
                etiqueta = ("Nunca", COR_AMBER_BG, COR_AMBER_T)
            for col, (texto, fundo, cor) in (
                    (5, (situacao_label, *_SITUACAO_COR.get(situacao_label, (COR_NEUTRO_BG, COR_TEXTO_SEC)))),
                    (6, etiqueta)):
                celula = ctk.CTkFrame(grade, fg_color=bg, corner_radius=0)
                celula.grid(row=row_idx, column=col, sticky="nsew")
                ctk.CTkLabel(celula, text=texto, fg_color=fundo, text_color=cor,
                             font=fonte(FONTE_ROTULO, negrito=True),
                             corner_radius=6, padx=8, height=24).pack(expand=True)

            if ultima_manutencao:
                txt_manut, cor_manut = ultima_manutencao.strftime("%d/%m/%Y"), COR_TEXTO
            else:
                txt_manut, cor_manut = "Nunca", COR_AMBER_T
            ctk.CTkLabel(grade, text=txt_manut, text_color=cor_manut,
                         fg_color="transparent", bg_color=bg, font=fonte(FONTE_CORPO), anchor="center",
                         ).grid(row=row_idx, column=7, sticky="nsew")

            celula_acao = ctk.CTkFrame(grade, fg_color=bg, corner_radius=0)
            celula_acao.grid(row=row_idx, column=len(_COLUNAS) + 1, sticky="nsew")
            ctk.CTkButton(
                celula_acao, text="Abrir", width=64, height=ALTURA_BOTAO_LINHA,
                fg_color=COR_BRANCO, text_color=COR_PETROLEO_T,
                border_width=1, border_color=COR_CINZA_B,
                hover_color=COR_PETROLEO_L, font=fonte(FONTE_CORPO),
                command=lambda b=bem.id: self._on_navigate("movimentar_bem", extra=b)
            ).pack(expand=True, pady=4)

        # Conta pelo que acabou de ser desenhado: _pagina_atual só avança
        # DEPOIS desta chamada (o rodapé mostrava "0 de N" na primeira página).
        total = len(self._lista_filtrada_atual)
        mostrados = min(indice_inicial + len(bens), total)
        self._lbl_rodape.configure(
            text=f"{mostrados} de {total} bem(ns)" +
                 (f" · {len(self._selecionados)} selecionado(s)" if self._selecionados else ""))

    # ── Etiquetas ─────────────────────────────────────────────────────────────

    def _modelo_selecionado(self) -> ModeloEtiqueta:
        return (ModeloEtiqueta.compacta if self._opt_modelo.get().startswith("Compacta")
                else ModeloEtiqueta.padrao)

    def _imprimir_termica(self):
        if not self._selecionados:
            self._banner.erro("Selecione ao menos um bem.")
            return
        if self._painel_impressora:
            self._painel_impressora.destroy()
        self._painel_impressora = SeletorImpressora(
            self, servico=self._servico, usuario=self._usuario,
            on_confirmar=self._ao_confirmar_impressora,
            on_cancelar=self._fechar_seletor_impressora,
        )
        self._painel_impressora.place(relx=0.5, rely=0.5, anchor="center", relwidth=0.45, relheight=0.5)

    def _fechar_seletor_impressora(self):
        if self._painel_impressora:
            self._painel_impressora.destroy()
            self._painel_impressora = None

    def _ao_confirmar_impressora(self, nome_impressora: str):
        self._fechar_seletor_impressora()
        try:
            resultado = self._servico.gerar_etiquetas(
                list(self._selecionados), SaidaEtiqueta.impressora_cabo,
                usuario_id=self._usuario.id, nome_impressora=nome_impressora,
                modelo=self._modelo_selecionado())
            self._banner.sucesso(f"{resultado.quantidade} etiqueta(s) enviada(s) para '{nome_impressora}'.")
            self._limpar_selecao()
            self._carregar()
        except PatrimonioError as exc:
            self._banner.erro(str(exc))
        except Exception as exc:
            logger.error("Erro ao imprimir etiquetas: %s", exc)
            self._banner.erro(f"Erro ao imprimir: {exc}")

    def _gerar_arquivo(self, saida: SaidaEtiqueta):
        if not self._selecionados:
            self._banner.erro("Selecione ao menos um bem.")
            return
        try:
            resultado = self._servico.gerar_etiquetas(
                list(self._selecionados), saida, usuario_id=self._usuario.id,
                modelo=self._modelo_selecionado())
        except PatrimonioError as exc:
            self._banner.erro(str(exc))
            return
        except Exception as exc:
            logger.error("Erro ao gerar etiquetas: %s", exc)
            self._banner.erro(f"Erro ao gerar: {exc}")
            return

        sufixo = "individual" if saida == SaidaEtiqueta.arquivo_unitario else "folha_a4"
        destino = filedialog.asksaveasfilename(
            defaultextension=".pdf", filetypes=[("PDF", "*.pdf")],
            initialfile=f"etiquetas_{sufixo}.pdf")
        if destino:
            try:
                shutil.copy(resultado.caminho_arquivo, destino)
                self._banner.sucesso(f"{resultado.quantidade} etiqueta(s) salva(s) em {destino}.")
            except OSError as exc:
                self._banner.erro(f"Erro ao salvar arquivo: {exc}")
        else:
            self._banner.sucesso(
                f"{resultado.quantidade} etiqueta(s) geradas — arquivo temporário em {resultado.caminho_arquivo}.")

        self._limpar_selecao()
        self._carregar()

    def _visualizar_layout(self):
        """
        Pré-visualiza o layout da etiqueta (modelo escolhido) pro primeiro
        bem selecionado — só TI, só pra calibração visual. Não marca
        etiqueta_impressa_em (não é uma emissão de verdade).
        """
        if not self._selecionados:
            self._banner.erro("Selecione ao menos um bem.")
            return
        bem_id = next(iter(self._selecionados))
        try:
            caminho = self._servico.pre_visualizar_etiqueta(
                bem_id, self._modelo_selecionado(), usuario_id=self._usuario.id)
        except PatrimonioError as exc:
            self._banner.erro(str(exc))
            return
        except Exception as exc:
            logger.error("Erro ao pré-visualizar etiqueta: %s", exc)
            self._banner.erro(f"Erro ao gerar pré-visualização: {exc}")
            return

        try:
            os.startfile(caminho)
        except OSError as exc:
            self._banner.erro(f"Pré-visualização gerada, mas não consegui abrir: {exc}")
            return
        self._banner.sucesso("Pré-visualização aberta no visualizador padrão do Windows.")

    def limpar_memoria(self):
        """Chamado pelo app.py ao sair da tela para esvaziar a RAM."""
        if self._painel_impressora is not None:
            self._painel_impressora.destroy()
            self._painel_impressora = None
        if self._bens is not None:
            self._bens.clear()
            self._bens = None
        if self._timer_scroll is not None:
            self.after_cancel(self._timer_scroll)
            self._timer_scroll = None
        if self._timer_busca is not None:
            self.after_cancel(self._timer_busca)
            self._timer_busca = None
