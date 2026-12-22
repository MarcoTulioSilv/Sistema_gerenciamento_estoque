"""
scripts/auditar_interface.py

Auditoria de usabilidade das telas do SCE — abre cada tela sozinha (como
scripts/preview_tela.py, sem login) numa área de conteúdo do tamanho que ela
teria em cada resolução de monitor, percorre a árvore de widgets e mede:

    C1  Contraste de texto      WCAG 2.2 · 1.4.3 (AA): 4,5:1; texto grande
                                (≥ 24 px, ou ≥ 18,66 px em negrito): 3:1.
    C2  Tamanho de fonte        mínimo 12 px (texto auxiliar), corpo ≥ 13 px.
    C3  Alvo de clique          WCAG 2.2 · 2.5.8 (AA): 24 × 24 px.
    C4  Texto cortado           texto que recebeu menos largura do que pede.
    C5  Fora da área visível    widget que passa da borda da janela sem
                                scroll que o alcance, que o pack/grid deixou
                                de exibir por falta de espaço, ou tabela que
                                exige rolagem lateral (WCAG 1.4.10 · reflow).

Cada resolução é auditada com o mesmo fator de escala automático que o app
aplica (gui.componentes.tema.escala_por_resolucao); tamanhos de fonte são
comparados já multiplicados por ele.

As resoluções são LÓGICAS (já descontado o zoom do Windows): 1920×1080 a 125 %
vira 1536×864, a 150 % vira 1280×720. A área de conteúdo desconta a sidebar
(200 px), a barra de título do SCE (36 px) e a moldura da janela (~40 px).

Uso:
    python scripts/auditar_interface.py                 # todas as telas, todas as resoluções
    python scripts/auditar_interface.py --subsistema estoque
    python scripts/auditar_interface.py bens_patrimoniais --res 1366x768
    python scripts/auditar_interface.py --capturas DIR  # salva PNG de cada tela × resolução
    python scripts/auditar_interface.py --detalhe       # lista cada ocorrência, não só o resumo

Só lê o banco (as telas carregam listas); não grava nada.
"""
import argparse
import importlib
import logging
import sys
import time
import tkinter as tk
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import customtkinter as ctk

from Modulo_06_dados import init_db, PerfilEnum
from Modulo_05_admin import UsuarioService
from gui.componentes.tabela_scroll import TabelaScroll
from gui.componentes.tabela_canvas import TabelaCanvas
from gui.componentes.tema import escala_por_resolucao, aplicar_tema_ctk

# Mesmo contorno de gui/app.py: o CTk mantém registrados no ScalingTracker os
# menus de CTkOptionMenu já destruídos, e mudar a escala explode neles.
from customtkinter.windows.widgets.core_widget_classes.dropdown_menu import DropdownMenu
_set_scaling_original = DropdownMenu._set_scaling


def _set_scaling_seguro(self, *args, **kwargs):
    try:
        _set_scaling_original(self, *args, **kwargs)
    except tk.TclError:
        pass


DropdownMenu._set_scaling = _set_scaling_seguro

logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("auditar_interface")

# destino -> (módulo, classe, kwarg do id, tipo do id: "bem" | "produto" | None)
TELAS_PATRIMONIO = {
    "bens_patrimoniais":     ("gui.telas.t23_bens_patrimoniais",   "TelaBensPatrimoniais",     None, None),
    "novo_bem":              ("gui.telas.t24_cadastro_bem",        "TelaCadastroBem",          "bem_id", "bem"),
    "movimentar_bem":        ("gui.telas.t25_movimentacao_baixa",  "TelaMovimentacaoBaixa",    "bem_id", "bem"),
    "inventario":            ("gui.telas.t26_inventario",          "TelaInventario",           None, None),
    "relatorios_patrimonio": ("gui.telas.t27_relatorios",          "TelaRelatoriosPatrimonio", None, None),
    "localizacoes":          ("gui.telas.t28_localizacoes",        "TelaLocalizacoes",         None, None),
    "log_patrimonio":        ("gui.telas.t30_log_patrimonio",      "TelaLogPatrimonio",        None, None),
}
TELAS_ESTOQUE = {
    "inicio":          ("gui.telas.t02_inicio",            "TelaInicio",            None, None),
    "produtos":        ("gui.telas.t03_produtos",          "TelaProdutos",          None, None),
    "novo_produto":    ("gui.telas.t05_novo_produto",      "TelaNovoProduto",       None, None),
    "editar_produto":  ("gui.telas.t05_novo_produto",      "TelaNovoProduto",       "produto_id", "produto"),
    "entrada_manual":  ("gui.telas.t07_entrada_manual",    "TelaEntradaManual",     None, None),
    "entrada_danfe":   ("gui.telas.t07c_entrada_danfe",    "TelaEntradaDANFE",      None, None),
    "retirada":        ("gui.telas.t09_retirada",          "TelaRetirada",          None, None),
    "transferencia":   ("gui.telas.t09b_transferencia",    "TelaTransferencia",     None, None),
    "posicao":         ("gui.telas.t10_posicao_estoque",   "TelaPosicaoEstoque",    None, None),
    "relatorios":      ("gui.telas.t11_relatorios",        "TelaCentralRelatorios", None, None),
    "agendamento":     ("gui.telas.t12_agendamento",       "TelaAgendamento",       None, None),
    "estoque_minimo":  ("gui.telas.t13_estoque_minimo",    "TelaEstoqueMinimo",     None, None),
    "usuarios":        ("gui.telas.t15_usuarios",          "TelaUsuarios",          None, None),
    "gmail":           ("gui.telas.t17_gmail",             "TelaGmail",             None, None),
    "backup":          ("gui.telas.t18_backup",            "TelaBackup",            None, None),
    "log":             ("gui.telas.t19_log",               "TelaLog",               None, None),
    "troca_senha":     ("gui.telas.t21_troca_senha",       "TelaTrocaSenha",        None, None),
    "dashboard":       ("gui.telas.t22_dashboard",         "TelaDashboard",         None, None),
    "revisao_cadastro":("gui.telas.t31_revisao_cadastro",  "TelaRevisaoCadastro",   None, None),
}
TELAS = {**TELAS_PATRIMONIO, **TELAS_ESTOQUE}

RESOLUCOES = [(1280, 720), (1366, 768), (1536, 864), (1920, 1080)]
SIDEBAR, TITLEBAR, MOLDURA_V, MOLDURA_H = 200, 36, 40, 16

FONTE_MIN = 12
ALVO_MIN = 24

_INTERATIVOS = (ctk.CTkButton, ctk.CTkCheckBox, ctk.CTkEntry, ctk.CTkOptionMenu,
                ctk.CTkComboBox, ctk.CTkRadioButton, ctk.CTkSwitch, ctk.CTkSegmentedButton)
_COM_TEXTO = (ctk.CTkLabel, ctk.CTkButton, ctk.CTkCheckBox, ctk.CTkRadioButton,
              ctk.CTkOptionMenu, ctk.CTkSwitch)


# ── Contraste (WCAG 2.x, luminância relativa) ───────────────────────────────

def _rgb(widget, cor):
    if isinstance(cor, (tuple, list)):
        cor = cor[0]  # modo claro
    r, g, b = widget.winfo_rgb(cor)
    return r / 65535, g / 65535, b / 65535


def _luminancia(rgb):
    def canal(c):
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (canal(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contraste(widget, frente, fundo) -> float:
    l1, l2 = _luminancia(_rgb(widget, frente)), _luminancia(_rgb(widget, fundo))
    claro, escuro = max(l1, l2), min(l1, l2)
    return (claro + 0.05) / (escuro + 0.05)


def _fundo_efetivo(w):
    """Cor que está realmente atrás do texto do widget."""
    fg = getattr(w, "_fg_color", "transparent")
    if isinstance(w, (ctk.CTkButton, ctk.CTkOptionMenu)) and fg != "transparent":
        return fg
    if isinstance(w, ctk.CTkLabel) and fg != "transparent":
        return fg
    bg = getattr(w, "_bg_color", None)
    if bg and bg != "transparent":
        return bg
    m = w.master
    while m is not None:
        cor = getattr(m, "_fg_color", None)
        if cor and cor != "transparent":
            return cor
        m = m.master
    return "#FFFFFF"


def _fonte(w):
    f = getattr(w, "_font", None)
    if isinstance(f, ctk.CTkFont):
        return abs(f.cget("size")), f.cget("weight") == "bold"
    if isinstance(f, tuple) and len(f) >= 2:
        return abs(int(f[1])), "bold" in f[2:]
    return 13, False  # padrão do tema "blue" do CTk


def _texto(w) -> str:
    try:
        return str(w.cget("text"))
    except Exception:
        return ""


def _label_interno(w):
    return getattr(w, "_label", None) or getattr(w, "_text_label", None)


# ── Geometria ────────────────────────────────────────────────────────────────

def _canvas_ancestral(w):
    """(canvas, rola_horizontal) mais próximo, ou (None, False)."""
    m = w.master
    while m is not None:
        if isinstance(m, tk.Canvas) and not isinstance(m, ctk.CTkCanvas):
            return m, bool(m.cget("xscrollcommand"))
        if isinstance(m, ctk.CTkCanvas) and m.cget("yscrollcommand"):
            return m, bool(m.cget("xscrollcommand"))
        m = m.master
    return None, False


def _visivel(w) -> bool:
    try:
        return bool(w.winfo_ismapped()) and w.winfo_viewable()
    except tk.TclError:
        return False


def auditar(raiz, tela, escala: float = 1.0) -> list[dict]:
    achados = []
    jx, jy = tela.winfo_rootx(), tela.winfo_rooty()
    jw, jh = tela.winfo_width(), tela.winfo_height()

    def visitar(w):
        for filho in w.winfo_children():
            visitar(filho)
        if (isinstance(w, ctk.CTkBaseClass) and w.winfo_manager() in ("pack", "grid")
                and not w.winfo_ismapped() and _visivel(w.master)):
            achados.append({"c": "C5", "w": f"{type(w).__name__}('{_texto(w)[:40]}')",
                            "v": "sem espaço — não exibido"})
            return
        if hasattr(w, "itens_auditaveis") and _visivel(w):
            # Itens desenhados no canvas não são widgets: o componente
            # (TabelaCanvas, gráficos) informa o que está visível (texto,
            # fonte em px já escalada, cores, alvo).
            for item in w.itens_auditaveis():
                rotulo = f"{type(w).__name__}('{item['texto'][:40]}')"
                if item["px"] < FONTE_MIN:
                    achados.append({"c": "C2", "w": rotulo, "v": f"{item['px']} px"})
                razao = contraste(w, item["cor"], item["fundo"])
                grande = item["px"] >= 24 or (item["negrito"] and item["px"] >= 19)
                minimo = 3.0 if grande else 4.5
                # controle desabilitado é isento do critério (WCAG 1.4.3)
                if razao < minimo and item["tipo"] != "desabilitado":
                    achados.append({"c": "C1", "w": rotulo, "v": f"{razao:.2f}:1 (mín {minimo}:1)"})
                if "alvo" in item and min(item["alvo"]) < ALVO_MIN:
                    achados.append({"c": "C3", "w": rotulo, "v": "×".join(map(str, item["alvo"])) + " px"})
                if item["fora"]:
                    achados.append({"c": "C5", "w": rotulo, "v": "passa da borda da lista"})
        if isinstance(w, TabelaScroll) and _visivel(w):
            pede, cabe = w.grade.winfo_reqwidth(), w._canvas.winfo_width()
            if pede > cabe + 1:
                achados.append({"c": "C5", "w": "TabelaScroll",
                                "v": f"rolagem lateral: {pede} px numa área de {cabe} px"})
        if not isinstance(w, ctk.CTkBaseClass) or not _visivel(w):
            return
        texto = _texto(w).strip().replace("\n", " ")
        rotulo = f"{type(w).__name__}('{texto[:40]}')" if texto else type(w).__name__
        x, y = w.winfo_rootx() - jx, w.winfo_rooty() - jy
        largura, altura = w.winfo_width(), w.winfo_height()

        if isinstance(w, _COM_TEXTO) and texto:
            px, negrito = _fonte(w)
            px = round(px * escala, 1)
            if px < FONTE_MIN:
                achados.append({"c": "C2", "w": rotulo, "v": f"{px} px"})
            try:
                if str(w.cget("state")) != "disabled":
                    frente = w._text_color
                    razao = contraste(w, frente, _fundo_efetivo(w))
                    grande = px >= 24 or (negrito and px >= 19)
                    minimo = 3.0 if grande else 4.5
                    if razao < minimo:
                        achados.append({"c": "C1", "w": rotulo,
                                        "v": f"{razao:.2f}:1 (mín {minimo}:1)"})
            except (tk.TclError, AttributeError, ValueError):
                pass
            interno = _label_interno(w)
            if interno is not None and _visivel(interno):
                pede, recebe = interno.winfo_reqwidth(), interno.winfo_width()
                if recebe + 2 < pede:
                    achados.append({"c": "C4", "w": rotulo, "v": f"{recebe}/{pede} px"})

        if isinstance(w, _INTERATIVOS):
            menor = min(largura, altura)
            if menor < ALVO_MIN:
                achados.append({"c": "C3", "w": rotulo, "v": f"{largura}×{altura} px"})

        canvas, rola_h = _canvas_ancestral(w)
        if canvas is None:
            if x + largura > jw + 1 or y + altura > jh + 1:
                achados.append({"c": "C5", "w": rotulo,
                                "v": f"termina em ({x + largura},{y + altura}) na área {jw}×{jh}"})
        elif not rola_h:
            cx = canvas.winfo_rootx() - jx
            if x + largura > cx + canvas.winfo_width() + 1:
                achados.append({"c": "C5", "w": rotulo,
                                "v": f"passa {x + largura - cx - canvas.winfo_width()} px da lista"})

    visitar(tela)
    return achados


# ── Execução ────────────────────────────────────────────────────────────────

def _usuario_ti():
    for u in UsuarioService.listar():
        if u.perfil == PerfilEnum.ti and u.ativo:
            return u
    raise SystemExit("Nenhum usuário TI ativo — informe --usuario-id.")


def _ids_exemplo() -> dict:
    """Primeiro bem e primeiro produto do banco, para as telas de detalhe."""
    from Modulo_06_dados import get_read_session, BemPatrimonial, Produto
    with get_read_session() as s:
        bem = s.query(BemPatrimonial.id).order_by(BemPatrimonial.id).first()
        produto = s.query(Produto.id).order_by(Produto.id).first()
    return {"bem": bem[0] if bem else None, "produto": produto[0] if produto else None}


def _esperar(raiz, ms, limite_carga_s: float = 20.0):
    """Roda o laço do Tk por `ms` e, depois, até as cargas em segundo plano
    (gui.componentes.carga_fundo) chegarem — as telas buscam dados fora da
    thread do Tk e só desenham a lista quando a resposta volta."""
    from gui.componentes.carga_fundo import tarefas_pendentes
    fim = {"ok": False}
    raiz.after(ms, lambda: fim.update(ok=True))
    while not fim["ok"]:
        raiz.update()
    prazo = time.monotonic() + limite_carga_s
    while tarefas_pendentes() and time.monotonic() < prazo:
        raiz.update()
        time.sleep(0.01)
    if tarefas_pendentes():
        logger.warning("cargas ainda pendentes após %.0f s — a medição pode ver 'Carregando...'",
                       limite_carga_s)
    for _ in range(5):   # deixa o desenho das linhas (after/idle) terminar
        raiz.update()


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("telas", nargs="*", default=[], help=", ".join(sorted(TELAS)))
    p.add_argument("--res", action="append", help="LxA lógica, ex. 1366x768 (repetível)")
    p.add_argument("--capturas", help="pasta onde salvar PNG de cada tela × resolução")
    p.add_argument("--detalhe", action="store_true")
    p.add_argument("--usuario-id", type=int)
    p.add_argument("--subsistema", choices=["patrimonio", "estoque", "todos"], default="todos")
    p.add_argument("--extra", type=int, default=None,
                   help="bem_id/produto_id para telas de detalhe (padrão: o primeiro do banco)")
    a = p.parse_args()

    ctk.deactivate_automatic_dpi_awareness()   # 1 unidade = 1 px: medidas lógicas
    aplicar_tema_ctk()   # o mesmo tema do app (gui/app.py)
    init_db()
    usuario = UsuarioService.buscar(a.usuario_id) if a.usuario_id else _usuario_ti()

    resolucoes = ([tuple(int(n) for n in r.lower().split("x")) for r in a.res]
                  if a.res else RESOLUCOES)
    grupo = {"patrimonio": TELAS_PATRIMONIO, "estoque": TELAS_ESTOQUE, "todos": TELAS}[a.subsistema]
    telas = a.telas or list(grupo)
    ids = _ids_exemplo()
    pasta = Path(a.capturas) if a.capturas else None
    if pasta:
        pasta.mkdir(parents=True, exist_ok=True)

    raiz = ctk.CTk()
    raiz.overrideredirect(True)
    # Sempre por cima: as capturas copiam a região da tela, e qualquer janela
    # na frente (o próprio SCE, o editor) sairia no PNG no lugar da tela.
    raiz.attributes("-topmost", True)
    raiz.geometry("+0+0")
    raiz.configure(fg_color="#F2F1ED")

    total = {}
    falhas = []
    for nome in telas:
        modulo_nome, classe_nome, kw, tipo_id = TELAS[nome]
        classe = getattr(importlib.import_module(modulo_nome), classe_nome)
        for (lw, lh) in resolucoes:
            aw, ah = lw - SIDEBAR - MOLDURA_H, lh - TITLEBAR - MOLDURA_V
            escala = escala_por_resolucao(lw, lh)
            ctk.set_widget_scaling(escala)
            raiz.geometry(f"{aw}x{ah}+0+0")
            kwargs = {"usuario": usuario, "on_navigate": lambda *x, **y: None}
            if kw:
                kwargs[kw] = a.extra if a.extra is not None else ids.get(tipo_id)
            try:
                tela = classe(raiz, **kwargs)
            except Exception:
                logger.exception("falha ao montar %s", nome)
                falhas.append(f"{nome} {lw}x{lh}")
                print(f"{nome:22} {lw}x{lh:<5} FALHOU AO MONTAR")
                continue
            tela.pack(fill="both", expand=True)
            _esperar(raiz, 1200)
            achados = auditar(raiz, tela, escala)
            contagem = {c: sum(1 for x in achados if x["c"] == c) for c in ("C1", "C2", "C3", "C4", "C5")}
            total[(nome, lw, lh)] = contagem
            print(f"{nome:22} {lw}x{lh:<5} ×{escala:<4} " + "  ".join(f"{c}={n:<3}" for c, n in contagem.items()))
            if a.detalhe:
                vistos = set()
                for x in achados:
                    chave = (x["c"], x["w"], x["v"])
                    if chave not in vistos:
                        vistos.add(chave)
                        print(f"    {x['c']}  {x['w']:50} {x['v']}")
            if pasta:
                from PIL import ImageGrab
                bx, by = tela.winfo_rootx(), tela.winfo_rooty()
                ImageGrab.grab((bx, by, bx + tela.winfo_width(), by + tela.winfo_height())).save(
                    pasta / f"{nome}_{lw}x{lh}.png")
            if hasattr(tela, "limpar_memoria"):
                try:
                    tela.limpar_memoria()
                except Exception:
                    pass
            tela.destroy()

    soma = {c: sum(v[c] for v in total.values()) for c in ("C1", "C2", "C3", "C4", "C5")}
    print("\nTOTAL  " + "  ".join(f"{c}={n}" for c, n in soma.items()))
    print("C1 contraste < AA · C2 fonte < 12 px · C3 alvo < 24 px · C4 texto cortado · C5 fora da área")
    if falhas:
        print()
        print(f"{len(falhas)} montagem(ns) falharam: " + ", ".join(falhas))
    raiz.destroy()
    if falhas or any(soma.values()):
        sys.exit(1)


if __name__ == "__main__":
    main()
