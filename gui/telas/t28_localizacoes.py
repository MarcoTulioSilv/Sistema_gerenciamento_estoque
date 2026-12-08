"""
gui.telas.t28_localizacoes.py
Tela T-28 — Cadastro de localizações (MOD-07, RF-27) — exclusiva do perfil TI.
"""
import logging
from tkinter import messagebox

import customtkinter as ctk

from gui.componentes.form_widgets import Campo, SecaoFormulario, FeedbackBanner
from gui.componentes.tabela_scroll import TabelaScroll
from Modulo_07_patrimonio import PatrimonioService, PatrimonioError, LocalizacaoEmUsoError

logger = logging.getLogger(__name__)

from gui.componentes.tema import (
    COR_VERM_H,
    ALTURA_BOTAO_LINHA,
    FONTE_ROTULO,
    ALTURA_CONTROLE,
    FONTE_TITULO,
    ALTURA_TOPBAR, COR_BRANCO, COR_CINZA_B, COR_CINZA_E, COR_NEUTRO_BG, COR_PETROLEO,
    COR_PETROLEO_M, COR_TEXTO, COR_TEXTO_AUX, COR_TEXTO_SEC, COR_VERDE_BG, COR_VERDE_T,
    COR_VERM, FONTE_CORPO, FONTE_SECAO, fonte,
)

# (título, largura mínima, peso) — ver TabelaScroll.definir_colunas.
_COLUNAS = [
    ("Setor",       130, 2),
    ("Sala",        130, 2),
    ("Descrição",   180, 4),
    ("Situação",    100, 0),
    ("Bens ativos", 110, 0),
    ("Ações",       180, 0),
]


class TelaLocalizacoes(ctk.CTkFrame):
    """T-28 — cadastro, edição e desativação de localizações (RF-27), exclusiva do TI."""

    def __init__(self, master, usuario, on_navigate):
        super().__init__(master, fg_color=COR_CINZA_E, corner_radius=0)
        self._usuario = usuario
        self._on_navigate = on_navigate
        self._servico = PatrimonioService()
        self._localizacoes = []  # list[tuple[Localizacao, int]]
        self._painel_edicao = None
        self._construir()
        self._carregar()

    # ── Construção ────────────────────────────────────────────────────────────

    def _construir(self):
        topbar = ctk.CTkFrame(self, fg_color=COR_BRANCO, height=ALTURA_TOPBAR, corner_radius=0)
        topbar.pack(fill="x")
        topbar.pack_propagate(False)
        ctk.CTkLabel(topbar, text="Localizações", font=fonte(FONTE_TITULO, negrito=True),
                     text_color=COR_PETROLEO).pack(side="left", padx=16, pady=10)
        ctk.CTkButton(topbar, text="+ Nova localização", height=ALTURA_CONTROLE,
                      fg_color=COR_PETROLEO_M, text_color=COR_BRANCO, hover_color=COR_PETROLEO,
                      font=fonte(FONTE_CORPO, negrito=True),
                      command=self._abrir_novo).pack(side="right", padx=16)

        self._banner = FeedbackBanner(self)
        self._banner.pack(fill="x", padx=16, pady=(8, 0))

        # Cabeçalho e linhas na MESMA grade (TabelaScroll): alinhamento
        # garantido e colunas proporcionais à largura disponível.
        self._tabela = TabelaScroll(self, fg_color_grade=COR_BRANCO,
                                    border_width=1, border_color=COR_CINZA_B, corner_radius=0)
        self._tabela.pack(fill="both", expand=True, padx=16, pady=(10, 16))
        self._tabela.definir_colunas([(m, p) for _, m, p in _COLUNAS], padx=0)
        for col, (txt, _, _) in enumerate(_COLUNAS):
            ancora = "w" if col < 3 else "center"
            ctk.CTkLabel(self._tabela.grade, text=txt.upper(), text_color=COR_TEXTO_AUX,
                         font=fonte(FONTE_ROTULO, negrito=True), padx=8, anchor=ancora,
                         ).grid(row=0, column=col, pady=8, sticky="ew")

    # ── Dados ─────────────────────────────────────────────────────────────────

    def _carregar(self):
        try:
            self._localizacoes = self._servico.listar_localizacoes_com_contagem(
                self._usuario.id, apenas_ativas=False)
        except PatrimonioError as exc:
            logger.error("Erro ao carregar localizações: %s", exc)
            self._banner.erro(str(exc))
            return
        self._renderizar()

    def _renderizar(self):
        self._tabela.limpar_linhas(a_partir_da_row=1)
        grade = self._tabela.grade

        if not self._localizacoes:
            ctk.CTkLabel(grade, text="Nenhuma localização cadastrada.", font=fonte(FONTE_CORPO),
                         text_color=COR_TEXTO_AUX).grid(row=1, column=0, columnspan=len(_COLUNAS), pady=24)
            return

        for i, (loc, total_ativos) in enumerate(self._localizacoes):
            row = i + 1
            bg = COR_BRANCO if i % 2 == 0 else COR_CINZA_E

            for col, val in enumerate((loc.setor, loc.sala, loc.descricao or "—")):
                ctk.CTkLabel(grade, text=val, text_color=COR_TEXTO, font=fonte(FONTE_CORPO),
                             fg_color="transparent", bg_color=bg, padx=8, anchor="w", justify="left",
                             height=ALTURA_CONTROLE, wraplength=self._tabela.largura_texto(col),
                             ).grid(row=row, column=col, sticky="nsew")

            fg_s, tc_s = (COR_VERDE_BG, COR_VERDE_T) if loc.ativo else (COR_NEUTRO_BG, COR_TEXTO_SEC)
            celula = ctk.CTkFrame(grade, fg_color=bg, corner_radius=0)
            celula.grid(row=row, column=3, sticky="nsew")
            ctk.CTkLabel(celula, text="Ativa" if loc.ativo else "Inativa",
                         fg_color=fg_s, text_color=tc_s, font=fonte(FONTE_ROTULO, negrito=True),
                         corner_radius=6, padx=8, height=24).pack(expand=True)

            ctk.CTkLabel(grade, text=str(total_ativos), text_color=COR_TEXTO,
                         font=fonte(FONTE_CORPO), fg_color="transparent", bg_color=bg, anchor="center",
                         ).grid(row=row, column=4, sticky="nsew")

            acoes = ctk.CTkFrame(grade, fg_color=bg, corner_radius=0)
            acoes.grid(row=row, column=5, sticky="nsew")
            caixa = ctk.CTkFrame(acoes, fg_color="transparent")
            caixa.pack(expand=True, pady=4)
            ctk.CTkButton(caixa, text="Editar", width=70, height=ALTURA_BOTAO_LINHA,
                          fg_color=COR_BRANCO, text_color=COR_TEXTO,
                          border_width=1, border_color=COR_CINZA_B,
                          hover_color=COR_CINZA_E, font=fonte(FONTE_CORPO),
                          command=lambda l=loc: self._abrir_edicao(l)).pack(side="left", padx=(0, 4))
            if loc.ativo:
                ctk.CTkButton(caixa, text="Desativar", width=86, height=ALTURA_BOTAO_LINHA,
                              fg_color=COR_VERM, hover_color=COR_VERM_H,
                              text_color=COR_BRANCO, font=fonte(FONTE_CORPO),
                              command=lambda l=loc: self._desativar(l)).pack(side="left")

    # ── Painel de edição ──────────────────────────────────────────────────────

    def _abrir_novo(self):
        self._abrir_form(None)

    def _abrir_edicao(self, localizacao):
        self._abrir_form(localizacao)

    def _abrir_form(self, localizacao):
        if self._painel_edicao:
            self._painel_edicao.destroy()
        self._painel_edicao = PainelLocalizacao(
            self, localizacao=localizacao,
            on_salvar=self._ao_salvar, on_cancelar=self._fechar_form,
            servico=self._servico, usuario=self._usuario,
        )
        self._painel_edicao.place(relx=0.5, rely=0.5, anchor="center", relwidth=0.5, relheight=0.55)

    def _fechar_form(self):
        if self._painel_edicao:
            self._painel_edicao.destroy()
            self._painel_edicao = None

    def _ao_salvar(self, msg: str):
        self._fechar_form()
        self._banner.sucesso(msg)
        self._carregar()

    # ── Desativar ─────────────────────────────────────────────────────────────

    def _desativar(self, localizacao):
        if not messagebox.askyesno("Confirmar",
                                    f"Desativar '{localizacao.nome_completo}'?", parent=self):
            return
        try:
            self._servico.desativar_localizacao(localizacao.id, usuario_id=self._usuario.id)
            self._banner.sucesso("Localização desativada.")
            self._carregar()
        except LocalizacaoEmUsoError as exc:
            self._banner.erro(str(exc))
        except PatrimonioError as exc:
            self._banner.erro(str(exc))
        except Exception as exc:
            logger.error("Erro ao desativar localização: %s", exc)
            self._banner.erro(f"Erro: {exc}")

    def limpar_memoria(self):
        """Chamado pelo app.py ao sair da tela para esvaziar a RAM."""
        if self._painel_edicao is not None:
            self._painel_edicao.destroy()
            self._painel_edicao = None
        self._localizacoes = None


# ── Painel de cadastro/edição ─────────────────────────────────────────────────

class PainelLocalizacao(ctk.CTkFrame):
    """Painel flutuante de cadastro/edição de localização (T-28), padrão de PainelUsuario (T-15/16)."""

    def __init__(self, master, localizacao, on_salvar, on_cancelar, servico, usuario):
        super().__init__(master, fg_color=COR_BRANCO, corner_radius=10,
                         border_width=1, border_color=COR_CINZA_B)
        self._localizacao = localizacao
        self._on_salvar = on_salvar
        self._on_cancelar = on_cancelar
        self._servico = servico
        self._usuario = usuario
        self._construir()
        if localizacao:
            self._campo_setor.set(localizacao.setor)
            self._campo_sala.set(localizacao.sala)
            if localizacao.descricao:
                self._campo_descricao.set(localizacao.descricao)

    def _construir(self):
        titulo = "Editar localização" if self._localizacao else "Nova localização"
        ctk.CTkLabel(self, text=titulo, font=fonte(FONTE_SECAO, negrito=True),
                     text_color=COR_PETROLEO).pack(anchor="w", padx=20, pady=(16, 0))

        self._banner = FeedbackBanner(self)
        self._banner.pack(fill="x", padx=20, pady=(8, 0))

        sec = SecaoFormulario(self, titulo="Dados da localização")
        sec.pack(fill="x", padx=20, pady=8)

        self._campo_setor = Campo(sec, "Setor", obrigatorio=True)
        self._campo_setor.pack(fill="x", padx=14, pady=(4, 4))
        self._campo_sala = Campo(sec, "Sala", obrigatorio=True)
        self._campo_sala.pack(fill="x", padx=14, pady=(0, 4))
        self._campo_descricao = Campo(sec, "Descrição", obrigatorio=False)
        self._campo_descricao.pack(fill="x", padx=14, pady=(0, 12))

        row_btns = ctk.CTkFrame(self, fg_color="transparent")
        row_btns.pack(anchor="e", padx=20, pady=(8, 16))
        ctk.CTkButton(row_btns, text="Cancelar", width=90, height=32,
                      fg_color=COR_BRANCO, text_color=COR_TEXTO,
                      border_width=1, border_color=COR_CINZA_B,
                      hover_color=COR_CINZA_E,
                      command=self._on_cancelar).pack(side="left", padx=(0, 8))
        ctk.CTkButton(row_btns, text="Salvar", width=90, height=32,
                      fg_color=COR_PETROLEO_M, text_color=COR_BRANCO, hover_color=COR_PETROLEO,
                      command=self._salvar).pack(side="left")

    def _salvar(self):
        if not self._campo_setor.validar() or not self._campo_sala.validar():
            return
        setor = self._campo_setor.get()
        sala = self._campo_sala.get()
        descricao = self._campo_descricao.get() or None

        try:
            if self._localizacao:
                self._servico.editar_localizacao(
                    self._localizacao.id, setor, sala,
                    usuario_id=self._usuario.id, descricao=descricao)
                msg = f"Localização '{setor} — {sala}' atualizada com sucesso."
            else:
                self._servico.cadastrar_localizacao(
                    setor, sala, usuario_id=self._usuario.id, descricao=descricao)
                msg = f"Localização '{setor} — {sala}' criada com sucesso."
            self._on_salvar(msg)
        except PatrimonioError as exc:
            self._banner.erro(str(exc))
        except Exception as exc:
            logger.error("Erro ao salvar localização: %s", exc)
            self._banner.erro(f"Erro ao salvar: {exc}")
