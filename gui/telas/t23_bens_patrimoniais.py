"""
gui.telas.t23_bens_patrimoniais.py
Tela T-23 — Listagem de bens patrimoniais, filtros e seleção (MOD-07).
Scroll infinito (páginas de 30) sobre TabelaCanvas: lista desenhada num
canvas, colunas proporcionais — cabe em 1280×720 sem rolagem lateral.
"""
import logging
import os
import shutil
import customtkinter as ctk

from datetime import date
from tkinter import filedialog

from gui.componentes.carga_fundo import CargaFundo
from gui.componentes.form_widgets import FeedbackBanner
from gui.componentes.seletor_impressora import SeletorImpressora
from gui.componentes.tabela_canvas import (
    TabelaCanvas, Coluna, Texto, Selo, Botao, Botoes, Marcador,
)
from Modulo_07_patrimonio import (
    PatrimonioService, FiltroBens, ModeloEtiqueta, PatrimonioError, SaidaEtiqueta,
)

logger = logging.getLogger(__name__)

from gui.componentes.tema import (
    COR_PETROLEO, COR_PETROLEO_M, COR_PETROLEO_L, COR_PETROLEO_T, COR_PETROLEO_BORDA,
    COR_CINZA_E, COR_CINZA_B, COR_BRANCO, COR_NEUTRO_BG, COR_TEXTO_FORTE, COR_TEXTO_SEC,
    COR_TEXTO_AUX, COR_VERDE_BG, COR_VERDE_T, COR_AMBER_BG, COR_AMBER_T, COR_VERM_BG, COR_VERM,
    FONTE_TITULO, FONTE_CORPO, FONTE_ROTULO, FONTE_AUX, ALTURA_TOPBAR, ALTURA_CONTROLE,
    ALTURA_BOTAO_LINHA, fonte,
)

_SITUACAO_LABEL = {
    "ativo": "Ativo",
    "em_apuracao": "Em apuração",
    "baixado": "Baixado",
    "em_manutencao": "Manutenção",
}
_SITUACAO_COR = {
    "Ativo":         (COR_VERDE_BG, COR_VERDE_T),
    "Em apuração":   (COR_AMBER_BG, COR_AMBER_T),
    "Baixado":       (COR_VERM_BG, COR_VERM),
    "Manutenção":    (COR_AMBER_BG, COR_AMBER_T),  # fora da clínica (5,9:1)
}

# Larguras mínimas na escala 1,0; as colunas com peso dividem a sobra e
# quebram o texto. A soma das mínimas cabe em 1280×720 sem rolagem lateral.
_COLUNAS = [
    Coluna("",                44),
    Coluna("Tombo",           96),
    Coluna("Descrição",      128, peso=3),
    Coluna("Marca / modelo", 100, peso=2),
    Coluna("Localização",    128, peso=3),
    Coluna("Situação",       124, alinhar="center"),
    Coluna("Etiqueta",        92, alinhar="center"),
    Coluna("Manutenção",     112, alinhar="center"),
    Coluna("Ação",            84, alinhar="center"),
]

# Situações aceitas por opção do filtro. "Ativos" inclui os bens em
# manutenção: continuam patrimônio ativo, só estão fora da clínica (selo azul).
_FILTRO_SITUACAO = {
    "Ativos": {"ativo", "em_manutencao"},
    "Manutenção": {"em_manutencao"},
    "Em apuração": {"em_apuracao"},
    "Baixados": {"baixado"},
    "Todas": None,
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
        self._dados_prontos = False      # bens e localizações já chegaram do banco?
        self._estado_pendente = None     # restaurar_estado pedido antes de os dados chegarem
        self._carga = CargaFundo(self)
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

        # Lista desenhada num canvas (TabelaCanvas): widgets por célula
        # travavam o scroll infinito e o A+/A- por segundos.
        self._tabela = TabelaCanvas(self, _COLUNAS, cor_selecao=COR_PETROLEO_L,
                                    cor_marca_selecao=COR_PETROLEO_M,
                                    marcador_cabecalho=self._alternar_selecao_pagina)
        self._tabela.pack(fill="both", expand=True, padx=16, pady=(0, 0))

        self._lbl_rodape = ctk.CTkLabel(
            self, text="", text_color=COR_TEXTO_AUX, font=fonte(FONTE_AUX))
        self._lbl_rodape.pack(anchor="w", padx=18, pady=(4, 8))

    # ── Dados ─────────────────────────────────────────────────────────────────

    def _carregar(self):
        """Busca localizações e bens em segundo plano (CargaFundo); a tela abre
        na hora com "Carregando..." e os filtros já usáveis."""
        usuario_id = self._usuario.id

        def buscar():
            with self._servico.mesma_autorizacao():   # 1 leitura do usuário, não 2
                localizacoes = self._servico.listar_localizacoes(usuario_id)
                bens = self._servico.listar_bens_com_manutencao(usuario_id, FiltroBens(apenas_ativos=False))
            return localizacoes, bens

        self._dados_prontos = False
        self._tabela.mostrar_mensagem("Carregando...")
        self._carga.executar("bens", buscar, self._ao_carregar, self._falha_carga)

    def _falha_carga(self, exc: Exception):
        logger.error("Erro ao carregar bens patrimoniais: %s", exc)
        if isinstance(exc, PatrimonioError):
            self._banner.erro(str(exc))
        else:
            self._banner.erro(f"Erro ao carregar bens: {exc}")
        self._tabela.mostrar_mensagem("Não foi possível carregar os bens.")

    def _ao_carregar(self, resultado):
        self._localizacoes, self._bens = resultado
        labels = ["Todas as localizações"] + [loc.nome_completo for loc in self._localizacoes]
        self._opt_localizacao.configure(values=labels)

        self._dados_prontos = True
        if self._estado_pendente is not None:
            estado, self._estado_pendente = self._estado_pendente, None
            self.restaurar_estado(estado)
            return
        self._opt_situacao.set("Ativos")
        self._filtrar()

    def _filtrar(self):
        if not self._dados_prontos:
            return   # segue "Carregando..."; o filtro se aplica quando os bens chegarem
        busca = self._entry_busca.get().lower().strip()
        loc_label = self._opt_localizacao.get()
        situacao_opt = self._opt_situacao.get()
        situacoes_aceitas = _FILTRO_SITUACAO.get(situacao_opt)
        manutencao_opt = self._opt_manutencao.get()
        etiqueta_opt = self._opt_etiqueta.get()
        hoje = date.today()

        filtrados = []
        for bem, ultima_manutencao in self._bens:
            if busca and busca not in bem.tombo.lower() and busca not in bem.descricao.lower():
                continue
            if loc_label != "Todas as localizações" and (not bem.localizacao or bem.localizacao.nome_completo != loc_label):
                continue
            if situacoes_aceitas and bem.situacao.value not in situacoes_aceitas:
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
        self._tabela.limpar()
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
                if self._tabela.fracao_final_visivel() >= 0.95:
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

    def _alternar_selecao_pagina(self, marcar: bool):
        visiveis = self._lista_filtrada_atual[:self._pagina_atual * self._itens_por_pagina]
        for bem, _ in visiveis:
            self._alternar_bem(bem.id, marcar)
        self._filtrar_sem_resetar_pagina()

    def _filtrar_sem_resetar_pagina(self):
        pagina_atual = self._pagina_atual
        self._tabela.limpar()
        self._pagina_atual = 0
        while self._pagina_atual < pagina_atual:
            self._renderizar_proxima_pagina()

    def _limpar_selecao(self):
        self._selecionados.clear()
        self._tabela.definir_marcador_cabecalho(False)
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
        if not bens and indice_inicial == 0:
            self._tabela.mostrar_mensagem("Nenhum bem encontrado com esses filtros.")
            self._lbl_rodape.configure(text="")
            return

        linhas = []
        for bem, ultima_manutencao in bens:
            situacao = _SITUACAO_LABEL.get(bem.situacao.value, bem.situacao.value)
            if bem.etiqueta_impressa_em:
                etiqueta = Selo("Impressa", COR_NEUTRO_BG, COR_TEXTO_SEC)
            else:
                etiqueta = Selo("Nunca", COR_AMBER_BG, COR_AMBER_T)
            if ultima_manutencao:
                manutencao = Texto(ultima_manutencao.strftime("%d/%m/%Y"))
            else:
                manutencao = Texto("Nunca", cor=COR_AMBER_T)
            linhas.append([
                Marcador(bem.id in self._selecionados,
                         lambda marcado, b=bem.id: self._alternar_bem(b, marcado)),
                Texto(bem.tombo, cor=COR_PETROLEO, negrito=True, mono=True),
                Texto(bem.descricao),
                Texto(bem.marca_modelo or "—"),
                Texto(bem.localizacao.nome_completo if bem.localizacao else "—"),
                Selo(situacao, *_SITUACAO_COR.get(situacao, (COR_NEUTRO_BG, COR_TEXTO_SEC))),
                etiqueta,
                manutencao,
                Botoes([Botao("Abrir", lambda b=bem.id: self._on_navigate("movimentar_bem", extra=b))]),
            ])
        self._tabela.adicionar_linhas(linhas)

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

    # ── Navegação (voltar do detalhe do bem) ──────────────────────────────────

    def capturar_estado(self) -> dict:
        """Chamado pelo app ao abrir um bem: o que é preciso para voltar igual."""
        return {
            "busca": self._entry_busca.get(),
            "localizacao": self._opt_localizacao.get(),
            "situacao": self._opt_situacao.get(),
            "manutencao": self._opt_manutencao.get(),
            "etiqueta": self._opt_etiqueta.get(),
            "modelo": self._opt_modelo.get(),
            "paginas": self._pagina_atual,
            "rolagem": self._tabela.posicao_rolagem(),
            "selecionados": set(self._selecionados),
        }

    def restaurar_estado(self, estado: dict):
        """Reaplica filtros, seleção, páginas carregadas e posição da rolagem."""
        if not self._dados_prontos:
            self._estado_pendente = estado   # aplicado em _ao_carregar
            return
        self._entry_busca.delete(0, "end")
        self._entry_busca.insert(0, estado["busca"])
        # Um valor que deixou de existir (localização desativada) cai no padrão.
        for opcao, chave in ((self._opt_localizacao, "localizacao"), (self._opt_situacao, "situacao"),
                             (self._opt_manutencao, "manutencao"), (self._opt_etiqueta, "etiqueta"),
                             (self._opt_modelo, "modelo")):
            if estado[chave] in opcao.cget("values"):
                opcao.set(estado[chave])

        existentes = {bem.id for bem, _ in (self._bens or [])}
        self._selecionados = {b for b in estado["selecionados"] if b in existentes}
        self._filtrar()
        while (self._pagina_atual < estado["paginas"]
               and self._pagina_atual * self._itens_por_pagina < len(self._lista_filtrada_atual)):
            self._renderizar_proxima_pagina()
        self._atualizar_barra_selecao()
        self._tabela.rolar_para(estado["rolagem"])

    def tratar_escape(self) -> bool:
        """Esc fecha o seletor de impressora, se aberto; devolve True se tratou."""
        if self._painel_impressora is not None:
            self._fechar_seletor_impressora()
            return True
        return False

    def limpar_memoria(self):
        """Chamado pelo app.py ao sair da tela para esvaziar a RAM."""
        self._carga.cancelar()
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
