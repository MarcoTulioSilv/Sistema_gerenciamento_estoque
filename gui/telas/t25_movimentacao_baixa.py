"""
gui.telas.t25_movimentacao_baixa.py
Tela T-25 — Movimentação, baixa e histórico de um bem patrimonial (MOD-07).
"""
import logging
import os
import tempfile
from datetime import date, datetime
from pathlib import Path
from tkinter import filedialog

import customtkinter as ctk

from fuso_horario import formatar
from gui.componentes.form_widgets import Campo, FeedbackBanner, botao_voltar
from Modulo_07_patrimonio import (
    PatrimonioService, DadosBem, DadosBaixa, PatrimonioError,
    AnexoObrigatorioError, AnexoInvalidoError, AnexoExcedidoError,
)
from gui.telas.t29_historico_manutencao import PainelHistoricoManutencao

logger = logging.getLogger(__name__)

from gui.componentes.tema import (
    COR_AMBER_H,
    ALTURA_CONTROLE,
    COR_PETROLEO_T,
    FONTE_TITULO, ALTURA_TOPBAR, COR_AMBER_BG, COR_AMBER_T, COR_BRANCO, COR_CINZA_B,
    COR_CINZA_E, COR_NEUTRO_BG, COR_PETROLEO, COR_PETROLEO_L, COR_PETROLEO_M, COR_TEXTO,
    COR_TEXTO_AUX, COR_TEXTO_SEC, COR_VERDE_BG, COR_VERDE_T, COR_VERM, COR_VERM_BG,
    COR_VERM_BORDA_SUAVE, COR_VERM_H, FONTE_AUX, FONTE_CORPO, FONTE_ROTULO, FONTE_SECAO, fonte,
)

_SITUACAO_LABEL = {"ativo": "Ativo", "em_apuracao": "Em apuração", "baixado": "Baixado",
                   "em_manutencao": "Manutenção"}
_SITUACAO_COR = {
    "Ativo": (COR_VERDE_BG, COR_VERDE_T),
    "Em apuração": (COR_AMBER_BG, COR_AMBER_T),
    "Baixado": (COR_VERM_BG, COR_VERM),
    "Manutenção": (COR_AMBER_BG, COR_AMBER_T),
}
_MOTIVOS_BAIXA = {
    "Descarte": "descarte", "Doação": "doacao", "Venda": "venda",
    "Extravio": "extravio", "Obsolescência": "obsolescencia", "Sinistro": "sinistro",
}


class TelaMovimentacaoBaixa(ctk.CTkFrame):
    """T-25 — transferir, baixar e ver histórico de um bem (RF-29, RF-30)."""

    def __init__(self, master, usuario, on_navigate, bem_id: int):
        super().__init__(master, fg_color=COR_CINZA_E, corner_radius=0)
        self._usuario = usuario
        self._on_navigate = on_navigate
        self._bem_id = bem_id
        self._servico = PatrimonioService()
        self._bem = None
        self._localizacoes = []
        self._aba_atual = "transferir"
        self._pode_baixar = usuario.perfil.value in ("admin", "ti")
        self._anexo_bytes: bytes | None = None
        self._anexo_nome: str | None = None
        self._card_baixa_info = None
        self._painel_manutencao = None
        self._valores_iniciais = None
        self._editando = False
        self._construir()
        self._carregar()

    # ── Construção ────────────────────────────────────────────────────────────

    def _construir(self):
        self._topbar = ctk.CTkFrame(self, fg_color=COR_BRANCO, height=ALTURA_TOPBAR, corner_radius=0)
        self._topbar.pack(fill="x")
        self._topbar.pack_propagate(False)
        botao_voltar(self._topbar, lambda: self._on_navigate("voltar"),
                     cor=COR_PETROLEO, hover=COR_PETROLEO_L).pack(side="left", padx=(16, 0))
        self._lbl_titulo = ctk.CTkLabel(self._topbar, text="Movimentar bem",
                                        font=fonte(FONTE_TITULO, negrito=True),
                                        text_color=COR_PETROLEO)
        self._lbl_titulo.pack(side="left", padx=16)
        ctk.CTkLabel(self._topbar, text="Patrimônio › Bens › Movimentar",
                     font=fonte(FONTE_AUX), text_color=COR_TEXTO_AUX).pack(side="left", padx=4)

        self._banner = FeedbackBanner(self)
        self._banner.pack(fill="x", padx=16)

        corpo = ctk.CTkFrame(self, fg_color="transparent")
        corpo.pack(fill="both", expand=True, padx=16, pady=(10, 16))
        corpo.grid_columnconfigure(0, weight=6)
        corpo.grid_columnconfigure(1, weight=4)
        corpo.grid_rowconfigure(0, weight=1)

        # ── Coluna esquerda: abas + formulários ─────────────────────────────────
        self._esquerda = ctk.CTkScrollableFrame(corpo, fg_color="transparent")
        self._esquerda.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        esquerda = self._esquerda

        self._abas_frame = ctk.CTkFrame(esquerda, fg_color="transparent")
        self._abas_frame.pack(fill="x", pady=(0, 8))
        self._botoes_aba = {}
        self._construir_botao_aba("transferir", "Transferir")
        if self._pode_baixar:
            self._construir_botao_aba("baixar", "Baixar")

        # Aba Transferir: dados completos do bem (travados; "Editar" libera)
        # em cima, formulário de transferência embaixo.
        self._frame_transferir = ctk.CTkFrame(esquerda, fg_color="transparent")
        self._card_dados = self._construir_dados(self._frame_transferir)
        self._card_dados.pack(fill="x", pady=(0, 10))
        self._card_transferir = self._construir_form_transferir(self._frame_transferir)
        self._card_transferir.pack(fill="x")
        self._aviso_manutencao = self._construir_aviso_manutencao(self._frame_transferir)
        self._frame_baixar = self._construir_form_baixar(esquerda) if self._pode_baixar else None

        self._lbl_baixado = ctk.CTkLabel(
            esquerda, text="Bem baixado — operações de transferência, baixa e edição indisponíveis (RN-12).",
            text_color=COR_VERM, font=fonte(FONTE_CORPO), wraplength=420, justify="left")

        # ── Coluna direita: resumo + histórico ──────────────────────────────────
        direita = ctk.CTkFrame(corpo, fg_color="transparent")
        direita.grid(row=0, column=1, sticky="nsew")

        self._resumo_card = ctk.CTkFrame(direita, fg_color=COR_BRANCO, corner_radius=8,
                                         border_width=1, border_color=COR_CINZA_B)
        self._resumo_card.pack(fill="x", pady=(0, 14))
        self._construir_resumo(self._resumo_card)

        hist_card = ctk.CTkFrame(direita, fg_color=COR_BRANCO, corner_radius=8,
                                 border_width=1, border_color=COR_CINZA_B)
        hist_card.pack(fill="both", expand=True)
        ctk.CTkLabel(hist_card, text="HISTÓRICO · SOMENTE LEITURA", text_color=COR_PETROLEO,
                     font=fonte(FONTE_ROTULO, negrito=True)).pack(anchor="w", padx=14, pady=(12, 4))
        ctk.CTkFrame(hist_card, fg_color=COR_CINZA_B, height=1).pack(fill="x", padx=14, pady=(0, 6))
        self._historico_scroll = ctk.CTkScrollableFrame(hist_card, fg_color="transparent")
        self._historico_scroll.pack(fill="both", expand=True, padx=8, pady=(0, 10))

        self._mostrar_aba("transferir")

    def _construir_botao_aba(self, nome: str, texto: str):
        btn = ctk.CTkButton(self._abas_frame, text=texto, height=30, corner_radius=6,
                            fg_color="transparent", text_color=COR_PETROLEO,
                            border_width=1, border_color=COR_CINZA_B,
                            command=lambda: self._mostrar_aba(nome))
        btn.pack(side="left", padx=(0, 6))
        self._botoes_aba[nome] = btn

    def _construir_form_transferir(self, master) -> ctk.CTkFrame:
        card = ctk.CTkFrame(master, fg_color=COR_BRANCO, corner_radius=8,
                            border_width=1, border_color=COR_CINZA_B)

        grid = ctk.CTkFrame(card, fg_color="transparent")
        grid.pack(fill="x", padx=16, pady=(16, 8))
        grid.grid_columnconfigure((0, 1), weight=1)

        ctk.CTkLabel(grid, text="Localização atual", text_color=COR_TEXTO_SEC,
                     font=fonte(FONTE_ROTULO, negrito=True), anchor="w").grid(row=0, column=0, sticky="w")
        self._lbl_localizacao_atual = ctk.CTkLabel(grid, text="—", text_color=COR_TEXTO,
                                                    font=fonte(FONTE_CORPO), anchor="w")
        self._lbl_localizacao_atual.grid(row=1, column=0, sticky="w", pady=(4, 0))

        ctk.CTkLabel(grid, text="Nova localização*", text_color=COR_TEXTO_SEC,
                     font=fonte(FONTE_ROTULO, negrito=True), anchor="w").grid(row=0, column=1, sticky="w")
        self._opt_destino = ctk.CTkOptionMenu(grid, values=["Carregando..."], width=200, height=32,
                                              fg_color=COR_CINZA_E, button_color=COR_PETROLEO_M, text_color=COR_TEXTO)
        self._opt_destino.grid(row=1, column=1, sticky="ew", pady=(4, 0))

        ctk.CTkLabel(card, text="Motivo*", text_color=COR_TEXTO_SEC,
                     font=fonte(FONTE_ROTULO, negrito=True), anchor="w").pack(anchor="w", padx=16, pady=(10, 3))
        self._txt_motivo_transf = ctk.CTkTextbox(card, height=50, corner_radius=6, fg_color=COR_CINZA_E, text_color=COR_TEXTO)
        self._txt_motivo_transf.pack(fill="x", padx=16)
        ctk.CTkLabel(card, text="Fica no histórico permanente do bem e não pode ser editado depois.",
                     text_color=COR_TEXTO_AUX, font=fonte(FONTE_AUX), anchor="w").pack(anchor="w", padx=16, pady=(2, 12))

        rodape = ctk.CTkFrame(card, fg_color="transparent")
        rodape.pack(fill="x", padx=16, pady=(0, 16))
        ctk.CTkButton(rodape, text="Confirmar transferência", width=200, height=34,
                      fg_color=COR_PETROLEO_M, text_color=COR_BRANCO, hover_color=COR_PETROLEO,
                      command=self._confirmar_transferencia).pack(side="right")
        return card

    def _construir_form_baixar(self, master) -> ctk.CTkFrame:
        card = ctk.CTkFrame(master, fg_color=COR_BRANCO, corner_radius=8,
                            border_width=1, border_color=COR_VERM_BORDA_SUAVE)

        alerta = ctk.CTkFrame(card, fg_color=COR_VERM_BG, corner_radius=6)
        alerta.pack(fill="x", padx=16, pady=(16, 10))
        ctk.CTkLabel(alerta, text="A baixa é irreversível pela interface. O bem sai do escopo de "
                                  "inventários futuros e permanece consultável apenas para auditoria.",
                     text_color=COR_VERM_H, font=fonte(FONTE_AUX), wraplength=380,
                     justify="left").pack(padx=10, pady=8, anchor="w")

        grid = ctk.CTkFrame(card, fg_color="transparent")
        grid.pack(fill="x", padx=16, pady=(0, 8))
        grid.grid_columnconfigure((0, 1, 2), weight=1, minsize=120)

        ctk.CTkLabel(grid, text="Motivo*", text_color=COR_TEXTO_SEC,
                     font=fonte(FONTE_ROTULO, negrito=True), anchor="w").grid(row=0, column=0, sticky="nw", pady=(0,3))
        self._opt_motivo_baixa = ctk.CTkOptionMenu(grid, values=list(_MOTIVOS_BAIXA.keys()),
                                                    width=140, height=32, fg_color=COR_CINZA_E,
                                                    button_color=COR_PETROLEO_M,text_color=COR_TEXTO)
        self._opt_motivo_baixa.grid(row=0, column=0, sticky="sw", pady=(4, 0), padx=(0,8))

        self._campo_data_baixa = Campo(grid, "Data da baixa", largura=60, placeholder="dd/mm/aaaa")
        self._campo_data_baixa.grid(row=0, column=1, rowspan=2, sticky="ew", padx=(0, 8))
        self._campo_data_baixa.set(date.today().strftime("%d/%m/%Y"))

        self._campo_documento = Campo(grid, "Referência (ata/termo/processo)", largura=140)
        self._campo_documento.grid(row=0, column=2, rowspan=2, sticky="ew")

        grid2 = ctk.CTkFrame(card, fg_color="transparent")
        grid2.pack(fill="x", padx=16, pady=(8, 0))
        grid2.grid_columnconfigure((0, 1), weight=1)

        self._campo_mtr = Campo(grid2, "Número MTR", largura=140)
        self._campo_mtr.grid(row=0, column=0, sticky="ew", padx=(0, 8))

        self._campo_laudo = Campo(grid2, "Número do laudo", largura=140)
        self._campo_laudo.grid(row=0, column=1, sticky="ew")

        anexo_frame = ctk.CTkFrame(card, fg_color=COR_CINZA_E, corner_radius=6)
        anexo_frame.pack(fill="x", padx=16, pady=(12, 8))
        ctk.CTkLabel(anexo_frame, text="Anexo em PDF*", text_color=COR_TEXTO_SEC,
                     font=fonte(FONTE_ROTULO, negrito=True), anchor="w").pack(anchor="w", padx=10, pady=(8, 4))
        linha_anexo = ctk.CTkFrame(anexo_frame, fg_color="transparent")
        linha_anexo.pack(fill="x", padx=10, pady=(0, 10))
        ctk.CTkButton(linha_anexo, text="Selecionar arquivo…", width=140, height=28,
                      fg_color=COR_BRANCO, text_color=COR_TEXTO,
                      border_width=1, border_color=COR_CINZA_B, hover_color=COR_CINZA_E,
                      font=fonte(FONTE_CORPO), command=self._selecionar_anexo_pdf).pack(side="left")
        self._lbl_anexo = ctk.CTkLabel(linha_anexo, text="Nenhum arquivo selecionado.",
                                       text_color=COR_TEXTO_AUX, font=fonte(FONTE_AUX))
        self._lbl_anexo.pack(side="left", padx=10)

        rodape = ctk.CTkFrame(card, fg_color="transparent")
        rodape.pack(fill="x", padx=16, pady=(8, 16))
        ctk.CTkButton(rodape, text="Registrar baixa", width=160, height=34,
                      fg_color=COR_BRANCO, text_color=COR_VERM,
                      border_width=1, border_color=COR_VERM_BORDA_SUAVE, hover_color=COR_VERM_BG,
                      command=self._confirmar_baixa).pack(side="right")
        return card

    def _construir_dados(self, master) -> ctk.CTkFrame:
        """Dados completos do bem. Ficam travados; "Editar" libera e mostra Cancelar/Salvar."""
        card = ctk.CTkFrame(master, fg_color=COR_BRANCO, corner_radius=8,
                            border_width=1, border_color=COR_CINZA_B)
        topo = ctk.CTkFrame(card, fg_color="transparent")
        topo.pack(fill="x", padx=16, pady=(14, 6))
        ctk.CTkLabel(topo, text="Dados do bem", text_color=COR_PETROLEO,
                     font=fonte(FONTE_SECAO, negrito=True)).pack(side="left")
        self._botoes_dados = ctk.CTkFrame(topo, fg_color="transparent")
        self._botoes_dados.pack(side="right")
        self._btn_editar = ctk.CTkButton(
            self._botoes_dados, text="Editar", width=90, height=ALTURA_CONTROLE,
            fg_color=COR_BRANCO, text_color=COR_PETROLEO, border_width=1, border_color=COR_PETROLEO,
            hover_color=COR_PETROLEO_L, font=fonte(FONTE_CORPO, negrito=True),
            command=lambda: self._definir_edicao(True))
        self._btn_cancelar = ctk.CTkButton(
            self._botoes_dados, text="Cancelar", width=90, height=ALTURA_CONTROLE,
            fg_color=COR_BRANCO, text_color=COR_TEXTO, border_width=1, border_color=COR_CINZA_B,
            hover_color=COR_CINZA_E, font=fonte(FONTE_CORPO), command=self._cancelar_edicao)
        self._btn_salvar = ctk.CTkButton(
            self._botoes_dados, text="Salvar", width=90, height=ALTURA_CONTROLE,
            fg_color=COR_PETROLEO_M, text_color=COR_BRANCO, hover_color=COR_PETROLEO,
            font=fonte(FONTE_CORPO, negrito=True), command=self._confirmar_edicao)

        def rotulo(pai, texto):
            ctk.CTkLabel(pai, text=texto, text_color=COR_TEXTO_SEC, font=fonte(FONTE_ROTULO, negrito=True),
                         anchor="w").pack(fill="x", padx=16, pady=(6, 3))

        rotulo(card, "Descrição*")
        self._txt_descricao = ctk.CTkTextbox(card, height=52, corner_radius=6, wrap="word",
                                             font=fonte(FONTE_CORPO), text_color=COR_TEXTO)
        self._txt_descricao.pack(fill="x", padx=16)

        grid = ctk.CTkFrame(card, fg_color="transparent")
        grid.pack(fill="x", padx=16, pady=(8, 0))
        grid.grid_columnconfigure((0, 1), weight=1, uniform="dados")
        self._campo_marca = Campo(grid, "Marca / modelo", largura=120)
        self._campo_marca.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        self._campo_nf = Campo(grid, "Nota fiscal", largura=120)
        self._campo_nf.grid(row=0, column=1, sticky="ew")
        self._campo_data_aq = Campo(grid, "Data de aquisição", placeholder="dd/mm/aaaa", largura=120)
        self._campo_data_aq.grid(row=1, column=0, sticky="ew", padx=(0, 8))
        self._campo_valor = Campo(grid, "Valor de aquisição (R$)", placeholder="0,00", largura=120)
        self._campo_valor.grid(row=1, column=1, sticky="ew")

        rotulo(card, "Comentários")
        self._txt_observacao = ctk.CTkTextbox(card, height=64, corner_radius=6, wrap="word",
                                              font=fonte(FONTE_CORPO), text_color=COR_TEXTO)
        self._txt_observacao.pack(fill="x", padx=16, pady=(0, 6))
        ctk.CTkLabel(card, text="Mudança de lotação é feita abaixo, em Transferir — editar não move o bem.",
                     text_color=COR_TEXTO_AUX, font=fonte(FONTE_AUX), anchor="w"
                     ).pack(fill="x", padx=16, pady=(0, 14))
        return card

    def _definir_edicao(self, editando: bool):
        """Trava/destrava os campos do cartão de dados e troca os botões do cabeçalho."""
        self._editando = editando
        estado = "normal" if editando else "disabled"
        fundo = COR_CINZA_E if editando else COR_BRANCO
        borda = 2 if editando else 0
        for caixa in (self._txt_descricao, self._txt_observacao):
            caixa.configure(state=estado, fg_color=fundo, border_width=borda)
        for campo in (self._campo_marca, self._campo_nf, self._campo_data_aq, self._campo_valor):
            campo._widget.configure(state=estado, fg_color=fundo, border_width=borda)
        for b in (self._btn_editar, self._btn_cancelar, self._btn_salvar):
            b.pack_forget()
        baixado = self._bem is not None and self._bem.situacao.value == "baixado"
        if editando:
            self._btn_cancelar.pack(side="left", padx=(0, 6))
            self._btn_salvar.pack(side="left")
            self._txt_descricao.focus_set()
        elif not baixado:
            self._btn_editar.pack(side="left")

    def _preencher_dados(self):
        """Preenche o cartão a partir do bem (destrava para escrever e trava de novo)."""
        self._definir_edicao(True)
        bem = self._bem
        self._txt_descricao.delete("1.0", "end")
        self._txt_descricao.insert("1.0", bem.descricao)
        self._campo_marca.set(bem.marca_modelo or "")
        self._campo_nf.set(bem.nota_fiscal or "")
        self._campo_data_aq.set(bem.data_aquisicao.strftime("%d/%m/%Y") if bem.data_aquisicao else "")
        self._campo_valor.set(f"{bem.valor_aquisicao:.2f}".replace(".", ",")
                              if bem.valor_aquisicao is not None else "")
        self._txt_observacao.delete("1.0", "end")
        if bem.observacao:
            self._txt_observacao.insert("1.0", bem.observacao)
        for campo in (self._campo_marca, self._campo_nf, self._campo_data_aq, self._campo_valor):
            campo.erro("")
        self._definir_edicao(False)

    def _cancelar_edicao(self):
        self._preencher_dados()
        self._valores_iniciais = self._valores_formulario()

    def _construir_aviso_manutencao(self, master) -> ctk.CTkFrame:
        """No lugar do formulário de transferência enquanto o bem está fora em manutenção."""
        card = ctk.CTkFrame(master, fg_color=COR_AMBER_BG, corner_radius=8)
        self._lbl_aviso_manutencao = ctk.CTkLabel(card, text="", text_color=COR_AMBER_T, font=fonte(FONTE_CORPO),
                                                  justify="left", anchor="w", wraplength=460)
        self._lbl_aviso_manutencao.pack(fill="x", padx=16, pady=(14, 8))
        ctk.CTkButton(card, text="Registrar retorno", height=ALTURA_CONTROLE,
                      fg_color=COR_AMBER_T, text_color=COR_BRANCO, hover_color=COR_AMBER_H,
                      font=fonte(FONTE_CORPO, negrito=True),
                      command=self._abrir_historico_manutencao).pack(anchor="e", padx=16, pady=(0, 14))
        return card

    def _construir_resumo(self, master):
        topo = ctk.CTkFrame(master, fg_color="transparent")
        topo.pack(fill="x", padx=16, pady=(14, 4))
        self._lbl_tombo_resumo = ctk.CTkLabel(topo, text="—", text_color=COR_PETROLEO,
                                              font=fonte(FONTE_SECAO, negrito=True, mono=True))
        self._lbl_tombo_resumo.pack(side="left")
        self._lbl_situacao_resumo = ctk.CTkLabel(topo, text="", corner_radius=6, padx=8, pady=2,
                                                 font=fonte(FONTE_ROTULO, negrito=True))
        self._lbl_situacao_resumo.pack(side="left", padx=8)

        self._lbl_desc_resumo = ctk.CTkLabel(master, text="", text_color=COR_TEXTO,
                                             font=fonte(FONTE_CORPO, negrito=True), anchor="w")
        self._lbl_desc_resumo.pack(fill="x", padx=16, pady=(0, 10))

        self._linhas_resumo_frame = ctk.CTkFrame(master, fg_color="transparent")
        self._linhas_resumo_frame.pack(fill="x", padx=16, pady=(0, 14))

        self._btn_manutencao = ctk.CTkButton(
            master, text="Manutenção", height=ALTURA_CONTROLE,
            fg_color=COR_BRANCO, text_color=COR_PETROLEO_T,
            border_width=1, border_color=COR_CINZA_B,
            hover_color=COR_CINZA_E, font=fonte(FONTE_CORPO),
            command=self._abrir_historico_manutencao)
        self._btn_manutencao.pack(fill="x", padx=16, pady=(0, 14))

    def _mostrar_aba(self, nome: str):
        if self._bem and self._bem.situacao.value == "baixado":
            return
        self._aba_atual = nome
        for aba, btn in self._botoes_aba.items():
            ativo = aba == nome
            btn.configure(fg_color=COR_BRANCO if ativo else COR_CINZA_B,
                          text_color=COR_PETROLEO, border_color=COR_CINZA_B if ativo else COR_CINZA_E,
                          font=fonte(FONTE_CORPO, negrito=ativo))

        for frame in (self._frame_transferir, self._frame_baixar):
            if frame:
                frame.pack_forget()

        alvo = {"transferir": self._frame_transferir, "baixar": self._frame_baixar}.get(nome)
        if alvo:
            alvo.pack(fill="x")

    # ── Dados ─────────────────────────────────────────────────────────────────

    def _carregar(self):
        # As 5 chamadas ao serviço desta abertura leem o usuário uma vez só.
        with self._servico.mesma_autorizacao():
            self._carregar_ficha()

    def _carregar_ficha(self):
        try:
            self._bem = self._servico.obter_bem(self._usuario.id, self._bem_id)
            self._localizacoes = self._servico.listar_localizacoes(self._usuario.id)
        except PatrimonioError as exc:
            logger.error("Erro ao carregar bem %s: %s", self._bem_id, exc)
            self._banner.erro(str(exc))
            return

        try:
            historico_manut = self._servico.historico_manutencao(self._usuario.id, self._bem_id)
            self._ultima_manutencao = historico_manut[-1].data_manutencao if historico_manut else None
            self._saida_manutencao = self._servico.saida_manutencao_aberta(self._usuario.id, self._bem_id)
        except PatrimonioError:
            self._ultima_manutencao = None
            self._saida_manutencao = None

        self._lbl_titulo.configure(text=f"{self._bem.tombo} — {self._bem.descricao}")
        self._preencher_resumo()
        self._preencher_historico()
        self._preencher_dados()

        if self._bem.situacao.value == "baixado":
            # Só leitura: dados do bem (sem Editar) e informações da baixa.
            self._abas_frame.pack_forget()
            self._card_transferir.pack_forget()
            self._aviso_manutencao.pack_forget()
            if self._frame_baixar:
                self._frame_baixar.pack_forget()
            self._frame_transferir.pack(fill="x")
            self._lbl_baixado.pack(anchor="w", pady=(0, 12), before=self._frame_transferir)
            self._mostrar_info_baixa()
            self._valores_iniciais = self._valores_formulario()
            return

        # Em manutenção (fora da clínica): sem transferência — aviso com o retorno.
        if self._bem.situacao.value == "em_manutencao":
            desde = formatar(self._saida_manutencao.data_hora, "%d/%m/%Y") if self._saida_manutencao else "—"
            texto = f"Fora da clínica, em manutenção, desde {desde}. A transferência fica bloqueada até o retorno."
            if self._saida_manutencao and self._saida_manutencao.motivo:
                texto += f"\n{self._saida_manutencao.motivo}"
            self._lbl_aviso_manutencao.configure(text=texto)
            self._card_transferir.pack_forget()
            self._aviso_manutencao.pack(fill="x")
        else:
            self._aviso_manutencao.pack_forget()
            self._card_transferir.pack(fill="x")

        # Combo de destino: todas as localizações, exceto a atual.
        labels_destino = [loc.nome_completo for loc in self._localizacoes if loc.id != self._bem.localizacao_id]
        self._opt_destino.configure(values=labels_destino or ["Nenhuma outra localização"])
        if labels_destino:
            self._opt_destino.set(labels_destino[0])
        self._lbl_localizacao_atual.configure(
            text=self._bem.localizacao.nome_completo if self._bem.localizacao else "—")

        # Limpa SEMPRE: _carregar roda de novo depois de cada ação, e o motivo
        # da transferência ficava no campo depois de gravar.
        self._txt_motivo_transf.delete("1.0", "end")
        self._valores_iniciais = self._valores_formulario()

    def _valores_formulario(self) -> tuple:
        valores = [self._txt_motivo_transf.get("1.0", "end").strip(),
                   self._txt_descricao.get("1.0", "end").strip(), self._campo_marca.get(), self._campo_data_aq.get(),
                   self._campo_valor.get(), self._campo_nf.get(),
                   self._txt_observacao.get("1.0", "end").strip()]
        if self._frame_baixar:
            valores += [self._campo_data_baixa.get(), self._campo_documento.get(),
                        self._campo_mtr.get(), self._campo_laudo.get(), self._anexo_nome or ""]
        return tuple(valores)

    def tem_alteracoes(self) -> bool:
        """True se há dados digitados e ainda não gravados (o app pergunta antes de voltar)."""
        return self._valores_iniciais is not None and self._valores_formulario() != self._valores_iniciais

    def tratar_escape(self) -> bool:
        """Esc fecha o painel de histórico de manutenção, se aberto."""
        if self._painel_manutencao is not None:
            self._fechar_historico_manutencao()
            return True
        return False

    def _preencher_resumo(self):
        bem = self._bem
        self._lbl_tombo_resumo.configure(text=bem.tombo)
        situacao_label = _SITUACAO_LABEL.get(bem.situacao.value, bem.situacao.value)
        fg, tc = _SITUACAO_COR.get(situacao_label, (COR_NEUTRO_BG, COR_TEXTO_SEC))
        self._lbl_situacao_resumo.configure(text=situacao_label, fg_color=fg, text_color=tc)
        self._lbl_desc_resumo.configure(text=bem.descricao)

        for w in self._linhas_resumo_frame.winfo_children():
            w.destroy()

        linhas = [
            ("Marca / modelo", bem.marca_modelo or "—"),
            ("Localização", bem.localizacao.nome_completo if bem.localizacao else "—"),
            ("Aquisição", bem.data_aquisicao.strftime("%d/%m/%Y") if bem.data_aquisicao else "—"),
            ("Valor", f"R$ {bem.valor_aquisicao:.2f}" if bem.valor_aquisicao is not None else "—"),
            ("Nota fiscal", bem.nota_fiscal or "—"),
            ("Última manutenção",
             self._ultima_manutencao.strftime("%d/%m/%Y") if self._ultima_manutencao else "Nunca"),
        ]
        situacao = bem.situacao.value
        if situacao == "em_manutencao":
            linhas.append(("Fora desde", formatar(self._saida_manutencao.data_hora, "%d/%m/%Y")
                           if self._saida_manutencao else "—"))
            self._btn_manutencao.configure(text="Registrar retorno da manutenção", fg_color=COR_AMBER_T,
                                           text_color=COR_BRANCO, hover_color=COR_AMBER_H, border_color=COR_AMBER_T)
        else:
            texto = "Histórico de manutenção" if situacao == "baixado" else "Manutenção — histórico e saída"
            self._btn_manutencao.configure(text=texto, fg_color=COR_BRANCO, text_color=COR_PETROLEO_T,
                                           hover_color=COR_CINZA_E, border_color=COR_CINZA_B)
        for i, (k, v) in enumerate(linhas):
            linha = ctk.CTkFrame(self._linhas_resumo_frame, fg_color="transparent")
            linha.pack(fill="x", pady=3)
            if i > 0:
                ctk.CTkFrame(self._linhas_resumo_frame, fg_color=COR_CINZA_E, height=1).pack(fill="x")
            ctk.CTkLabel(linha, text=k, text_color=COR_TEXTO_AUX, font=fonte(FONTE_AUX),
                         width=140, anchor="w").pack(side="left")
            ctk.CTkLabel(linha, text=v, text_color=COR_TEXTO, font=fonte(FONTE_CORPO),
                         anchor="w", justify="left", wraplength=240).pack(side="left", fill="x", expand=True)

    def _preencher_historico(self):
        """Linha do tempo: movimentações (inclusive saída/retorno de manutenção) e manutenções."""
        for w in self._historico_scroll.winfo_children():
            w.destroy()

        try:
            eventos = self._servico.historico_completo(self._usuario.id, self._bem_id)
        except PatrimonioError as exc:
            self._banner.erro(str(exc))
            return

        if not eventos:
            ctk.CTkLabel(self._historico_scroll, text="Sem movimentações registradas.",
                        text_color=COR_TEXTO_AUX, font=fonte(FONTE_AUX)).pack(pady=12)
            return

        for e in reversed(eventos):
            item = ctk.CTkFrame(self._historico_scroll, fg_color="transparent")
            item.pack(fill="x", pady=4, padx=6)
            cor = COR_AMBER_T if e.tipo in ("manutencao", "saida_manutencao", "retorno_manutencao") else COR_TEXTO
            ctk.CTkLabel(item, text=e.titulo, text_color=cor,
                         font=fonte(FONTE_ROTULO, negrito=True), anchor="w").pack(fill="x")
            quando = formatar(e.quando, "%d/%m/%Y" if e.so_data else "%d/%m/%Y %H:%M")
            partes = [f"{quando} · {e.usuario}"] + ([e.detalhe] if e.detalhe else [])
            ctk.CTkLabel(item, text="\n".join(partes), text_color=COR_TEXTO_AUX,
                         font=fonte(FONTE_AUX), anchor="w", justify="left", wraplength=320).pack(fill="x")
            ctk.CTkFrame(self._historico_scroll, fg_color=COR_CINZA_E, height=1).pack(fill="x", padx=6, pady=(4, 0))

    # ── Ações ─────────────────────────────────────────────────────────────────

    def _confirmar_transferencia(self):
        loc_label = self._opt_destino.get()
        destino = next((loc for loc in self._localizacoes if loc.nome_completo == loc_label), None)
        motivo = self._txt_motivo_transf.get("1.0", "end").strip()

        if not destino:
            self._banner.erro("Selecione uma localização de destino válida.")
            return
        if not motivo:
            self._banner.erro("Motivo é obrigatório.")
            return

        try:
            self._servico.transferir_bem(self._bem_id, destino.id, motivo, usuario_id=self._usuario.id)
            self._banner.sucesso("Bem transferido com sucesso.")
            self._carregar()
        except PatrimonioError as exc:
            self._banner.erro(str(exc))
        except Exception as exc:
            logger.error("Erro ao transferir bem: %s", exc)
            self._banner.erro(f"Erro ao transferir: {exc}")

    def _selecionar_anexo_pdf(self):
        caminho = filedialog.askopenfilename(
            title="Selecionar anexo da baixa", filetypes=[("PDF", "*.pdf")])
        if not caminho:
            return
        try:
            with open(caminho, "rb") as f:
                self._anexo_bytes = f.read()
            self._anexo_nome = os.path.basename(caminho)
            self._lbl_anexo.configure(text=self._anexo_nome, text_color=COR_TEXTO)
        except OSError as exc:
            self._banner.erro(f"Erro ao ler arquivo: {exc}")

    def _confirmar_baixa(self):
        motivo = _MOTIVOS_BAIXA.get(self._opt_motivo_baixa.get())
        data_texto = self._campo_data_baixa.get()

        try:
            data_baixa = datetime.strptime(data_texto, "%d/%m/%Y").date()
        except ValueError:
            self._banner.erro("Data da baixa inválida. Use dd/mm/aaaa.")
            return

        dados = DadosBaixa(
            motivo=motivo,
            data_baixa=data_baixa,
            anexo_conteudo=self._anexo_bytes or b"",
            anexo_nome=self._anexo_nome or "",
            numero_mtr=self._campo_mtr.get() or None,
            numero_laudo=self._campo_laudo.get() or None,
            documento=self._campo_documento.get() or None,
        )

        try:
            self._servico.baixar_bem(self._bem_id, dados, usuario_id=self._usuario.id)
            self._banner.sucesso("Baixa registrada com sucesso.")
            self._carregar()
        except (AnexoObrigatorioError, AnexoInvalidoError, AnexoExcedidoError, PatrimonioError) as exc:
            self._banner.erro(str(exc))
        except Exception as exc:
            logger.error("Erro ao baixar bem: %s", exc)
            self._banner.erro(f"Erro ao baixar: {exc}")

    def _mostrar_info_baixa(self):
        if self._card_baixa_info:
            self._card_baixa_info.destroy()
            self._card_baixa_info = None

        try:
            baixa = self._servico.obter_baixa(self._usuario.id, self._bem_id)
        except PatrimonioError as exc:
            self._banner.erro(str(exc))
            return

        card = ctk.CTkFrame(self._esquerda, fg_color=COR_BRANCO, corner_radius=8,
                            border_width=1, border_color=COR_CINZA_B)
        card.pack(fill="x", pady=(0, 12))

        motivo_label = next((k for k, v in _MOTIVOS_BAIXA.items() if v == baixa.motivo.value), baixa.motivo.value)
        linhas = [
            ("Motivo", motivo_label),
            ("Data da baixa", baixa.data_baixa.strftime("%d/%m/%Y")),
            ("Número MTR", baixa.numero_mtr or "—"),
            ("Número do laudo", baixa.numero_laudo or "—"),
            ("Referência", baixa.documento or "—"),
        ]
        for k, v in linhas:
            linha = ctk.CTkFrame(card, fg_color="transparent")
            linha.pack(fill="x", padx=16, pady=3)
            ctk.CTkLabel(linha, text=k, text_color=COR_TEXTO_AUX, font=fonte(FONTE_AUX),
                         width=120, anchor="w").pack(side="left")
            ctk.CTkLabel(linha, text=v, text_color=COR_TEXTO, font=fonte(FONTE_AUX),
                         anchor="w").pack(side="left")

        botoes_doc = ctk.CTkFrame(card, fg_color="transparent")
        botoes_doc.pack(fill="x", padx=16, pady=(8, 16))
        ctk.CTkButton(botoes_doc, text="Visualizar documento", height=30,
                      fg_color=COR_PETROLEO_M, text_color=COR_BRANCO, hover_color=COR_PETROLEO,
                      font=fonte(FONTE_CORPO),
                      command=self._visualizar_documento_pdf).pack(side="left", fill="x", expand=True, padx=(0, 6))
        ctk.CTkButton(botoes_doc, text="Baixar (PDF)", height=30,
                      fg_color=COR_BRANCO, text_color=COR_PETROLEO_M,
                      border_width=1, border_color=COR_CINZA_B, hover_color=COR_CINZA_E,
                      font=fonte(FONTE_CORPO),
                      command=self._baixar_documento_pdf).pack(side="left", fill="x", expand=True, padx=(6, 0))

        self._card_baixa_info = card

    def _visualizar_documento_pdf(self):
        # Abre no visualizador padrão do Windows — sem depender de biblioteca
        # nova para renderizar PDF dentro da janela do SCE. Mesmo padrão de
        # arquivo temporário já usado em XlsxBuilder para relatórios.
        try:
            documento = self._servico.obter_documento_baixa(self._usuario.id, self._bem_id)
        except PatrimonioError as exc:
            self._banner.erro(str(exc))
            return

        try:
            pasta_tmp = Path(tempfile.gettempdir()) / "SCU-Uronefrologia" / "patrimonio"
            pasta_tmp.mkdir(exist_ok=True, parents=True)
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            caminho_tmp = pasta_tmp / f"baixa_{self._bem.tombo}_{ts}.pdf"
            caminho_tmp.write_bytes(documento.conteudo)
            os.startfile(caminho_tmp)
        except OSError as exc:
            logger.error("Erro ao abrir documento de baixa: %s", exc)
            self._banner.erro(f"Erro ao abrir documento: {exc}")

    def _baixar_documento_pdf(self):
        try:
            documento = self._servico.obter_documento_baixa(self._usuario.id, self._bem_id)
        except PatrimonioError as exc:
            self._banner.erro(str(exc))
            return

        destino = filedialog.asksaveasfilename(
            defaultextension=".pdf", filetypes=[("PDF", "*.pdf")],
            initialfile=documento.nome_original)
        if not destino:
            return
        try:
            with open(destino, "wb") as f:
                f.write(documento.conteudo)
            self._banner.sucesso("Documento salvo com sucesso.")
        except OSError as exc:
            self._banner.erro(f"Erro ao salvar arquivo: {exc}")

    def _abrir_historico_manutencao(self):
        if not self._bem:
            return
        if self._painel_manutencao:
            self._painel_manutencao.destroy()
        self._painel_manutencao = PainelHistoricoManutencao(
            self, servico=self._servico, usuario=self._usuario, bem=self._bem,
            on_fechar=self._fechar_historico_manutencao)
        self._painel_manutencao.place(relx=0.5, rely=0.5, anchor="center", relwidth=0.6, relheight=0.94)

    def _fechar_historico_manutencao(self):
        if self._painel_manutencao:
            self._painel_manutencao.destroy()
            self._painel_manutencao = None
        self._carregar()

    def limpar_memoria(self):
        """Chamado pelo app.py ao sair da tela — fecha painéis flutuantes abertos."""
        if self._painel_manutencao:
            self._painel_manutencao.destroy()
            self._painel_manutencao = None

    def _confirmar_edicao(self):
        descricao = self._txt_descricao.get("1.0", "end").strip()
        observacao = self._txt_observacao.get("1.0", "end").strip()
        if not descricao:
            self._banner.erro("A descrição é obrigatória.")
            return
        if len(descricao) > 160:
            self._banner.erro(f"A descrição tem {len(descricao)} caracteres; o limite é 160.")
            return
        if len(observacao) > 500:
            self._banner.erro(f"Os comentários têm {len(observacao)} caracteres; o limite é 500.")
            return
        if self._campo_data_aq.get() and self._parse_data(self._campo_data_aq.get()) is None:
            self._campo_data_aq.erro("Data inválida. Use dd/mm/aaaa.")
            return
        if self._campo_valor.get() and self._parse_valor(self._campo_valor.get()) is None:
            self._campo_valor.erro("Valor inválido. Ex.: 1.250,00")
            return

        dados = DadosBem(
            descricao=descricao,
            localizacao_id=self._bem.localizacao_id,
            marca_modelo=self._campo_marca.get() or None,
            data_aquisicao=self._parse_data(self._campo_data_aq.get()),
            valor_aquisicao=self._parse_valor(self._campo_valor.get()),
            nota_fiscal=self._campo_nf.get() or None,
            observacao=observacao or None,
        )

        try:
            self._servico.editar_bem(self._bem_id, dados, usuario_id=self._usuario.id)
            self._banner.sucesso("Dados atualizados com sucesso.")
            self._carregar()
        except PatrimonioError as exc:
            self._banner.erro(str(exc))
        except Exception as exc:
            logger.error("Erro ao editar bem: %s", exc)
            self._banner.erro(f"Erro ao salvar: {exc}")

    @staticmethod
    def _parse_data(texto: str):
        if not texto:
            return None
        try:
            return datetime.strptime(texto, "%d/%m/%Y").date()
        except ValueError:
            return None

    @staticmethod
    def _parse_valor(texto: str):
        if not texto:
            return None
        from decimal import Decimal, InvalidOperation
        try:
            return Decimal(texto.replace(".", "").replace(",", "."))
        except InvalidOperation:
            return None
