"""
gui · telas · t10_posicao_estoque.py
Tela T-10 — Posição atual do estoque por lote — todos os perfis (UC-07).
Exibe produto, lote, nota fiscal, saldo, vencimento e situação.
Ações de Entrada/Retirada disponíveis apenas para Técnico.
"""
import logging
import customtkinter as ctk

from Modulo_02_estoque import EstoqueService
from gui.componentes.form_widgets import FeedbackBanner, botao_voltar_se_houver
from gui.componentes.carga_fundo import CargaFundo
from gui.componentes.tabela_canvas import TabelaCanvas, Coluna, Texto, Selo, Botao, Botoes

logger= logging.getLogger(__name__)

from gui.componentes.tema import (
    ALTURA_CONTROLE, ALTURA_TOPBAR, COR_AMBER_BG, COR_AMBER_T, COR_AZUL, COR_AZUL_M,
    COR_BRANCO, COR_CINZA_B, COR_CINZA_E, COR_NEUTRO_BG, COR_TEXTO, COR_TEXTO_AUX,
    COR_TEXTO_FORTE, COR_TEXTO_SEC, COR_VERDE_BG, COR_VERDE_T, COR_VERM, COR_VERM_BG,
    FONTE_AUX, FONTE_CORPO, FONTE_TITULO, fonte,
)

_SITUACAO_COR = {
    "Vencido":       (COR_VERM_BG, COR_VERM),
    "Vence em 7d":   (COR_VERM_BG, COR_VERM),
    "Vence em 15d":   (COR_AMBER_BG, COR_AMBER_T),
    "Vence em 30d":  (COR_AMBER_BG, COR_AMBER_T),
    "Normal":        (COR_VERDE_BG, COR_VERDE_T),
    "Uso Contínuo":   (COR_VERDE_BG, COR_VERDE_T),
}

# Larguras mínimas na escala 1,0; as colunas com peso dividem a sobra e
# quebram o texto. A soma das mínimas cabe em 1280×720 sem rolagem lateral.
_COLUNAS = [
    Coluna("Produto",     150, peso=4),
    Coluna("Lote",         90, peso=1),
    Coluna("Nota fiscal",  84, peso=1),
    Coluna("Centro",       96),
    Coluna("Unidade",      84),
    Coluna("Qtd atual",    76, alinhar="center"),
    Coluna("Vencimento",   96, alinhar="center"),
    Coluna("Situação",    116, alinhar="center"),
    Coluna("Ações",       180, alinhar="center"),
]


_SITUACAO_LABEL = {
    "uso_continuo": "Uso Contínuo",
    "vencido":      "Vencido",
    "vence_7d":     "Vence em 7d",
    "vence_15d":    "Vence em 15d",
    "vence_30d":    "Vence em 30d",
    "normal":       "Normal",
    }

class TelaPosicaoEstoque(ctk.CTkFrame):
    #posição atual do estoque por lote- somente leitura para TI, com ações para administração e Tecnico
    def __init__(self, master, usuario, on_navigate, produto_id:int=None):
        super().__init__(master,fg_color=COR_CINZA_E,corner_radius=0)
        self._usuario = usuario
        self._on_navigate= on_navigate
        self._produto_id= produto_id
        self._linhas= [] #(lote, produto, situacao)
        self.permissao= usuario.perfil.value in ("tecnico", "admin", "ti")
        self._timer_busca= None
        self._pagina_atual = 0          
        self._itens_por_pagina = 30 # Lotes ocupam menos espaço visual, podemos renderizar 30 por vez
        self._lista_filtrada_atual = [] 
        self._carregando_pagina = False 
        self._timer_scroll = None
        self._dados_prontos = False      # os lotes já chegaram do banco?
        self._estado_pendente = None     # restaurar_estado pedido antes de os lotes chegarem
        self._carga = CargaFundo(self)
        self._construir()
        self._carregar()
        self._monitorar_scroll()

    #___ Construçãp_________________________________________________________________________________________
    def _construir(self):
        self._topbar=ctk.CTkFrame(self,fg_color=COR_BRANCO, height=ALTURA_TOPBAR, corner_radius=0)
        self._topbar.pack(fill="x")
        self._topbar.pack_propagate(False)
        botao_voltar_se_houver(self._topbar, self._on_navigate)
        ctk.CTkLabel(self._topbar, text="Estado atual do estoque",
                     font=fonte(FONTE_TITULO, negrito=True),
                     text_color=COR_AZUL).pack(side="left", padx=16, pady=10)
        ctk.CTkButton(self._topbar, text="Atualizar", width=90, height=ALTURA_CONTROLE,
                      fg_color=COR_BRANCO, text_color=COR_TEXTO_FORTE,
                      border_width=1, border_color=COR_CINZA_B,
                      hover_color=COR_CINZA_E, font=fonte(FONTE_CORPO),
                      command=self._carregar).pack(side="right", padx=16, pady=8)
        
        #Filtros
        filt= ctk.CTkFrame(self, fg_color="transparent")
        filt.pack(fill="x", padx=16, pady=(10,0))
        

        self._entry_busca= ctk.CTkEntry(
            filt, placeholder_text="Buscar produto ou lote",
            height=32, width=260, corner_radius=6)
        self._entry_busca.pack(side="left")
        self._entry_busca.bind("<KeyRelease>",self._agendar_filtro)

        self._opt_centro= ctk.CTkOptionMenu(
            filt, values=["Todos os centros", "Almoxarifado", "Farmacia","Deposito"],
            width=150, height=32, corner_radius=6,
            fg_color=COR_BRANCO, button_color= COR_AZUL_M, text_color=COR_TEXTO_FORTE,
            command=lambda _: self._filtrar())
        self._opt_centro.pack(side="left", padx=8)

        self._opt_situacao= ctk.CTkOptionMenu(
            filt,
            values=["Todas as situações", "Normal", 
                    "Vence em 30d", "Vence em 15d", "Vence em 7d", "Vencido"],
                    width=170, height=32, corner_radius=6,
                    fg_color=COR_BRANCO, button_color=COR_AZUL_M, text_color=COR_TEXTO_FORTE,
                    command=lambda _: self._filtrar())
        self._opt_situacao.pack(side="left", padx=(0,8))

        ctk.CTkButton(filt, text="Limpar", width=70, height=32,
                      fg_color=COR_BRANCO, text_color=COR_TEXTO_FORTE,
                      border_width=1, border_color=COR_CINZA_B,
                      hover_color=COR_CINZA_E,
                      command= self._limpar_filtros).pack(side="left")
        
        self._banner= FeedbackBanner(self)
        self._banner.pack(fill="x", padx=16)
        
        # Lista desenhada num canvas (TabelaCanvas): widgets por célula
        # travavam o scroll infinito e o A+/A-. Duplo clique copia a célula.
        self._tabela = TabelaCanvas(self, _COLUNAS, copiavel=True)
        self._tabela.pack(fill="both", expand=True, padx=16, pady=(10, 0))

        self._lbl_rodape= ctk.CTkLabel(
            self, text="", text_color=COR_TEXTO_AUX, font=fonte(FONTE_AUX))
        self._lbl_rodape.pack(anchor="w", padx=18, pady=(0,8))
    
    
    #___________Dados___________________________________________________________________
    def _carregar(self):
        """Busca os lotes em segundo plano (CargaFundo); a tela abre na hora
        com "Carregando..." e os filtros já usáveis."""
        produto_id = self._produto_id

        def buscar():
            nome_produto_filtro = ""
            if produto_id:
                produto_ref = EstoqueService.buscar_produto_por_id(produto_id)
                if produto_ref:
                    nome_produto_filtro = produto_ref.nome
            # apenas_com_saldo=True (padrão) já exclui lotes esgotados na origem.
            return nome_produto_filtro, EstoqueService.listar_situacao_lotes(produto_id=produto_id)

        self._dados_prontos = False
        self._tabela.mostrar_mensagem("Carregando...")
        self._lbl_rodape.configure(text="")
        self._carga.executar("lotes", buscar, self._ao_carregar, self._falha_carga)

    def _falha_carga(self, exc: Exception):
        logger.error("Erro ao carregar posição estoque: %s", exc)
        self._banner.erro(str(exc))
        self._erro_na_tela(str(exc))

    def _ao_carregar(self, resultado):
        nome_produto_filtro, lotes = resultado
        self._linhas = [
            (dto, _SITUACAO_LABEL.get(dto.situacao, "Normal"))
            for dto in lotes
        ]
        if nome_produto_filtro:
            self._entry_busca.delete(0, "end")
            self._entry_busca.insert(0, nome_produto_filtro)

        self._dados_prontos = True
        if self._estado_pendente is not None:
            estado, self._estado_pendente = self._estado_pendente, None
            self.restaurar_estado(estado)
        else:
            self._filtrar()
    
    def _filtrar(self):
        if not self._dados_prontos:
            return   # segue "Carregando..."; o filtro se aplica quando os lotes chegarem
        busca = self._entry_busca.get().lower().strip()
        centro = self._opt_centro.get()
        situacao = self._opt_situacao.get()

        filtrados = []
        for dto, s in self._linhas:
            try:
                nome_prod = dto.produto_nome.lower() if dto.produto_nome else ""
                num_lote = dto.num_lote.lower() if dto.num_lote else ""
                nf_segura = dto.nota_fiscal.lower() if dto.nota_fiscal else ""

                centro_val = ""
                if dto.centro_alocacao:
                    centro_val = str(getattr(dto.centro_alocacao, 'value', dto.centro_alocacao)).lower()

                nome_ok = (busca in nome_prod or busca in num_lote or busca in nf_segura)
                centro_ok = (centro == "Todos os centros" or centro_val in centro.lower())
                situacao_ok = (situacao == "Todas as situações" or s == situacao)

                if nome_ok and centro_ok and situacao_ok:
                    filtrados.append((dto, s))

            except Exception as e:
                logger.error(f"Falha ao filtrar o lote {getattr(dto, 'lote_id', 'Desconhecido')}: {e}")
                continue
                
        # --- ATIVA A PAGINAÇÃO ---
        self._lista_filtrada_atual = filtrados
        self._pagina_atual = 0
        self._tabela.limpar()
        self._renderizar_proxima_pagina()

    def _renderizar_proxima_pagina(self):
        self._carregando_pagina = True

        inicio = self._pagina_atual * self._itens_por_pagina
        fim = inicio + self._itens_por_pagina

        lote_linhas = self._lista_filtrada_atual[inicio:fim]
        self._renderizar(lote_linhas, inicio)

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
        busca = self._entry_busca.get().strip()
        centro = self._opt_centro.get()
        situacao = self._opt_situacao.get()

        if not busca and centro == "Todos os centros" and situacao == "Todas as situações":
            return

        self._entry_busca.delete(0, "end")
        self._opt_centro.set("Todos os centros")
        self._opt_situacao.set("Todas as situações")
        self._filtrar()

    def _renderizar(self, linhas, indice_inicial: int):
        if not linhas and indice_inicial == 0:
            self._tabela.mostrar_mensagem("Nenhum lote encontrado.")
            self._lbl_rodape.configure(text="")
            return

        novas = []
        for dto, situacao in linhas:
            venc_str = dto.data_vencimento.strftime("%d/%m/%Y") if dto.data_vencimento else "—"
            acoes = None
            if self.permissao:
                pid = dto.produto_id
                centro_val = dto.centro_alocacao.value
                pode_retirar = situacao != "Vencido"   # retirada bloqueada para lote vencido
                acoes = Botoes([
                    Botao("Entrada", lambda p=pid: self._on_navigate("entrada_manual", extra=p),
                          cor=COR_TEXTO, hover=COR_CINZA_E),
                    Botao("Retirada",
                          lambda p=pid, c=centro_val: self._on_navigate(
                              "retirada", extra={"produto_id": p, "centro_origem": c}),
                          cor=COR_TEXTO, hover=COR_CINZA_E, ativo=pode_retirar),
                ])
            novas.append([
                Texto(dto.produto_nome),
                Texto(dto.num_lote or "S/L"),
                Texto(dto.nota_fiscal or "S/N"),
                Texto(dto.centro_alocacao.value.capitalize()),
                Texto(dto.unidade_estoque.value.capitalize()),
                Texto(str(dto.quantidade_atual)),
                Texto(venc_str),
                Selo(situacao, *_SITUACAO_COR.get(situacao, (COR_NEUTRO_BG, COR_TEXTO_SEC))),
                acoes,
            ])
        self._tabela.adicionar_linhas(novas)

        total_encontrado = len(self._lista_filtrada_atual)
        vencidos = sum(1 for _, s in self._lista_filtrada_atual if s == "Vencido")
        self._lbl_rodape.configure(
            text=f"{self._tabela.total_linhas} de {total_encontrado} lote(s)"
                 + (f" · {vencidos} vencido(s)" if vencidos else ""))

    def _erro_na_tela(self, detalhe: str):
        self._tabela.mostrar_mensagem(f"Erro ao carregar estoque:\n{detalhe}")

    # ── Navegação (voltar de Entrada / Retirada) ──────────────────────────────

    def capturar_estado(self) -> dict:
        return {"busca": self._entry_busca.get(), "centro": self._opt_centro.get(),
                "situacao": self._opt_situacao.get(), "paginas": self._pagina_atual,
                "rolagem": self._tabela.posicao_rolagem()}

    def restaurar_estado(self, estado: dict):
        """Reaplica filtros, páginas carregadas e posição da rolagem."""
        if not self._dados_prontos:
            self._estado_pendente = estado   # aplicado em _ao_carregar
            return
        self._entry_busca.delete(0, "end")
        self._entry_busca.insert(0, estado["busca"])
        for opcao, chave in ((self._opt_centro, "centro"), (self._opt_situacao, "situacao")):
            if estado[chave] in opcao.cget("values"):
                opcao.set(estado[chave])
        self._filtrar()
        while (self._pagina_atual < estado["paginas"]
               and self._pagina_atual * self._itens_por_pagina < len(self._lista_filtrada_atual)):
            self._renderizar_proxima_pagina()
        self._tabela.rolar_para(estado["rolagem"])

    def limpar_memoria(self):
        """Método chamado pelo app.py ao sair da tela para esvaziar a RAM."""
        if hasattr(self, '_linhas') and self._linhas is not None:
            self._linhas.clear()
            self._linhas = None
            
        if self._timer_scroll is not None:
            self.after_cancel(self._timer_scroll)
            self._timer_scroll = None
        self._carga.cancelar()

    def _agendar_filtro(self, event=None):
        #timer para usuario digitar 
        if self._timer_busca is not None:
            self.after_cancel(self._timer_busca)

        self._timer_busca = self.after(400, self._filtrar)