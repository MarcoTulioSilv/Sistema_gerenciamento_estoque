"""
gui.telas.t28_localizacoes.py
Tela T-28 — Cadastro de localizações (MOD-07, RF-27) — exclusiva do perfil TI.
"""
import logging
from tkinter import messagebox

import customtkinter as ctk

from gui.componentes.carga_fundo import CargaFundo
from gui.componentes.form_widgets import Campo, SecaoFormulario, FeedbackBanner
from gui.componentes.tabela_canvas import TabelaCanvas, Coluna, Texto, Selo, Botao, Botoes
from Modulo_07_patrimonio import PatrimonioService, PatrimonioError, LocalizacaoEmUsoError

logger = logging.getLogger(__name__)

from gui.componentes.tema import (
    COR_PETROLEO_L, COR_VERM_H, ALTURA_CONTROLE, FONTE_TITULO, ALTURA_TOPBAR, COR_BRANCO,
    COR_CINZA_B, COR_CINZA_E, COR_NEUTRO_BG, COR_PETROLEO, COR_PETROLEO_M, COR_TEXTO,
    COR_TEXTO_SEC, COR_VERDE_BG, COR_VERDE_T, COR_VERM, FONTE_CORPO, FONTE_SECAO, fonte,
)

# Larguras mínimas na escala 1,0; as colunas com peso dividem a sobra.
_COLUNAS = [
    Coluna("Setor",       130, peso=2),
    Coluna("Sala",        130, peso=2),
    Coluna("Descrição",   180, peso=4),
    Coluna("Situação",    100, alinhar="center"),
    Coluna("Bens ativos", 110, alinhar="center"),
    Coluna("Ações",       190, alinhar="center"),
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
        self._carga = CargaFundo(self)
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

        # Lista desenhada num canvas (TabelaCanvas) — leve no A+/A-.
        self._tabela = TabelaCanvas(self, _COLUNAS, cor_selecao=COR_PETROLEO_L,
                                    cor_marca_selecao=COR_PETROLEO_M)
        self._tabela.pack(fill="both", expand=True, padx=16, pady=(10, 16))

    # ── Dados ─────────────────────────────────────────────────────────────────

    def _carregar(self):
        """Busca em segundo plano (CargaFundo): a janela não trava esperando o banco."""
        usuario_id = self._usuario.id
        if not self._localizacoes:
            self._tabela.mostrar_mensagem("Carregando...")   # recarga mantém a lista atual até chegar a nova
        self._carga.executar(
            "localizacoes",
            lambda: self._servico.listar_localizacoes_com_contagem(usuario_id, apenas_ativas=False),
            self._ao_carregar, self._falha_carga)

    def _falha_carga(self, exc: Exception):
        logger.error("Erro ao carregar localizações: %s", exc)
        self._banner.erro(str(exc) if isinstance(exc, PatrimonioError) else f"Erro ao carregar localizações: {exc}")
        if not self._localizacoes:
            self._tabela.mostrar_mensagem("Não foi possível carregar as localizações.")

    def _ao_carregar(self, localizacoes):
        self._localizacoes = localizacoes
        self._renderizar()

    def _renderizar(self):
        self._tabela.limpar()
        if not self._localizacoes:
            self._tabela.mostrar_mensagem("Nenhuma localização cadastrada.")
            return

        linhas = []
        for loc, total_ativos in self._localizacoes:
            if loc.ativo:
                selo = Selo("Ativa", COR_VERDE_BG, COR_VERDE_T)
                acoes = [Botao("Editar", lambda l=loc: self._abrir_edicao(l), cor=COR_TEXTO,
                               hover=COR_CINZA_E),
                         Botao("Desativar", lambda l=loc: self._desativar(l), cor=COR_BRANCO,
                               fundo=COR_VERM, hover=COR_VERM_H, borda=COR_VERM)]
            else:
                selo = Selo("Inativa", COR_NEUTRO_BG, COR_TEXTO_SEC)
                acoes = [Botao("Editar", lambda l=loc: self._abrir_edicao(l), cor=COR_TEXTO,
                               hover=COR_CINZA_E)]
            linhas.append([
                Texto(loc.setor), Texto(loc.sala), Texto(loc.descricao or "—"),
                selo, Texto(str(total_ativos)), Botoes(acoes),
            ])
        self._tabela.adicionar_linhas(linhas)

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

    def tratar_escape(self) -> bool:
        """Esc fecha o painel de edição, se aberto; devolve True se tratou."""
        if self._painel_edicao is not None:
            self._fechar_form()
            return True
        return False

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
        self._carga.cancelar()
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
