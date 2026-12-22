"""
gui · componentes · dialogo_unir.py
DialogoUnir — janela de união de dois produtos (um produto, vários EAN; migração 014).
Usada pela T-31 (revisão de cadastro) e pela T-03 (pop-up de códigos, união manual).

A janela mostra o RESULTADO: o produto unido (nome genérico, editável) com os
códigos de barras que passa a ter — cada um com o nome com que chegou na nota,
os fornecedores e o saldo dos lotes que entraram por ele. Cada lote continua
ligado ao código por onde entrou. A pessoa define o nome e o estoque mínimo.

Internamente um dos dois registros é reaproveitado como o produto unido
(`destino_id`: na T-03, o do pop-up; sem ele, o de maior saldo). Isso não
aparece para quem usa.
"""
from __future__ import annotations

import customtkinter as ctk

from gui.componentes.tabela_canvas import Coluna, TabelaCanvas, Texto
from gui.componentes.tema import (
    ALTURA_CONTROLE, COR_AZUL, COR_AZUL_H, COR_AZUL_M, COR_BRANCO, COR_CINZA_B, COR_CINZA_E,
    COR_TEXTO, COR_TEXTO_AUX, COR_TEXTO_SEC, COR_VERM, FONTE_AUX, FONTE_CORPO, FONTE_ROTULO,
    FONTE_SECAO, fonte,
)
from Modulo_02_estoque import CadastroService

_COLUNAS = [
    Coluna("EAN",           130),
    Coluna("Nome na nota",  180, peso=3),
    Coluna("Fornecedores",  120, peso=2),
    Coluna("Saldo",          70, alinhar="center"),
]


class DialogoUnir(ctk.CTkToplevel):
    """Produto unido: nome, códigos de barras que passa a ter e estoque mínimo."""

    def __init__(self, master, a: dict, b: dict, ao_confirmar, destino_id: int | None = None):
        super().__init__(master, fg_color=COR_BRANCO)
        self.title("Unir produtos")
        self._app = master.winfo_toplevel()
        self.transient(self._app)
        self._ao_confirmar = ao_confirmar
        if destino_id not in (a["id"], b["id"]):
            destino_id = a["id"] if a["saldo"] >= b["saldo"] else b["id"]
        self._destino = a if destino_id == a["id"] else b
        self._origem = b if self._destino is a else a

        ctk.CTkLabel(self, text="Unir produtos", font=fonte(FONTE_SECAO, negrito=True), text_color=COR_AZUL,
                     anchor="w").pack(fill="x", padx=20, pady=(16, 4))
        ctk.CTkLabel(self, text="Os dois viram um produto só, com os códigos de barras abaixo. Cada lote "
                                "continua ligado ao código por onde entrou. Pode ser desfeito em "
                                "Revisão de cadastro › Uniões feitas.",
                     font=fonte(FONTE_AUX), text_color=COR_TEXTO_SEC, anchor="w", justify="left",
                     wraplength=660).pack(fill="x", padx=20)

        # Rodapé antes da lista: é o último a perder espaço.
        rod = ctk.CTkFrame(self, fg_color="transparent")
        rod.pack(side="bottom", fill="x", padx=20, pady=16)
        ctk.CTkButton(rod, text="Unir", width=110, height=ALTURA_CONTROLE, fg_color=COR_AZUL_M,
                      hover_color=COR_AZUL_H, text_color=COR_BRANCO, font=fonte(FONTE_CORPO, negrito=True),
                      command=self._unir).pack(side="right")
        ctk.CTkButton(rod, text="Cancelar", width=100, height=ALTURA_CONTROLE, fg_color=COR_BRANCO,
                      text_color=COR_TEXTO, border_width=1, border_color=COR_CINZA_B, hover_color=COR_CINZA_E,
                      font=fonte(FONTE_CORPO), command=self.destroy).pack(side="right", padx=8)
        self._lbl_erro = ctk.CTkLabel(rod, text="", text_color=COR_VERM, font=fonte(FONTE_AUX))
        self._lbl_erro.pack(side="left")

        # Estoque mínimo (sugestão: soma dos mínimos atuais)
        lin = ctk.CTkFrame(self, fg_color="transparent")
        lin.pack(side="bottom", fill="x", padx=20, pady=(10, 0))
        ctk.CTkLabel(lin, text="Estoque mínimo:", font=fonte(FONTE_ROTULO, negrito=True),
                     text_color=COR_TEXTO_SEC).pack(side="left")
        self._minimo = ctk.CTkEntry(lin, width=80, height=ALTURA_CONTROLE)
        self._minimo.pack(side="left", padx=8)
        self._minimo.insert(0, str(a["estoque_minimo"] + b["estoque_minimo"]))
        ctk.CTkLabel(lin, text=f"sugestão: soma dos mínimos atuais ({a['estoque_minimo']} + {b['estoque_minimo']})",
                     font=fonte(FONTE_AUX), text_color=COR_TEXTO_AUX).pack(side="left")

        # Nome do produto unido (sugestão sem marca, fornecedor e embalagem; editável)
        ctk.CTkLabel(self, text="Nome do produto unido:", font=fonte(FONTE_ROTULO, negrito=True),
                     text_color=COR_TEXTO_SEC, anchor="w").pack(fill="x", padx=20, pady=(14, 2))
        self._nome = ctk.CTkEntry(self, height=ALTURA_CONTROLE)
        self._nome.pack(fill="x", padx=20)
        self._nome.insert(0, CadastroService.sugerir_nome(self._destino["nome"]))
        ctk.CTkLabel(self, text="Sugestão sem marca, fornecedor e embalagem. O nome de cada nota continua "
                                "guardado no seu código de barras.", font=fonte(FONTE_AUX),
                     text_color=COR_TEXTO_AUX, anchor="w", justify="left", wraplength=660
                     ).pack(fill="x", padx=20)

        codigos = self._destino.get("codigos", []) + self._origem.get("codigos", [])
        total = a["saldo"] + b["saldo"]
        ctk.CTkLabel(self, text=f"Códigos de barras do produto unido ({len(codigos)})  ·  saldo total {total}",
                     font=fonte(FONTE_ROTULO, negrito=True), text_color=COR_TEXTO_SEC,
                     anchor="w").pack(fill="x", padx=20, pady=(14, 4))
        self.tabela = TabelaCanvas(self, _COLUNAS, copiavel=True)
        self.tabela.pack(fill="both", expand=True, padx=20)
        if codigos:
            self.tabela.adicionar_linhas([[Texto(c["ean"], mono=True), Texto(c["nome_original"]),
                                           Texto(", ".join(c["fornecedores"]) or "—"), Texto(str(c["saldo"]))]
                                          for c in codigos])
        else:
            self.tabela.mostrar_mensagem("Nenhum código cadastrado.")

        self.bind("<Escape>", lambda e: self.destroy())
        self._posicionar()
        self.after(150, self._modal)

    def _unir(self):
        try:
            minimo = int(self._minimo.get().strip())
            if minimo < 0:
                raise ValueError
        except ValueError:
            self._lbl_erro.configure(text="Mínimo: inteiro ≥ 0.")
            return
        nome = " ".join(self._nome.get().split())
        if not nome:
            self._lbl_erro.configure(text="Informe o nome do produto unido.")
            return
        origem, destino = self._origem["id"], self._destino["id"]
        self.destroy()
        self._ao_confirmar(origem, destino, minimo, nome)

    def _posicionar(self):
        self._app.update_idletasks()
        esc_w = ctk.ScalingTracker.get_widget_scaling(self)
        esc_j = ctk.ScalingTracker.get_window_scaling(self)
        app_w, app_h = self._app.winfo_width(), self._app.winfo_height()
        w, h = min(720 * esc_w, app_w * 0.92), min(560 * esc_w, app_h * 0.92)
        x = self._app.winfo_rootx() + (app_w - w) / 2
        y = self._app.winfo_rooty() + (app_h - h) / 2
        self.geometry(f"{int(w / esc_j)}x{int(h / esc_j)}+{int(max(0, x))}+{int(max(0, y))}")

    def _modal(self):
        if self.winfo_exists():
            self.lift()
            self.focus_force()
            try:
                self.grab_set()
            except Exception:
                pass
