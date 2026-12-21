"""
gui.telas.t05_novo_produto.py
Tela T-05 — Cadastro / edição de produto (UC-02, RF-01).
 
Questão 1 aplicada:
- Fornecedor agora é campo texto livre (CTkComboBox) — sem FK, sem tabela auxiliar.
- ComboBox carrega valores únicos já cadastrados no banco como sugestão.
- Usuário pode selecionar um existente OU digitar qualquer texto novo livremente.
"""
import logging
import customtkinter as ctk
from gui.componentes.form_widgets import (
    Campo, CampoBarras, BotoesFormulario, SecaoFormulario, FeedbackBanner, CampoFornecedor
)
from Modulo_02_estoque import EstoqueService, ProdutoRepo
 
logger = logging.getLogger(__name__)
 
from gui.componentes.form_widgets import botao_voltar_se_houver
from gui.componentes.tema import (
    ALTURA_TOPBAR, COR_AZUL, COR_BRANCO, COR_CINZA_E, COR_TEXTO, COR_TEXTO_AUX, FONTE_AUX,
    FONTE_ROTULO, FONTE_TITULO, fonte,
)
 
 
 
class TelaNovoProduto(ctk.CTkFrame):
    """Cadastro e edição de produto — fornecedor como texto livre com autocomplete."""

    # Esc/Voltar pergunta antes de descartar dados digitados (ver SCEApp.voltar).
    PROTEGER_FORMULARIO = True
 
    def __init__(self, master, usuario, on_navigate, produto_id: int = None):
        super().__init__(master, fg_color=COR_CINZA_E, corner_radius=0)
        self._usuario     = usuario
        self._on_navigate = on_navigate
        self._produto_id  = produto_id
        self._construir()
        if self._produto_id:
            self._preencher_produto(self._produto_id)
 
    # ── Construção ────────────────────────────────────────────────────────────
 
    def _construir(self):
        titulo = "Editar produto" if self._produto_id else "Novo produto"
 
        self._topbar = ctk.CTkFrame(self, fg_color=COR_BRANCO, height=ALTURA_TOPBAR, corner_radius=0)
        self._topbar.pack(fill="x")
        self._topbar.pack_propagate(False)
        botao_voltar_se_houver(self._topbar, self._on_navigate)
        ctk.CTkLabel(self._topbar, text=titulo, font=fonte(FONTE_TITULO, negrito=True),
                     text_color=COR_AZUL).pack(side="left", padx=16)
        ctk.CTkLabel(self._topbar, text="Início › Produtos › " + titulo,
                     font=fonte(FONTE_AUX),
                     text_color=COR_TEXTO_AUX).pack(side="left", padx=4)
 
        self._banner = FeedbackBanner(self)
        self._banner.pack(fill="x", padx=16)
 
        scroll = ctk.CTkScrollableFrame(self, fg_color=COR_CINZA_E, corner_radius=0)
        scroll.pack(fill="both", expand=True, padx=16, pady=15)
 
        # ── Seção 1: Identificação ────────────────────────────────────────────
        sec1 = SecaoFormulario(scroll, "Identificação")
        sec1.pack(fill="x", pady=(0, 10))
 
        self._nome = Campo(sec1, "Nome do produto", obrigatorio=True, largura=500)
        self._nome.pack(fill="x", padx=14, pady=(0, 8))
 
        self._ean = CampoBarras(sec1, "Código de barras (EAN)", obrigatorio= False,
                                largura=300, on_leitura=self._ao_ler_ean)
        self._ean.pack(fill="x", padx=14, pady=(0, 8))
 
        self._descricao = Campo(sec1, "Descrição", placeholder="Opcional", largura=500)
        self._descricao.pack(fill="x", padx=14, pady=(0, 12))
 
        # ── Seção 2: Classificação ────────────────────────────────────────────
        sec2 = SecaoFormulario(scroll, "Classificação e estoque")
        sec2.pack(fill="x", pady=(0, 10))
 
        grid1 = ctk.CTkFrame(sec2, fg_color="transparent")
        grid1.pack(fill="x", padx=14, pady=(0, 8))
        grid1.grid_columnconfigure((0, 1, 2), weight=1)

        self._marca = Campo(grid1, "Marca", placeholder="Texto livre", largura=220)
        self._marca.grid(row=0, column=0, padx=(0, 12), sticky="ew")

        self._estoque_min = Campo(grid1, "Estoque mínimo", tipo="number",
                                  placeholder="0", largura=120, obrigatorio=True)
        self._estoque_min.grid(row=0, column=2, sticky="ew")
 
        grid2 = ctk.CTkFrame(sec2, fg_color="transparent")
        grid2.pack(fill="x", padx=14, pady=(0, 8))
 
        
        # ── Fornecedor: ComboBox editável ─────────────────────────────────────
        self._fornecedor=CampoFornecedor(grid2, obrigatorio=False)
        self._fornecedor.pack(fill="x", pady=(4, 0))
        self._fornecedor.set("")
         
        self._ativo_var = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(sec2, text="Produto ativo",
                        variable=self._ativo_var,
                        text_color=COR_TEXTO).pack(anchor="w", padx=14, pady=(0, 12))
        
        # Lote e validade são independentes (migração 013): uso contínuo = as duas desmarcadas.
        linha_ctl = ctk.CTkFrame(sec2, fg_color="transparent")
        linha_ctl.pack(anchor="w", padx=14, pady=(0, 12))
        self._controla_lote= ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(linha_ctl, text="Possui lote",
                        font= fonte(FONTE_ROTULO, negrito=True), text_color=COR_TEXTO,
                        variable=self._controla_lote).pack(side="left", padx=(0, 24))
        self._controla_val= ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(linha_ctl, text="Possui validade",
                        font= fonte(FONTE_ROTULO, negrito=True), text_color=COR_TEXTO,
                        variable=self._controla_val).pack(side="left")
        
 
        btns = BotoesFormulario(scroll, texto_salvar="Salvar produto",
                                on_salvar=self._salvar,
                                on_cancelar=lambda: self._on_navigate("voltar", "produtos"))
        btns.pack(anchor="e", pady=8)
 
    # ── Dados ─────────────────────────────────────────────────────────────────
 
    def _preencher_produto(self, produto_id: int):
        try:
            p = ProdutoRepo.buscar_por_id(produto_id)
        except Exception as exc:
            logger.error("Erro ao carregar produto %s: %s", produto_id, exc)
            self._banner.erro(f"Erro ao carregar produto: {exc}")
            return
        if not p:
            self._banner.erro(f"Produto {produto_id} não encontrado.")
            return
        self._nome.set(p.nome)
        self._ean.set(p.ean or "")
        self._descricao.set(p.descricao or "")
        self._estoque_min.set(str(p.estoque_minimo))
        self._marca.set(p.marca or "")
        self._ativo_var.set(p.ativo)
        self._fornecedor.set(p.fornecedor or "")
        self._controla_val.set(bool(getattr(p, 'controla_validade', True)))
        self._controla_lote.set(bool(getattr(p, 'controla_lote', True)))
 
    def _ao_ler_ean(self, ean: str):
        try:
            prod = EstoqueService.buscar_produto_por_ean(ean)
        except Exception as exc:
            logger.error("Erro ao verificar EAN: %s", exc)
            self._ean.erro(f"Erro ao verificar EAN: {exc}")
            return
        if prod and prod.id != self._produto_id:
            self._ean.erro(f"EAN já cadastrado: {prod.nome}")
        else:
            self._ean.erro("")
 
    # ── Salvar ────────────────────────────────────────────────────────────────
 
    def _salvar(self):
        try:
            ok = all([self._nome.validar(), self._ean.validar(), self._estoque_min.validar()])
            if not ok:
                return
        except Exception as Exc:
            logger.error("erro ao validar parametros de salvamento: %s", Exc)
 
        try:
            estoque_min = int(self._estoque_min.get() or 0)
            if estoque_min < 0:
                raise ValueError()
        except ValueError:
            self._estoque_min.erro("Informe um número inteiro não negativo.")
            return
 
        fornecedor = self._fornecedor.get().strip() or None
 
        try:
            if self._produto_id:
                EstoqueService.atualizar_produto(
                    self._produto_id,
                    nome            = self._nome.get(),
                    ean             = self._ean.get(),
                    descricao       = self._descricao.get() or None,
                    estoque_minimo  = estoque_min,
                    marca           = self._marca.get() or None,
                    fornecedor      = fornecedor,
                    ativo           = self._ativo_var.get(),
                    controla_validade= self._controla_val.get(),
                    controla_lote   = self._controla_lote.get(),
                )
                self._banner.sucesso("Produto atualizado com sucesso.")
                
                
            else:
                EstoqueService.criar_produto(
                    nome            = self._nome.get(),
                    ean             = self._ean.get(),
                    descricao       = self._descricao.get() or None,
                    estoque_minimo  = estoque_min,
                    marca           = self._marca.get() or None,
                    fornecedor      = fornecedor,
                    controla_validade= self._controla_val.get(),
                    controla_lote   = self._controla_lote.get(),
                )
                self._banner.sucesso("Produto criado com sucesso.")
                self._limpar()
        
            self._on_navigate("concluir", "produtos")
 
        except ValueError as exc:
            self._banner.erro(str(exc))
        except Exception as exc:
            logger.error("Erro ao salvar produto: %s", exc)
            self._banner.erro(f"Erro ao salvar: {exc}")
 
    def _limpar(self):
        self._nome.limpar()
        self._ean.limpar()
        self._descricao.limpar()
        self._marca.limpar()
        self._estoque_min.set("0")
        self._fornecedor.limpar()
        self._ativo_var.set(True)
        self._controla_val.set(True)
        self._controla_lote.set(True)
        self._nome.focus()
 