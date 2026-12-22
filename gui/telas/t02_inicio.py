"""
gui.telas.t02_inicio.py
Tela T-02 - Painel de situação (KPIs de estoque, lotes vencidos/a vencer).
"""

import logging
from datetime import date, datetime
import customtkinter as ctk

from Modulo_02_estoque import CadastroService, EstoqueService

logger= logging.getLogger(__name__)

from gui.componentes.carga_fundo import CargaFundo
from gui.componentes.popup_lista import PopupLista
from gui.componentes.tabela_canvas import Coluna, Selo, TabelaCanvas, Texto
from gui.componentes.tema import (
    ALTURA_TOPBAR, COR_AMBER, COR_AMBER_BG, COR_AMBER_BORDA, COR_AMBER_H, COR_AMBER_T, COR_AZUL,
    COR_BRANCO, COR_CINZA_B, COR_CINZA_E, COR_NEUTRO_BG, COR_TEXTO_SEC,
    COR_TEXTO_AUX, COR_VERM, COR_VERM_BG, COR_VERM_BORDA, COR_VERM_H, FONTE_AUX,
    FONTE_CORPO, FONTE_DESTAQUE, FONTE_ROTULO, FONTE_TITULO, fonte,
)

# Colunas dos pop-ups dos cards (escala 1,0). A soma das mínimas cabe na
# largura mínima do PopupLista; as com peso dividem a sobra e quebram o texto.
_COLUNAS_VENCIDOS = [
    Coluna("Produto",    130, peso=4),
    Coluna("Lote",        70, peso=1),
    Coluna("Centro",      90),
    Coluna("Qtd",         56, alinhar="center"),
    Coluna("Vencimento", 100, alinhar="center"),
    Coluna("Vencido há",  90, alinhar="center"),
]
# Lotes a vencer em até 30 dias (quadro da tela). Duplo clique copia a célula;
# clique/Ctrl+clique seleciona linhas e Ctrl+C copia com cabeçalho.
_COLUNAS_A_VENCER = [
    Coluna("Produto",    200, peso=4),
    Coluna("Lote",       100, peso=1),
    Coluna("Centro",      90),
    Coluna("Qtd",         60, alinhar="center"),
    Coluna("Vencimento", 100, alinhar="center"),
    Coluna("Vence em",   110, alinhar="center"),
]
_DIAS_A_VENCER = 30
_COLUNAS_ESTOQUE_BAIXO = [
    Coluna("Produto",        200, peso=1),
    Coluna("Saldo",           80, alinhar="center"),
    Coluna("Estoque mínimo", 120, alinhar="center"),
]

def _consultar_kpis()->dict:
    """
    Consulta os KPIs de situação de estoque via EstoqueService.
    Retorna dicionário com contagens para exibição nos cards.
    """
    hoje= date.today()
    kpis={
        "produtos_ativos":  0,
        "lotes_vencidos":   0,
        "lotes_vencendo_30": 0,
        "estoque_baixo":    0,
        "mov_hoje":         0,
        "lista_vencidos":   [],   # SituacaoLoteDTO — pop-up do card "Lotes vencidos"
        "lista_estoque_baixo": [],  # linhas da vw_saldo_produtos — pop-up do card
        "lista_vencendo_30": [],  # SituacaoLoteDTO — quadro "Lotes a vencer em 30 dias"
    }

    try:
        # Saldo via vw_saldo_produtos: exclui vencidos ainda não retirados,
        # inclui lotes "de consumo" sem data_vencimento (soma feita no banco).
        produtos_view = EstoqueService.listar_view_produtos()
        kpis["produtos_ativos"] = sum(1 for p in produtos_view if p.ativo)

        # Estoque abaixo do mínimo — o mesmo cálculo do card do Dashboard
        # (T-22); a lista alimenta o pop-up do card, sem nova consulta.
        kpis["lista_estoque_baixo"] = EstoqueService.filtrar_abaixo_minimo(produtos_view)
        kpis["estoque_baixo"] = len(kpis["lista_estoque_baixo"])

        # Lotes vencidos / vencendo em até 30 dias — só de produtos ativos,
        # como no Dashboard (T-22)
        for l in EstoqueService.listar_situacao_lotes(apenas_produtos_ativos=True):
            if l.data_vencimento is None:
                continue
            if l.situacao == "vencido":
                kpis["lotes_vencidos"] += 1
                kpis["lista_vencidos"].append(l)
            elif l.situacao in ("vence_7d", "vence_15d", "vence_30d"):
                kpis["lotes_vencendo_30"] += 1
                kpis["lista_vencendo_30"].append(l)
        kpis["lista_vencendo_30"].sort(key=lambda l: (l.data_vencimento, l.produto_nome or ""))

        # Movimentações do dia
        inicio_hoje= datetime.combine(hoje,datetime.min.time())
        kpis["mov_hoje"] = EstoqueService.contar_movimentacoes_desde(inicio_hoje)
    except Exception as exc:
        logger.error("Erro ao consultar KPIs:%s",exc)
    return kpis

class TelaInicio(ctk.CTkFrame):
    """Tela inicial com KPIs e Painel de alertas- UC-07, UC-17,RF-22."""

    REFRESH_MS=120_000 # atualiza KPIs a cada 2 minutos

    # Cards que abrem um pop-up com a lista ao clicar -> método que abre.
    _ABRIR_CARD = {
        "lotes_vencidos": "_mostrar_detalhes_vencidos",
        "estoque_baixo":  "_mostrar_estoque_baixo",
    }

    def __init__(self,master,usuario, on_navigate=None):
        super().__init__(master,fg_color=COR_CINZA_E,corner_radius=0)
        self._usuario = usuario
        self._timer   = None
        self._on_navigate = on_navigate
        self._lista_vencidos = []        # preenchidas por _aplicar_kpis()
        self._lista_estoque_baixo = []
        self._carregado = False          # primeira carga já chegou?
        # Aviso de revisão de cadastro (um produto, vários EAN): só admin e TI.
        perfil = getattr(getattr(usuario, "perfil", None), "value", getattr(usuario, "perfil", ""))
        self._ver_revisao = perfil in ("admin", "ti")
        self._carga = CargaFundo(self)
        self._construir()
        self._atualizar()
    
    def _construir(self):
        #Topbar
        topbar= ctk.CTkFrame(self,fg_color=COR_BRANCO, height=ALTURA_TOPBAR, corner_radius=0)
        topbar.pack(fill="x")
        topbar.pack_propagate(False)
        ctk.CTkLabel(topbar, text="Painel de situação",
                     font=fonte(FONTE_TITULO, negrito=True),
                     text_color= COR_AZUL).pack(side="left", padx=16, pady=10)
        self._lbl_ts = ctk.CTkLabel(topbar, text="", text_color=COR_TEXTO_AUX, 
                                         font= fonte(FONTE_AUX))
        self._lbl_ts.pack(side="right", padx=16)

        #Banner de lotes vencidos(oculto por padrão)
        self._banner= ctk.CTkFrame(self, fg_color=COR_VERM_BG, corner_radius=6,
                               border_width=1, border_color=COR_VERM_BORDA)
        self._lbl_banner= ctk.CTkLabel(
            self._banner, text="", text_color=COR_VERM,
            font=fonte(FONTE_CORPO), wraplength=800,justify="left"
        )
        self._lbl_banner.pack(side="left",padx=14,pady=8)
        # Sem botão: a lista dos vencidos abre pelo card "Lotes vencidos".

        # Aviso de revisão de cadastro (âmbar, oculto por padrão; só admin/TI):
        # produtos "não tenho certeza" + EAN vinculados na entrada a conferir.
        self._aviso_revisao = ctk.CTkFrame(self, fg_color=COR_AMBER_BG, corner_radius=6,
                                           border_width=1, border_color=COR_AMBER_BORDA)
        ctk.CTkButton(self._aviso_revisao, text="Revisar ›", width=110, height=30,
                      fg_color=COR_AMBER_T, hover_color=COR_AMBER_H, text_color=COR_BRANCO,
                      font=fonte(FONTE_CORPO, negrito=True),
                      command=lambda: self._on_navigate and self._on_navigate("revisao_cadastro")
                      ).pack(side="right", padx=10, pady=6)
        self._lbl_aviso_revisao = ctk.CTkLabel(self._aviso_revisao, text="", text_color=COR_AMBER_T,
                                               font=fonte(FONTE_CORPO, negrito=True), anchor="w",
                                               justify="left", wraplength=820)
        self._lbl_aviso_revisao.pack(side="left", padx=14, pady=8, fill="x", expand=True)

        #Grid de KPIs cards
        self._frame_kpis= ctk.CTkFrame(self, fg_color="transparent")
        self._frame_kpis.pack(fill="x",padx=16,pady=(12,0))
        for i in range(4):
            self._frame_kpis.grid_columnconfigure(i,weight=1)
        
        self._cards={}
        specs=[
            ("produtos_ativos",  "Produtos ativos",          COR_AZUL, ""),
            ("lotes_vencidos",   "Lotes vencidos",           COR_VERM, ""),
            ("estoque_baixo",    "Estoque abaixo do mínimo", COR_AMBER, "produtos"),
            ("mov_hoje",         "Movimentações hoje",       COR_AZUL,  "entradas + saídas"),
        ]

        for col,(chave,titulo,cor,sub) in enumerate(specs):
            card= ctk.CTkFrame( self._frame_kpis, fg_color=COR_BRANCO,
                               corner_radius=8,border_width= 1, border_color=COR_CINZA_B)
            card.grid(row=0,column=col,padx=(0 if col==0 else 8,0), pady=0, sticky="ew")
            ctk.CTkLabel(card, text=titulo.upper(),
                         text_color=COR_TEXTO_AUX,
                         font=fonte(FONTE_ROTULO, negrito=True)).pack(anchor="w",padx=14,pady=(12,0))
            lbl_val= ctk.CTkLabel(card, text="—",text_color=cor,
                                  font=fonte(FONTE_DESTAQUE, negrito=True))
            lbl_val.pack(anchor="w",padx=14)
            ctk.CTkLabel(card,text=sub,text_color=COR_TEXTO_AUX,
                         font=fonte(FONTE_AUX)).pack(anchor="w",padx=14,pady=(0,12))
            self._cards[chave]=lbl_val
            if chave in self._ABRIR_CARD:
                self._tornar_clicavel(card, cor, getattr(self, self._ABRIR_CARD[chave]))

        #Tabela vencimentos próximos
        frame_tab= ctk.CTkFrame(self,fg_color=COR_BRANCO,corner_radius=8,
                                border_width=1,border_color=COR_CINZA_B)
        frame_tab.pack(fill="both", expand=True, padx=16,pady=12)
        self._lbl_titulo_30 = ctk.CTkLabel(frame_tab, text=f"Lotes a vencer em {_DIAS_A_VENCER} dias",
                                           font=fonte(FONTE_ROTULO, negrito=True),
                                           text_color=COR_AZUL)
        self._lbl_titulo_30.pack(anchor="w",padx=14,pady=(10,4))
        # Lista no canvas: dá para copiar lote e produto (duplo clique ou Ctrl+C).
        self._tabela_30 = TabelaCanvas(frame_tab, _COLUNAS_A_VENCER, copiavel=True)
        self._tabela_30.pack(fill="both", expand=True, padx=14, pady=(0, 12))
        self._tabela_30.mostrar_mensagem("Carregando...")

    def _tornar_clicavel(self, card: ctk.CTkFrame, cor_destaque: str, ao_clicar):
        """
        Card que abre a lista do indicador num pop-up. Cursor de mão e
        contorno na cor do indicador mostram que é clicável.
        """
        card.configure(cursor="hand2")   # os filhos herdam o cursor do frame

        def realcar(_e=None):
            card.configure(border_color=cor_destaque)

        def apagar(e):
            # Passar do card para um rótulo dentro dele também gera <Leave>:
            # só apaga quando o ponteiro saiu de fato do card.
            dentro = card.winfo_containing(e.x_root, e.y_root)
            if dentro is not None and str(dentro).startswith(str(card)):
                return
            card.configure(border_color=COR_CINZA_B)

        # Só o card e seus rótulos: CTkFrame.bind já liga o canvas interno do
        # frame (também listado em winfo_children) — ligá-lo de novo abriria
        # o pop-up duas vezes por clique.
        rotulos = [w for w in card.winfo_children() if isinstance(w, ctk.CTkLabel)]
        for w in (card, *rotulos):
            w.bind("<Button-1>", lambda _e: ao_clicar())
            w.bind("<Enter>", realcar)
            w.bind("<Leave>", apagar)

    def _abrir_baixa_vencidos(self):
        """Envia para a tela de retirada os mesmos lotes vencidos listados no pop-up."""
        lotes_vencidos_raw = [
            {"ean": l.produto_ean, "lote": l.num_lote,
             "quantidade": l.quantidade_atual, "nome": l.produto_nome}
            for l in (self._lista_vencidos or [])
        ]
        # Encaminha o destino junto com a lista estruturada de lotes no argumento extra
        self._on_navigate("baixa_vencido", lotes_vencidos_raw)
    
    def _atualizar(self):
        """
        Consulta os KPIs em segundo plano (CargaFundo) e reagenda o refresh.
        Até a resposta chegar, a tela mostra os valores anteriores ("—" e
        "Carregando..." na primeira vez) sem travar a janela.
        """
        self._timer = None
        self._carga.executar("kpis", _consultar_kpis, self._aplicar_kpis, self._falha_kpis)
        if self._ver_revisao:
            self._carga.executar("revisao", CadastroService.resumo_revisao, self._aplicar_revisao,
                                 lambda exc: logger.error("Falha ao contar revisões de cadastro: %s", exc))

    def _aplicar_revisao(self, resumo):
        if resumo.total > 0:
            self._lbl_aviso_revisao.configure(
                text=f"⚠  {resumo.total} produto(s) aguardando revisão de cadastro — códigos de barras "
                     f"vinculados na entrada ou cadastros marcados “não tenho certeza”.")
            self._aviso_revisao.pack(fill="x", padx=16, pady=(10, 0), before=self._frame_kpis)
        else:
            self._aviso_revisao.pack_forget()

    def _falha_kpis(self, exc):
        logger.error("Falha ao atualizar KPIs:%s", exc)
        self._aplicar_kpis({})

    def _aplicar_kpis(self, kpis: dict):
        """Desenha os KPIs recebidos (thread do Tk) e agenda o próximo refresh."""
        self._carregado = True
        #atualiza cards
        for chave, lbl in self._cards.items():
            lbl.configure(text=str(kpis.get(chave,"—")))
        
        # Listas dos pop-ups dos cards (as mesmas que geram as contagens)
        n_venc= kpis.get("lotes_vencidos",0)
        self._lista_vencidos=kpis.get("lista_vencidos",[])
        self._lista_estoque_baixo=kpis.get("lista_estoque_baixo",[])

        # Banner de vencidos
        if n_venc>0:
            self._lbl_banner.configure(
                text=f"Atenção: {n_venc} lote(s) vencido(s) com saldo em estoque",
            )
            # acima do aviso de revisão, se houver (vencido é o alerta mais grave)
            antes = self._aviso_revisao if self._aviso_revisao.winfo_manager() else self._frame_kpis
            self._banner.pack(fill="x", padx=16, pady=(10, 0), before=antes)
        else:
            self._banner.pack_forget()
        
        # Quadro de lotes a vencer em até 30 dias
        self._preencher_a_vencer(kpis.get("lista_vencendo_30", []))
        
        #Timestamp
        self._timer=self.after(self.REFRESH_MS,self._atualizar)
    
    def _preencher_a_vencer(self, lotes: list):
        """Lotes a vencer em até 30 dias, do mais próximo ao mais distante, com a quantidade."""
        hoje = date.today()
        self._lbl_titulo_30.configure(text=f"Lotes a vencer em {_DIAS_A_VENCER} dias ({len(lotes)})")
        posicao = self._tabela_30.posicao_rolagem()
        self._tabela_30.limpar()
        if not lotes:
            self._tabela_30.mostrar_mensagem(f"Nenhum lote a vencer nos próximos {_DIAS_A_VENCER} dias.")
            return
        linhas = []
        for l in lotes:
            dias = (l.data_vencimento - hoje).days
            texto = "hoje" if dias == 0 else f"{dias} dia(s)"
            if dias <= 7:
                selo = Selo(texto, COR_VERM_BG, COR_VERM)
            elif dias <= 15:
                selo = Selo(texto, COR_AMBER_BG, COR_AMBER_T)
            else:
                selo = Selo(texto, COR_NEUTRO_BG, COR_TEXTO_SEC)
            linhas.append([Texto(l.produto_nome), Texto(l.num_lote or "S/L"),
                           Texto(l.centro_alocacao.value.capitalize()), Texto(str(l.quantidade_atual)),
                           Texto(l.data_vencimento.strftime("%d/%m/%Y")), selo])
        self._tabela_30.adicionar_linhas(linhas)
        self._tabela_30.rolar_para(posicao)   # o refresh de 2 min não perde a rolagem

    def _mostrar_detalhes_vencidos(self):
        """Pop-up (card "Lotes vencidos") com os lotes vencidos e a opção de dar baixa."""
        hoje = date.today()
        linhas = [
            [Texto(l.produto_nome), Texto(l.num_lote or "S/L"),
             Texto(l.centro_alocacao.value.capitalize()), Texto(str(l.quantidade_atual)),
             Texto(l.data_vencimento.strftime("%d/%m/%Y")),
             Texto(f"{(hoje - l.data_vencimento).days} dia(s)")]
            for l in (self._lista_vencidos or [])
        ]
        PopupLista(
            self, "Lotes vencidos", COR_VERM, _COLUNAS_VENCIDOS, linhas,
            texto="Os seguintes lotes já passaram da data de validade:",
            rodape="Favor realizar a retirada de estoque.",
            vazio=("Nenhum lote vencido com saldo em estoque." if self._carregado
                   else "Carregando..."),
            acoes=[("Dar baixa", COR_VERM, COR_VERM_H, self._abrir_baixa_vencidos)],
            largura_ideal=820,
        )

    def _mostrar_estoque_baixo(self):
        """Pop-up (card "Estoque abaixo do mínimo"): produtos com saldo <= mínimo."""
        linhas = []
        for p in (self._lista_estoque_baixo or []):
            saldo = int(p.saldo_total) if p.saldo_total is not None else 0
            linhas.append([Texto(p.nome), Texto(str(saldo)), Texto(str(p.estoque_minimo))])
        PopupLista(
            self, "Estoque abaixo do mínimo", COR_AMBER_T, _COLUNAS_ESTOQUE_BAIXO, linhas,
            texto="Produtos ativos com saldo igual ou abaixo do estoque mínimo "
                  "(lotes vencidos não entram no saldo):",
            vazio=("Nenhum produto abaixo do estoque mínimo." if self._carregado
                   else "Carregando..."),
            largura_ideal=640,
        )

    def destroy(self):
        """Cancela o timer e a carga pendente ao destruir tela"""
        if self._timer:
            self.after_cancel(self._timer)
        self._carga.cancelar()
        super().destroy()

    def limpar_memoria(self):
        """Para o timer de auto-refresh e limpa as listas dos pop-ups."""
        if hasattr(self, '_timer') and self._timer is not None:
            self.after_cancel(self._timer)
            self._timer = None

        for nome in ("_lista_vencidos", "_lista_estoque_baixo"):
            lista = getattr(self, nome, None)
            if lista is not None:
                lista.clear()
                setattr(self, nome, None)
