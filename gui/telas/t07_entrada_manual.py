"""
gui.telas.t07_entrada_manual.py
Tela T-07 — Registro de entrada manual (UC-03, UC-04, RF-02, RF-03, RN-07).
 
Questão 2 aplicada:
- EAN não encontrado: expande mini-formulário inline para cadastro rápido do produto
  (nome, — fornecedor e marca opcionais) sem sair da tela.
- Após cadastro rápido, prossegue diretamente para o formulário do lote.
- Modo "lote em lote": após registrar uma entrada, oferece "Próximo lote deste produto"
  e "Próximo produto" para agilizar NFs físicas com vários itens.
"""
import logging
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
 
import customtkinter as ctk
from gui.componentes.form_widgets import (
    CampoNome, CampoBarras, BotoesFormulario, SecaoFormulario, FeedbackBanner, Campo,
    CaixaSimNao,
)
from Modulo_02_estoque import EstoqueService, ProdutoRepo, LoteRepo, OrigemCodigoEnum
from gui.componentes.janela_ean_novo import decidir_ean_novo
from gui.telas.t07c_entrada_danfe import TelaEntradaDANFE
 
logger = logging.getLogger(__name__)
 
from gui.componentes.form_widgets import botao_voltar_se_houver
from gui.componentes.tema import (
    ALTURA_TOPBAR, COR_AMBER_BG, COR_AMBER_BORDA, COR_AMBER_T, COR_AZUL, COR_AZUL_BG,
    COR_AZUL_H, COR_AZUL_M, COR_BRANCO, COR_CINZA_B, COR_CINZA_E, COR_TEXTO, COR_TEXTO_AUX,
    COR_TEXTO_SEC, COR_VERDE_BG, COR_VERDE_BORDA, COR_VERDE_T, FONTE_AUX, FONTE_CORPO,
    FONTE_ROTULO, FONTE_TITULO, fonte,
)
 
UNIDADES = ["unidade","pacote","ampola","galao","fardo","litro","rolo","kit","dose","caixa"]
CENTROS  = ["deposito","almoxarifado", "farmacia"]
 
 
class TelaEntradaManual(ctk.CTkFrame):
    """Entrada manual com cadastro rápido inline e modo lote em lote."""

    # Esc/Voltar pergunta antes de descartar dados digitados (ver SCEApp.voltar).
    PROTEGER_FORMULARIO = True
 
    def __init__(self, master, usuario, on_navigate, produto_id: int = None):
        super().__init__(master, fg_color=COR_CINZA_E, corner_radius=0)
        self._usuario      = usuario
        self._on_navigate  = on_navigate
        self._produto_sel  = None   # Produto selecionado
        self._ean_pendente = None   # EAN lido mas produto não cadastrado
        self._construir()
        if produto_id:
            self._buscar_produto_por_id(produto_id)
 
    # ── Construção ────────────────────────────────────────────────────────────
 
    def _construir(self):
        self._topbar = ctk.CTkFrame(self, fg_color=COR_BRANCO, height=ALTURA_TOPBAR, corner_radius=0)
        self._topbar.pack(fill="x")
        self._topbar.pack_propagate(False)
        botao_voltar_se_houver(self._topbar, self._on_navigate)
        ctk.CTkLabel(self._topbar, text="Entrada manual de produto",
                     font=fonte(FONTE_TITULO, negrito=True),
                     text_color=COR_AZUL).pack(side="left", padx=16)
        ctk.CTkLabel(self._topbar, text="Início › Estoque › Entrada manual",
                     font=fonte(FONTE_AUX),
                     text_color=COR_TEXTO_AUX).pack(side="left", padx=4)
 
        self._banner = FeedbackBanner(self)
        self._banner.pack(fill="x", padx=16)
        
        self._scroll = ctk.CTkScrollableFrame(self, fg_color=COR_CINZA_E, corner_radius=8, border_width=1, border_color=COR_CINZA_B)
        self._scroll.pack(fill="both", expand=True, padx=16, pady=1)
 
        # ── Seção 1: Identificar produto ──────────────────────────────────────
        self._sec1 = SecaoFormulario(self._scroll, "1. Identificar produto")
        self._sec1.pack(fill="x", pady=(0, 8))
 
        frame_identificacao = ctk.CTkFrame(self._sec1, fg_color="transparent")
        frame_identificacao.pack(fill="x", padx=14, pady=(0, 6))

        frame_identificacao.grid_columnconfigure((0, 1), weight=1)

        self._ean = CampoBarras(frame_identificacao, on_leitura=self._on_leitura_ean)
        self._ean.grid(row=0,column=0,padx=(0,8), sticky="ew")

        self._nome = CampoNome(frame_identificacao, on_leitura=self._on_leitura_nome)
        self._nome.grid(row=0,column=1, sticky="ew")
 
        # Card: produto encontrado (verde)
        self._card_produto = ctk.CTkFrame(
            self._sec1, fg_color=COR_VERDE_BG, corner_radius=6,
            border_width=1, border_color=COR_VERDE_BORDA)
        self._lbl_produto = ctk.CTkLabel(
            self._card_produto, text="", text_color=COR_VERDE_T,
            font=fonte(FONTE_CORPO), anchor="w", justify="left")
        self._lbl_produto.pack(anchor="w", padx=12, pady=8)
 
        # ── Mini-form: cadastro rápido inline (âmbar, oculto por padrão) ──────
        self._frame_cadastro_rapido = ctk.CTkFrame(
            self._sec1, fg_color=COR_AMBER_BG, corner_radius=8,
            border_width=1, border_color=COR_AMBER_BORDA)
 
        ctk.CTkLabel(
            self._frame_cadastro_rapido,
            text="Produto não encontrado — cadastro rápido",
            font=fonte(FONTE_ROTULO, negrito=True),
            text_color=COR_AMBER_T, anchor="w",
        ).pack(fill="x", padx=14, pady=(10, 0))
 
        ctk.CTkLabel(
            self._frame_cadastro_rapido,
            text="Preencha os campos abaixo para cadastrar e continuar "
                 "a entrada sem sair da tela.",
            font=fonte(FONTE_AUX), text_color=COR_TEXTO_SEC,
            anchor="w", justify="left",
        ).pack(fill="x", padx=14, pady=(2, 8))
 
        # EAN pré-preenchido (somente leitura no mini-form)
        self._lbl_ean_rap = ctk.CTkLabel(
            self._frame_cadastro_rapido,
            text="", text_color=COR_AZUL,
            font=fonte(FONTE_ROTULO, negrito=True), anchor="w")
        self._lbl_ean_rap.pack(fill="x", padx=14, pady=(0, 6))
 
        grid_rap = ctk.CTkFrame(self._frame_cadastro_rapido, fg_color="transparent")
        grid_rap.pack(fill="x", padx=14, pady=(0, 8))
        grid_rap.grid_columnconfigure((0, 1, 2), weight=1)
 
        self._rap_nome = Campo(grid_rap, "Nome do produto *", obrigatorio=True)
        self._rap_nome.grid(row=0, column=0, padx=(0, 8), sticky="ew", columnspan=2)

 
        grid_rap2 = ctk.CTkFrame(self._frame_cadastro_rapido, fg_color="transparent")
        grid_rap2.pack(fill="x", padx=14, pady=(0, 4))
        grid_rap2.grid_columnconfigure((0, 1, 2), weight=1)
 
 
        self._rap_fornecedor = Campo(grid_rap2, "Fornecedor", placeholder="Opcional")
        self._rap_fornecedor.grid(row=0, column=1, padx=(0, 8), sticky="ew")
 
        self._rap_marca = Campo(grid_rap2, "Marca", placeholder="Opcional")
        self._rap_marca.grid(row=0, column=2, sticky="ew")
 
        row_rap_btns = ctk.CTkFrame(self._frame_cadastro_rapido, fg_color="transparent")
        row_rap_btns.pack(anchor="e", padx=14, pady=(4, 12))
        ctk.CTkButton(
            row_rap_btns, text="Cancelar", width=90, height=28,
            fg_color=COR_BRANCO, text_color=COR_TEXTO,
            border_width=1, border_color=COR_CINZA_B, hover_color=COR_CINZA_E,
            font=fonte(FONTE_CORPO),
            command=self._cancelar_cadastro_rapido,
        ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            row_rap_btns, text="Cadastrar e continuar ->", width=180, height=28,
            fg_color=COR_AZUL_M, text_color=COR_BRANCO, hover_color=COR_AZUL_H,
            font=fonte(FONTE_CORPO),
            command=self._executar_cadastro_rapido,
        ).pack(side="left")
 
        # ── Seção 2: Dados do lote ────────────────────────────────────────────
        self._sec2 = SecaoFormulario(self._scroll, "2. Dados do lote")
        self._sec2.pack(fill="x", pady=(0, 8))
 
        row1 = ctk.CTkFrame(self._sec2, fg_color="transparent")
        row1.pack(fill="x", padx=14, pady=(0, 6))
        row1.grid_columnconfigure((0, 1), weight=1)
        self._num_lote = Campo(row1, "Número do lote",
                               placeholder="Ex: L2024-0512")
        self._num_lote.grid(row=0, column=0, padx=(0, 8), sticky="ew")
        self._cor_campo = self._num_lote._widget.cget("fg_color")
        self._nota_fiscal = Campo(row1, "Nota fiscal (NF)", obrigatorio=False,
                                  placeholder="Número da NF física")
        self._nota_fiscal.grid(row=0, column=1, sticky="ew")
        
        
        row2 = ctk.CTkFrame(self._sec2, fg_color="transparent")
        row2.pack(fill="x", padx=14, pady=(0, 6))
        row2.grid_columnconfigure((0, 1, 2), weight=1)
        #campo centro de alocação
        self._centro = Campo(row2, "Centro de alocação *", tipo="select",
                                 opcoes=CENTROS, largura=160)
        self._centro.grid(row=0, column=0, padx=(0, 8), sticky="ew")

        #campo unidade
        self._unidade = Campo(row2, "Unidade *", tipo="select",
                                  opcoes=UNIDADES, largura=160)
        self._unidade.grid(row=0, column=1, sticky="e")

        # Caixas do cadastro: lote e validade independentes (migração 013).
        # Produto novo: editáveis; produto já cadastrado: refletem o cadastro, travadas.
        caixas = ctk.CTkFrame(row2, fg_color="transparent")
        caixas.grid(row=0, column=2, sticky="e", padx=(0, 8))
        self.controla_lote= ctk.BooleanVar(value=True)
        self._rap_controla_lote= CaixaSimNao(
            caixas, text="Possui lote",
            text_color= COR_AZUL, font= fonte(FONTE_ROTULO, negrito=True),
            variable= self.controla_lote
        )
        self._rap_controla_lote.pack(anchor="w", pady=(0, 4))
        self.controla_val= ctk.BooleanVar(value=True)
        self._rap_controla_val= CaixaSimNao(
            caixas, text="Possui validade",
            text_color= COR_AZUL, font= fonte(FONTE_ROTULO, negrito=True),
            variable= self.controla_val
        )
        self._rap_controla_val.pack(anchor="w")
        
 
        row3 = ctk.CTkFrame(self._sec2, fg_color="transparent")
        row3.pack(fill="x", padx=14, pady=(0, 6))
        row3.grid_columnconfigure((0, 1), weight=1)
        self._data_fab = Campo(row3, "Data de fabricação", placeholder="DD/MM/AAAA")
        self._data_fab.grid(row=0, column=0, padx=(0, 8), sticky="ew")
        self._data_venc = Campo(row3, "Data de vencimento",
                                placeholder="DD/MM/AAAA")
        self._data_venc.grid(row=0, column=1, sticky="ew")
 
        row4 = ctk.CTkFrame(self._sec2, fg_color="transparent")
        row4.pack(fill="x", padx=14, pady=(0, 6))
        row4.grid_columnconfigure((0, 1), weight=1)
        self._quantidade = Campo(row4, "Quantidade *", obrigatorio=True,
                                 tipo="number", placeholder="0")
        self._quantidade.grid(row=0, column=0, padx=(0, 8), sticky="ew")
        self._quantidade._widget.bind("<KeyRelease>", lambda e: self._atualizar_total())
        self._valor_unit = Campo(row4, "Valor unitário (R$) *", obrigatorio=True,
                                 tipo="number", placeholder="0,00")
        self._valor_unit.grid(row=0, column=1, sticky="ew")
        self._valor_unit._widget.bind("<KeyRelease>", lambda e: self._atualizar_total())
 
        self._lbl_total = ctk.CTkLabel(
            self._sec2, text="Valor total: —",
            text_color=COR_AZUL, font=fonte(FONTE_ROTULO, negrito=True), anchor="w")
        self._lbl_total.pack(fill="x", padx=14, pady=(0, 10))
 
        # ── Botões principais ─────────────────────────────────────────────────
        self._row_btns = ctk.CTkFrame(self._scroll, fg_color="transparent")
        self._row_btns.pack(anchor="e", pady=(0, 8))
 
        ctk.CTkButton(
            self._row_btns, text="Cancelar", width=90, height=34,
            fg_color=COR_BRANCO, text_color=COR_TEXTO,
            border_width=1, border_color=COR_CINZA_B, hover_color=COR_CINZA_E,
            command=lambda: self._on_navigate("voltar", "produtos"),
        ).pack(side="left", padx=(0, 8))
 
        ctk.CTkButton(
            self._row_btns, text="Registrar entrada", width=160, height=34,
            fg_color=COR_AZUL_M, text_color=COR_BRANCO, hover_color=COR_AZUL_H,
            command=self._salvar,
        ).pack(side="left")
 
        self._ean.focus()
 
    # ── Leitura EAN ───────────────────────────────────────────────────────────
 
    def _on_leitura_ean(self, ean: str):
        """Chamado ao pressionar Enter no campo EAN."""
        self._card_produto.pack_forget()
        self._frame_cadastro_rapido.pack_forget()
        self._produto_sel  = None
        self._ean_pendente = None
 
        if not ean.strip():
            return
 
        try:
            produto = EstoqueService.buscar_produto_por_ean(ean)
        except Exception as exc:
            self._banner.erro(f"Erro ao buscar produto: {exc}")
            return
 
        if produto:
            # Produto encontrado — exibe card verde
            self._mostrar_produto(produto)
        else:
            # Produto não encontrado — abre mini-form inline
            self._ean_pendente = ean
            self._lbl_ean_rap.configure(text=f"  EAN lido: {ean}")
            self._rap_nome.limpar()
            self._rap_fornecedor.limpar()
            self._rap_marca.limpar()
            self._liberar_caixas_cadastro()
            self._frame_cadastro_rapido.pack(fill="x", padx=14, pady=(0, 8))
            self._rap_nome.focus()
 
    def _on_leitura_nome(self, nome: str):
        """Chamado ao pressionar Enter no campo NOME."""
        self._card_produto.pack_forget()
        self._frame_cadastro_rapido.pack_forget()
        self._produto_sel  = None
        self._nome_pendente = None
 
        if not nome.strip():
            return
 
        try:
            produto = EstoqueService.buscar_produto_por_nome(nome)
        except Exception as exc:
            self._banner.erro(f"Erro ao buscar produto: {exc}")
            return
 
        if produto:
            # Produto encontrado — exibe card verde
            self._mostrar_produto(produto)

    def _buscar_produto_por_id(self, id_: int):
        try:
            p = ProdutoRepo.buscar_por_id(id_)
        except Exception as exc:
            logger.error("Erro ao buscar produto %s: %s", id_, exc)
            self._banner.erro(f"Erro ao buscar produto: {exc}")
            return
        if p:
            self._ean.set(p.ean)
            self._on_leitura_ean(p.ean)

    def _mostrar_produto(self, produto):
        """Card verde do produto + campos do lote conforme o cadastro."""
        self._produto_sel = produto
        controla_lote = bool(getattr(produto, 'controla_lote', True))
        controla_val  = bool(getattr(produto, 'controla_validade', True))

        self._lbl_produto.configure(
            text=(f"  {produto.nome}\n"
                  f"  ·  Fornecedor: {produto.fornecedor or '—'}  ·  "
                  f"Estoque mín.: {produto.estoque_minimo}  ·  "
                  f"Lote: {'Sim' if controla_lote else 'Não'}  ·  "
                  f"Validade: {'Sim' if controla_val else 'Não'}")
        )
        self._card_produto.pack(fill="x", padx=14, pady=(0, 8))
        self._refletir_cadastro(produto)
        self._aplicar_regras_campos(controla_lote, controla_val)
        self._banner._limpar()

        if controla_lote and not self._num_lote.get():
            self._num_lote.focus()
        elif controla_val and not self._data_venc.get():
            self._data_venc.focus()
        else:
            self._quantidade.focus()

    def _refletir_cadastro(self, produto):
        """Caixas do cadastro mostram o que o produto já tem, travadas."""
        for caixa in (self._rap_controla_lote, self._rap_controla_val):
            caixa.configure(state="normal")
        self.controla_lote.set(bool(getattr(produto, 'controla_lote', True)))
        self.controla_val.set(bool(getattr(produto, 'controla_validade', True)))
        for caixa in (self._rap_controla_lote, self._rap_controla_val):
            caixa.configure(state="disabled")

    def _liberar_caixas_cadastro(self):
        """Produto novo: caixas editáveis, marcadas por padrão."""
        for caixa in (self._rap_controla_lote, self._rap_controla_val):
            caixa.configure(state="normal")
        self.controla_lote.set(True)
        self.controla_val.set(True)

    def _aplicar_regras_campos(self, controla_lote: bool, controla_val: bool):
        """Trava e limpa o campo que o produto não usa; fabricação fica sempre livre."""
        for campo, usa in ((self._num_lote, controla_lote), (self._data_venc, controla_val)):
            campo._widget.configure(state="normal", fg_color=self._cor_campo)
            if not usa:
                campo.limpar()
                campo._widget.configure(state="disabled", fg_color=COR_CINZA_B)

    def _liberar_campos_lote(self):
        for campo in (self._num_lote, self._data_venc, self._data_fab):
            campo._widget.configure(state="normal", fg_color=self._cor_campo)

    # ── Cadastro rápido ───────────────────────────────────────────────────────
 
    def _executar_cadastro_rapido(self):
        """
        Cadastra produto com dados mínimos e continua para o formulário do lote.
        EAN novo cujo nome lembra um produto existente abre a janela "EAN novo"
        (vincular / outro produto / não tenho certeza) — ver decidir_ean_novo.
        """
        if not self._rap_nome.validar():
            return
        nome = self._rap_nome.get().strip()
        marca = self._rap_marca.get().strip() or None
        decidir_ean_novo(self, self._ean_pendente, nome, marca, OrigemCodigoEnum.manual, self._usuario.id,
                         criar=self._criar_produto_rapido, usar_produto=self._usar_produto_existente,
                         erro=self._banner.erro)

    def _criar_produto_rapido(self, pendente: bool):
        ean       = self._ean_pendente
        nome      = self._rap_nome.get().strip()
        fornecedor= self._rap_fornecedor.get().strip() or None
        marca     = self._rap_marca.get().strip() or None
        try:
            produto = EstoqueService.criar_produto(
                nome            = nome,
                ean             = ean,
                estoque_minimo  = 0,
                fornecedor      = fornecedor,
                marca           = marca,
                controla_validade= self.controla_val.get(),
                controla_lote   = self.controla_lote.get(),
                usuario_id      = self._usuario.id,
                origem          = OrigemCodigoEnum.manual,
                revisao_pendente= pendente,
            )
            self._produto_sel  = produto
            self._ean_pendente = None
            logger.info("Produto criado via cadastro rápido em T-07: %s [%s]%s", nome, ean,
                        " (pendente de revisão)" if pendente else "")
        except ValueError as exc:
            self._banner.erro(str(exc))
            return
        except Exception as exc:
            logger.error("Erro no cadastro rápido: %s", exc)
            self._banner.erro(f"Erro ao cadastrar produto: {exc}")
            return

        # Fecha mini-form e mostra card verde com produto recém-criado
        self._frame_cadastro_rapido.pack_forget()
        self._mostrar_produto(produto)
        self._banner.sucesso(
            f"Produto '{nome}' cadastrado" + (" (pendente de revisão)" if pendente else "")
            + ". Preencha os dados do lote para registrar a entrada.")

    def _usar_produto_existente(self, produto, mensagem: str):
        """EAN vinculado a um produto já cadastrado: segue a entrada nele."""
        self._ean_pendente = None
        self._frame_cadastro_rapido.pack_forget()
        self._mostrar_produto(produto)
        self._banner.sucesso(mensagem + " Preencha os dados do lote.")

    def _cancelar_cadastro_rapido(self):
        self._frame_cadastro_rapido.pack_forget()
        self._ean_pendente = None
        self._ean.limpar()
        self._ean.focus()
 
    # ── Cálculo ───────────────────────────────────────────────────────────────
 
    def _atualizar_total(self):
        try:
            qtd  = int(self._quantidade.get() or "0")
            vunt = Decimal(self._valor_unit.get().replace(",", ".") or "0")
            total = qtd * vunt
            self._lbl_total.configure(text=f"Valor total calculado: R$ {total:,.2f}")
        except Exception:
            self._lbl_total.configure(text="Valor total: —")
 
    # ── Salvar ────────────────────────────────────────────────────────────────
 
    def _salvar(self):
        if not self._produto_sel:
            self._banner.erro("Identifique o produto pelo código de barras antes de registrar.")
            return
        controla_lote= bool(getattr(self._produto_sel, 'controla_lote', True))
        controla_val = bool(getattr(self._produto_sel, 'controla_validade', True))

        validos = [self._quantidade.validar(), self._valor_unit.validar()]
        # Lote e vencimento obrigatórios só para o produto que os usa.
        if controla_lote and not self._num_lote.get():
            self._num_lote.erro("Campo obrigatório")
            validos.append(False)
        if controla_val and not self._data_venc.get():
            self._data_venc.erro("Campo obrigatório")
            validos.append(False)
        if not all(validos):
            return
 
        data_venc=None
        data_fab= None

        num_lote_final= self._num_lote.get() if controla_lote else ""

        if controla_val:
            data_venc = _parse_date(self._data_venc.get())
            if not data_venc:
                self._data_venc.erro("Data inválida. Use DD/MM/AAAA.")
                return
 
        
        if self._data_fab.get():
                data_fab = _parse_date(self._data_fab.get())
                if not data_fab:
                    self._data_fab.erro("Data inválida. Use DD/MM/AAAA.")
                    return
 
        try:
            qtd = int(self._quantidade.get())
            if qtd <= 0:
                raise ValueError()
        except ValueError:
            self._quantidade.erro("Informe um número inteiro positivo.")
            return
 
        try:
            vunt = Decimal(self._valor_unit.get().replace(",", "."))
            if vunt <= 0:
                raise ValueError()
        except (InvalidOperation, ValueError):
            self._valor_unit.erro("Informe um valor unitário positivo.")
            return

        try:
            lote_salvo=EstoqueService.registrar_entrada_manual(
                produto_id              = self._produto_sel.id,
                num_lote                = num_lote_final,
                nota_fiscal             = self._nota_fiscal.get() or None,
                data_vencimento         = data_venc,
                data_fabricacao         = data_fab,
                quantidade              = qtd,
                valor_unitario          = vunt,
                usuario_id              = self._usuario.id,
                centro_alocacao         = self._centro.get(),
                unidade_estoque         = self._unidade.get(),
                ean_lido                = self._ean.get() or None,
            )
        except ValueError as exc:
            self._banner.erro(str(exc))
            return
        except Exception as exc:
            logger.error("Erro ao registrar entrada: %s", exc)
            self._banner.erro(f"Erro ao registrar: {exc}")
            return
 
        # Verificar estoque mínimo pós-entrada
        aviso = ""
        try:
            saldo  = LoteRepo.saldo_total_produto(self._produto_sel.id)
            minimo = self._produto_sel.estoque_minimo
            if minimo > 0 and saldo <= minimo:
                aviso = f" · Atenção: saldo ({saldo}) ainda abaixo do mínimo ({minimo})."
        except Exception:
            pass
        
        lote_msg= (num_lote_final if controla_lote
                   else f"sem lote — identificador interno {lote_salvo.num_lote}")
        nome_prod = self._produto_sel.nome
        nf        = self._nota_fiscal.get()
        self._banner.sucesso(
            f"Entrada registrada: {qtd} unid. de '{nome_prod}' · "
            f"Lote: {lote_msg} · NF: {nf or '—'}.{aviso}", 15000
        )
 
        # ── Modo lote em lote: oferecer próxima ação ──────────────────────────
        self._oferecer_proxima_acao(nome_prod)
 
    def _oferecer_proxima_acao(self, nome_produto: str):
        """Exibe botões para registrar o próximo lote sem reiniciar todo o fluxo."""
        # Remove botões anteriores se existirem
        for w in self._scroll.winfo_children():
            if getattr(w, "_proximo_lote_bar", False):
                w.destroy()
 
        bar = ctk.CTkFrame(self._scroll, fg_color=COR_AZUL_BG,
                           corner_radius=8, border_width=1, border_color=COR_AZUL_M)
        bar._proximo_lote_bar = True
        bar.pack(fill="x", pady=(8, 0))
 
        ctk.CTkLabel(
            bar,
            text=f"Entrada de '{nome_produto[:30]}' registrada. O que deseja fazer?",
            font=fonte(FONTE_AUX), text_color=COR_AZUL, anchor="w",
        ).pack(side="left", padx=14, pady=10)
 
        ctk.CTkButton(
            bar, text="Próximo lote deste produto", width=190, height=28,
            fg_color=COR_AZUL_M, text_color=COR_BRANCO, hover_color=COR_AZUL_H,
            font=fonte(FONTE_CORPO),
            command=lambda: self._proximo_lote(manter_produto=True),
        ).pack(side="right", padx=8, pady=8)
 
        ctk.CTkButton(
            bar, text="Próximo produto", width=130, height=28,
            fg_color=COR_BRANCO, text_color=COR_AZUL_M,
            border_width=1, border_color=COR_AZUL_M,
            hover_color=COR_AZUL_BG, font=fonte(FONTE_CORPO),
            command=lambda: self._proximo_lote(manter_produto=False),
        ).pack(side="right", pady=8)
 
    def _proximo_lote(self, manter_produto: bool):
        """Limpa apenas o formulário do lote, mantendo ou não o produto selecionado."""
        produto_anterior = self._produto_sel if manter_produto else None
 
        # Limpa campos do lote (liberados antes: campo travado não apaga)
        self._liberar_campos_lote()
        for campo in [self._num_lote, self._nota_fiscal,
                      self._data_fab, self._data_venc,
                      self._quantidade, self._valor_unit]:
            campo.limpar()
        self._lbl_total.configure(text="Valor total: —")
        self._banner._limpar()
 
        # Remove barra de próxima ação
        for w in self._scroll.winfo_children():
            if getattr(w, "_proximo_lote_bar", False):
                w.destroy()
 
        if manter_produto and produto_anterior:
            # Mantém o produto selecionado — foca direto no lote
            self._produto_sel = produto_anterior
            self._mostrar_produto(produto_anterior)
        else:
            # Reinicia a busca de produto
            self._produto_sel = None
            self._card_produto.pack_forget()
            self._ean.limpar()
            
            self._liberar_campos_lote()
            self._ean.focus()
 
    def _limpar(self):
        self._produto_sel  = None
        self._ean_pendente = None
        self._ean.limpar()
        self._card_produto.pack_forget()
        self._frame_cadastro_rapido.pack_forget()
        self._liberar_campos_lote()
        for campo in [self._num_lote, self._nota_fiscal, self._data_fab,
                      self._data_venc, self._quantidade, self._valor_unit]:
            campo.limpar()
        self._lbl_total.configure(text="Valor total: —")
        self._ean.focus()
    
    def limpar_memoria(self):
        """Solta a referência ao objeto SQLAlchemy do produto."""
        if hasattr(self, '_produto_sel'):
            self._produto_sel = None
        if hasattr(self, '_ean_pendente'):
            self._ean_pendente = None
 
 
# ── Utilitário ────────────────────────────────────────────────────────────────
 
def _parse_date(texto: str) -> date | None:
    if not texto:
        return None
    
    texto = texto.strip()
    for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(texto, fmt).date()
        except ValueError:
            continue
    return None