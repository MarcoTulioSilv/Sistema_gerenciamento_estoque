"""
gui.componentes.janela_ean_novo.py

JanelaEanNovo — aparece na entrada (T-07 manual, T-07c DANFE) quando o EAN
lido não existe e o nome lembra um produto já cadastrado
(CadastroService.resolver_codigo → "identico" ou "parecidos").

Mostra até 3 candidatos com as DIFERENÇAS destacadas (20ml × 1ml, com ×
sem agulha...) e três respostas:
  - "É este produto"   → on_vincular(produto_id)   (o EAN passa a ser dele)
  - "É outro produto"  → on_novo()                 (cadastro novo, como antes)
  - "Não tenho certeza"→ on_incerto()              (cadastro novo "pendente de
                                                     revisão" — TI/admin decidem)
Fechar (ou Esc) não faz nada: a pessoa volta ao cadastro rápido.

Vincular errado mistura itens físicos diferentes no estoque sem aparecer no
total — por isso o texto incentiva "Não tenho certeza" na dúvida.
"""
from __future__ import annotations

import logging
from typing import Callable

import customtkinter as ctk

from gui.componentes.tema import (
    ALTURA_CONTROLE, COR_AMBER_BG, COR_AMBER_BORDA, COR_AMBER_T, COR_AZUL, COR_AZUL_BG, COR_AZUL_H,
    COR_AZUL_M, COR_BRANCO, COR_CINZA_B, COR_TEXTO, COR_TEXTO_AUX, COR_TEXTO_FORTE, COR_TEXTO_SEC,
    COR_VERDE_BG, COR_VERDE_E, FONTE_AUX, FONTE_CORPO, FONTE_ROTULO, FONTE_SECAO, fonte,
)

logger = logging.getLogger(__name__)

_LARGURA = 820      # escala 1,0
_ALTURA = 600


class JanelaEanNovo(ctk.CTkToplevel):

    def __init__(self, master, ean: str, nome_nota: str, candidatos: list,
                 on_vincular: Callable[[int], None], on_novo: Callable[[], None],
                 on_incerto: Callable[[], None], detalhes: Callable[[int], tuple[int, int]] | None = None):
        """
        candidatos: list[Candidato] (Modulo_02_estoque.cadastro_service).
        detalhes(produto_id) -> (saldo, nº de códigos), opcional, para cada candidato.
        """
        super().__init__(master, fg_color=COR_BRANCO)
        self.title("Código de barras novo")
        self._app = master.winfo_toplevel()
        self.transient(self._app)
        self._on_vincular, self._on_novo, self._on_incerto = on_vincular, on_novo, on_incerto

        ctk.CTkLabel(self, text="Código de barras novo", font=fonte(FONTE_SECAO, negrito=True),
                     text_color=COR_AZUL, anchor="w").pack(fill="x", padx=20, pady=(16, 2))
        ctk.CTkLabel(self, text=f"EAN {ean}  ·  nome: “{nome_nota}”", font=fonte(FONTE_CORPO),
                     text_color=COR_TEXTO, anchor="w", justify="left", wraplength=760).pack(fill="x", padx=20)
        ctk.CTkLabel(self, text="Este código ainda não existe no sistema. É algum destes produtos já cadastrados?",
                     font=fonte(FONTE_AUX), text_color=COR_TEXTO_SEC, anchor="w").pack(fill="x", padx=20, pady=(8, 6))

        # Rodapé antes da lista (side="bottom"): é o último a perder espaço.
        rod = ctk.CTkFrame(self, fg_color="transparent")
        rod.pack(side="bottom", fill="x", padx=20, pady=(8, 16))
        ctk.CTkButton(rod, text="Não tenho certeza", width=150, height=ALTURA_CONTROLE, fg_color=COR_BRANCO,
                      text_color=COR_AMBER_T, border_width=1, border_color=COR_AMBER_BORDA,
                      hover_color=COR_AMBER_BG, font=fonte(FONTE_CORPO),
                      command=lambda: self._responder(self._on_incerto)).pack(side="right")
        ctk.CTkButton(rod, text="É outro produto (cadastrar)", width=210, height=ALTURA_CONTROLE,
                      fg_color=COR_BRANCO, text_color=COR_AZUL, border_width=1, border_color=COR_CINZA_B,
                      hover_color=COR_AZUL_BG, font=fonte(FONTE_CORPO),
                      command=lambda: self._responder(self._on_novo)).pack(side="right", padx=(0, 8))
        ctk.CTkLabel(rod, text="Na dúvida, “Não tenho certeza”: a revisão (TI/admin) une depois.\n"
                               "Vincular errado mistura itens diferentes no estoque.",
                     font=fonte(FONTE_AUX), text_color=COR_TEXTO_AUX, anchor="w", justify="left"
                     ).pack(side="left", fill="x", expand=True)

        lista = ctk.CTkScrollableFrame(self, fg_color="transparent")
        lista.pack(fill="both", expand=True, padx=14)
        for c in candidatos:
            self._caixa(lista, c, detalhes(c.produto_id) if detalhes else None)

        self.bind("<Escape>", lambda e: self.destroy())
        self._posicionar()
        self.after(150, self._modal)

    def _caixa(self, master, c, info):
        caixa = ctk.CTkFrame(master, fg_color=COR_BRANCO, corner_radius=8, border_width=1,
                             border_color=COR_AZUL_M if c.mesmo_codigo else
                             (COR_AMBER_BORDA if c.diferencas else COR_CINZA_B))
        caixa.pack(fill="x", pady=4)
        linha = ctk.CTkFrame(caixa, fg_color="transparent")
        linha.pack(fill="x", padx=12, pady=(10, 2))
        ctk.CTkButton(linha, text="É este produto", width=130, height=30, fg_color=COR_AZUL_M,
                      hover_color=COR_AZUL_H, text_color=COR_BRANCO, font=fonte(FONTE_CORPO),
                      command=lambda pid=c.produto_id: self._responder(lambda: self._on_vincular(pid))
                      ).pack(side="right")
        ctk.CTkLabel(linha, text=c.nome, font=fonte(FONTE_CORPO, negrito=True), text_color=COR_TEXTO_FORTE,
                     anchor="w", justify="left", wraplength=560).pack(side="left", fill="x", expand=True)
        if info:
            saldo, n_codigos = info
            ctk.CTkLabel(caixa, text=f"Saldo {saldo} · {n_codigos} código(s) de barras", font=fonte(FONTE_AUX),
                         text_color=COR_TEXTO_AUX, anchor="w").pack(fill="x", padx=12)
        dif = ctk.CTkFrame(caixa, fg_color="transparent")
        dif.pack(fill="x", padx=12, pady=(4, 10))
        if c.mesmo_codigo:
            # "1189" × "00001189": mesmo código de barras com zeros à esquerda — indício forte
            ctk.CTkLabel(dif, text=" Mesmo código (zeros à esquerda) ", font=fonte(FONTE_ROTULO, negrito=True),
                         text_color=COR_AZUL, fg_color=COR_AZUL_BG, corner_radius=6).pack(side="left", padx=(0, 8))
        if c.diferencas:
            ctk.CTkLabel(dif, text="Diferenças:", font=fonte(FONTE_ROTULO, negrito=True),
                         text_color=COR_AMBER_T).pack(side="left", padx=(0, 6))
            for d in c.diferencas[:4]:
                ctk.CTkLabel(dif, text=f" {d} ", font=fonte(FONTE_ROTULO, negrito=True), text_color=COR_AMBER_T,
                             fg_color=COR_AMBER_BG, corner_radius=6).pack(side="left", padx=(0, 6))
        elif not c.mesmo_codigo:
            texto = "Mesmo nome" if c.identico else "Sem diferença de medida, modelo ou atributo"
            ctk.CTkLabel(dif, text=f" {texto} ", font=fonte(FONTE_ROTULO, negrito=True),
                         text_color=COR_VERDE_E, fg_color=COR_VERDE_BG, corner_radius=6).pack(side="left")

    def _responder(self, acao: Callable[[], None]):
        self.destroy()
        try:
            acao()
        except Exception as exc:   # a tela de origem mostra o erro no banner
            logger.error("Erro ao tratar EAN novo: %s", exc)
            raise

    def _posicionar(self):
        """Centraliza sobre o SCE (mesma conta do PopupLista: pixels físicos; a
        geometria do CTkToplevel multiplica largura/altura pela escala de DPI)."""
        self._app.update_idletasks()
        esc_widget = ctk.ScalingTracker.get_widget_scaling(self)
        esc_janela = ctk.ScalingTracker.get_window_scaling(self)
        app_w, app_h = self._app.winfo_width(), self._app.winfo_height()
        w = min(_LARGURA * esc_widget, app_w * 0.92)
        h = min(_ALTURA * esc_widget, app_h * 0.92)
        x = self._app.winfo_rootx() + (app_w - w) / 2
        y = self._app.winfo_rooty() + (app_h - h) / 2
        self.geometry(f"{int(w / esc_janela)}x{int(h / esc_janela)}+{int(max(0, x))}+{int(max(0, y))}")

    def _modal(self):
        if self.winfo_exists():
            self.lift()
            self.focus_force()
            try:
                self.grab_set()
            except Exception:
                pass


def decidir_ean_novo(tela, ean: str | None, nome: str, marca: str | None, origem, usuario_id: int,
                     criar: Callable[[bool], None], usar_produto: Callable[[object, str], None],
                     erro: Callable[[str], None]) -> None:
    """
    Fluxo comum do "Cadastrar e continuar" das entradas (T-07, T-07c), para EAN
    desconhecido:
      - nada parecido (ou sem EAN)  → criar(pendente=False), como antes;
      - nome idêntico / parecidos   → JanelaEanNovo:
          "É este produto"   → vincula o EAN e chama usar_produto(produto, mensagem)
          "É outro produto"  → criar(False)
          "Não tenho certeza"→ criar(True)   (pendente de revisão)
    """
    from Modulo_02_estoque import CadastroService, LoteRepo, ProdutoRepo

    if not ean:
        criar(False)
        return
    try:
        res = CadastroService.resolver_codigo(ean, nome, marca)
    except Exception as exc:
        logger.error("Erro ao comparar o EAN novo com o cadastro: %s", exc)
        criar(False)        # a comparação é só ajuda: sem ela, segue o cadastro normal
        return
    if res.situacao == "conhecido":
        usar_produto(res.produto, f"O código {ean} já pertence a '{res.produto.nome}'.")
        return
    if res.situacao == "nenhum":
        criar(False)
        return

    def vincular(produto_id: int):
        try:
            CadastroService.vincular_codigo(produto_id, ean, nome, usuario_id, origem=origem, marca=marca)
            produto = ProdutoRepo.buscar_por_id(produto_id)
        except (ValueError, PermissionError) as exc:
            erro(str(exc))
            return
        except Exception as exc:
            logger.error("Erro ao vincular EAN %s: %s", ean, exc)
            erro(f"Erro ao vincular o código: {exc}")
            return
        usar_produto(produto, f"Código {ean} vinculado a '{produto.nome}'. A administração vai conferir o vínculo.")

    def detalhes(pid: int) -> tuple[int, int]:
        try:
            return int(LoteRepo.saldo_total_produto(pid) or 0), len(CadastroService.codigos_do_produto(pid))
        except Exception:
            return 0, 0

    JanelaEanNovo(tela, ean, nome, res.candidatos, on_vincular=vincular,
                  on_novo=lambda: criar(False), on_incerto=lambda: criar(True), detalhes=detalhes)
