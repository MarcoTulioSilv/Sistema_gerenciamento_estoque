"""
gui . telas . t03_produto.py
Tela T-03 - Listagem de produtos - Técnico e ti
"""
import logging
import customtkinter as ctk
from Modulo_02_estoque import EstoqueService

from gui.componentes.carga_fundo import CargaFundo
from gui.componentes.tabela_canvas import TabelaCanvas, Coluna, Texto, Selo, Botao, Botoes

logger= logging.getLogger(__name__)

from gui.componentes.tema import (
    ALTURA_CONTROLE, ALTURA_TOPBAR, COR_AMBER_BG, COR_AMBER_T, COR_AZUL, COR_AZUL_H,
    COR_AZUL_M, COR_BRANCO, COR_CINZA_B, COR_CINZA_E, COR_NEUTRO_BG, COR_TEXTO,
    COR_TEXTO_FORTE, COR_TEXTO_SEC, COR_VERDE_BG, COR_VERDE_T, FONTE_CORPO, FONTE_TITULO,
    fonte,
)

_STATUS_COR={
     "Ativo":          (COR_VERDE_BG, COR_VERDE_T),
    "Inativo":        (COR_NEUTRO_BG, COR_TEXTO_SEC),
    "Estoque baixo":  (COR_AMBER_BG, COR_AMBER_T),
}

# Larguras mínimas na escala 1,0; as colunas com peso dividem a sobra e
# quebram o texto. A soma das mínimas cabe em 1280×720 sem rolagem lateral.
_COLUNAS = [
    Coluna("Nome",        180, peso=4),
    Coluna("EAN",         130),
    Coluna("Marca",       100, peso=1),
    Coluna("Fornecedor",  110, peso=2),
    Coluna("Est. mín.",    80, alinhar="center"),
    Coluna("Saldo",        80, alinhar="center"),
    Coluna("Status",      120, alinhar="center"),
    Coluna("Ações",       166, alinhar="center"),
]

class TelaProdutos(ctk.CTkFrame):
    """Listagem de produtos com filtros e ações de navegação"""

    def __init__(self, master, usuario,on_navigate):
        super().__init__(master, fg_color=COR_CINZA_E, corner_radius=0)
        self._usuario     = usuario
        self._on_navigate = on_navigate
        self._produtos    = []
        self._timer_busca= None
        self._pagina_atual = 0          
        self._itens_por_pagina = 20     
        self._lista_filtrada_atual = [] 
        self._carregando_pagina = False 
        self._timer_scroll = None
        self._dados_completos = []
        self._dados_prontos = False      # a lista do banco já chegou?
        self._estado_pendente = None     # restaurar_estado pedido antes de a lista chegar
        self._carga = CargaFundo(self)
        self._construir()
        self._carregar_todos()
        self._monitorar_scroll()

    def _construir(self):
        #Topbar
        topbar= ctk.CTkFrame(self, fg_color=COR_BRANCO, height=ALTURA_TOPBAR, corner_radius=0)
        topbar.pack(fill="x")
        topbar.pack_propagate(False)
        ctk.CTkLabel(topbar, text="Produtos",
                     font= fonte(FONTE_TITULO, negrito=True),
                     text_color= COR_AZUL).pack(side="left", padx=16, pady=10)
        ctk.CTkButton(topbar, text="+ Novo produto", height=ALTURA_CONTROLE,
                      fg_color= COR_AZUL_M, text_color=COR_BRANCO, hover_color=COR_AZUL_H,
                      font=fonte(FONTE_CORPO, negrito=True),
                      command=lambda: self._on_navigate("novo_produto")).pack(side="right", padx=16)
        
        #filtros
        filt= ctk.CTkFrame(self, fg_color="transparent")
        filt.pack(fill="x", padx=16, pady=(10,0))

        self._entry_busca= ctk.CTkEntry(filt, placeholder_text="Buscar por nome, EAN ou Fornecedor...",
                                    height=32, width= 300, corner_radius=6)
        self._entry_busca.pack(side="left", padx=(0,8))
        self._entry_busca.bind("<KeyRelease>", self._agendar_filtro)

        self._opt_lista= ctk.CTkOptionMenu( 
            filt,
            values=["Todas as situações", "Somente ativos", "Somente inativos", "Estoque baixo"],
            width=170, height=32, corner_radius=6,
            fg_color=COR_BRANCO, button_color=COR_AZUL_M, text_color=COR_TEXTO_FORTE,
            command=self._filtrar)
        self._opt_lista.pack(side="left", padx=(0,8))

        ctk.CTkButton(filt, text="Limpar", width=70, height=32,
                      fg_color=COR_BRANCO, text_color=COR_TEXTO,
                      border_width=1, border_color= COR_CINZA_B,
                      hover_color= COR_CINZA_E,
                      command= self._limpar_filtros).pack(side="left")


        # Lista desenhada num canvas (TabelaCanvas): uma CTkEntry por célula
        # travava o scroll infinito e o A+/A-. Duplo clique copia a célula
        # (as entries somente-leitura permitiam selecionar o EAN).
        self._tabela = TabelaCanvas(self, _COLUNAS, copiavel=True)
        self._tabela.pack(fill="both", expand=True, padx=16, pady=(10, 16))

    def _carregar_todos(self):
        """Busca os produtos em segundo plano (CargaFundo); a tela abre na hora
        com "Carregando..." e os filtros já usáveis."""
        self._dados_prontos = False
        self._tabela.mostrar_mensagem("Carregando...")
        self._carga.executar("produtos", EstoqueService.listar_view_produtos,
                             self._ao_carregar, self._falha_carga)

    def _falha_carga(self, exc: Exception):
        logger.error("Erro ao carregar produtos pela View: %s", exc)
        self._ao_carregar([])

    def _ao_carregar(self, produtos_view):
        self._dados_completos = []
        try:
            for p in produtos_view:
                saldo = int(p.saldo_total) if p.saldo_total is not None else 0
                
                ativo = bool(p.ativo)
                
                if not ativo:
                    status = "Inativo"
                elif p.estoque_minimo > 0 and saldo <= p.estoque_minimo:
                    status = "Estoque baixo"
                else:
                    status = "Ativo"
                
                self._dados_completos.append((p, saldo, status))
                
        except Exception as exc:
            logger.error("Erro ao carregar produtos pela View: %s", exc)
            self._dados_completos = []

        # Aplica os filtros (inclusive o que foi digitado durante a carga) ou o
        # estado guardado pela navegação, e aciona a paginação.
        self._dados_prontos = True
        if self._estado_pendente is not None:
            estado, self._estado_pendente = self._estado_pendente, None
            self.restaurar_estado(estado)
        else:
            self._filtrar()

    def _filtrar(self, event=None):
        """Filtra apenas na memória (super rápido), sem ir ao banco de dados."""
        if not self._dados_prontos:
            return   # segue "Carregando..."; o filtro se aplica quando a lista chegar
        busca = self._entry_busca.get().lower().strip()
        filtro_selecionado = self._opt_lista.get()

        filtrados = []
        for p, saldo, status in self._dados_completos:
            nome_seguro = p.nome.lower() if p.nome else ""
            ean_seguro  = p.ean.lower() if p.ean else ""
            fornecedor_seguro = p.fornecedor.lower() if p.fornecedor else ""
            # 1. Filtro de Texto
            nome_ok = busca in nome_seguro or busca in ean_seguro or  busca in fornecedor_seguro
    
            # 2. Filtro de Situação 
            status_ok = True
            if filtro_selecionado == "Somente ativos":
                status_ok = p.ativo is True
            elif filtro_selecionado == "Somente inativos":
                status_ok = p.ativo is False
            elif filtro_selecionado == "Estoque baixo":
                status_ok = status == "Estoque baixo"

            # Se atendeu as duas condições, adiciona na lista da tela
            if nome_ok and status_ok:
                filtrados.append((p, saldo, status))
            
        self._lista_filtrada_atual = filtrados  # Guarda a lista completa
        self._pagina_atual = 0
        self._tabela.limpar()
        self._renderizar_proxima_pagina()

    def _limpar_filtros(self):
        self._entry_busca.delete(0, "end")
        self._opt_lista.set("Todas as situações")
        self._filtrar()
    
    def _renderizar(self, lista_produtos, indice_inicial: int):
        """Apenas desenha as linhas, sem processamento de dados."""
        if not lista_produtos and indice_inicial == 0:
            self._tabela.mostrar_mensagem("Nenhum produto encontrado.")
            return

        linhas = []
        for p, saldo, status in lista_produtos:
            pid = p.id
            linhas.append([
                Texto(p.nome),
                Texto(p.ean or "—"),
                Texto(p.marca or "—"),
                Texto(p.fornecedor or "—"),
                Texto(str(p.estoque_minimo)),
                Texto(str(saldo)),
                Selo(status, *_STATUS_COR.get(status, (COR_NEUTRO_BG, COR_TEXTO_SEC))),
                Botoes([
                    Botao("Editar", lambda p=pid: self._on_navigate("editar_produto", extra=p),
                          cor=COR_TEXTO, hover=COR_CINZA_E),
                    Botao("Ver lotes", lambda p=pid: self._on_navigate("posicao", extra=p),
                          cor=COR_TEXTO, hover=COR_CINZA_E),
                ]),
            ])
        self._tabela.adicionar_linhas(linhas)

    def _renderizar_proxima_pagina(self):
        #avisa ao sistema que já estamos buscando dados para ele não duplicar
        self._carregando_pagina = True

        inicio = self._pagina_atual * self._itens_por_pagina
        fim = inicio + self._itens_por_pagina

        lote_produtos = self._lista_filtrada_atual[inicio:fim]
        self._renderizar(lote_produtos, inicio)

        self._pagina_atual += 1

        self.after(100, lambda: setattr(self, '_carregando_pagina', False))

    def _monitorar_scroll(self):
        """Monitora se a barra de rolagem chegou ao fim para carregar mais itens."""
        inicio_proxima = self._pagina_atual * self._itens_por_pagina
        
        if not self._carregando_pagina and inicio_proxima < len(self._lista_filtrada_atual):
            try:
                if self._tabela.fracao_final_visivel() >= 0.95:
                    self._renderizar_proxima_pagina()
            except Exception:
                pass
            
        self._timer_scroll = self.after(200, self._monitorar_scroll)

    # ── Navegação (voltar de Editar / Ver lotes) ──────────────────────────────

    def capturar_estado(self) -> dict:
        return {"busca": self._entry_busca.get(), "situacao": self._opt_lista.get(),
                "paginas": self._pagina_atual, "rolagem": self._tabela.posicao_rolagem()}

    def restaurar_estado(self, estado: dict):
        """Reaplica filtros, páginas carregadas e posição da rolagem."""
        if not self._dados_prontos:
            self._estado_pendente = estado   # aplicado em _ao_carregar
            return
        self._entry_busca.delete(0, "end")
        self._entry_busca.insert(0, estado["busca"])
        if estado["situacao"] in self._opt_lista.cget("values"):
            self._opt_lista.set(estado["situacao"])
        self._filtrar()
        while (self._pagina_atual < estado["paginas"]
               and self._pagina_atual * self._itens_por_pagina < len(self._lista_filtrada_atual)):
            self._renderizar_proxima_pagina()
        self._tabela.rolar_para(estado["rolagem"])

    def limpar_memoria(self):

        """Método chamado pelo app.py ao sair da tela para esvaziar a RAM."""
        # Limpa a lista principal de renderização
        if hasattr(self, '_dados_completos') and self._dados_completos is not None:
            self._dados_completos.clear()
            self._dados_completos = None
            
        # Limpa a lista secundária
        if hasattr(self, '_produtos') and self._produtos is not None:
            self._produtos.clear()
            self._produtos = None
        
        if self._timer_scroll is not None:
            self.after_cancel(self._timer_scroll)
            self._timer_scroll = None
        self._carga.cancelar()
    
    def _agendar_filtro(self, event=None):
        """Espera o usuário parar de digitar por 400ms antes de travar a tela renderizando."""
        # Se já existe uma contagem rodando (o usuário ainda está digitando), cancela!
        if self._timer_busca is not None:
            self.after_cancel(self._timer_busca)
            
        # Inicia um novo cronômetro de 400 milissegundos para disparar o filtro real
        self._timer_busca = self.after(400, self._filtrar)