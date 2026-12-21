"""
gui · telas · t13_estoque_minimo.py
Tela T-13 — Configuração de estoque mínimo por produto (UC-08, RF-14, RN-04).
Gestora e TI podem visualizar e alterar o estoque mínimo de cada produto.
Edição inline — sem abrir nova tela; Salvar por linha (não em lote).
"""
import logging
import customtkinter as ctk
from gui.componentes.carga_fundo import CargaFundo
from gui.componentes.selecao_linhas import SelecaoLinhas
from gui.componentes.form_widgets import FeedbackBanner
from Modulo_02_estoque import EstoqueService

logger = logging.getLogger(__name__)

from gui.componentes.tema import (
    ALTURA_TOPBAR, COR_AZUL, COR_AZUL_H, COR_AZUL_M, COR_BRANCO, COR_CINZA_B, COR_CINZA_E,
    COR_NEUTRO_BG, COR_TEXTO, COR_TEXTO_AUX, COR_TEXTO_FORTE, COR_TEXTO_SEC, COR_VERDE_BG,
    COR_VERDE_T, FONTE_AUX, FONTE_CORPO, FONTE_ROTULO, FONTE_TITULO, fonte,
)

_SITUACAO_COR = {
    "Normal":           (COR_VERDE_BG, COR_VERDE_T),
    "Sem controle":     (COR_NEUTRO_BG, COR_TEXTO_SEC),
}

_COLUNAS = [
    ("Produto",         220),
    ("Saldo atual",      90),
    ("Estoque mínimo",  120),
    ("Situação",        120),
    ("",                 65),
]


class TelaEstoqueMinimo(ctk.CTkFrame):
    """T-13 — Configuração de estoque mínimo por produto."""

    def __init__(self, master, usuario, on_navigate):
        super().__init__(master, fg_color=COR_CINZA_E, corner_radius=0)
        self._usuario     = usuario
        self._on_navigate = on_navigate
        self._dados: list[dict] = []
        self._linhas: list[dict] = []
        self._dados_prontos = False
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
        self._entry_busca.bind("<KeyRelease>", lambda e: self._filtrar())


        ctk.CTkButton(self._topbar, text="Limpar", width=70, height=32,
                      fg_color=COR_BRANCO, text_color=COR_TEXTO_FORTE,
                      border_width=1, border_color=COR_CINZA_B,
                      hover_color=COR_CINZA_E,
                      command=self._limpar_filtros).pack(side="left", padx=16, pady=8)

        # Cabeçalho da tabela
        hdr = ctk.CTkFrame(self, fg_color=COR_BRANCO, corner_radius=0,
                           border_width=1, border_color=COR_CINZA_B)
        hdr.pack(fill="x", padx=16, pady=(10, 0))
        hdr.grid_columnconfigure(2, weight=1)
        for col, (txt, largura) in enumerate(_COLUNAS):           
            ctk.CTkLabel(hdr, text=txt.upper(), text_color=COR_TEXTO_AUX,
                         font=fonte(FONTE_ROTULO, negrito=True),
                         width=largura, anchor="w").grid(
                row=0, column=col, padx=6, pady=6, sticky="w")
            
        # Área de scroll
        self._scroll = ctk.CTkScrollableFrame(self, fg_color=COR_CINZA_E,
                                               corner_radius=0)
        self._scroll.pack(fill="both", expand=True, padx=16, pady=(0, 4))
        # Seleção de linhas (só visual) — a linha tem campo editável, por isso
        # não é TabelaCanvas; ver gui/componentes/selecao_linhas.py.
        self._selecao = SelecaoLinhas(self._scroll, ["Produto", "Saldo atual", "Estoque mínimo", "Situação"])

        # Rodapé com nota RN-04
        rod = ctk.CTkFrame(self, fg_color=COR_BRANCO, corner_radius=0,
                           border_width=1, border_color=COR_CINZA_B, height=28)
        rod.pack(fill="x", padx=16, pady=(0, 8))
        rod.pack_propagate(False)
        ctk.CTkLabel(rod,
                     text="Valor 0 = sem controle de mínimo para este produto (RN-04)."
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
        for w in self._scroll.winfo_children():
            w.destroy()
        ctk.CTkLabel(self._scroll, text="Carregando...", text_color=COR_TEXTO_AUX,
                     font=fonte(FONTE_CORPO)).pack(pady=24)
        # Busca em segundo plano (CargaFundo): a janela não trava esperando o banco.
        self._carga.executar("produtos", EstoqueService.listar_view_produtos,
                             self._ao_carregar, self._falha_carga)

    def _falha_carga(self, exc: Exception):
        logger.error("Erro ao carregar produtos: %s", exc)
        self._banner.erro(f"Erro ao carregar produtos: {exc}")

    def _ao_carregar(self, produtos_view):
        try:
            produtos = [p for p in produtos_view if p.ativo]
            dados = [
                {
                    "id":             p.id,
                    "nome":           p.nome,
                    "estoque_minimo": p.estoque_minimo,
                    "saldo":          int(p.saldo_total) if p.saldo_total is not None else 0,
                }
                for p in produtos
            ]
            dados.sort(key=lambda d: d["nome"])
            self._dados = dados
            self._dados_prontos = True
            self._filtrar()   # aplica o que foi digitado durante a carga
        except Exception as exc:
            logger.error("Erro ao carregar produtos: %s", exc)
            self._banner.erro(f"Erro ao carregar produtos: {exc}")

    def _filtrar(self):
        if not self._dados_prontos:
            return   # segue "Carregando..."; o filtro se aplica quando a lista chegar
        busca  = self._entry_busca.get().lower()
       
        filtrados = [
            d for d in self._dados
            if (busca in d["nome"].lower())
        ]
        self._renderizar(filtrados)

    def _limpar_filtros(self):
        self._entry_busca.delete(0, "end")
        if self._dados_prontos:
            self._renderizar(self._dados)

    # ── Renderização ──────────────────────────────────────────────────────────

    def _renderizar(self, dados: list[dict]):
        for w in self._scroll.winfo_children():
            w.destroy()
        self._linhas.clear()
        self._selecao.limpar()

        if not dados:
            ctk.CTkLabel(self._scroll, text="Nenhum produto encontrado.",
                         text_color=COR_TEXTO_AUX,
                         font=fonte(FONTE_CORPO)).pack(pady=24)
            return

        for i, d in enumerate(dados):
            bg = COR_BRANCO if i % 2 == 0 else COR_CINZA_E
            row = ctk.CTkFrame(self._scroll, fg_color=bg, corner_radius=0)
            row.pack(fill="x")

            row.grid_columnconfigure(3, weight=1)
            # Nome do produto
            ctk.CTkLabel(row, text=d["nome"][:28], text_color=COR_TEXTO,
                         font=fonte(FONTE_AUX), width=220,
                         anchor="w").grid(row=0, column=0, padx=6, pady=7, sticky="w")

            # Saldo atual
            ctk.CTkLabel(row, text=str(d["saldo"]), text_color=COR_TEXTO,
                         font=fonte(FONTE_ROTULO, negrito=True), width=90,
                         anchor="center").grid(row=0, column=2, padx=6, pady=7, sticky="w")

            # Campo de edição do mínimo — pré-preenchido
            entry_min = ctk.CTkEntry(row, width=80, height=28, corner_radius=4)
            entry_min.insert(0, str(d["estoque_minimo"]))
            entry_min.grid(row=0, column=3, padx=6, pady=7, sticky="w")

            # Badge de situação calculada em tempo real
            situacao = _situacao_minimo(d["saldo"], d["estoque_minimo"])
            fg_s, tc_s = _SITUACAO_COR.get(situacao, (COR_NEUTRO_BG, COR_TEXTO_SEC))
            ctk.CTkLabel(row, text=situacao,
                         fg_color=fg_s, text_color=tc_s,
                         font=fonte(FONTE_ROTULO, negrito=True),
                         corner_radius=6, padx=6, pady=2, width=120).grid(
                row=0, column=4, padx=6, pady=7, sticky="w")

            # Botão salvar por linha (RNF-06: alteração registrada em log)
            pid = d["id"]
            ctk.CTkButton(
                row, text="Salvar", width=64, height=26,
                fg_color=COR_AZUL_M, text_color=COR_BRANCO, hover_color=COR_AZUL_H,
                font=fonte(FONTE_CORPO),
                command=lambda p=pid, e=entry_min: self._salvar_linha(p, e),
            ).grid(row=0, column=5, padx=6, pady=7, sticky="e")

            self._linhas.append({"id": pid, "entry": entry_min, "dados": d})
            self._selecao.registrar(row, bg, [d["nome"], d["saldo"], d["estoque_minimo"], situacao])

    # ── Persistência ──────────────────────────────────────────────────────────

    def _salvar_linha(self, produto_id: int, entry: ctk.CTkEntry):
        valor_str = entry.get().strip()
        try:
            novo_min = int(valor_str)
            if novo_min < 0:
                raise ValueError
        except ValueError:
            self._banner.erro(
                "Valor inválido. Informe um número inteiro ≥ 0.")
            return

        nome_produto = produto_id
        try:
            EstoqueService.atualizar_produto(produto_id, estoque_minimo=novo_min)

            # Atualizar cache local para filtro continuar correto
            for linha in self._linhas:
                if linha["id"] == produto_id:
                    linha["dados"]["estoque_minimo"] = novo_min
                    nome_produto = linha["dados"]["nome"]
                    break
            self._banner.sucesso("Estoque mínimo atualizado com sucesso.")
            logger.info("Estoque mínimo do produto %s → %s (usuário: %s).",
                        nome_produto, novo_min, self._usuario.login)
        except Exception as exc:
            logger.error("Erro ao salvar estoque mínimo (produto %s): %s", produto_id, exc)
            self._banner.erro(f"Erro ao salvar: {exc}")
        self._renderizar(self._dados)
    
    def limpar_memoria(self):
        """Esvazia os dicionários e listas de cache de estoque."""
        self._carga.cancelar()
        if hasattr(self, '_dados') and self._dados is not None:
            self._dados.clear()
            self._dados = None
        if hasattr(self, '_linhas') and self._linhas is not None:
            self._linhas.clear()
            self._linhas = None

# ── Utilitários ───────────────────────────────────────────────────────────────

def _situacao_minimo(saldo: int, minimo: int) -> str:
    """Retorna rótulo de situação para o badge."""
    if minimo == 0:
        return "Sem controle"
    return "Normal"