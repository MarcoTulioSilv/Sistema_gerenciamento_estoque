"""
gui · telas · t13_estoque_minimo.py
Tela T-13 — Configuração de estoque mínimo por produto (UC-08, RF-14, RN-04).
Gestora e TI podem visualizar e alterar o estoque mínimo de cada produto.
Edição inline — sem abrir nova tela; Salvar por linha (não em lote).
"""
import logging
import customtkinter as ctk
from gui.componentes.carga_fundo import CargaFundo
from gui.componentes.form_widgets import FeedbackBanner
from gui.componentes.tabela_canvas import Botao, Botoes, Coluna, Selo, TabelaCanvas, Texto
from Modulo_02_estoque import EstoqueService

logger = logging.getLogger(__name__)

from gui.componentes.tema import (
    ALTURA_TOPBAR, COR_AMBER_BG, COR_AMBER_T, COR_AZUL, COR_AZUL_H, COR_AZUL_L, COR_AZUL_M,
    COR_BRANCO, COR_CINZA_B, COR_CINZA_E, COR_NEUTRO_BG, COR_TEXTO, COR_TEXTO_AUX,
    COR_TEXTO_FORTE, COR_TEXTO_SEC, COR_VERDE_BG, COR_VERDE_T, FONTE_AUX, FONTE_CORPO,
    FONTE_TITULO, fonte,
)

_SITUACAO_COR = {
    "Normal":           (COR_VERDE_BG, COR_VERDE_T),
    "Abaixo do mínimo": (COR_AMBER_BG, COR_AMBER_T),
    "Sem controle":     (COR_NEUTRO_BG, COR_TEXTO_SEC),
}

# Lista num canvas único (TabelaCanvas): com um widget por célula, 217 linhas
# deixavam a janela parada ~4 s a cada desenho. O mínimo é editado num único
# campo embutido na célula clicada.
_COL_MINIMO = 2
_COLUNAS = [
    Coluna("Produto",        220, peso=1),
    Coluna("Saldo atual",     90, alinhar="center"),
    Coluna("Estoque mínimo", 130, alinhar="center"),
    Coluna("Situação",       150, alinhar="center"),
    Coluna("",               100, alinhar="center"),
]
_ATRASO_BUSCA_MS = 150


class TelaEstoqueMinimo(ctk.CTkFrame):
    """T-13 — Configuração de estoque mínimo por produto."""

    def __init__(self, master, usuario, on_navigate):
        super().__init__(master, fg_color=COR_CINZA_E, corner_radius=0)
        self._usuario     = usuario
        self._on_navigate = on_navigate
        self._dados: list[dict] = []
        self._visiveis: list[dict] = []     # linhas na tabela, na ordem desenhada
        self._dados_prontos = False
        self._editando: dict | None = None  # {"indice": i, "dado": d, "entry": CTkEntry}
        self._timer_busca = None
        self._carga = CargaFundo(self)
        self._construir()
        self._carregar()

    # ── Construção ────────────────────────────────────────────────────────────

    def _construir(self):
        # Topbar
        self._topbar = ctk.CTkFrame(self, fg_color=COR_BRANCO, height=ALTURA_TOPBAR, corner_radius=0)
        self._topbar.pack(fill="x")
        self._topbar.pack_propagate(False)
        ctk.CTkLabel(self._topbar, text="Configuração de estoque mínimo",
                     font=fonte(FONTE_TITULO, negrito=True),
                     text_color=COR_AZUL).pack(side="left", padx=16, pady=0)
        ctk.CTkButton(self._topbar, text="Atualizar", width=90, height=28,
                      fg_color=COR_BRANCO, text_color=COR_TEXTO_FORTE,
                      border_width=1, border_color=COR_CINZA_B,
                      hover_color=COR_CINZA_E, font=fonte(FONTE_CORPO),
                      command=self._carregar).pack(side="right", padx=16, pady=8)

        self._banner = FeedbackBanner(self)
        self._banner.pack(fill="x", padx=16)

        self._entry_busca = ctk.CTkEntry(
            self._topbar, placeholder_text="Buscar produto...",
            height=32, width=280, corner_radius=6)
        self._entry_busca.pack(side="left")
        self._entry_busca.bind("<KeyRelease>", lambda e: self._agendar_filtro())

        ctk.CTkButton(self._topbar, text="Limpar", width=70, height=32,
                      fg_color=COR_BRANCO, text_color=COR_TEXTO_FORTE,
                      border_width=1, border_color=COR_CINZA_B,
                      hover_color=COR_CINZA_E,
                      command=self._limpar_filtros).pack(side="left", padx=16, pady=8)

        # Tabela (seleção de linhas e Ctrl+C já vêm da TabelaCanvas)
        self._tabela = TabelaCanvas(self, _COLUNAS, copiavel=True)
        self._tabela.pack(fill="both", expand=True, padx=16, pady=(10, 4))

        # Rodapé com nota RN-04
        rod = ctk.CTkFrame(self, fg_color=COR_BRANCO, corner_radius=0,
                           border_width=1, border_color=COR_CINZA_B, height=28)
        rod.pack(fill="x", padx=16, pady=(0, 8))
        rod.pack_propagate(False)
        ctk.CTkLabel(rod,
                     text="Clique no valor do mínimo para alterar (Enter salva, Esc cancela)."
                          " Valor 0 = sem controle de mínimo (RN-04)."
                          " Alterações registradas em log com usuário e data/hora (RNF-06).",
                     text_color=COR_TEXTO_AUX, font=fonte(FONTE_AUX)).pack(
            side="left", padx=10)

    # ── Dados ─────────────────────────────────────────────────────────────────

    def _carregar(self):
        """Carrega produtos ativos com saldo via vw_saldo_produtos (EstoqueService).

        Exclui lotes vencidos ainda não retirados do estoque; inclui lotes
        "de consumo" sem data_vencimento.
        """
        self._dados_prontos = False
        self._fechar_editor()
        self._tabela.mostrar_mensagem("Carregando...")
        # Busca em segundo plano (CargaFundo): a janela não trava esperando o banco.
        self._carga.executar("produtos", EstoqueService.listar_view_produtos,
                             self._ao_carregar, self._falha_carga)

    def _falha_carga(self, exc: Exception):
        logger.error("Erro ao carregar produtos: %s", exc)
        self._tabela.mostrar_mensagem("Não foi possível carregar os produtos.")
        self._banner.erro(f"Erro ao carregar produtos: {exc}")

    def _ao_carregar(self, produtos_view):
        try:
            dados = [
                {
                    "id":             p.id,
                    "nome":           p.nome,
                    "estoque_minimo": p.estoque_minimo,
                    "saldo":          int(p.saldo_total) if p.saldo_total is not None else 0,
                }
                for p in produtos_view if p.ativo
            ]
            dados.sort(key=lambda d: (d["nome"] or "").lower())
            self._dados = dados
            self._dados_prontos = True
            self._filtrar()   # aplica o que foi digitado durante a carga
        except Exception as exc:
            logger.error("Erro ao carregar produtos: %s", exc)
            self._banner.erro(f"Erro ao carregar produtos: {exc}")

    def _agendar_filtro(self):
        if self._timer_busca is not None:
            self.after_cancel(self._timer_busca)
        self._timer_busca = self.after(_ATRASO_BUSCA_MS, self._filtrar)

    def _filtrar(self):
        self._timer_busca = None
        if not self._dados_prontos:
            return   # segue "Carregando..."; o filtro se aplica quando a lista chegar
        busca = self._entry_busca.get().strip().lower()
        self._renderizar([d for d in self._dados if busca in (d["nome"] or "").lower()])

    def _limpar_filtros(self):
        self._entry_busca.delete(0, "end")
        self._filtrar()

    # ── Renderização ──────────────────────────────────────────────────────────

    def _renderizar(self, dados: list[dict], indice_editando: int | None = None):
        self._fechar_editor()
        self._visiveis = dados
        if not dados:
            self._tabela.mostrar_mensagem("Nenhum produto encontrado.")
            return
        self._tabela.limpar()
        self._tabela.adicionar_linhas(
            [self._celulas(i, d, editando=(i == indice_editando)) for i, d in enumerate(dados)])

    def _celulas(self, indice: int, d: dict, editando: bool = False) -> list:
        situacao = _situacao_minimo(d["saldo"], d["estoque_minimo"])
        fundo, cor = _SITUACAO_COR[situacao]
        return [
            Texto(d["nome"]),
            Texto(str(d["saldo"]), negrito=True),
            # Valor com borda, com aparência de campo: o clique abre a edição.
            Botoes([Botao(str(d["estoque_minimo"]), lambda i=indice: self._abrir_editor(i),
                          cor=COR_TEXTO, fundo=COR_BRANCO, hover=COR_AZUL_L, borda=COR_TEXTO_AUX,
                          largura=90)]),
            Selo(situacao, fundo, cor),
            # "Salvar" só vale na linha em edição; nas outras, esmaecido.
            Botoes([Botao("Salvar", self._salvar_edicao, cor=COR_BRANCO, fundo=COR_AZUL_M,
                          hover=COR_AZUL_H, borda=COR_AZUL_M) if editando
                    else Botao("Salvar", self._salvar_edicao, ativo=False)]),
        ]

    # ── Edição na célula ──────────────────────────────────────────────────────

    def _abrir_editor(self, indice: int):
        if self._editando and self._editando["indice"] == indice:
            self._editando["entry"].focus_set()
            return
        d = self._visiveis[indice]
        posicao = self._tabela.posicao_rolagem()
        # Redesenha com "Salvar" ativo só nesta linha; depois embute o campo.
        self._renderizar(self._visiveis, indice_editando=indice)
        self._tabela.rolar_para(posicao)
        self.after_idle(lambda: self._embutir_editor(indice, d))

    def _embutir_editor(self, indice: int, d: dict):
        if not self.winfo_exists() or indice >= len(self._visiveis) or self._visiveis[indice] is not d:
            return
        entry = ctk.CTkEntry(self._tabela.superficie, corner_radius=4, justify="center",
                             border_color=COR_AZUL_M, font=fonte(FONTE_CORPO))
        entry.insert(0, str(d["estoque_minimo"]))
        entry.bind("<Return>", lambda e: self._salvar_edicao())
        entry.bind("<KP_Enter>", lambda e: self._salvar_edicao())
        self._tabela.embutir_na_celula(entry, indice, _COL_MINIMO)
        self._editando = {"indice": indice, "dado": d, "entry": entry}
        entry.focus_set()
        entry.select_range(0, "end")

    def _fechar_editor(self):
        if self._editando:
            self._tabela.retirar_embutido()
            self._editando["entry"].destroy()
            self._editando = None

    def _cancelar_edicao(self):
        if self._editando:
            posicao = self._tabela.posicao_rolagem()
            self._renderizar(self._visiveis)
            self._tabela.rolar_para(posicao)

    def tratar_escape(self) -> bool:
        """Esc com o campo de edição aberto cancela só a edição (não sai da tela)."""
        if self._editando:
            self._cancelar_edicao()
            return True
        return False

    # ── Persistência ──────────────────────────────────────────────────────────

    def _salvar_edicao(self):
        if not self._editando:
            return
        d, entry = self._editando["dado"], self._editando["entry"]
        try:
            novo_min = int(entry.get().strip())
            if novo_min < 0:
                raise ValueError
        except ValueError:
            self._banner.erro("Valor inválido. Informe um número inteiro ≥ 0.")
            entry.focus_set()
            return

        try:
            EstoqueService.atualizar_produto(d["id"], estoque_minimo=novo_min)
        except Exception as exc:
            logger.error("Erro ao salvar estoque mínimo (produto %s): %s", d["id"], exc)
            self._banner.erro(f"Erro ao salvar: {exc}")
            return

        d["estoque_minimo"] = novo_min   # o mesmo dict está em _dados (filtro segue correto)
        self._banner.sucesso("Estoque mínimo atualizado com sucesso.")
        logger.info("Estoque mínimo do produto %s → %s (usuário: %s).",
                    d["nome"], novo_min, self._usuario.login)
        posicao = self._tabela.posicao_rolagem()
        self._renderizar(self._visiveis)
        self._tabela.rolar_para(posicao)

    def limpar_memoria(self):
        """Esvazia os dicionários e listas de cache de estoque."""
        self._carga.cancelar()
        if self._timer_busca is not None:
            self.after_cancel(self._timer_busca)
            self._timer_busca = None
        self._editando = None
        if hasattr(self, '_dados') and self._dados is not None:
            self._dados.clear()
            self._dados = None
        self._visiveis = []

# ── Utilitários ───────────────────────────────────────────────────────────────

def _situacao_minimo(saldo: int, minimo: int) -> str:
    """Rótulo do selo; "abaixo do mínimo" segue a regra única do EstoqueService."""
    if minimo == 0:
        return "Sem controle"
    if EstoqueService.esta_abaixo_minimo(saldo, minimo):
        return "Abaixo do mínimo"
    return "Normal"
