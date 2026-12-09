"""
gui.componentes.tabela_scroll.py

TabelaScroll — área de tabela com scroll vertical E horizontal reais,
usando UMA ÚNICA grade (`self.grade`) compartilhada entre cabeçalho e
linhas de dados.

POR QUE ISSO EXISTE
    CTkScrollableFrame só rola num eixo por vez (não dá pra ter vertical e
    horizontal juntos). E o padrão anterior — cabeçalho num CTkFrame, cada
    linha de dados em OUTRO CTkFrame independente, cada um com seu próprio
    grid_columnconfigure — nunca garante alinhamento: o Tkinter calcula
    largura de coluna por container, então nada força a coluna 5 do
    cabeçalho a ter a mesma largura da coluna 5 da linha 3. Basta um texto
    um pouco mais longo numa linha pra desalinhar só aquela linha.

    Aqui, cabeçalho (row=0) e cada linha de dados (row=1, 2, 3...) são
    filhos do MESMO frame (`self.grade`), com uma ÚNICA
    grid_columnconfigure — o Tkinter resolve a largura de cada coluna
    considerando a tabela inteira de uma vez, então alinhamento é garantido
    por construção, não por coincidência de larguras declaradas batendo.

USO
    tabela = TabelaScroll(self)
    tabela.pack(fill="both", expand=True)
    tabela.grade.grid_columnconfigure(...)   # uma vez, cobre cabeçalho e linhas
    ctk.CTkLabel(tabela.grade, ...).grid(row=0, column=0, ...)   # cabeçalho
    ctk.CTkLabel(tabela.grade, ...).grid(row=1, column=0, ...)   # linha 1
    ...
    tabela.limpar_linhas(a_partir_da_row=1)   # remove só as linhas, mantém cabeçalho

COLUNAS PROPORCIONAIS (opcional)
    tabela.definir_colunas([(36, 0), (90, 0), (160, 3), (120, 2)], padx=6)

    Cada coluna é (largura mínima, peso), em unidades da escala 1,0. Peso 0 =
    largura fixa; as demais repartem a sobra da área visível pelo peso. O
    texto dos CTkLabel das colunas com peso quebra linha na largura da
    coluna (`largura_texto(col)` dá o wraplength para linhas novas), então a
    tabela cabe na tela em vez de exigir rolagem lateral. A rolagem lateral
    só aparece se nem as larguras mínimas couberem (zoom alto do usuário).
"""
import tkinter as tk

import customtkinter as ctk

_ESPACO_SCROLLBAR = 4   # folga para não encostar na barra vertical


class TabelaScroll(ctk.CTkFrame):
    """Scroll vertical + horizontal sobre uma grade única (cabeçalho + linhas)."""

    def __init__(self, master, fg_color_grade: str = "#FFFFFF", **kwargs):
        super().__init__(master, fg_color="transparent", **kwargs)

        # Canvas puro (não CTk): precisa de xview/yview programável para
        # as duas scrollbars, que CTkScrollableFrame não expõe.
        self._canvas = tk.Canvas(self, highlightthickness=0, bd=0, bg=fg_color_grade)
        self._vsb = ctk.CTkScrollbar(self, orientation="vertical", command=self._canvas.yview)
        self._hsb = ctk.CTkScrollbar(self, orientation="horizontal", command=self._canvas.xview)
        self._canvas.configure(yscrollcommand=self._vsb.set, xscrollcommand=self._hsb.set)

        self._canvas.grid(row=0, column=0, sticky="nsew")
        self._vsb.grid(row=0, column=1, sticky="ns")
        self._hsb.grid(row=1, column=0, sticky="ew")
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

        # cabeçalho E linhas de dados são filhos deste ÚNICO frame.
        self.grade = ctk.CTkFrame(self._canvas, fg_color=fg_color_grade, corner_radius=0)
        self._janela_id = self._canvas.create_window((0, 0), window=self.grade, anchor="nw")

        self.grade.bind("<Configure>", self._sincronizar_scrollregion)
        self._canvas.bind("<Configure>", self._ajustar_largura_minima)

        self._colunas: list[tuple[int, int]] = []
        self._padx = 0
        self._larguras_px: dict[int, int] = {}
        self._timer_colunas = None
        self._ultimo_calculo = None   # (largura disponível, escala) já aplicados

        self._canvas.bind("<Enter>", self._ativar_scroll_mouse)
        self._canvas.bind("<Leave>", self._desativar_scroll_mouse)

    # ── Geometria ────────────────────────────────────────────────────────────

    def _sincronizar_scrollregion(self, event=None):
        self._canvas.configure(scrollregion=self._canvas.bbox("all"))
        self._mostrar_barra_horizontal_se_preciso()
        self._agendar_redistribuicao()

    def _mostrar_barra_horizontal_se_preciso(self):
        # A barra lateral só ocupa espaço quando há o que rolar.
        largura = self._canvas.winfo_width()
        if largura <= 1:
            return
        precisa = self.grade.winfo_reqwidth() > largura + 1
        if precisa and not self._hsb.winfo_ismapped():
            self._hsb.grid()
        elif not precisa and self._hsb.winfo_ismapped():
            self._hsb.grid_remove()
            self._canvas.xview_moveto(0)

    def _agendar_redistribuicao(self):
        if self._colunas:
            if self._timer_colunas is not None:
                self.after_cancel(self._timer_colunas)
            self._timer_colunas = self.after(60, self._redistribuir_colunas)

    def _ajustar_largura_minima(self, event):
        # Se a grade for mais estreita que a área visível, estica pra
        # preencher — evita uma faixa vazia à direita quando a tabela cabe
        # sem precisar de scroll horizontal.
        self._agendar_redistribuicao()
        largura_grade = self.grade.winfo_reqwidth()
        largura_alvo = max(event.width, largura_grade)
        self._canvas.itemconfigure(self._janela_id, width=largura_alvo)
        self._mostrar_barra_horizontal_se_preciso()

    # ── Colunas proporcionais ────────────────────────────────────────────────

    def definir_colunas(self, colunas: list[tuple[int, int]], padx: int = 6):
        """(largura mínima, peso) por coluna, em unidades da escala 1,0 — ver docstring do módulo."""
        self._colunas = list(colunas)
        self._padx = padx
        self._ultimo_calculo = None
        escala = self._get_widget_scaling()
        for col, (minimo, _) in enumerate(self._colunas):
            self._larguras_px[col] = int(minimo * escala)
            self.grade.grid_columnconfigure(col, minsize=self._larguras_px[col], weight=0)
        self._redistribuir_colunas()

    def largura_texto(self, coluna: int) -> int:
        """wraplength (unidades CTk) para um CTkLabel novo na coluna; 0 = sem quebra."""
        if not self._colunas or coluna >= len(self._colunas) or self._colunas[coluna][1] == 0:
            return 0
        escala = self._get_widget_scaling()
        # desconta o padx interno do rótulo (até 8 de cada lado)
        return max(40, int(self._larguras_px.get(coluna, 0) / escala) - 16)

    def _redistribuir_colunas(self):
        self._timer_colunas = None
        if not self._colunas:
            return
        escala = self._get_widget_scaling()
        disponivel = self._canvas.winfo_width() - _ESPACO_SCROLLBAR
        # A grade muda de tamanho a cada página do scroll infinito e o zoom
        # (A+/A-) muda a escala sem mudar o canvas — por isso o gatilho é a
        # grade, e o cálculo só roda de novo quando largura ou escala mudam.
        if disponivel <= 1 or self._ultimo_calculo == (disponivel, escala):
            return
        self._ultimo_calculo = (disponivel, escala)
        pad_total = 2 * self._padx * escala * len(self._colunas)
        minimos = [m * escala for m, _ in self._colunas]
        pesos = [p for _, p in self._colunas]
        sobra = max(0.0, disponivel - pad_total - sum(minimos))
        soma_pesos = sum(pesos) or 1
        for col, (minimo, peso) in enumerate(zip(minimos, pesos)):
            largura = int(minimo + (sobra * peso / soma_pesos if peso else 0))
            self._larguras_px[col] = largura
            self.grade.grid_columnconfigure(col, minsize=largura, weight=0)
        for w in self.grade.winfo_children():
            if not isinstance(w, ctk.CTkLabel):
                continue
            info = w.grid_info()
            if not info:
                continue
            quebra = self.largura_texto(int(info.get("column", 0)))
            if quebra:
                w.configure(wraplength=quebra)

    # ── Scroll por mouse (ativo só com o cursor sobre a tabela) ─────────────

    def _ativar_scroll_mouse(self, event=None):
        self._canvas.bind_all("<MouseWheel>", self._on_mousewheel_vertical)
        self._canvas.bind_all("<Shift-MouseWheel>", self._on_mousewheel_horizontal)

    def _desativar_scroll_mouse(self, event=None):
        self._canvas.unbind_all("<MouseWheel>")
        self._canvas.unbind_all("<Shift-MouseWheel>")

    def _on_mousewheel_vertical(self, event):
        self._canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    def _on_mousewheel_horizontal(self, event):
        self._canvas.xview_scroll(int(-1 * (event.delta / 120)), "units")

    # ── Utilidade ────────────────────────────────────────────────────────────

    def limpar_linhas(self, a_partir_da_row: int = 1):
        """Remove só as linhas de dados (grid row >= a_partir_da_row), mantém o cabeçalho."""
        for w in self.grade.winfo_children():
            info = w.grid_info()
            if info and int(info.get("row", 0)) >= a_partir_da_row:
                w.destroy()

    def voltar_ao_topo(self):
        self._canvas.yview_moveto(0)
        self._canvas.xview_moveto(0)

    def destroy(self):
        if self._timer_colunas is not None:
            self.after_cancel(self._timer_colunas)
            self._timer_colunas = None
        self._desativar_scroll_mouse()
        super().destroy()
