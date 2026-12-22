"""
gui . telas . t03_produto.py
Tela T-03 - Listagem de produtos - Técnico e ti
"""
import logging
from tkinter import messagebox

import customtkinter as ctk
from Modulo_02_estoque import CadastroService, EstoqueService
from gui.componentes.popup_lista import PopupLista
from fuso_horario import formatar

from gui.componentes.carga_fundo import CargaFundo
from gui.componentes.dialogo_unir import DialogoUnir
from gui.componentes.tabela_canvas import TabelaCanvas, Coluna, Texto, Selo, Botao, Botoes

logger= logging.getLogger(__name__)

from gui.componentes.tema import (
    ALTURA_CONTROLE, ALTURA_TOPBAR, COR_AMBER_BG, COR_AMBER_T, COR_AZUL, COR_AZUL_H,
    COR_AZUL_M, COR_BRANCO, COR_CINZA_B, COR_CINZA_E, COR_NEUTRO_BG, COR_TEXTO,
    COR_TEXTO_FORTE, COR_TEXTO_SEC, COR_VERDE_BG, COR_VERDE_T, FONTE_CORPO, FONTE_TITULO,
    fonte,
)

# Filtro de situação. O padrão mostra só os ativos (inclui "Em revisão" e
# "Estoque baixo"); inativos e unidos ficam nos filtros próprios.
_FILTRO_PADRAO = "Somente ativos"
_FILTROS = [_FILTRO_PADRAO, "Todas as situações", "Somente inativos", "Unidos", "Estoque baixo"]

# Escolha do produto a unir (pop-up de códigos › "Unir a outro produto…")
_COLUNAS_ESCOLHA = [
    Coluna("Produto", 220, peso=3),
    Coluna("EAN",     130),
    Coluna("Saldo",    70, alinhar="center"),
    Coluna("",        100, alinhar="center"),
]

_STATUS_COR={
     "Ativo":          (COR_VERDE_BG, COR_VERDE_T),
    "Inativo":        (COR_NEUTRO_BG, COR_TEXTO_SEC),
    "Estoque baixo":  (COR_AMBER_BG, COR_AMBER_T),
    "Em revisão":     (COR_AMBER_BG, COR_AMBER_T),   # cadastrado como "não tenho certeza" (migração 014)
    "Unido":          (COR_NEUTRO_BG, COR_TEXTO_SEC), # duplicata unida a outro produto
}

# Pop-up "códigos de barras do produto" (clique no nome)
_COLUNAS_CODIGOS = [
    Coluna("EAN",           130),
    Coluna("Nome original", 180, peso=3),
    Coluna("Fornecedores",  120, peso=2),
    Coluna("Vinculado",     120, alinhar="center"),
]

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
        self._codigos: dict[int, dict] = {}   # EAN de cada produto, pendente, unido (CadastroService)
        self._dados_prontos = False      # a lista do banco já chegou?
        self._estado_pendente = None     # restaurar_estado pedido antes de a lista chegar
        self._carga = CargaFundo(self)
        perfil = getattr(getattr(usuario, "perfil", None), "value", getattr(usuario, "perfil", ""))
        self._pode_unir = perfil in ("admin", "ti")   # conferido de novo no CadastroService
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
            values=_FILTROS,
            width=170, height=32, corner_radius=6,
            fg_color=COR_BRANCO, button_color=COR_AZUL_M, text_color=COR_TEXTO_FORTE,
            command=self._filtrar)
        self._opt_lista.set(_FILTRO_PADRAO)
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
        # Saldos (view) + resumo dos códigos (todos os EAN, pendente, unido) numa carga só.
        self._carga.executar("produtos",
                             lambda: (EstoqueService.listar_view_produtos(), CadastroService.resumo_codigos()),
                             self._ao_carregar, self._falha_carga)

    def _falha_carga(self, exc: Exception):
        logger.error("Erro ao carregar produtos pela View: %s", exc)
        self._ao_carregar(([], {}))

    def _ao_carregar(self, resultado):
        produtos_view, self._codigos = resultado
        self._dados_completos = []
        try:
            for p in produtos_view:
                saldo = int(p.saldo_total) if p.saldo_total is not None else 0
                
                ativo = bool(p.ativo)
                
                info = self._codigos.get(p.id, {})
                if info.get("unido_em"):
                    status = "Unido"
                elif not ativo:
                    status = "Inativo"
                elif info.get("pendente"):
                    status = "Em revisão"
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
            # busca em TODOS os EAN do produto (principal e vinculados)
            ean_seguro  = " ".join(self._codigos.get(p.id, {}).get("eans") or [p.ean or ""]).lower()
            fornecedor_seguro = p.fornecedor.lower() if p.fornecedor else ""
            # 1. Filtro de Texto
            nome_ok = busca in nome_seguro or busca in ean_seguro or  busca in fornecedor_seguro
    
            # 2. Filtro de Situação 
            status_ok = True
            if filtro_selecionado == "Somente ativos":
                status_ok = status not in ("Inativo", "Unido")
            elif filtro_selecionado == "Somente inativos":
                status_ok = status == "Inativo"          # inativado à mão; unidos têm filtro próprio
            elif filtro_selecionado == "Unidos":
                status_ok = status == "Unido"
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
        self._opt_lista.set(_FILTRO_PADRAO)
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
                # clique no nome: nomes originais e EAN do produto
                Texto(p.nome, cor=COR_AZUL, ao_clicar=lambda prod=p: self._mostrar_codigos(prod)),
                Texto(self._texto_ean(p)),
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

    def _texto_ean(self, p) -> str:
        eans = self._codigos.get(p.id, {}).get("eans") or []
        principal = p.ean or (eans[0] if eans else "—")
        extras = len(eans) - 1
        return f"{principal} +{extras}" if extras > 0 else principal

    def _mostrar_codigos(self, produto):
        """Pop-up com os códigos de barras do produto: nome com que cada EAN chegou e fornecedores."""
        try:
            codigos = CadastroService.codigos_do_produto(produto.id)
        except Exception as exc:
            logger.error("Erro ao buscar códigos do produto %s: %s", produto.id, exc)
            return
        linhas = []
        for c in codigos:
            if c["origem"] == "cadastro" and not c["vinculado_por_nome"]:
                vinculo = "cadastro"
            else:
                quem = c["vinculado_por_nome"] or "—"
                vinculo = f"{quem} · {formatar(c['vinculado_em'], '%d/%m/%Y')}"
                if not c["conferido_em"]:
                    vinculo += " (a conferir)"
            linhas.append([Texto(c["ean"], mono=True), Texto(c["nome_original"]),
                           Texto(", ".join(c["fornecedores"]) or "—"), Texto(vinculo)])
        acoes = None
        if self._pode_unir and self._univel(produto.id):
            acoes = [("Unir a outro produto…", COR_AZUL_M, COR_AZUL_H,
                      lambda prod=produto: self._escolher_para_unir(prod))]
        PopupLista(self, produto.nome, COR_AZUL, _COLUNAS_CODIGOS, linhas,
                   texto="Códigos de barras deste produto e o nome com que cada um chegou nas notas:",
                   vazio="Nenhum código cadastrado.", largura_ideal=820, acoes=acoes)

    # ── União manual (sinônimos já cadastrados) — admin e TI ──────────────────

    def _univel(self, produto_id: int) -> bool:
        """Ativo e não unido: só esses entram numa união."""
        info = self._codigos.get(produto_id, {})
        return not info.get("unido_em") and any(
            p.id == produto_id and p.ativo for p, _, _ in self._dados_completos or [])

    def _escolher_para_unir(self, produto):
        """Lista os produtos já carregados (ativos, não unidos) para escolher o que se une a este."""
        candidatos = [(p, saldo) for p, saldo, status in self._dados_completos or []
                      if p.id != produto.id and status not in ("Inativo", "Unido")]

        def linhas_de(busca: str) -> list[list]:
            busca = busca.lower().strip()
            saida = []
            for p, saldo in candidatos:
                eans = " ".join(self._codigos.get(p.id, {}).get("eans") or [p.ean or ""]).lower()
                if busca and busca not in (p.nome or "").lower() and busca not in eans:
                    continue
                saida.append([Texto(p.nome), Texto(self._texto_ean(p), mono=True), Texto(str(saldo)),
                              Botoes([Botao("Escolher", lambda b=p.id: (popup.destroy(), self._abrir_unir(produto.id, b)),
                                            cor=COR_BRANCO, fundo=COR_AZUL_M, hover=COR_AZUL_H, borda=COR_AZUL_M)])])
            return saida

        popup = PopupLista(self, f"Unir a: {produto.nome}", COR_AZUL, _COLUNAS_ESCOLHA, linhas_de(""),
                           texto="Escolha o produto que é o mesmo item (ex.: outro nome ou outro fornecedor). "
                                 "Na próxima janela você define o nome do produto unido e o estoque mínimo.",
                           vazio="Nenhum outro produto ativo.", largura_ideal=760)
        busca = ctk.CTkEntry(popup, placeholder_text="Buscar por nome ou EAN...", height=ALTURA_CONTROLE)
        busca.pack(fill="x", padx=20, pady=(0, 8), before=popup.tabela)

        def filtrar(_e=None):
            popup.tabela.limpar()
            linhas = linhas_de(busca.get())
            if linhas:
                popup.tabela.adicionar_linhas(linhas)
            else:
                popup.tabela.mostrar_mensagem("Nenhum produto encontrado.")
        busca.bind("<KeyRelease>", filtrar)
        popup.after(150, busca.focus_set)

    def _abrir_unir(self, fica_id: int, outro_id: int):
        uid = self._usuario.id
        try:
            a = CadastroService.detalhes_para_uniao(uid, fica_id)
            b = CadastroService.detalhes_para_uniao(uid, outro_id)
        except Exception as exc:
            messagebox.showerror("Unir produtos", str(exc), parent=self)
            return
        DialogoUnir(self, a, b, self._confirmar_uniao, destino_id=fica_id)

    def _confirmar_uniao(self, origem_id: int, destino_id: int, minimo: int, nome: str | None = None):
        try:
            CadastroService.unir(self._usuario.id, origem_id, destino_id, minimo, nome)
        except (ValueError, PermissionError) as exc:
            messagebox.showerror("Unir produtos", str(exc), parent=self)
            return
        except Exception as exc:
            logger.error("Erro ao unir produtos %s › %s: %s", origem_id, destino_id, exc)
            messagebox.showerror("Unir produtos", f"Erro: {exc}", parent=self)
            return
        messagebox.showinfo("Unir produtos", "Produtos unidos. Para desfazer: Revisão de cadastro › "
                                             "Uniões feitas.", parent=self)
        estado = self.capturar_estado()
        self._carregar_todos()
        self.restaurar_estado(estado)   # aplicado quando a lista nova chegar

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