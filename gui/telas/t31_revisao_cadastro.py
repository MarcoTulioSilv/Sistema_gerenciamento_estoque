"""
gui · telas · t31_revisao_cadastro.py
Tela T-31 — Revisão de cadastro (um produto, vários EAN; migração 014/015). Admin e TI.

Sem item no menu lateral: abre pelo aviso da T-02 ("Revisar ›") e pela faixa
da Central de relatórios (T-11).

Abas:
  - A conferir: EAN vinculados na entrada a um produto existente → Confirmar / Separar.
  - Pendentes: cadastros "não tenho certeza" → Unir com o sugerido / É produto próprio.
  - Prováveis duplicados: pares sugeridos pela comparação de nomes → Unir… / Não é o mesmo.
  - Uniões feitas: histórico → Desfazer.

Toda decisão é de quem revisa; a comparação de nomes só sugere. Permissão
verificada no CadastroService.
"""
from __future__ import annotations

import logging
from tkinter import messagebox

import customtkinter as ctk

from fuso_horario import formatar
from gui.componentes.carga_fundo import CargaFundo
from gui.componentes.dialogo_unir import DialogoUnir
from gui.componentes.form_widgets import FeedbackBanner, botao_voltar_se_houver
from gui.componentes.tabela_canvas import Botao, Botoes, Coluna, Selo, TabelaCanvas, Texto
from gui.componentes.tema import (
    ALTURA_TOPBAR, COR_AMBER_BG, COR_AMBER_T, COR_AZUL, COR_AZUL_BG, COR_AZUL_H, COR_AZUL_M,
    COR_BRANCO, COR_CINZA_B, COR_CINZA_E, COR_NEUTRO_BG, COR_TEXTO, COR_TEXTO_SEC, COR_VERDE_E,
    COR_VERDE_EH, COR_VERM, COR_VERM_BG, FONTE_AUX, FONTE_CORPO, FONTE_TITULO, fonte,
)
from Modulo_02_estoque import CadastroService

logger = logging.getLogger(__name__)

_ABAS = [("conferir", "A conferir"), ("pendentes", "Pendentes"),
         ("duplicados", "Prováveis duplicados"), ("unioes", "Uniões feitas")]
_DESCRICAO = {
    "conferir": "Códigos de barras vinculados na entrada a um produto existente. Confira se é mesmo o mesmo item.",
    "pendentes": "Produtos cadastrados na entrada como “não tenho certeza”. Una ao produto certo ou confirme como item próprio.",
    "duplicados": "Pares com o mesmo tipo de item, mesmas medidas e atributos. São sugestões: confira os nomes antes de unir.",
    "unioes": "Uniões já feitas. Desfazer devolve os lotes e os códigos de barras ao produto de origem.",
}


def _btn_primario(texto, comando):
    return Botao(texto, comando, cor=COR_BRANCO, fundo=COR_AZUL_M, hover=COR_AZUL_H, borda=COR_AZUL_M)


class TelaRevisaoCadastro(ctk.CTkFrame):

    def __init__(self, master, usuario, on_navigate):
        super().__init__(master, fg_color=COR_CINZA_E, corner_radius=0)
        self._usuario, self._on_navigate = usuario, on_navigate
        self._aba = "conferir"
        self._dados: dict | None = None
        self._carga = CargaFundo(self)
        perfil = getattr(getattr(usuario, "perfil", None), "value", getattr(usuario, "perfil", ""))
        self._permitido = perfil in ("admin", "ti")
        self._construir()
        if self._permitido:
            self._carregar()
        else:
            self._tabela.mostrar_mensagem("Revisão de cadastro disponível para administração e TI.")

    # ── Construção ────────────────────────────────────────────────────────────

    def _construir(self):
        top = ctk.CTkFrame(self, fg_color=COR_BRANCO, height=ALTURA_TOPBAR, corner_radius=0)
        top.pack(fill="x")
        top.pack_propagate(False)
        botao_voltar_se_houver(top, self._on_navigate)
        ctk.CTkLabel(top, text="Revisão de cadastro", font=fonte(FONTE_TITULO, negrito=True),
                     text_color=COR_AZUL).pack(side="left", padx=16)
        ctk.CTkButton(top, text="Atualizar", width=90, height=30, fg_color=COR_BRANCO, text_color=COR_TEXTO,
                      border_width=1, border_color=COR_CINZA_B, hover_color=COR_CINZA_E,
                      font=fonte(FONTE_CORPO), command=self._carregar).pack(side="right", padx=16)

        self._banner = FeedbackBanner(self)
        self._banner.pack(fill="x", padx=16)

        barra = ctk.CTkFrame(self, fg_color="transparent")
        barra.pack(fill="x", padx=16, pady=(10, 4))
        self._btns_aba = {}
        for chave, rotulo in _ABAS:
            b = ctk.CTkButton(barra, text=rotulo, height=32, width=10, border_width=1, font=fonte(FONTE_CORPO),
                              command=lambda c=chave: self._mudar_aba(c))
            b.pack(side="left", padx=(0, 6))
            self._btns_aba[chave] = b
        self._lbl_desc = ctk.CTkLabel(self, text="", font=fonte(FONTE_AUX), text_color=COR_TEXTO_SEC, anchor="w")
        self._lbl_desc.pack(fill="x", padx=16)

        self._area = ctk.CTkFrame(self, fg_color="transparent")
        self._area.pack(fill="both", expand=True, padx=16, pady=(6, 12))
        self._tabela = None
        self._pintar_abas()
        self._montar_tabela()

    def _pintar_abas(self):
        contagem = {}
        if self._dados:
            contagem = {"conferir": len(self._dados["a_conferir"]), "pendentes": len(self._dados["pendentes"]),
                        "duplicados": len(self._dados["duplicados"])}
        for chave, rotulo in _ABAS:
            sel = chave == self._aba
            texto = f"{rotulo} ({contagem[chave]})" if chave in contagem else rotulo
            self._btns_aba[chave].configure(
                text=texto, fg_color=COR_AZUL_M if sel else COR_BRANCO, text_color=COR_BRANCO if sel else COR_AZUL,
                border_color=COR_AZUL_M if sel else COR_CINZA_B, hover_color=COR_AZUL_H if sel else COR_AZUL_BG)
        self._lbl_desc.configure(text=_DESCRICAO[self._aba])

    def _montar_tabela(self):
        if self._tabela is not None:
            self._tabela.destroy()
        colunas = {
            "conferir": [Coluna("Nome na nota", 200, peso=1), Coluna("EAN", 120), Coluna("Vinculado a", 200, peso=1),
                         Coluna("Por / quando", 130, alinhar="center"), Coluna("", 200, alinhar="center")],
            "pendentes": [Coluna("Produto", 200, peso=1), Coluna("Parecido com", 200, peso=1),
                          Coluna("Diferenças", 150, peso=1), Coluna("", 260, alinhar="center")],
            "duplicados": [Coluna("Produto A", 220, peso=1), Coluna("Produto B", 220, peso=1),
                           Coluna("Semelhança", 110, alinhar="center"), Coluna("", 210, alinhar="center")],
            "unioes": [Coluna("Quando", 110, alinhar="center"), Coluna("Unido", 200, peso=1),
                       Coluna("No produto", 200, peso=1), Coluna("Por", 110, alinhar="center"),
                       Coluna("", 140, alinhar="center")],
        }[self._aba]
        self._tabela = TabelaCanvas(self._area, colunas, copiavel=True)
        self._tabela.pack(fill="both", expand=True)

    # ── Dados ─────────────────────────────────────────────────────────────────

    def _carregar(self):
        if not self._permitido:
            return
        if self._dados is None:
            self._tabela.mostrar_mensagem("Carregando...")
        uid = self._usuario.id
        self._carga.executar("revisao", lambda: CadastroService.carregar_revisao(uid),
                             self._ao_carregar, self._falha)

    def _falha(self, exc):
        logger.error("Erro ao carregar a revisão de cadastro: %s", exc)
        self._tabela.mostrar_mensagem("Não foi possível carregar a revisão.")
        self._banner.erro(f"Erro ao carregar: {exc}")

    def _ao_carregar(self, dados: dict):
        self._dados = dados
        self._pintar_abas()
        self._preencher()

    def _mudar_aba(self, chave: str):
        if chave == self._aba:
            return
        self._aba = chave
        self._pintar_abas()
        self._montar_tabela()
        if self._dados is not None:
            self._preencher()
        elif self._permitido:
            self._tabela.mostrar_mensagem("Carregando...")

    def _preencher(self):
        t, d = self._tabela, self._dados
        t.limpar()
        if self._aba == "conferir":
            linhas = [[Texto(v["nome_original"]), Texto(v["ean"], mono=True), Texto(v["produto_nome"]),
                       Texto(f"{v['vinculado_por_nome'] or '—'} · {formatar(v['vinculado_em'], '%d/%m %H:%M')}"),
                       Botoes([Botao("Confirmar", lambda c=v["codigo_id"]: self._acao(
                                   lambda: CadastroService.conferir_vinculo(self._usuario.id, c), "Vínculo confirmado."),
                                     cor=COR_BRANCO, fundo=COR_VERDE_E, hover=COR_VERDE_EH, borda=COR_VERDE_E),
                               Botao("Separar", lambda v=v: self._separar(v), cor=COR_VERM, hover=COR_VERM_BG)])]
                      for v in d["a_conferir"]]
            vazio = "Nenhum vínculo a conferir."
        elif self._aba == "pendentes":
            linhas = []
            for p, cands in d["pendentes"]:
                melhor = cands[0] if cands else None
                acoes = [Botao("É produto próprio", lambda pid=p.id: self._acao(
                    lambda: CadastroService.confirmar_produto(self._usuario.id, pid), "Produto confirmado."))]
                if melhor:
                    acoes.insert(0, _btn_primario("Unir com o sugerido…",
                                                  lambda a=p.id, b=melhor.produto_id: self._abrir_unir(a, b)))
                linhas.append([Texto(p.nome), Texto(melhor.nome if melhor else "—"),
                               Texto(", ".join(melhor.diferencas) if melhor and melhor.diferencas
                                     else ("—" if not melhor else "nenhuma")),
                               Botoes(acoes)])
            vazio = "Nenhum produto pendente de revisão."
        elif self._aba == "duplicados":
            linhas = [[Texto(a.nome), Texto(b.nome),
                       Selo("mesmo código", COR_AZUL_BG, COR_AZUL) if a.mesmo_codigo else
                       (Selo("nome idêntico", COR_AMBER_BG, COR_AMBER_T) if a.identico else Texto(f"{a.semelhanca:.0%}")),
                       Botoes([_btn_primario("Unir…", lambda a=a, b=b: self._abrir_unir(a.produto_id, b.produto_id)),
                               Botao("Não é o mesmo", lambda a=a, b=b: self._acao(
                                   lambda: CadastroService.descartar_par(self._usuario.id, a.produto_id, b.produto_id),
                                   "Par descartado: não volta à lista."))])]
                      for a, b in d["duplicados"]]
            vazio = "Nenhum provável duplicado."
        else:
            linhas = []
            for u in d["unioes"]:
                if u["desfeito_em"]:
                    acao = Selo("desfeita", COR_NEUTRO_BG, COR_TEXTO_SEC)
                else:
                    acao = Botoes([Botao("Desfazer", lambda uid_=u["id"], u=u: self._desfazer(u))])
                linhas.append([Texto(formatar(u["feito_em"], "%d/%m/%Y")), Texto(u["origem_nome"]),
                               Texto(u["destino_nome"]), Texto(u["usuario_nome"]), acao])
            vazio = "Nenhuma união feita."
        if linhas:
            t.adicionar_linhas(linhas)
        else:
            t.mostrar_mensagem(vazio)

    # ── Ações ─────────────────────────────────────────────────────────────────

    def _acao(self, fn, sucesso: str):
        try:
            fn()
        except (ValueError, PermissionError) as exc:
            self._banner.erro(str(exc))
            return
        except Exception as exc:
            logger.error("Erro na revisão de cadastro: %s", exc)
            self._banner.erro(f"Erro: {exc}")
            return
        self._banner.sucesso(sucesso)
        self._carregar()

    def _separar(self, v: dict):
        if not messagebox.askyesno(
                "Separar código", f"O código {v['ean']} (“{v['nome_original']}”) deixa de ser de "
                f"“{v['produto_nome']}” e vira um produto próprio, levando os lotes que entraram por ele.\n\n"
                "Confirmar?", parent=self):
            return
        self._acao(lambda: CadastroService.separar_codigo(self._usuario.id, v["codigo_id"]),
                   "Código separado em produto próprio.")

    def _desfazer(self, u: dict):
        if not messagebox.askyesno(
                "Desfazer união", f"“{u['origem_nome']}” volta a ser um produto separado, com os "
                f"{u['lotes']} lote(s) e {u['codigos']} código(s) que tinha.\n\nConfirmar?", parent=self):
            return
        self._acao(lambda: CadastroService.desfazer_uniao(self._usuario.id, u["id"]), "União desfeita.")

    def _abrir_unir(self, produto_a: int, produto_b: int):
        try:
            a = CadastroService.detalhes_para_uniao(self._usuario.id, produto_a)
            b = CadastroService.detalhes_para_uniao(self._usuario.id, produto_b)
        except Exception as exc:
            self._banner.erro(str(exc))
            return
        DialogoUnir(self, a, b, self._confirmar_uniao)

    def _confirmar_uniao(self, origem_id: int, destino_id: int, minimo: int, nome: str | None = None):
        self._acao(lambda: CadastroService.unir(self._usuario.id, origem_id, destino_id, minimo, nome),
                   "Produtos unidos. Pode desfazer em “Uniões feitas”.")

    def tratar_escape(self) -> bool:
        return False

    def limpar_memoria(self):
        self._carga.cancelar()
        self._dados = None

    def destroy(self):
        self._carga.cancelar()
        super().destroy()
