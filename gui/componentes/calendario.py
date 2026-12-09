"""
gui.componentes.calendario.py

Calendário para os campos de data — painel flutuante desenhado num único
tk.Canvas (42 botões CTk por mês custariam ~0,3 s para abrir; ver
tabela_canvas.py para o mesmo motivo).

USO (campos de período "De"/"Até" já empacotados com pack(side="left")):

    from gui.componentes.calendario import adicionar_calendario_periodo
    adicionar_calendario_periodo(self._entry_ini, self._entry_fim, cor=COR_AZUL_M)

    Põe um botão de calendário logo depois de cada campo. Em período, o
    painel escolhe as DUAS datas: o 1º clique define a inicial, o 2º a final
    (enquanto isso o intervalo acompanha o mouse) e só então fecha; se a 2ª
    vier antes da 1ª, elas são trocadas. Com um campo só (sem par), fecha no
    1º clique. Teclado: setas mudam o dia, PageUp/PageDown o mês, Enter
    escolhe, Esc fecha. Clique fora fecha. O texto continua editável.

Círculos (data escolhida, foco, hoje, hover, setas) são imagens com alfa
desenhadas em 4× e reduzidas: o Canvas do Tk não suaviza bordas de ovais
(ficavam serrilhadas).
"""
from __future__ import annotations

import calendar
import tkinter as tk
import tkinter.font as tkfont
from datetime import date, datetime, timedelta

import customtkinter as ctk
from customtkinter import ThemeManager
from PIL import Image, ImageDraw, ImageTk

from gui.componentes.tema import (
    COR_AZUL_L, COR_AZUL_M, COR_BRANCO, COR_CINZA_B, COR_CINZA_E, COR_PETROLEO_L, COR_PETROLEO_M,
    COR_TEXTO, COR_TEXTO_AUX, COR_TEXTO_FORTE, FONTE_CORPO, FONTE_ROTULO, FONTE_SECAO,
)

_MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto",
          "setembro", "outubro", "novembro", "dezembro"]
_DIAS = ["D", "S", "T", "Q", "Q", "S", "S"]   # semana começando no domingo
_CELULA = 34          # lado da célula do dia (escala 1,0) — alvo ≥ 24 px (WCAG 2.5.8)
_MARGEM = 10
_FORMATO = "%d/%m/%Y"
_SUPER = 4            # fator de superamostragem das imagens suavizadas

# Fundo claro do intervalo por cor de destaque (azul do estoque / petróleo do patrimônio)
_FUNDO_INTERVALO = {COR_AZUL_M: COR_AZUL_L, COR_PETROLEO_M: COR_PETROLEO_L}


def _ler(entry) -> date | None:
    try:
        return datetime.strptime(entry.get().strip(), _FORMATO).date()
    except (ValueError, tk.TclError, AttributeError):
        return None


def _icone(cor: str, lado: int = 32) -> Image.Image:
    """Ícone de calendário desenhado (a fonte do tema não tem glifo de calendário)."""
    img = Image.new("RGBA", (lado, lado), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    m, traco = lado * 0.12, max(2, lado // 14)
    d.rounded_rectangle((m, m * 1.6, lado - m, lado - m), radius=lado * 0.1, outline=cor, width=traco)
    d.rectangle((m, m * 1.6, lado - m, m * 1.6 + lado * 0.18), fill=cor)
    for x in (lado * 0.33, lado * 0.67):
        d.line((x, m * 0.6, x, m * 2.4), fill=cor, width=traco)
    passo = (lado - 2 * m) / 4
    for i in range(3):
        for j in range(2):
            cx, cy = m + passo * (i + 0.9), lado * 0.55 + j * passo * 0.95
            d.rectangle((cx, cy, cx + passo * 0.45, cy + passo * 0.45), fill=cor)
    return img


def _circulo(diametro: int, cor: str, cheio: bool = True, traco: float = 2,
             tracejado: bool = False) -> Image.Image:
    """
    Círculo suavizado com fundo transparente: a forma é desenhada em _SUPER×
    só no canal alfa e reduzida com LANCZOS; a cor é uniforme na imagem
    inteira, então a borda suavizada não ganha franja escura. O Canvas do Tk
    8.6 combina o alfa com o que estiver embaixo (faixa do intervalo, fundo).
    """
    lado = diametro * _SUPER
    mascara = Image.new("L", (lado, lado), 0)
    d = ImageDraw.Draw(mascara)
    t = max(1, round(traco * _SUPER))
    caixa = (t / 2, t / 2, lado - 1 - t / 2, lado - 1 - t / 2)
    if cheio:
        d.ellipse(caixa, fill=255)
    elif tracejado:
        for inicio in range(0, 360, 30):          # 12 traços de 18°
            d.arc(caixa, inicio, inicio + 18, fill=255, width=t)
    else:
        d.ellipse(caixa, outline=255, width=t)
    img = Image.new("RGBA", (lado, lado), cor)
    img.putalpha(mascara)
    return img.resize((diametro, diametro), Image.LANCZOS)


class CalendarioPopup(tk.Toplevel):
    """
    Painel flutuante de um mês. `par`/`papel` ligam os dois campos de um
    período (o painel escolhe as duas datas). Chame `abrir()`.
    """

    def __init__(self, entry, cor: str = COR_AZUL_M, par=None, papel: str = "ini"):
        janela = entry.winfo_toplevel()
        super().__init__(janela)
        self.withdraw()
        self.overrideredirect(True)
        # Janela dependente da principal: nunca fica atrás dela (nem se a
        # principal estiver "sempre por cima").
        self.transient(janela)
        if janela.attributes("-topmost"):
            self.attributes("-topmost", True)
        self.configure(bg=COR_CINZA_B)
        self._entry, self._cor = entry, cor
        # Período: os dois campos, na ordem (inicial, final).
        self._campos = None
        if par is not None:
            self._campos = (entry, par) if papel == "ini" else (par, entry)
        self._escala = entry._get_widget_scaling()
        self._fundo_intervalo = _FUNDO_INTERVALO.get(cor, COR_CINZA_E)
        familia = ThemeManager.theme["CTkFont"]["family"]
        px = lambda t: -round(t * self._escala)
        self._f_titulo = tkfont.Font(root=self, family=familia, size=px(FONTE_SECAO), weight="bold")
        self._f_dia = tkfont.Font(root=self, family=familia, size=px(FONTE_CORPO))
        self._f_dia_b = tkfont.Font(root=self, family=familia, size=px(FONTE_CORPO), weight="bold")
        self._f_rotulo = tkfont.Font(root=self, family=familia, size=px(FONTE_ROTULO), weight="bold")
        self._imagens: dict[tuple, ImageTk.PhotoImage] = {}   # cache (o Tk precisa da referência viva)

        if self._campos:
            self._ini, self._fim = _ler(self._campos[0]), _ler(self._campos[1])
            self._escolhendo_fim = False        # 1º clique: inicial; 2º: final
            self._foco = (self._ini if papel == "ini" else self._fim) or date.today()
        else:
            self._valor = _ler(entry)
            self._foco = self._valor or date.today()
        self._hover: date | None = None
        self._mes = self._foco.replace(day=1)
        self._areas: list[tuple[tuple[float, float, float, float], object, date | None]] = []

        cel, marg = self._e(_CELULA), self._e(_MARGEM)
        self._larg = 7 * cel + 2 * marg
        self._alt = marg + self._e(40) + self._e(24) + 6 * cel + self._e(44) + marg
        self._cv = tk.Canvas(self, width=self._larg, height=self._alt, bg=COR_BRANCO,
                             highlightthickness=0, bd=0, takefocus=1)
        self._cv.pack(padx=1, pady=1)
        self._cv.bind("<Button-1>", self._clique)
        self._cv.bind("<Motion>", self._mover)
        self._cv.bind("<Leave>", lambda e: self._definir_hover(None))
        for tecla, fn in (("<Escape>", lambda e: self.fechar()),
                          ("<Return>", lambda e: self._escolher(self._foco)),
                          ("<Left>", lambda e: self._andar(-1)), ("<Right>", lambda e: self._andar(1)),
                          ("<Up>", lambda e: self._andar(-7)), ("<Down>", lambda e: self._andar(7)),
                          ("<Prior>", lambda e: self._trocar_mes(-1, manter_dia=True)),
                          ("<Next>", lambda e: self._trocar_mes(1, manter_dia=True))):
            self._cv.bind(tecla, fn)

    def _e(self, v: float) -> int:
        return round(v * self._escala)

    def _img(self, diametro: int, cor: str, cheio: bool = True, traco: float = 2,
             tracejado: bool = False) -> ImageTk.PhotoImage:
        chave = (diametro, cor, cheio, traco, tracejado)
        if chave not in self._imagens:
            self._imagens[chave] = ImageTk.PhotoImage(
                _circulo(diametro, cor, cheio, traco, tracejado), master=self)
        return self._imagens[chave]

    # ── ciclo de vida ──────────────────────────────────────────────────────

    def abrir(self):
        self._desenhar()
        self.update_idletasks()
        x = self._entry.winfo_rootx()
        y = self._entry.winfo_rooty() + self._entry.winfo_height() + 4
        largura, altura = self.winfo_reqwidth(), self.winfo_reqheight()
        tela_l, tela_a = self.winfo_screenwidth(), self.winfo_screenheight()
        if x + largura > tela_l:
            x = tela_l - largura - 4
        if y + altura > tela_a:          # sem espaço embaixo: abre acima do campo
            y = self._entry.winfo_rooty() - altura - 4
        self.geometry(f"+{x}+{y}")
        self.deiconify()
        self.lift()
        self._cv.focus_force()
        # Clique fora do painel fecha: o grab manda todos os cliques para cá.
        self.grab_set()
        self.bind("<Button-1>", self._clique_fora, add="+")

    def fechar(self):
        try:
            self.grab_release()
        except tk.TclError:
            pass
        self.destroy()
        try:
            self._entry.focus_set()
        except tk.TclError:
            pass

    def _clique_fora(self, e):
        x, y = e.x_root - self.winfo_rootx(), e.y_root - self.winfo_rooty()
        if not (0 <= x < self.winfo_width() and 0 <= y < self.winfo_height()):
            self.fechar()

    # ── desenho ────────────────────────────────────────────────────────────

    def _intervalo(self) -> tuple[date, date] | None:
        """Intervalo a sombrear: o escolhido, ou — esperando a final — até o dia sob o mouse."""
        if not self._campos:
            return None
        ini = self._ini
        fim = (self._hover or self._foco) if self._escolhendo_fim else self._fim
        if not (ini and fim):
            return None
        return (ini, fim) if ini <= fim else (fim, ini)

    def _escolhidos(self) -> set[date]:
        if not self._campos:
            return {self._valor} if self._valor else set()
        if self._escolhendo_fim:
            return {self._ini}
        return {d for d in (self._ini, self._fim) if d}

    def _desenhar(self):
        cv = self._cv
        cv.delete("all")
        self._areas.clear()
        cel, marg = self._e(_CELULA), self._e(_MARGEM)
        diam = cel - self._e(4)

        # cabeçalho: ‹  mês de ano  ›
        y_cab = marg + self._e(20)
        cv.create_text(self._larg / 2, y_cab, text=f"{_MESES[self._mes.month - 1].capitalize()} de "
                       f"{self._mes.year}", font=self._f_titulo, fill=COR_TEXTO_FORTE)
        for lado, txt, delta in ((marg, "‹", -1), (self._larg - marg - cel, "›", 1)):
            cx = lado + cel / 2
            cv.create_image(cx, y_cab, image=self._img(diam, COR_CINZA_B, cheio=False, traco=1.2))
            cv.create_text(cx, y_cab - 1, text=txt, font=self._f_titulo, fill=COR_TEXTO)
            self._areas.append(((lado, y_cab - cel / 2, lado + cel, y_cab + cel / 2),
                                lambda d=delta: self._trocar_mes(d), None))

        # dias da semana
        y_sem = marg + self._e(40) + self._e(12)
        for i, d in enumerate(_DIAS):
            cv.create_text(marg + cel * (i + 0.5), y_sem, text=d, font=self._f_rotulo, fill=COR_TEXTO_AUX)

        # grade do mês (6 semanas, domingo primeiro)
        topo = marg + self._e(40) + self._e(24)
        primeiro = self._mes - timedelta(days=(self._mes.weekday() + 1) % 7)
        intervalo = self._intervalo()
        escolhidos = self._escolhidos()
        hoje = date.today()
        faixa = self._e(4)              # recuo vertical da faixa do intervalo
        for k in range(42):
            dia = primeiro + timedelta(days=k)
            lin, col = divmod(k, 7)
            x0, y0 = marg + col * cel, topo + lin * cel
            cx, cy = x0 + cel / 2, y0 + cel / 2
            do_mes = dia.month == self._mes.month
            escolhido = dia in escolhidos

            # Faixa do intervalo: nas pontas vai só até o centro; o círculo fecha.
            if intervalo and intervalo[0] <= dia <= intervalo[1] and intervalo[0] != intervalo[1]:
                esq = cx if dia == intervalo[0] else x0
                dir_ = cx if dia == intervalo[1] else x0 + cel
                cv.create_rectangle(esq, y0 + faixa, dir_, y0 + cel - faixa,
                                    fill=self._fundo_intervalo, width=0)

            destacado = escolhido or (self._campos and self._escolhendo_fim and dia == self._hover)
            if destacado:
                cv.create_image(cx, cy, image=self._img(diam, self._cor))
            elif dia == self._foco:
                cv.create_image(cx, cy, image=self._img(diam, self._cor, cheio=False, traco=2))
            elif dia == self._hover:
                cv.create_image(cx, cy, image=self._img(diam, COR_CINZA_B))
            if dia == hoje and not destacado:
                cv.create_image(cx, cy, image=self._img(diam - self._e(6), COR_TEXTO_AUX, cheio=False,
                                                        traco=1.2, tracejado=True))
            cor_txt = COR_BRANCO if destacado else (COR_TEXTO if do_mes else COR_TEXTO_AUX)
            cv.create_text(cx, cy, text=str(dia.day), fill=cor_txt,
                           font=self._f_dia_b if (escolhido or dia == hoje) else self._f_dia)
            self._areas.append(((x0, y0, x0 + cel, y0 + cel), lambda d=dia: self._escolher(d), dia))

        # rodapé: orientação + Hoje
        y_rod = topo + 6 * cel + self._e(8)
        larg_b = self._f_dia.measure("Hoje") + self._e(28)
        caixa = (self._larg - marg - larg_b, y_rod, self._larg - marg, y_rod + self._e(28))
        cv.create_rectangle(*caixa, fill=COR_BRANCO, outline=COR_CINZA_B)
        cv.create_text((caixa[0] + caixa[2]) / 2, (caixa[1] + caixa[3]) / 2, text="Hoje",
                       font=self._f_dia, fill=COR_TEXTO)
        self._areas.append((caixa, lambda: self._escolher(date.today()), None))
        if self._campos:
            dica = "Agora a data final" if self._escolhendo_fim else "Escolha a data inicial"
        else:
            dica = "Esc fecha"
        cv.create_text(marg, (caixa[1] + caixa[3]) / 2, anchor="w", text=dica,
                       font=self._f_rotulo, fill=self._cor if self._campos else COR_TEXTO_AUX)

    # ── interação ──────────────────────────────────────────────────────────

    def _area_em(self, x, y):
        for (x1, y1, x2, y2), acao, dia in self._areas:
            if x1 <= x <= x2 and y1 <= y <= y2:
                return acao, dia
        return None, None

    def _clique(self, e):
        acao, _ = self._area_em(e.x, e.y)
        if acao:
            acao()
        return "break"

    def _mover(self, e):
        acao, dia = self._area_em(e.x, e.y)
        self._cv.configure(cursor="hand2" if acao else "")
        self._definir_hover(dia)

    def _definir_hover(self, dia: date | None):
        if dia != self._hover:
            self._hover = dia
            self._desenhar()

    def _trocar_mes(self, delta: int, manter_dia: bool = False):
        ano, mes = divmod(self._mes.month - 1 + delta, 12)
        self._mes = date(self._mes.year + ano, mes + 1, 1)
        if manter_dia:
            ultimo = calendar.monthrange(self._mes.year, self._mes.month)[1]
            self._foco = self._mes.replace(day=min(self._foco.day, ultimo))
        self._desenhar()

    def _andar(self, dias: int):
        self._foco += timedelta(days=dias)
        if (self._foco.year, self._foco.month) != (self._mes.year, self._mes.month):
            self._mes = self._foco.replace(day=1)
        self._desenhar()
        return "break"

    @staticmethod
    def _gravar(entry, dia: date):
        entry.delete(0, "end")
        entry.insert(0, dia.strftime(_FORMATO))
        entry.event_generate("<<DataEscolhida>>")

    def _escolher(self, dia: date):
        self._foco = dia
        if not self._campos:
            self._gravar(self._entry, dia)
            self.fechar()
            return
        if not self._escolhendo_fim:                 # 1º clique: data inicial
            self._ini, self._fim = dia, None
            self._escolhendo_fim = True
            self._desenhar()
            return
        ini, fim = sorted((self._ini, dia))         # 2º clique: data final (ordena)
        self._gravar(self._campos[0], ini)
        self._gravar(self._campos[1], fim)
        self.fechar()


def botao_calendario(master, entry, cor: str = COR_AZUL_M, par=None, papel: str = "ini") -> ctk.CTkButton:
    """Botão que abre o calendário para `entry` (não empacota)."""
    img = _icone(COR_TEXTO)
    altura = max(28, int(entry.cget("height")))
    return ctk.CTkButton(
        master, text="", width=altura, height=altura, corner_radius=6,
        image=ctk.CTkImage(light_image=img, dark_image=img, size=(18, 18)),
        fg_color=COR_BRANCO, hover_color=COR_CINZA_E, border_width=1, border_color=COR_CINZA_B,
        command=lambda: CalendarioPopup(entry, cor=cor, par=par, papel=papel).abrir())


def _encaixar_depois(entry, botao):
    """Empacota `botao` logo depois de `entry`, herdando o espaço que vinha depois dele."""
    info = entry.pack_info()
    padx = info.get("padx", 0)
    esquerda, direita = (padx if isinstance(padx, tuple) else (padx, padx))
    esquerda, direita = int(esquerda), int(direita)
    entry.pack_configure(padx=(esquerda, 2))
    botao.pack(side=info.get("side", "left"), after=entry, padx=(0, direita))


def adicionar_calendario_periodo(entry_ini, entry_fim, cor: str = COR_AZUL_M):
    """Calendário nos dois campos de um período (pack side=left); escolhe as duas datas."""
    for entry, par, papel in ((entry_ini, entry_fim, "ini"), (entry_fim, entry_ini, "fim")):
        _encaixar_depois(entry, botao_calendario(entry.master, entry, cor=cor, par=par, papel=papel))
