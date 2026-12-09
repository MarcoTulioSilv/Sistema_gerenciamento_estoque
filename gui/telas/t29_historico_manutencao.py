"""
gui.telas.t29_historico_manutencao.py
Tela T-29 — Manutenção de um bem (MOD-07, RF-38 + manutenção externa, migração 012).
Painel flutuante, aberto pela ficha do bem em T-25 — não é rota nem item de menu.

O formulário muda conforme a situação do bem:
  - ativo: registra manutenção. Com "O bem saiu da clínica" marcado (padrão —
    a maioria dos bens sai para manutenção), registra a SAÍDA: o bem fica
    "em manutenção" até o retorno. Desmarcado, registra manutenção feita no
    local, como antes.
  - em manutenção: mostra desde quando está fora e registra o RETORNO.
"""
import logging
from datetime import datetime

import customtkinter as ctk

from fuso_horario import formatar
from gui.componentes.form_widgets import Campo, FeedbackBanner
from Modulo_07_patrimonio import (
    PatrimonioService, DadosManutencao, DadosMovimentoManutencao, PatrimonioError,
)

logger = logging.getLogger(__name__)

from gui.componentes.tema import (
    ALTURA_CONTROLE, ALTURA_OPCAO, COR_AMBER_BG, COR_AMBER_T, COR_BRANCO, COR_CINZA_B, COR_CINZA_E,
    COR_PETROLEO, COR_PETROLEO_M, COR_TEXTO, COR_TEXTO_AUX, COR_TEXTO_SEC, FONTE_AUX,
    FONTE_CORPO, FONTE_ROTULO, FONTE_SECAO, fonte,
)


class PainelHistoricoManutencao(ctk.CTkFrame):
    """T-29 — manutenção do bem: saída/retorno, manutenção no local e histórico."""

    def __init__(self, master, servico: PatrimonioService, usuario, bem, on_fechar):
        super().__init__(master, fg_color=COR_BRANCO, corner_radius=10,
                         border_width=1, border_color=COR_CINZA_B)
        self._servico = servico
        self._usuario = usuario
        self._bem = bem
        self._on_fechar = on_fechar
        self._var_saiu = ctk.BooleanVar(value=True)
        self._construir()
        self._montar_formulario()
        self._carregar()

    # ── Construção ────────────────────────────────────────────────────────────

    def _construir(self):
        topo = ctk.CTkFrame(self, fg_color="transparent")
        topo.pack(fill="x", padx=20, pady=(16, 0))
        ctk.CTkLabel(topo, text="Manutenção", font=fonte(FONTE_SECAO, negrito=True),
                     text_color=COR_PETROLEO).pack(side="left")
        ctk.CTkButton(topo, text="Fechar", width=70, height=ALTURA_CONTROLE,
                      fg_color=COR_BRANCO, text_color=COR_TEXTO,
                      border_width=1, border_color=COR_CINZA_B,
                      hover_color=COR_CINZA_E, font=fonte(FONTE_CORPO),
                      command=self._on_fechar).pack(side="right")

        ctk.CTkLabel(self, text=f"{self._bem.tombo} — {self._bem.descricao}",
                     text_color=COR_TEXTO_AUX, font=fonte(FONTE_AUX), anchor="w",
                     justify="left", wraplength=520).pack(fill="x", padx=20, pady=(0, 8))

        self._banner = FeedbackBanner(self)
        self._banner.pack(fill="x", padx=20)

        self._form = ctk.CTkFrame(self, fg_color=COR_CINZA_E, corner_radius=8)
        self._form.pack(fill="x", padx=20, pady=(4, 10))

        ctk.CTkLabel(self, text="HISTÓRICO DE MANUTENÇÃO", text_color=COR_PETROLEO,
                     font=fonte(FONTE_ROTULO, negrito=True)).pack(anchor="w", padx=20, pady=(0, 4))
        self._lista_scroll = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self._lista_scroll.pack(fill="both", expand=True, padx=12, pady=(0, 16))

    def _montar_formulario(self):
        """Refaz o formulário conforme a situação ATUAL do bem (relida do banco)."""
        for w in self._form.winfo_children():
            w.destroy()
        try:
            self._bem = self._servico.obter_bem(self._usuario.id, self._bem.id)
            saida = self._servico.saida_manutencao_aberta(self._usuario.id, self._bem.id)
        except PatrimonioError as exc:
            self._banner.erro(str(exc))
            return
        em_manutencao = self._bem.situacao.value == "em_manutencao"
        baixado = self._bem.situacao.value == "baixado"

        if em_manutencao:
            aviso = ctk.CTkFrame(self._form, fg_color=COR_AMBER_BG, corner_radius=6)
            aviso.pack(fill="x", padx=12, pady=(12, 4))
            desde = formatar(saida.data_hora, "%d/%m/%Y") if saida else "—"
            texto = f"Fora da clínica, em manutenção, desde {desde}."
            if saida and saida.motivo:
                texto += f"\n{saida.motivo}"
            ctk.CTkLabel(aviso, text=texto, text_color=COR_AMBER_T, font=fonte(FONTE_CORPO),
                         justify="left", anchor="w", wraplength=480).pack(anchor="w", padx=10, pady=8)
            titulo = "Registrar retorno da manutenção"
        else:
            titulo = "Registrar manutenção"
        ctk.CTkLabel(self._form, text=titulo, text_color=COR_PETROLEO,
                     font=fonte(FONTE_ROTULO, negrito=True)).pack(anchor="w", padx=12, pady=(10, 4))

        if baixado:
            ctk.CTkLabel(self._form, text="Bem baixado — não recebe manutenção.", text_color=COR_TEXTO_SEC,
                         font=fonte(FONTE_CORPO)).pack(anchor="w", padx=12, pady=(0, 12))
            return

        self._campo_data = Campo(self._form, "Data de retorno" if em_manutencao else "Data", largura=140)
        self._campo_data.pack(anchor="w", padx=12)
        self._campo_data.set(datetime.now().strftime("%d/%m/%Y"))

        dica = ("Serviço realizado, empresa, garantia…" if em_manutencao
                else "Empresa/técnico, defeito, serviço…")
        ctk.CTkLabel(self._form, text=f"Comentário* — {dica}", text_color=COR_TEXTO_SEC,
                     font=fonte(FONTE_ROTULO, negrito=True), anchor="w").pack(anchor="w", padx=12, pady=(8, 3))
        self._txt_comentario = ctk.CTkTextbox(self._form, height=48, corner_radius=6,
                                              fg_color=COR_BRANCO, font=fonte(FONTE_CORPO))
        self._txt_comentario.pack(fill="x", padx=12)

        rodape = ctk.CTkFrame(self._form, fg_color="transparent")
        rodape.pack(fill="x", padx=12, pady=10)
        self._botao = ctk.CTkButton(rodape, text="", height=ALTURA_CONTROLE,
                                    fg_color=COR_PETROLEO_M, text_color=COR_BRANCO, hover_color=COR_PETROLEO,
                                    font=fonte(FONTE_CORPO, negrito=True), command=self._registrar)
        self._botao.pack(side="right")
        if em_manutencao:
            self._botao.configure(text="Registrar retorno")
        else:
            ctk.CTkCheckBox(rodape, text="O bem saiu da clínica (manutenção externa)",
                            variable=self._var_saiu, height=ALTURA_OPCAO, font=fonte(FONTE_CORPO),
                            text_color=COR_TEXTO, fg_color=COR_PETROLEO_M, hover_color=COR_PETROLEO,
                            command=self._atualizar_botao).pack(side="left")
            self._atualizar_botao()

    def _atualizar_botao(self):
        self._botao.configure(text="Registrar saída" if self._var_saiu.get() else "Registrar manutenção")

    # ── Dados ─────────────────────────────────────────────────────────────────

    def _carregar(self):
        for w in self._lista_scroll.winfo_children():
            w.destroy()
        try:
            eventos = [e for e in self._servico.historico_completo(self._usuario.id, self._bem.id)
                       if e.tipo in ("manutencao", "saida_manutencao", "retorno_manutencao")]
        except PatrimonioError as exc:
            self._banner.erro(str(exc))
            return

        if not eventos:
            ctk.CTkLabel(self._lista_scroll, text="Nenhuma manutenção registrada.",
                         text_color=COR_TEXTO_AUX, font=fonte(FONTE_CORPO)).pack(pady=12)
            return

        for e in reversed(eventos):
            item = ctk.CTkFrame(self._lista_scroll, fg_color=COR_CINZA_E, corner_radius=6)
            item.pack(fill="x", pady=4, padx=4)
            quando = formatar(e.quando, "%d/%m/%Y")
            ctk.CTkLabel(item, text=f"{quando} · {e.titulo}",
                         text_color=COR_PETROLEO, font=fonte(FONTE_ROTULO, negrito=True),
                         anchor="w").pack(anchor="w", padx=10, pady=(8, 0))
            ctk.CTkLabel(item, text=e.detalhe, text_color=COR_TEXTO,
                         font=fonte(FONTE_CORPO), anchor="w", justify="left",
                         wraplength=480).pack(anchor="w", padx=10, pady=(2, 2))
            ctk.CTkLabel(item, text=f"Registrado por {e.usuario}",
                         text_color=COR_TEXTO_AUX, font=fonte(FONTE_AUX), anchor="w"
                         ).pack(anchor="w", padx=10, pady=(0, 8))

    # ── Ações ─────────────────────────────────────────────────────────────────

    def _registrar(self):
        comentario = self._txt_comentario.get("1.0", "end").strip()
        if not comentario:
            self._banner.erro("O comentário é obrigatório.")
            return
        try:
            data = datetime.strptime(self._campo_data.get(), "%d/%m/%Y").date()
        except ValueError:
            self._banner.erro("Data inválida. Use dd/mm/aaaa.")
            return

        em_manutencao = self._bem.situacao.value == "em_manutencao"
        try:
            if em_manutencao:
                self._servico.registrar_retorno_manutencao(
                    self._bem.id, DadosMovimentoManutencao(data=data, comentario=comentario),
                    usuario_id=self._usuario.id)
                mensagem = "Retorno registrado — o bem voltou a ativo."
            elif self._var_saiu.get():
                self._servico.enviar_para_manutencao(
                    self._bem.id, DadosMovimentoManutencao(data=data, comentario=comentario),
                    usuario_id=self._usuario.id)
                mensagem = "Saída registrada — o bem está em manutenção até o retorno."
            else:
                self._servico.registrar_manutencao(
                    self._bem.id, DadosManutencao(data_manutencao=data, descricao=comentario),
                    usuario_id=self._usuario.id)
                mensagem = "Manutenção registrada."
        except PatrimonioError as exc:
            self._banner.erro(str(exc))
            return
        except Exception as exc:
            logger.error("Erro ao registrar manutenção: %s", exc)
            self._banner.erro(f"Erro ao registrar: {exc}")
            return
        self._montar_formulario()
        self._carregar()
        self._banner.sucesso(mensagem)

    def tem_alteracoes(self) -> bool:
        try:
            return bool(self._txt_comentario.get("1.0", "end").strip())
        except Exception:
            return False
