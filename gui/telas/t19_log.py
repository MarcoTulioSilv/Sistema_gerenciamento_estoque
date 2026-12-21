"""
gui.telas.t19_log.py
T-19 — Log de operações (UC-20, RNF-06) — perfil TI.
Exibe movimentações, alertas e jobs do scheduler com filtros por período e usuário.
"""
import logging
from datetime import date, datetime, timedelta

import customtkinter as ctk

from fuso_horario import formatar
from gui.componentes.carga_fundo import CargaFundo
from gui.componentes.calendario import adicionar_calendario_periodo
from gui.componentes.form_widgets import FeedbackBanner
from gui.componentes.tabela_canvas import TabelaCanvas, Coluna, Texto, Selo
from Modulo_02_estoque import EstoqueService
from Modulo_04_notificacoes import NotificacaoService

logger = logging.getLogger(__name__)

from gui.componentes.tema import (
    COR_VERDE_T, ALTURA_TOPBAR, COR_AZUL, COR_AZUL_H, COR_AZUL_M, COR_BRANCO, COR_CINZA_B,
    COR_CINZA_E, COR_TEXTO, COR_TEXTO_AUX, COR_VERDE_BG, COR_VERM, COR_VERM_BG, FONTE_AUX,
    FONTE_CORPO, FONTE_TITULO, fonte,
)

_TIPOS_FILTRO = [
    "Todas as operações",
    "Entradas",
    "Saídas",
    "Transferências",
    "Baixas (vencido)",
    "Alertas enviados",
    "Jobs scheduler",
]

# Larguras mínimas na escala 1,0; as colunas com peso dividem a sobra e
# quebram o texto (antes o texto era cortado em 14-30 caracteres para caber).
_COLUNAS_MOV = [
    Coluna("Data/Hora",    150),
    Coluna("Usuário",      100, peso=1),
    Coluna("Operação",     120, peso=1),
    Coluna("Produto/Lote", 170, peso=4),
    Coluna("Qtd",           56, alinhar="center"),
    Coluna("Nº NF",         76, peso=1),
    Coluna("Observação",   120, peso=2),
    Coluna("Resultado",     96, alinhar="center"),
]

class TelaLog(ctk.CTkFrame):
    """T-19 — Log de operações do sistema (somente leitura)."""

    def __init__(self, master, usuario, on_navigate):
        super().__init__(master, fg_color=COR_CINZA_E, corner_radius=0)
        self._usuario     = usuario
        self._on_navigate = on_navigate
        self._linhas: list[dict] = []
        self._timer_busca= None
        self._pagina_atual = 0          
        self._itens_por_pagina = 30 
        self._lista_filtrada_atual = [] 
        self._carregando_pagina = False 
        self._timer_scroll = None
        self._dados_prontos = False
        self._carga = CargaFundo(self)
        self._construir()
        self._carregar()
        self._monitorar_scroll()

    # ── Construção ────────────────────────────────────────────────────────────

    def _construir(self):
        self._topbar = ctk.CTkFrame(self, fg_color=COR_BRANCO, height=ALTURA_TOPBAR, corner_radius=0)
        self._topbar.pack(fill="x")
        self._topbar.pack_propagate(False)
        ctk.CTkLabel(self._topbar, text="Log de operações",
                     font=fonte(FONTE_TITULO, negrito=True),
                     text_color=COR_AZUL).pack(side="left", padx=16, pady=10)
        ctk.CTkButton(self._topbar, text="Atualizar", width=90, height=34,
                      fg_color=COR_BRANCO, text_color=COR_TEXTO,
                      border_width=1, border_color=COR_CINZA_B,
                      hover_color=COR_CINZA_E, font=fonte(FONTE_CORPO),
                      command=self._carregar).pack(side="right", padx=16, pady=8)

        self._banner = FeedbackBanner(self)
        self._banner.pack(fill="x", padx=16)

        # Filtros
        filt = ctk.CTkFrame(self, fg_color="transparent")
        filt.pack(fill="x", padx=16, pady=(8, 0))

        ctk.CTkLabel(filt, text="De:", font=fonte(FONTE_CORPO)).pack(side="left")
        self._entry_ini = ctk.CTkEntry(filt, width=100, height=30, corner_radius=6,
                                        placeholder_text="DD/MM/AAAA")
        self._entry_ini.insert(0, (date.today() - timedelta(days=7)).strftime("%d/%m/%Y"))
        self._entry_ini.pack(side="left", padx=(4, 12))

        ctk.CTkLabel(filt, text="Até:", font=fonte(FONTE_CORPO)).pack(side="left")
        self._entry_fim = ctk.CTkEntry(filt, width=100, height=30, corner_radius=6,
                                        placeholder_text="DD/MM/AAAA")
        self._entry_fim.insert(0, date.today().strftime("%d/%m/%Y"))
        self._entry_fim.pack(side="left", padx=(4, 12))
        adicionar_calendario_periodo(self._entry_ini, self._entry_fim, cor=COR_AZUL_M)

        self._opt_tipo = ctk.CTkOptionMenu(
            filt, values=_TIPOS_FILTRO, width=180, height=30, corner_radius=6,
            fg_color=COR_BRANCO, button_color=COR_AZUL_M, text_color=COR_TEXTO,
        )
        self._opt_tipo.set("Todas as operações")
        self._opt_tipo.pack(side="left", padx=(0, 8))

        self._entry_busca = ctk.CTkEntry(filt, width=180, height=30, corner_radius=6,
                                          placeholder_text="Buscar produto/usuário...")
        self._entry_busca.pack(side="left", padx=(0, 8))
        self._entry_busca.bind("<KeyRelease>", lambda e: self._filtrar())

        ctk.CTkButton(filt, text="Filtrar", width=80, height=30,
                      fg_color=COR_AZUL_M, text_color=COR_BRANCO, hover_color=COR_AZUL_H,
                      font=fonte(FONTE_CORPO),
                      command=self._carregar).pack(side="left")

        # Lista desenhada num canvas (TabelaCanvas): CTkFrame + 8 CTkLabel por
        # linha travavam a cada página do scroll infinito.
        self._tabela = TabelaCanvas(self, _COLUNAS_MOV, copiavel=True)
        self._tabela.pack(fill="both", expand=True, padx=16, pady=(8, 4))

        # Rodapé
        self._lbl_rodape = ctk.CTkLabel(
            self, text="", text_color=COR_TEXTO_AUX, font=fonte(FONTE_AUX))
        self._lbl_rodape.pack(anchor="w", padx=16, pady=(0, 8))

    # ── Dados ─────────────────────────────────────────────────────────────────

    def _parse_data(self, entry: ctk.CTkEntry) -> date | None:
        txt = entry.get().strip()
        try:
            return datetime.strptime(txt, "%d/%m/%Y").date()
        except ValueError:
            return None

    def _carregar(self):
        self._banner._ocultar()
        
        dt_ini = self._parse_data(self._entry_ini)
        dt_fim = self._parse_data(self._entry_fim)
        if not dt_ini or not dt_fim:
            self._banner.erro("Datas inválidas. Use DD/MM/AAAA.")
            return
        if dt_ini > dt_fim:
            self._banner.erro("Data inicial deve ser anterior à data final.")
            return

        tipo_sel = self._opt_tipo.get()

        def buscar() -> list[dict]:
            """Consultas e montagem das linhas — roda fora da thread do Tk
            (CargaFundo): nada de widget aqui."""
            linhas: list[dict] = []
            ini_dt = datetime.combine(dt_ini, datetime.min.time())
            fim_dt = datetime.combine(dt_fim, datetime.max.time())

            # Movimentações
            if tipo_sel in ("Todas as operações", "Entradas", "Saídas",
                            "Transferências", "Baixas (vencido)"):
                # limite alto de propósito: a query já filtra pelo período (ini_dt/fim_dt)
                # e ordena DESC — um limite baixo corta silenciosamente os registros
                # mais ANTIGOS do período sempre que o total no intervalo passa do
                # limite (ex.: mês corrente com bastante movimento esconde tudo antes
                # dele, mesmo escolhendo uma data "De:" bem anterior). A paginação em
                # tela (_itens_por_pagina, scroll infinito) já cuida de exibir aos poucos.
                movs = EstoqueService.listar_movimentacoes_no_periodo(ini_dt, fim_dt, limite=5000)
                _TIPO_LABEL = {
                    "entrada_manual": "Entrada manual",
                    "entrada_nfe":    "Entrada NF-e",
                    "entrada_danfe":  "Entrada DANFE",
                    "saida":          "Saída",
                    "transferencia":  "Transferência",
                    "baixa_vencido":  "Baixa (vencido)",
                }
                _FILTRO_TIPO = {
                    "Entradas":          {"entrada_manual", "entrada_nfe", "entrada_danfe"},
                    "Saídas":            {"saida"},
                    "Transferências":    {"transferencia"},
                    "Baixas (vencido)":  {"baixa_vencido"},
                }
                tipos_aceitos = _FILTRO_TIPO.get(tipo_sel)

                for m in movs:
                    if tipos_aceitos and m.tipo.value not in tipos_aceitos:
                        continue
                    produto_lote = "—"
                    if m.lote and m.lote.produto:
                        produto_lote = f"{m.lote.produto.nome} | Lote {m.lote.num_lote}"
                    linhas.append({
                        "data_hora":  m.data_hora,
                        "_sort_dt":   m.data_hora,
                        "usuario":    m.usuario.nome if m.usuario else "Sistema",
                        "operacao":   _TIPO_LABEL.get(m.tipo.value, m.tipo.value),
                        "detalhe":    produto_lote,
                        "qtd":        str(m.quantidade),
                        "nf":         m.numero_nf or "—",
                        "obs":        m.observacao or "",
                        "resultado":  "OK",
                        "sucesso":    True,
                    })

            # Alertas
            if tipo_sel in ("Todas as operações", "Alertas enviados"):
                alertas = NotificacaoService.listar_notificacoes_no_periodo(ini_dt, fim_dt, limite=2000)
                for a in alertas:
                    produto_lote = "—"
                    if a.lote and a.lote.produto:
                        produto_lote = f"{a.lote.produto.nome} | Lote {a.lote.num_lote}"
                    linhas.append({
                        "data_hora":  a.enviado_em,
                        "_sort_dt":   a.enviado_em,
                        "usuario":    "Sistema",
                        "operacao":   f"Alerta {a.tipo_alerta.value}",
                        "detalhe":    produto_lote,
                        "qtd":        "—",
                        "nf":         "—",
                        "obs":        a.erro_msg or "",
                        "resultado":  "OK" if a.sucesso else "Falhou",
                        "sucesso":    a.sucesso,
                    })

            # Jobs scheduler
            if tipo_sel in ("Todas as operações", "Jobs scheduler"):
                jobs = NotificacaoService.listar_job_logs_no_periodo(ini_dt, fim_dt, limite=1000)
                for j in jobs:
                    linhas.append({
                        "data_hora":  j.executado_em,
                        "_sort_dt":   j.executado_em,
                        "usuario":    "Scheduler",
                        "operacao":   j.job_nome,
                        "detalhe":    j.detalhe or "",
                        "qtd":        "—",
                        "nf":         "—",
                        "obs":        "",
                        "resultado":  "OK" if j.sucesso else "Falhou",
                        "sucesso":    j.sucesso,
                    })


            # Ordenar por data/hora real (não pela string já formatada)
            linhas.sort(key=lambda x: x["_sort_dt"], reverse=True)
            return linhas

        self._dados_prontos = False
        self._tabela.mostrar_mensagem("Carregando...")
        self._lbl_rodape.configure(text="")
        self._carga.executar("log", buscar, self._ao_carregar, self._falha_carga)

    def _falha_carga(self, exc: Exception):
        logger.error("Erro ao carregar log: %s", exc)
        self._banner.erro(f"Erro ao carregar: {exc}")
        self._tabela.mostrar_mensagem("Não foi possível carregar o log.")

    def _ao_carregar(self, linhas: list[dict]):
        self._linhas = linhas
        self._dados_prontos = True
        self._filtrar()   # aplica a busca digitada durante a carga

    def _filtrar(self):
        if not self._dados_prontos:
            return   # segue "Carregando..."; a busca se aplica quando o log chegar
        busca = self._entry_busca.get().lower()
        filtrados = [
            l for l in self._linhas
            if not busca
            or busca in l["usuario"].lower()
            or busca in l["detalhe"].lower()
            or busca in l["operacao"].lower()
        ]
        self._lista_filtrada_atual= filtrados
        self._pagina_atual= 0
        self._tabela.limpar()
        self._renderizar_proxima_pagina()


    def _renderizar_proxima_pagina(self):
        self._carregando_pagina = True

        inicio = self._pagina_atual * self._itens_por_pagina
        fim = inicio + self._itens_por_pagina

        lote_linhas = self._lista_filtrada_atual[inicio:fim]
        if lote_linhas:
            self._renderizar(lote_linhas)
            self._pagina_atual += 1
        elif self._pagina_atual == 0:
            # Primeira página sem nenhum resultado — chama _renderizar mesmo
            # vazia para exibir "Nenhum registro encontrado" (sem incrementar
            # _pagina_atual, então o monitor de scroll não insiste depois).
            self._renderizar([])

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


    # ── Renderização ──────────────────────────────────────────────────────────

    def _renderizar(self, linhas: list[dict]):
        if not linhas and self._pagina_atual == 0:
            self._tabela.mostrar_mensagem("Nenhum registro encontrado.")
            self._lbl_rodape.configure(text="")
            return

        self._tabela.adicionar_linhas([
            [Texto(formatar(d["data_hora"], "%d/%m/%Y %H:%M:%S")), Texto(d["usuario"]),
             Texto(d["operacao"]), Texto(d["detalhe"]), Texto(d["qtd"]), Texto(d["nf"]),
             Texto(d["obs"]),
             Selo(d["resultado"], COR_VERDE_BG, COR_VERDE_T) if d["sucesso"]
             else Selo(d["resultado"], COR_VERM_BG, COR_VERM)]
            for d in linhas
        ])
        # Conta o total exibido (antes mostrava só o tamanho da última página).
        self._lbl_rodape.configure(
            text=f"{self._tabela.total_linhas} de {len(self._lista_filtrada_atual)} registro(s)"
                 " — somente leitura.")

    def limpar_memoria(self):
        """Limpa as centenas de registros de log baixados do banco."""
        self._carga.cancelar()
        if hasattr(self, '_linhas') and self._linhas is not None:
            self._linhas.clear()
            self._linhas = None
    
   