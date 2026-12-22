import logging
import os
import sys
import time
import tkinter as tk
import customtkinter as ctk
import gc
from customtkinter.windows.widgets.core_widget_classes.dropdown_menu import DropdownMenu
from customtkinter.windows.widgets.ctk_button import CTkButton
from datetime import datetime

from gui.componentes.tema import (
    COR_AZUL, COR_AZUL_M, COR_SIDEBAR, COR_SIDEBAR_H, COR_SIDEBAR_A, COR_PETROLEO,
    COR_PETROLEO_M, COR_SIDEBAR_PATRIM, COR_SIDEBAR_PATRIM_H, COR_SIDEBAR_PATRIM_A,
    COR_CINZA_E, COR_SIDEBAR_GRUPO, COR_SIDEBAR_PATRIM_GRUPO, COR_SIDEBAR_TEXTO_SEC,
    FONTE_SECAO, FONTE_CORPO, FONTE_ROTULO, ALTURA_CONTROLE, fonte, escala_por_resolucao,
    aplicar_tema_ctk,
)

logger = logging.getLogger(__name__)

# Tela-mãe das telas de detalhe: destino do Voltar quando elas foram abertas
# direto pela sidebar (sem histórico).
_TELA_MAE = {
    "novo_bem": "bens_patrimoniais",
    "editar_bem": "bens_patrimoniais",
    "movimentar_bem": "bens_patrimoniais",
    "novo_produto": "produtos",
    "editar_produto": "produtos",
    "revisao_cadastro": "relatorios",   # sem item no menu: aberta pela T-02 ou pela T-11
}


from Modulo_04_notificacoes.scheduler import NotificacaoScheduler
from gui.telas.t01_login import TelaLogin
from tkinter import messagebox
from Modulo_01_autenticacao import SessionManager
from Modulo_05_admin import ConfigService
from gui.componentes.troca_modo import TrocaModoOverlay
from gui.componentes.form_widgets import valores_formulario, formulario_alterado
from gui.telas.t02_inicio import TelaInicio
from gui.telas.t03_produtos import TelaProdutos
from gui.telas.t21_troca_senha import TelaTrocaSenha
from gui.telas.t05_novo_produto import TelaNovoProduto
from gui.telas.t07_entrada_manual import TelaEntradaManual
#from gui.telas.t08_importar_nfe import TelaImportarNFe
from gui.telas.t07c_entrada_danfe import TelaEntradaDANFE
from gui.telas.t09_retirada import TelaRetirada
from gui.telas.t09b_transferencia import TelaTransferencia
from gui.telas.t10_posicao_estoque import TelaPosicaoEstoque
from gui.telas.t22_dashboard import TelaDashboard
from gui.telas.t11_relatorios import TelaCentralRelatorios
from gui.telas.t12_agendamento import TelaAgendamento
from gui.telas.t13_estoque_minimo import TelaEstoqueMinimo
from gui.telas.t15_usuarios import TelaUsuarios
from gui.telas.t17_gmail    import TelaGmail
from gui.telas.t18_backup   import TelaBackup
from gui.telas.t19_log      import TelaLog
from gui.telas.t23_bens_patrimoniais import TelaBensPatrimoniais
from gui.telas.t24_cadastro_bem      import TelaCadastroBem
from gui.telas.t25_movimentacao_baixa import TelaMovimentacaoBaixa
from gui.telas.t28_localizacoes      import TelaLocalizacoes
from gui.telas.t26_inventario        import TelaInventario
from gui.telas.t27_relatorios        import TelaRelatoriosPatrimonio
from gui.telas.t30_log_patrimonio    import TelaLogPatrimonio
from gui.telas.t31_revisao_cadastro  import TelaRevisaoCadastro

# tema global
aplicar_tema_ctk()

_original_set_scaling = DropdownMenu._set_scaling

def _safe_set_scaling(self, *args, **kwargs):
    try:
        _original_set_scaling(self, *args, **kwargs)
    except tk.TclError:
        pass # Se o widget for um "fantasma", simplesmente ignora e segue o jogo

DropdownMenu._set_scaling = _safe_set_scaling


def _caminho_icone() -> str:
    """assets/Logo_Uro_sem_Nome.ico — no executável (PyInstaller) fica em sys._MEIPASS."""
    raiz = getattr(sys, "_MEIPASS", None) if getattr(sys, "frozen", False) else None
    raiz = raiz or os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    return os.path.join(raiz, "assets", "Logo_Uro_sem_Nome.ico")


_CAMINHO_ICONE = _caminho_icone()


def _trocar_icone_ctk(metodo):
    """
    O CustomTkinter põe o próprio ícone azul em toda CTkToplevel (200 ms depois
    de criá-la, sem checar nada) — popups do SCE apareciam com ícone de outro
    programa. Troca esse caminho pelo ícone do SCE.
    """
    def _iconbitmap(self, bitmap=None, default=None):
        if bitmap and os.path.basename(str(bitmap)) == "CustomTkinter_icon_Windows.ico" \
                and os.path.exists(_CAMINHO_ICONE):
            bitmap = _CAMINHO_ICONE
        return metodo(self, bitmap, default)
    return _iconbitmap


ctk.CTkToplevel.iconbitmap = _trocar_icone_ctk(ctk.CTkToplevel.iconbitmap)
ctk.CTkToplevel.wm_iconbitmap = _trocar_icone_ctk(ctk.CTkToplevel.wm_iconbitmap)

_original_button_clicked = CTkButton._clicked

def _safe_button_clicked(self, event=None):
    agora = time.time()
    
    # Inicializa a memória de tempo no botão, se não existir
    if not hasattr(self, '_ultimo_clique'):
        self._ultimo_clique = 0
        
    # COOLDOWN: Se passou menos de 0.5 segundos (500ms) desde o último clique, ele simplesmente ignora!
    if agora - self._ultimo_clique < 0.7:
        return 
        
    # Se passou no teste de tempo, atualiza a memória e executa a função do botão
    self._ultimo_clique = agora
    _original_button_clicked(self, event)

# Injeta a nossa função segura dentro do CustomTkinter
CTkButton._clicked = _safe_button_clicked

class SCEApp(ctk.CTk):
    # Janela raiz do sistema, gerencia login e navegação entre telas

    def report_callback_exception(self, exc, val, tb):
        """
        Substitui o handler padrão do Tkinter para exceção não tratada em
        callback de widget (clique de botão, etc.). O padrão do Tkinter só
        imprime a traceback em sys.stderr via print() — nunca passa pelo
        `logging` configurado em main.py, então nunca chega no arquivo de
        log (só aparece no terminal, porque o terminal mistura stdout e
        stderr). logger.error(..., exc_info=...) grava nos dois lugares —
        arquivo e terminal — com o mesmo texto que o Tkinter mostraria.
        """
        logger.error("Exceção não tratada em callback do Tkinter", exc_info=(exc, val, tb))

    def __init__(self):
        
        super().__init__()
        if sys.platform.startswith("win"):
            try:
                import ctypes
                myappid = 'uronefrologia.sce'
                 # Uma string única (ID) para o seu app
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(myappid)
            except Exception as e:
                logger.error("Erro ao definir App ID no Windows: %s", e)

        # Escala = fator automático pela resolução do monitor (tema.escala_por_resolucao)
        # × zoom escolhido pelo usuário em A+/A-. Aplicada no primeiro ciclo,
        # quando o Tk já sabe em qual monitor a janela está.
        self._escala_base = 1.0
        self._zoom_usuario = 1.0
        self.escala_atual = 1.0
        self.after(0, self._aplicar_escala_automatica)

        self.title("Sistema de Controle de Estoque - Centro de Uro-Nefrologia")
        self.geometry("1100x600")
        self.minsize(900, 600)

        if sys.platform.startswith("win"):
            # Maximiza na abertura. _definir_escala também maximiza de novo
            # depois de aplicar a escala automática, que roda neste mesmo ciclo.
            self._abrir_maximizada = True
            self.after(0, lambda: self.state("zoomed"))
        self.configure(fg_color=COR_CINZA_E)

        # Ícone do SCE já na criação da janela. Só o .ico (todos os tamanhos):
        # antes um iconphoto com o PNG do logotipo (traço preto sobre
        # transparente) sobrescrevia o .ico e o ícone sumia na barra de tarefas.
        # `default=` vale também para as janelas criadas depois.
        if os.path.exists(_CAMINHO_ICONE):
            try:
                self.iconbitmap(_CAMINHO_ICONE, default=_CAMINHO_ICONE)
            except tk.TclError as e:
                logger.error("Erro ao aplicar o ícone: %s", e)
        # ------------------------------------
        # Estado dee sessão
        self.usuario_logado = None #objeto do usuário logado

        # Estado do subsistema ativo (Estoque/Patrimônio) — ver _alternar_modo.
        self._modo = "estoque"
        # Última tela de cada subsistema, com o extra (ex.: bem_id) — sem o
        # extra, voltar ao Patrimônio estando na T-25 reabria a tela sem bem.
        self._memoria_tela = {"estoque": ("inicio", None), "patrimonio": ("bens_patrimoniais", None)}
        self._ultimo_destino = "inicio"
        self._ultimo_extra = None
        self._tela_atual = None
        # Histórico do "voltar", um por subsistema: (destino, extra, estado da
        # tela) — ver _on_navigate_com_extra.
        self._historicos = {"estoque": [], "patrimonio": []}
        self._valores_iniciais = None   # retrato do formulário aberto (PROTEGER_FORMULARIO)

        self.bind_all("<Button-1>", self._remover_foco_global)
        self.bind_all("<Control-m>", lambda e: self._alternar_modo())
        self.bind_all("<Escape>", self._atalho_voltar)
        self.bind_all("<Control-Left>", self._atalho_voltar)

        self.iniciar_scheduler()
        self.session_timer = None

        #exibe tela de login na inicialização
        self._mostrar_login()

#---- login/ logout ----
    def _mostrar_login(self):
        """limpa a janela e exibe a tela de login"""        
        for widget in self.winfo_children():
            widget.destroy()
        TelaLogin(self, on_login_success=self._on_login_success).pack(fill="both", expand=True)
    
    def _on_login_success(self, usuario):
        """callback chamaado pelo mod-01 apos autenticação bem sucedida"""
        self.usuario_logado = usuario
        SessionManager.iniciar_sessao(usuario)
        self._iniciar_timer_sessao()
        self._construir_layout_principal()

    def logout(self):
        """encerra sessão e volta para tela de login"""
        if self.session_timer:
            self.after_cancel(self.session_timer)
        SessionManager.encerrar_sessao()
        self.usuario_logado = None
        self._mostrar_login()

#----- sessão ---------------------------------------------------------------------------------
    def _iniciar_timer_sessao(self):
        
        timeout_min = int(os.getenv("SESSION_TIMEOUT_MIN", 30))
        timeout_ms = timeout_min * 60 * 1000
        if self.session_timer:
            self.after_cancel(self.session_timer)
        self.session_timer = self.after(timeout_ms, self._sessao_expirada)
    
    def resetar_timer_sessao(self):
        """chamado por telas para resetar o timer a cada interação do usuário"""
        self._iniciar_timer_sessao()
    
    def _sessao_expirada(self):
       
        messagebox.showinfo("Sessão Expirada", "Sua sessão expirou por inatividade. Faça login novamente.")
        self.logout()
        """ tecnico deve ter tempo de sessão maior, dash board não deve expirar """

#---- layout principal--------------------------------------------------------------------------------------

    def _construir_layout_principal(self):
        """Monta a estrutura de 3 faixas, titlebar, conteudo(sidebar + main)"""
        for w in self.winfo_children():
            w.destroy()
        self._modo = "estoque"

        #corpo: sidebar + main
        self._corpo = ctk.CTkFrame(self, fg_color=COR_CINZA_E)
        self._corpo.grid_columnconfigure(1, weight=1)
        self._corpo.grid_rowconfigure(0, weight=1)

        self._area_conteudo = ctk.CTkFrame(self._corpo, fg_color=COR_CINZA_E)
        self._area_conteudo.grid(row=0, column=1, sticky="nsew", padx=0, pady=0)

        self._reconstruir_chrome()

        #exibe tela inicial por padrão
        self._historicos = {"estoque": [], "patrimonio": []}
        self._navegar(self._memoria_tela[self._modo][0])

    def _reconstruir_chrome(self):
        """Reconstrói titlebar + sidebar para o modo (Estoque/Patrimônio) atual."""
        if getattr(self, "_titlebar", None):
            self._titlebar.destroy()
        if getattr(self, "_sidebar", None):
            self._sidebar.destroy()
        self._corpo.pack_forget()

        self._titlebar = TitleBar(self, usuario=self.usuario_logado, modo=self._modo)
        self._titlebar.pack(fill="x")

        self._corpo.pack(fill="both", expand=True)

        self._sidebar = Sidebar(
            self._corpo, usuario=self.usuario_logado, on_navigate=self._navegar,
            on_logout=self.logout, modo=self._modo, on_trocar_modo=self._alternar_modo,
        )
        self._sidebar.grid(row=0, column=0, sticky="nsw")

    def _alternar_modo(self):
        """Troca entre os subsistemas Estoque e Patrimônio (Ctrl+M ou botão da sidebar)."""
        if not self.usuario_logado:
            return

        indo_patrimonio = self._modo == "estoque"

        # RF-39/RN-21 — acesso ao Patrimônio exige permissão explícita (TI
        # sempre passa). Ponto único de checagem: cobre tanto o botão da
        # sidebar (que já se oculta sem permissão) quanto o atalho Ctrl+M.
        # Sair do Patrimônio (indo_patrimonio=False) nunca é bloqueado.
        if indo_patrimonio and not self.usuario_logado.pode_acessar_patrimonio:
            return

        self._memoria_tela[self._modo] = (self._ultimo_destino, self._ultimo_extra)
        novo_modo = "patrimonio" if indo_patrimonio else "estoque"

        def trocar():
            self._modo = novo_modo
            self._reconstruir_chrome()
            # Reabre a última tela do subsistema mantendo o histórico dele.
            self._abrir(*self._memoria_tela[self._modo])

        try:
            animacao_ligada = ConfigService.get("ui_animacao_transicao") != "0"
        except Exception:
            animacao_ligada = True

        if animacao_ligada:
            overlay = TrocaModoOverlay(self)
            overlay.animar(indo_patrimonio, trocar)
        else:
            trocar()

    def _navegar(self, destino: str):
        """Navegação pela sidebar: tela-raiz, começa um histórico novo."""
        self._historico.clear()
        self._abrir(destino)

    @property
    def _historico(self) -> list:
        return self._historicos[self._modo]

    def _abrir(self, destino: str, extra=None, estado=None):
        """Troca o conteúdo da área principal; `estado` vem do histórico (voltar)."""
        self.resetar_timer_sessao()
        self._ultimo_destino = destino
        self._ultimo_extra = extra
        self._limpar_area_conteudo()

        tela = self._resolver_tela(destino, extra=extra)
        self._tela_atual = tela
        self._valores_iniciais = None
        if tela:
            tela.pack(fill="both", expand=True)
            if estado is not None and hasattr(tela, "restaurar_estado"):
                try:
                    tela.restaurar_estado(estado)
                except Exception as e:
                    logger.error("Falha ao restaurar estado da tela '%s': %s", destino, e)
            if getattr(tela, "PROTEGER_FORMULARIO", False):
                self._valores_iniciais = valores_formulario(tela)

    def pode_voltar(self) -> bool:
        """Há para onde voltar? (botao_voltar_se_houver consulta ao montar a tela)."""
        return bool(self._historico) or self._ultimo_destino in _TELA_MAE    
    def _resolver_tela(self, destino: str, extra=None):
        """mapeia o indicador de destino para a classe de tela correspondente"""
        nav= self._on_navigate_com_extra
        # sprint 1: telas reia de autenticação plugadas.
        # telas reais colocadas aqui nas proximas sprints
        if destino=="inicio":
            return TelaInicio(self._area_conteudo, usuario=self.usuario_logado, on_navigate= nav)
        
        if destino=="troca_senha":
            return TelaTrocaSenha(self._area_conteudo, usuario=self.usuario_logado, on_navigate= nav)
        
    
        if destino=="produtos":
            return TelaProdutos(self._area_conteudo, usuario= self.usuario_logado, on_navigate= nav)
        
        if destino in("novo_produto", "editar_produto"):
            return TelaNovoProduto(self._area_conteudo, usuario= self.usuario_logado, on_navigate= nav, produto_id= extra)
        
        if destino=="entrada_manual":
            return TelaEntradaManual(self._area_conteudo, usuario= self.usuario_logado, on_navigate= nav, produto_id=extra)
        
        #if destino=="importar_nfe":
        #    return TelaImportarNFe(self._area_conteudo,usuario=self.usuario_logado,on_navigate=nav)
        
        if destino=="entrada_danfe":
            return TelaEntradaDANFE(self._area_conteudo,usuario=self.usuario_logado,on_navigate=nav, produto_id=extra)
        
        if destino == "retirada":
            # Se o extra for um dicionário (veio da T-10)
            if isinstance(extra, dict):
                return TelaRetirada(self._area_conteudo, usuario=self.usuario_logado, on_navigate=nav, 
                                    produto_id=extra.get("produto_id"), centro_origem=extra.get("centro_origem"))
            
            # Se for só um número simples (retrocompatibilidade)
            return TelaRetirada(self._area_conteudo, usuario=self.usuario_logado, on_navigate=nav, produto_id=extra)
        
        if destino=="baixa_vencido":
            return TelaRetirada(self._area_conteudo, usuario=self.usuario_logado, on_navigate=nav, baixa_vencido=True, lotes_vencidos=extra)

        if destino == "transferencia":
            if isinstance(extra, dict):
                return TelaTransferencia(self._area_conteudo, usuario=self.usuario_logado, on_navigate=nav,
                                         produto_id=extra.get("produto_id"), centro_origem=extra.get("centro_origem"))
            return TelaTransferencia(self._area_conteudo, usuario=self.usuario_logado, on_navigate=nav, produto_id=extra)


        if destino=="posicao":
            return TelaPosicaoEstoque(self._area_conteudo, usuario=self.usuario_logado, on_navigate=nav, produto_id=extra)
        
        if destino=="dashboard":
            return TelaDashboard(self._area_conteudo,usuario=self.usuario_logado,on_navigate=nav)
        
        if destino=="relatorios":
            return TelaCentralRelatorios(self._area_conteudo,usuario=self.usuario_logado,on_navigate=nav)

        if destino=="revisao_cadastro":
            return TelaRevisaoCadastro(self._area_conteudo, usuario=self.usuario_logado, on_navigate=nav)
        
        if destino=="agendamento":
            return TelaAgendamento(self._area_conteudo,usuario= self.usuario_logado, on_navigate= nav)
        
        if destino=="estoque_minimo":
            return TelaEstoqueMinimo(self._area_conteudo, usuario=self.usuario_logado, on_navigate= nav)
        
        if destino == "usuarios":
            return TelaUsuarios(self._area_conteudo, usuario=self.usuario_logado, on_navigate=nav)
        
        if destino == "gmail":
            return TelaGmail(self._area_conteudo, usuario=self.usuario_logado, on_navigate=nav)
        
        if destino == "backup":
            return TelaBackup(self._area_conteudo, usuario=self.usuario_logado, on_navigate=nav)
        
        if destino == "log":
            return TelaLog(self._area_conteudo, usuario=self.usuario_logado, on_navigate=nav)

        # MOD-07 — Patrimônio
        if destino == "bens_patrimoniais":
            return TelaBensPatrimoniais(self._area_conteudo, usuario=self.usuario_logado, on_navigate=nav)

        if destino in ("novo_bem", "editar_bem"):
            return TelaCadastroBem(self._area_conteudo, usuario=self.usuario_logado, on_navigate=nav, bem_id=extra)

        if destino == "movimentar_bem":
            return TelaMovimentacaoBaixa(self._area_conteudo, usuario=self.usuario_logado, on_navigate=nav, bem_id=extra)

        if destino == "localizacoes":
            return TelaLocalizacoes(self._area_conteudo, usuario=self.usuario_logado, on_navigate=nav)

        if destino == "inventario":
            return TelaInventario(self._area_conteudo, usuario=self.usuario_logado, on_navigate=nav)

        if destino == "relatorios_patrimonio":
            return TelaRelatoriosPatrimonio(self._area_conteudo, usuario=self.usuario_logado, on_navigate=nav)

        if destino == "log_patrimonio":
            return TelaLogPatrimonio(self._area_conteudo, usuario=self.usuario_logado, on_navigate=nav)

    def _on_navigate_com_extra(self, destino: str, extra=None):
        """
        Navegação pedida por uma tela (ex.: "Abrir" na T-23 -> T-25).

        No Patrimônio a tela de origem é empilhada com o estado que ela
        devolve em capturar_estado() (filtros, rolagem...). Ir para uma tela
        que já está na pilha — ex.: a T-24 salva e chama "bens_patrimoniais"
        — volta até ela e restaura o estado, em vez de abrir uma nova.
        `destino="voltar"` é o botão Voltar das telas.
        """
        # "voltar" (Cancelar, botão Voltar) pergunta se há dados não salvos;
        # "concluir" (depois de salvar) não. Sem histórico nem tela-mãe, vão
        # para `extra`, o destino fixo que a tela usava antes do histórico.
        if destino in ("voltar", "concluir"):
            if self.pode_voltar():
                self.voltar(perguntar=destino == "voltar")
            elif extra:
                self._navegar(extra)
            return
        if extra is None:
            for i in range(len(self._historico) - 1, -1, -1):
                if self._historico[i][0] == destino:
                    _, extra_salvo, estado = self._historico[i]
                    del self._historico[i:]
                    self._abrir(destino, extra_salvo, estado)
                    return
        if self._tela_atual is not None:
            estado = None
            if hasattr(self._tela_atual, "capturar_estado"):
                try:
                    estado = self._tela_atual.capturar_estado()
                except Exception as e:
                    logger.error("Falha ao capturar estado da tela '%s': %s", self._ultimo_destino, e)
            self._historico.append((self._ultimo_destino, self._ultimo_extra, estado))
        self._abrir(destino, extra)

    def voltar(self, perguntar: bool = True):
        """
        Volta à tela anterior (botão Voltar, Esc, Ctrl+←). Sem histórico — tela
        aberta pela sidebar — vai para a tela-mãe em _TELA_MAE, se houver; sem
        nenhuma das duas, não faz nada. Antes de sair, pergunta se há dados
        digitados e não salvos: tela.tem_alteracoes() quando a tela define,
        senão o retrato genérico das telas com PROTEGER_FORMULARIO.
        """
        if not self.pode_voltar():
            return
        tela = self._tela_atual
        alterada = False
        try:
            if not perguntar:
                alterada = False
            elif tela is not None and hasattr(tela, "tem_alteracoes"):
                alterada = tela.tem_alteracoes()
            elif self._valores_iniciais is not None:
                alterada = formulario_alterado(self._valores_iniciais, valores_formulario(tela))
        except Exception as e:
            logger.error("Falha ao verificar alterações da tela '%s': %s", self._ultimo_destino, e)
            alterada = False
        if alterada and not messagebox.askyesno(
                "Descartar alterações?",
                "Há dados preenchidos que ainda não foram salvos.\n\nVoltar mesmo assim?",
                parent=self):
            return
        if self._historico:
            destino, extra, estado = self._historico.pop()
            self._abrir(destino, extra, estado)
        else:
            self._abrir(_TELA_MAE[self._ultimo_destino])

    def _atalho_voltar(self, event):
        """Esc e Ctrl+← — na janela principal, com usuário logado."""
        if not self.usuario_logado:
            return
        widget = event.widget
        try:
            # Menus abertos (combos) e janelas auxiliares tratam o próprio Esc.
            if widget.winfo_class() == "Menu" or widget.winfo_toplevel() is not self:
                return
            # Em campo de texto, Ctrl+← continua pulando palavra.
            if event.keysym == "Left" and widget.winfo_class() in ("Entry", "Text"):
                return
        except (tk.TclError, AttributeError):
            return
        tela = self._tela_atual
        # Painel flutuante aberto (impressora, manutenção...): fecha só ele.
        if event.keysym == "Escape" and tela is not None and hasattr(tela, "tratar_escape"):
            if tela.tratar_escape():
                return "break"
        self.voltar()
        return "break"

    def _aplicar_escala_automatica(self):
        """
        Ajusta o tamanho de fontes e componentes à resolução do monitor.
        winfo_screenwidth/height vêm em pixels físicos (o CTk liga o DPI
        awareness); dividindo pelo zoom do Windows chega-se à resolução
        lógica, que é a que importa para o layout.
        """
        try:
            dpi = ctk.ScalingTracker.get_window_dpi_scaling(self)
            largura = self.winfo_screenwidth() / dpi
            altura = self.winfo_screenheight() / dpi
            self._escala_base = escala_por_resolucao(int(largura), int(altura))
            logger.info("Resolução lógica %dx%d (DPI %.2f) — escala automática %.2f",
                        largura, altura, dpi, self._escala_base)
        except Exception as e:
            logger.error("Falha ao calcular escala automática: %s", e)
            self._escala_base = 1.0
        self._definir_escala()

    def _definir_escala(self):
        nova = round(self._escala_base * self._zoom_usuario, 2)
        if nova == self.escala_atual:
            return
        try:
            maximizada = self.state() == "zoomed" or getattr(self, "_abrir_maximizada", False)
        except tk.TclError:
            maximizada = False
        self.escala_atual = nova
        ctk.set_widget_scaling(self.escala_atual)
        # CTk._set_scaling força a janela ao tamanho guardado e trava minsize =
        # maxsize = esse tamanho; só o mínimo é devolvido (1 s depois). Com o
        # máximo travado a janela não maximiza mais — nem pelo botão do
        # Windows. Libera o máximo e, se estava maximizada, maximiza de novo.
        tk.Tk.maxsize(self, self.winfo_screenwidth() * 4, self.winfo_screenheight() * 4)
        if maximizada:
            self.after(50, lambda: self.state("zoomed"))

    def ajustar_zoom(self, incremento):
        """A+/A-: zoom do usuário, multiplicado sobre a escala automática."""
        novo_zoom = round(self._zoom_usuario + incremento, 2)
        # Limites para a interface não explodir na tela nem ficar minúscula
        if 0.8 <= novo_zoom <= 1.4:
            self._zoom_usuario = novo_zoom
            self._definir_escala()

    def destroy(self):
       self._scheduler.parar()
       super().destroy()
    
    def iniciar_scheduler(self):
        #Inicializa o scheduler de notificações
        self._scheduler= NotificacaoScheduler()
        self._scheduler.iniciar()

    def parar_scheduler(self):
        self._scheduler.parar()
    
    def _limpar_area_conteudo(self):
        """Destrói os widgets e força o Python a liberar a memória RAM retida."""
        for w in self._area_conteudo.winfo_children():
            # 1. Tenta limpar grandes volumes de dados se a tela tiver esse recurso
            if hasattr(w, 'limpar_memoria'):
                try:
                    w.limpar_memoria()
                except Exception as e:
                    logger.error("Erro ao limpar memória da tela: %s", e)
            
            # 2. Destrói o widget visualmente
            w.destroy()
            
            # 3. Remove a referência local
            del w 
            
        # 4. Força o Coletor de Lixo do Python a passar e esvaziar a RAM imediatamente
        gc.collect()
    
    def _remover_foco_global(self, event):
        """Remove o cursor do campo de texto ao clicar no fundo ou em outros elementos."""
        try:
            # O CustomTkinter é feito de várias camadas. Precisamos saber a classe base do item clicado
            classe_widget = event.widget.winfo_class()
            
            # "Entry" é o input de uma linha, "Text" é o input de múltiplas linhas
            # Se o usuário clicou em algo que não seja um input (ex: no fundo cinza, num Label, etc)
            if classe_widget not in ("Entry", "Text"):
                # Nós mandamos a janela principal (o fundo) assumir o controle do teclado
                self.focus_set()
        except Exception:
            pass # Ignora erros caso o widget clicado já tenha sido destruído
       
#---- Componentes da janela principal (titlebar, sidebar) --------------------------------------------------------------

class TitleBar(ctk.CTkFrame):
    """Barra de titulo superior- CP-01"""

    def __init__(self, master, usuario, modo: str = "estoque"):
        cor_fundo = COR_PETROLEO if modo == "patrimonio" else COR_AZUL
        texto_titulo = ("Sistema de Controle de Patrimônio - Centro de Uro-nefrologia" if modo == "patrimonio"
                        else "Sistema de Controle de Estoque - Centro de Uro-nefrologia")
        # bg_color igual ao fundo: em escala fracionária (1,25) o CTk desenha o
        # fundo 1 px menor que o frame e a fresta mostrava o cinza da janela
        # como uma linha clara sob a barra, atravessando a tela toda.
        super().__init__(master, fg_color=cor_fundo, bg_color=cor_fundo, height=36, corner_radius=0)
        self.pack_propagate(False)
        cor_hover = COR_PETROLEO_M if modo == "patrimonio" else COR_AZUL_M

        ctk.CTkLabel(
            self, text= texto_titulo,
            text_color="white", font=fonte(FONTE_CORPO, negrito=True)
        ).pack(side="left", padx=8)

        #Informações do usuário e botão de logout
        frame_direita = ctk.CTkFrame(self, fg_color="transparent")
        frame_direita.pack(side="right", padx=12)

        # Exemplo de botões (podem ser colocados na sua barra de menu)
        frame_zoom = ctk.CTkFrame(self, fg_color="transparent")
        frame_zoom.pack(side="right", padx=16)


        # Botão Aumentar (A+)
        ctk.CTkButton(frame_zoom, text="A+", width=32, height=26,
                      fg_color="transparent", hover_color=cor_hover, text_color="white",
                      border_width=1, border_color="white", font=fonte(FONTE_ROTULO, negrito=True),
                      command=lambda: self.winfo_toplevel().ajustar_zoom(0.1)).pack(side="left", padx=2)

        # Botão Diminuir (A-)
        ctk.CTkButton(frame_zoom, text="A-", width=32, height=26,
                      fg_color="transparent", hover_color=cor_hover, text_color="white",
                      border_width=1, border_color="white", font=fonte(FONTE_ROTULO, negrito=True),
                      command=lambda: self.winfo_toplevel().ajustar_zoom(-0.1)).pack(side="left", padx=2)


        hora= datetime.now().strftime("| %d/%m/%Y %H:%M")
        nome_perfil= f"({usuario.perfil.value.capitalize()}): {usuario.nome} "
        ctk.CTkLabel(                   
            frame_direita,
            text= f"{nome_perfil} . {hora}",
            text_color="white", font=fonte(FONTE_ROTULO)
        ).pack(side="left")
    
class Sidebar(ctk.CTkFrame):
    """Menu lateral com itens por perfil - CP-02"""
    MENU_ESTOQUE = [
        ("__label__"        ,"Estoque",                       None),
        ("inicio"           ,"Início",                        ["tecnico", "admin","ti"]),
        ("produtos"         ,"Produtos",                      ["ti", "tecnico", "admin"]),
        ("__label__"        ,"Movimentações",                 None),
        ("entrada_manual"   ,"Entrada Manual",                ["admin", "tecnico", "ti"]),
        ("importar_nfe"     ,"Importar NF-e",                 []),
        ("entrada_danfe"    ,"Entrada DANFE",                 ["admin", "tecnico", "ti"]),
        ("retirada"         ,"Retirada",                      ["admin", "tecnico", "ti"]),
        ("transferencia"    ,"Transferência entre centros",   ["admin", "tecnico", "ti"]),
        ("__label__"        ,"Consulta",                      None),
        ("posicao"          ,"Lotes",                         ["admin", "tecnico", "ti"]),
        ("dashboard"        ,"Dashboard",                     ["admin", "ti"]),
        ("__label__"        ,"Relatórios",                    None),
        ("relatorios"       ,"Gerar Relatórios",              ["admin", "ti"]),
        ("agendamento"      ,"Agendamento",                   ["ti", "admin"]),
        ("estoque_minimo"   ,"Estoque Mínimo" ,               ["admin", "ti"]),
        ("__label__"        ,"Configurações",                 None),
        ("usuarios"         ,"Gerenciamento de Usuários" ,    ["ti"]),
        ("gmail"            ,"Configurações Gmail" ,          ["ti"]),
        ("backup"           ,"Backup do Sistema" ,            ["ti"]),
        ("log"              ,"Log de Operações" ,             ["ti"]),
    ]

    # MOD-07 — T-25 é aberta a partir de T-23 ("Abrir" na linha do bem, com
    # bem_id) e T-29 a partir de T-25, não por item de menu próprio.
    # Etiquetas/Configurações ficam de fora do menu até terem tela (S10/S11)
    # — mesmo padrão já usado aqui para "Importar NF-e". Localizações (T-28,
    # Sprint 10 Bloco 4) é exclusiva do TI (RF-27).
    MENU_PATRIMONIO = [
        ("__label__"          ,"Bens",              None),
        ("bens_patrimoniais"  ,"Bens patrimoniais", ["tecnico", "admin", "ti"]),
        ("novo_bem"           ,"Cadastrar bem",      ["tecnico", "admin", "ti"]),
        ("inventario"         ,"Inventário",         ["tecnico", "admin", "ti"]),
        ("__label__"          ,"Consulta",           None),
        ("relatorios_patrimonio","Relatórios",       ["admin", "ti"]),  # RF-35
        ("__label__"          ,"Acesso restrito",    None),
        ("localizacoes"       ,"Localizações",       ["ti"]),
        ("log_patrimonio"     ,"Log de Patrimônio",  ["ti"]),  # T-30
    ]

    def __init__(self, master, usuario, on_navigate, on_logout, modo: str = "estoque", on_trocar_modo=None):
        self._modo = modo
        cor_fundo = COR_SIDEBAR_PATRIM if modo == "patrimonio" else COR_SIDEBAR
        super().__init__(master, fg_color=cor_fundo, bg_color=cor_fundo, width=200, corner_radius=0)
        self.pack_propagate(False)
        self._on_navigate = on_navigate
        self._usuario=usuario
        self._perfil = usuario.perfil.value
        self._botoes = {}
        self._ativo= None
        self._on_logout= on_logout
        self._on_trocar_modo = on_trocar_modo
        self._menu = self.MENU_PATRIMONIO if modo == "patrimonio" else self.MENU_ESTOQUE
        self._cor_hover = COR_SIDEBAR_PATRIM_H if modo == "patrimonio" else COR_SIDEBAR_H
        self._cor_ativo = COR_SIDEBAR_PATRIM_A if modo == "patrimonio" else COR_SIDEBAR_A
        self._cor_grupo = COR_SIDEBAR_PATRIM_GRUPO if modo == "patrimonio" else COR_SIDEBAR_GRUPO
        self._construir()

    def _construir(self):
        nome_perfil= f" {self._usuario.nome} "
        usuario_perfil=f"{self._usuario.perfil.value.capitalize()}"
        frame_perfil=ctk.CTkFrame(self, fg_color="transparent")
        frame_perfil.pack(fill="x", padx=14,pady=(10,5), side="top")
        ctk.CTkLabel(                   
            frame_perfil,
            text= f"{nome_perfil}",
            text_color="white", font=fonte(FONTE_SECAO, negrito=True),
            anchor="w"
        ).pack(anchor="w", pady=(0,2))

        badge_perfil=ctk.CTkFrame(frame_perfil, fg_color=self._cor_hover,
                                  corner_radius=10)
        badge_perfil.pack(anchor="w")

        ctk.CTkLabel(badge_perfil, text=usuario_perfil,
                     text_color="white", font=fonte(FONTE_ROTULO, negrito=True),
                     anchor="w").pack(padx=10, pady=2)

        #linha separadora 
        ctk.CTkFrame(self, fg_color="#111111", height=1).pack(fill="x", padx=14, pady=(12, 10), side="top")

        #Menu de navegação
        self._menu_scroll = ctk.CTkScrollableFrame(
        self, 
        fg_color="transparent", 
        corner_radius=0,
        label_text="" 
        )
        self._menu_scroll.pack(fill="both", expand=True, side="top")

        label_pendente= None
        for item in self._menu:
            destino, label, perfis = item

            if destino == "__label__":
                label_pendente=label    
                continue

            permitido= perfis and self._perfil in perfis
            if permitido:
                if label_pendente:
                    ctk.CTkLabel(
                        self._menu_scroll, 
                        text=label_pendente.upper(),
                        text_color=self._cor_grupo,
                        font=fonte(FONTE_ROTULO, negrito=True),
                        anchor="w",
                    ).pack(fill="x", padx=14, pady=(10, 2))

                    label_pendente = None
                btn = ctk.CTkButton(
                    self._menu_scroll,
                    text=f"  {label}",
                    anchor="w",
                    fg_color="transparent",
                    text_color="white",
                    hover_color=self._cor_hover,
                    height=ALTURA_CONTROLE,
                    corner_radius=6,
                    font=fonte(FONTE_CORPO),
                    state="normal",
                    command=lambda d=destino: self._clicar(d)
                )
                btn.pack(fill="x", padx=6, pady=1)
                self._botoes[destino] = btn

        frame_rodape= ctk.CTkFrame(self, fg_color="transparent")
        frame_rodape.pack(fill="x", padx=14, pady=16, side="bottom")
        frame_rodape.grid_columnconfigure((0,1), weight=1)

        #botão troca senha
        btn_senha= ctk.CTkButton(frame_rodape, text="Trocar senha",
                                 fg_color="transparent", text_color=COR_SIDEBAR_TEXTO_SEC, height=30,
                                 hover_color=self._cor_hover, font=fonte(FONTE_ROTULO),
                                 command=lambda:self._on_navigate("troca_senha"))
        btn_senha.grid(row=0,column=0, padx=(0,4), sticky="ew")

        #botão sair
        btn_sair= ctk.CTkButton(
            frame_rodape, text="Sair",width=50, height=30,
            fg_color="transparent",text_color=COR_SIDEBAR_TEXTO_SEC, hover_color=self._cor_hover,
            font=fonte(FONTE_ROTULO, negrito=True),command=self._on_logout
        )
        btn_sair.grid(row=0,column=1,padx=(4,0), sticky="ew")

        # Botão de troca de subsistema — acima de "Trocar senha · Sair",
        # separado por borda superior (packed depois, side="bottom" empilha
        # por cima do que já foi packed no rodapé).
        # RF-39/RN-21 — entrar no Patrimônio exige permissão explícita (TI
        # sempre tem); voltar ao Estoque nunca é bloqueado.
        mostrar_botao_modo = self._modo == "patrimonio" or self._usuario.pode_acessar_patrimonio
        if self._on_trocar_modo and mostrar_botao_modo:
            texto_troca = "‹ Voltar ao Estoque" if self._modo == "patrimonio" else "Ir para Patrimônio  ›"
            btn_modo = ctk.CTkButton(
                self, text=texto_troca, anchor="w",
                fg_color=self._cor_hover, hover_color=self._cor_ativo,
                text_color="white", height=38, corner_radius=0,
                font=fonte(FONTE_CORPO, negrito=True),
                command=self._on_trocar_modo,
            )
            btn_modo.pack(fill="x", side="bottom")

    def _clicar(self, destino: str):
        # Remove destaque anterior
        if self._ativo and self._ativo in self._botoes:
            self._botoes[self._ativo].configure(fg_color="transparent")
        # Destaca ativo
        self._ativo = destino
        self._botoes[destino].configure(fg_color=self._cor_ativo)
        self._on_navigate(destino)


