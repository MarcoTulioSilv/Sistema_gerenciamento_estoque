"""
gui · telas · t22_dashboard.py
Tela T-22 — Dashboard de monitoramento em tempo real (RF-24).
Somente leitura. Auto-refresh via after(). Técnico e Gestora.
"""

import logging
import os
from datetime import date, datetime
import customtkinter as ctk

from Modulo_02_estoque import EstoqueService
from gui.componentes.carga_fundo import CargaFundo

logger = logging.getLogger(__name__)

from gui.componentes.tema import (
    COR_VERDE_E, COR_AMBER_T, ALTURA_TOPBAR, COR_AZUL, COR_BRANCO, COR_CINZA_B, COR_CINZA_E,
    COR_TEXTO, COR_TEXTO_AUX, COR_VERM, FONTE_AUX, FONTE_ROTULO, FONTE_TITULO, fonte,
)


def _buscar_dados_dashboard()->dict:
    #Consulta todos os dados necessário para o dashboard via EstoqueService.
    resultado = {
        "vencidos":    [],
        "vence_7d":    [],
        "vence_15d":    [],
        "vence_30d":   [],
        "baixo":       [],
        "normais":     0,
        "total_lotes": 0,
        "ts":          datetime.now().strftime("%d/%m/%Y %H:%M:%S"),
        "erro":        None,
    }

    try:
        lotes = EstoqueService.listar_situacao_lotes(apenas_produtos_ativos=True)
        resultado["total_lotes"] = len(lotes)

        for l in lotes:
            if l.data_vencimento is None:
                continue
            nome = f"{l.produto_nome[:24]} | Lote: {l.num_lote}"
            diff = (l.data_vencimento - date.today()).days
            if l.situacao == "vencido":
                resultado["vencidos"].append(nome)
            elif l.situacao == "vence_7d":
                resultado["vence_7d"].append(f"{nome} ({diff}d)")
            elif l.situacao == "vence_15d":
                resultado["vence_15d"].append(f"{nome} ({diff}d)")
            elif l.situacao == "vence_30d":
                resultado["vence_30d"].append(f"{nome} ({diff}d)")
            else:
                resultado["normais"] += 1

        # Estoque baixo (por produto, não por lote) — mesma regra do Painel de
        # situação (T-02). Vem da view de saldos, não dos lotes: produto com
        # mínimo definido e saldo zero (sem lote com saldo) também entra.
        for p in EstoqueService.filtrar_abaixo_minimo(EstoqueService.listar_view_produtos()):
            saldo = int(p.saldo_total) if p.saldo_total is not None else 0
            resultado["baixo"].append(f"{p.nome[:24]}\n{saldo}/{p.estoque_minimo}")

    except Exception as exc:
        logger.error("Erro ao buscar dados dashboard: %s", exc)
        resultado["erro"]=str(exc)
    return resultado

class TelaDashboard(ctk.CTkFrame):
    #Dashboard de monitoramento em tempo real- some leitura(RF-24)

    REFRESH_PADRAO_MS=120_000
    
    def __init__(self, master, usuario, on_navigate):
        super().__init__(master, fg_color=COR_CINZA_E, corner_radius=0)
        self._usuario= usuario
        self._on_navigate= on_navigate
        self._timer= None
        self._refresh_ms= int(os.getenv("DASHBOARD_REFRESH_SEC",30))*1000
        self._carga = CargaFundo(self)
        self._construir()
        self._lbl_ts.configure(text="Carregando...")
        for card in self._cards.values():
            card.atualizar_texto("Carregando...")
        self._atualizar()
    
    #___Construção________________________________________________________________

    def _construir(self):
        # toolbar
        toolbar= ctk.CTkFrame(self, fg_color=COR_BRANCO, height=ALTURA_TOPBAR, corner_radius=0)
        toolbar.pack(fill="x")
        toolbar.pack_propagate(False)

        ctk.CTkLabel(toolbar, text="Dashboard de monitoramento",
                     font=fonte(FONTE_TITULO, negrito=True),
                     text_color= COR_AZUL).pack(side="left", padx=16)
        
        self._lbl_conexao= ctk.CTkLabel(
            toolbar, text="● Conectado",
            text_color=COR_VERDE_E, font=fonte(FONTE_AUX))
        self._lbl_conexao.pack(side="left", padx=16)

        self._lbl_ts=ctk.CTkLabel(toolbar,
                                  text="", text_color=COR_TEXTO_AUX,
                                  font=fonte(FONTE_AUX))
        self._lbl_ts.pack(side="right", padx=8)

        ctk.CTkLabel(toolbar, text="Somente leitura",
                     text_color=COR_TEXTO_AUX, font=fonte(FONTE_AUX)
                     ).pack(side="right", padx=4)
        
        #Grid de cards- 3 columas
        self._grid= ctk.CTkFrame(self, fg_color=COR_CINZA_E)
        self._grid.pack(fill="both", expand=True, padx=12, pady=10)
        for c in range(3):
            self._grid.grid_columnconfigure(c,weight=1)

         # Criar 6 cards fixos
        self._cards: dict[str, "_CardDash"] = {}
        specs = [
            ("vencidos",  "⚠ Lotes vencidos",         COR_VERM,  0, 0),
            ("vence_7d",  "Vencimento em até 7 dias",  COR_VERM,  0, 1),
            ("vence_15d", "Vencimento em até 15 dias", COR_AMBER_T, 0, 2),
            ("vence_30d", "Vencimento em até 30 dias", COR_VERDE_E, 1, 1),
            ("normais",   "Situação normal",           COR_VERDE_E, 1, 2),
            ("baixo",     "Estoque abaixo do mínimo",  COR_AMBER_T, 1, 0)]
        
        for chave, titulo, cor, row, col in specs:
            card= _CardDash(self._grid, titulo, cor_titulo=cor)
            card.grid(row=row, column=col, padx=6, pady=6, sticky="nsew")
            self._cards[chave]=card
        
        self._grid.grid_rowconfigure(0,weight=1)
        self._grid.grid_rowconfigure(1, weight=1)
    
    #__________ Atualização______________________________________________________
    def _atualizar(self):
        """Busca em segundo plano (CargaFundo); a tela segue com os dados
        anteriores até a resposta chegar, sem travar a janela."""
        self._timer = None
        self._carga.executar("dashboard", _buscar_dados_dashboard, self._aplicar)

    def _aplicar(self, dados: dict):
        """Desenha os dados recebidos (thread do Tk) e agenda o próximo refresh."""

        if dados["erro"]:
            self._lbl_conexao.configure(text="● Desconectado",text_color=COR_VERM)
        else:
            self._lbl_conexao.configure(text="● Conectado", text_color=COR_VERDE_E)
        
        self._lbl_ts.configure(text=f"Atualizado:{dados['ts']}")

        # Preencher cards
        for chave in("vencidos","vence_7d","vence_15d", "vence_30d", "baixo"):
            itens=dados.get(chave,[])
            self._cards[chave].atualizar(itens)
        
        n_norm= dados.get("normais",0)
        total= dados.get("total_lotes", 0)
        self._cards["normais"].atualizar_texto(
            f"{n_norm} lote(s) sem ocorrências.",
            f"Total de lotes ativos com saldo:{total}"
        )

        #Agendar próxima atualização
        if self._timer:
            self.after_cancel(self._timer)
        if self._refresh_ms>0:
            self._timer= self.after(self._refresh_ms, self._atualizar)
    
    def destroy(self):
        if self._timer:
            self.after_cancel(self._timer)
        self._carga.cancelar()
        super().destroy()
    
    


class _CardDash(ctk.CTkFrame):
    #Card individuaç do dashboard com lista de itens scrollável.
    
    def __init__(self,master, titulo: str, cor_titulo: str, **kwargs):
        super().__init__(master, fg_color=COR_BRANCO, corner_radius=8,
                         border_width=1, border_color= COR_CINZA_B, **kwargs)
        self._cor_titulo=cor_titulo
        self._titulo_base = titulo
        # Último conteúdo desenhado: o refresh (30 s) só recria os rótulos
        # quando a lista muda — cada CTkLabel é uma janela do Windows.
        self._conteudo = None

        self._lbl_titulo= ctk.CTkLabel(
            self, text=titulo, font=fonte(FONTE_ROTULO, negrito=True),
            text_color=cor_titulo, anchor="w")
        self._lbl_titulo.pack(fill="x", padx=12, pady=(10,0))

        ctk.CTkFrame(self, fg_color=COR_CINZA_B, height=1).pack(
            fill="x", padx=12, pady=(4,6))
        
        self._scroll= ctk.CTkScrollableFrame(
            self, fg_color="transparent", height=120, corner_radius=0)
        self._scroll.pack(fill="both", expand=True, padx=8, pady=(0,8))
    
    def atualizar(self, itens: list[str]):
        #Atualiza a lista de itens no card (só se mudou).
        conteudo = ("lista", tuple(itens))
        if conteudo == self._conteudo:
            return
        self._conteudo = conteudo
        for w in self._scroll.winfo_children():
            w.destroy()
        
        self._lbl_titulo.configure(text=f"{self._titulo_base} ({len(itens)})")

        if not itens:
            ctk.CTkLabel(self._scroll, text="Nenhuma ocorrência.",
                         text_color=COR_TEXTO_AUX,
                         font=fonte(FONTE_AUX)).pack(anchor="w", pady=4)
            return
        
        for item in itens:
            ctk.CTkLabel(self._scroll, text=f"• {item}",
                         text_color=COR_TEXTO,
                         font=fonte(FONTE_AUX),
                         anchor="w", justify="left",
                         wraplength=280).pack(fill="x", pady=2)

    def atualizar_texto(self, *linhas:str):
        #Versão simples para o card 'Normais' (só se mudou).
        conteudo = ("texto", linhas)
        if conteudo == self._conteudo:
            return
        self._conteudo = conteudo
        for w in self._scroll.winfo_children():
            w.destroy()
        for linha in linhas:
             ctk.CTkLabel(self._scroll, text=linha,
                          text_color=COR_TEXTO,
                          font=fonte(FONTE_AUX),
                          anchor="w").pack(fill="x", pady=2)