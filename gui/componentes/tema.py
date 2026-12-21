"""
gui · componentes · tema.py
Fonte canônica de aparência do SCE: paleta de cores, escala tipográfica,
alturas de controle e o fator de escala automático por resolução. Nenhuma
tela redefine cor nem tamanho de fonte; qualquer alteração de tema é feita só
aqui.

CRITÉRIOS (medidos por scripts/auditar_interface.py)
    C1  Contraste de texto ≥ 4,5:1 (texto grande ≥ 3:1) — WCAG 2.2 · 1.4.3 AA.
        As cores de texto abaixo foram escolhidas para passar sobre COR_BRANCO,
        COR_CINZA_E e COR_CINZA_B; texto branco só sobre fundos ≥ 4,5:1.
    C2  Nenhum texto abaixo de FONTE_AUX (12 px na escala 1,0).
    C3  Controle clicável com o menor lado ≥ 24 px — WCAG 2.2 · 2.5.8 AA.
    C4/C5  Nada cortado nem fora da área visível a partir de 1280×720 lógicos.
"""
import customtkinter as ctk

# ── Azuis ──────────────────────────────────────────────────────────────────
COR_AZUL     = "#1F4E79"
COR_AZUL_M   = "#2E75B6"
COR_AZUL_L   = "#D6E4F0"
COR_AZUL_H   = "#1a5276"   # hover de botão AZUL_M (8,4:1 com branco)
COR_AZUL_E   = "#163a5c"   # hover de botão AZUL
COR_AZUL_BG  = "#E6F1FB"   # fundo de destaque suave (texto sobre ele: COR_AZUL)

# ── Neutros ────────────────────────────────────────────────────────────────
COR_CINZA_E  = "#F2F1ED"
COR_CINZA_B  = "#E8E6DE"
COR_BRANCO   = "#FFFFFF"
COR_TEXTO    = "#3d3d3a"
COR_FUNDO    = "#D6E4F0"
COR_NEUTRO_BG = "#F1EFE8"   # fundo de selo neutro ("Impressa", "Finalizada"...)
COR_FUNDO_CAB = "#FAFAF8"   # fundo de cabeçalho de tabela
COR_BORDA_CARTAO = "#353535"  # contorno do cartão de login

# ── Texto (contraste sobre branco / CINZA_E / CINZA_B) ────────────────────
COR_TEXTO_FORTE = "#161614"   # 17,9:1 — títulos e valores
COR_TEXTO_SEC   = "#5F5E5A"   # 5,2:1 sobre CINZA_B — rótulos de campo
COR_TEXTO_AUX   = "#5F5E5A"   # ajuda, rodapé, cabeçalho de tabela (era #888780, 3,6:1)
COR_TEXTO_DESAB = "#ABA9A2"   # SÓ para estado desabilitado (isento do critério C1)

# ── Vermelhos (erro/vencido) ─────────────────────────────────────────────
COR_VERM     = "#A32D2D"
COR_VERM_BG  = "#FCEBEB"
COR_VERM_T   = COR_VERM
COR_VERM_H   = "#7E2222"      # hover de botão destrutivo
COR_ERRO     = COR_VERM
COR_VERMELHO = COR_VERM
COR_VERM_BORDA = "#F09595"
COR_VERM_BORDA_SUAVE = "#E9C9C9"   # contorno de cartão/botão de ação destrutiva

# ── Verdes (sucesso/normal) ───────────────────────────────────────────────
# Gráficos (gui/componentes/grafico_canvas.py): linhas finas e discretas
COR_GRAFICO_GRADE = "#E7E6E1"   # grade: um passo fora do branco
COR_GRAFICO_EIXO  = "#C2C1BB"   # linha de base

COR_VERDE    = "#1D9E75"      # só como cor de ícone/borda — branco sobre ele dá 3,4:1
COR_VERDE_BG = "#EAF3DE"
COR_VERDE_T  = "#27500A"
COR_VERDE_E  = "#0F6E56"   # botão verde com texto branco (6,2:1) e texto sobre VERDE_BG
COR_VERDE_EH = "#0B5443"   # hover do botão VERDE_E
COR_VERDE_BORDA = "#97C459"

# ── Âmbar (atenção) ───────────────────────────────────────────────────────
COR_AMBER    = "#BA7517"
COR_AMBER_BG = "#FAEEDA"
COR_AMBER_T  = "#854F0B"   # também botão âmbar com texto branco (6,7:1); AMBER dá 3,7:1
COR_AMBER_BORDA = "#EF9F27"
COR_AMBER_H  = "#6B3F09"   # hover do botão AMBER_T (9,0:1 com branco)

# ── Sidebar (gui/app.py) ──────────────────────────────────────────────────
COR_SIDEBAR   = COR_AZUL
COR_SIDEBAR_H = COR_AZUL_M
COR_SIDEBAR_A = COR_AZUL_M
COR_SIDEBAR_GRUPO = "#B3D4F0"      # título de grupo do menu (5,6:1 sobre COR_AZUL)
COR_SIDEBAR_TEXTO_SEC = "#D9D7CF"  # "Trocar senha" / "Sair" (≥ 5,1:1 nas duas sidebars)

# ── Petróleo (MOD-07 · Patrimônio) ─────────────────────────────────────────
COR_PETROLEO    = "#1F5F5B"   # 7,4:1 com branco
COR_PETROLEO_M  = "#247A74"   # 5,1:1 com branco (era #2E8A83, 4,1:1)
COR_PETROLEO_L  = "#D7ECEA"
COR_PETROLEO_E  = "#173F3C"   # petróleo escuro (hover sobre PETROLEO)
COR_PETROLEO_T  = "#14504C"   # texto sobre PETROLEO_L
COR_PETROLEO_BG = "#EAF4F3"   # fundo de destaque suave
COR_PETROLEO_BORDA = "#B9DCD8"
COR_PETROLEO_CLARO = "#CFE6E4"   # texto secundário sobre PETROLEO (5,7:1)
COR_PETROLEO_TOMBO = "#0B6D65"   # tombo em lista (6,0:1 sobre branco)

COR_SIDEBAR_PATRIM   = COR_PETROLEO
COR_SIDEBAR_PATRIM_H = COR_PETROLEO_M
COR_SIDEBAR_PATRIM_A = COR_PETROLEO_M
COR_SIDEBAR_PATRIM_GRUPO = "#CFE6E4"   # 5,7:1 sobre COR_PETROLEO

# ── Escala tipográfica (px na escala 1,0) ─────────────────────────────────
# Cinco níveis e nada fora deles. O fator automático por resolução e o zoom
# A+/A- multiplicam tudo junto, então a proporção entre níveis se mantém.
FONTE_TITULO   = 18   # título da tela (topbar)
FONTE_SECAO    = 15   # título de cartão/seção, valor em destaque
FONTE_CORPO    = 13   # texto de lista, campo, botão
FONTE_ROTULO   = 12   # rótulo de campo, cabeçalho de tabela, selo (negrito)
FONTE_AUX      = 12   # ajuda, rodapé, metadado
FONTE_DESTAQUE = 24   # número grande de contador / estado vazio
FONTE_MONO     = "Consolas"

# ── Alturas de controle (px na escala 1,0) ────────────────────────────────
ALTURA_TOPBAR      = 52
ALTURA_CONTROLE    = 34   # campo, combo, botão de ação
ALTURA_BOTAO_LINHA = 28   # botão dentro de linha de tabela
ALTURA_OPCAO       = 28   # radio/checkbox com texto


def aplicar_tema_ctk():
    """
    Tema base do CustomTkinter (modo claro, "blue") com o botão padrão
    ajustado: o "blue" usa texto #DCE4EE sobre #3B8ED0 (3,5:1) — todo
    CTkButton sem cor própria reprovava no contraste AA. Chamar antes de
    criar qualquer janela (gui/app.py, scripts de preview/auditoria).
    """
    from customtkinter import ThemeManager
    ctk.set_appearance_mode("light")
    ctk.set_default_color_theme("blue")
    botao = ThemeManager.theme["CTkButton"]
    botao["fg_color"] = [COR_AZUL_M, COR_AZUL_M]
    botao["hover_color"] = [COR_AZUL_H, COR_AZUL_H]
    botao["text_color"] = [COR_BRANCO, COR_BRANCO]


def fonte(tamanho: int = FONTE_CORPO, negrito: bool = False, mono: bool = False) -> ctk.CTkFont:
    """CTkFont da escala do projeto. Use só com as constantes FONTE_*."""
    return ctk.CTkFont(size=tamanho, weight="bold" if negrito else "normal",
                       family=FONTE_MONO if mono else None)


# ── Escala automática por resolução ───────────────────────────────────────
# As telas são desenhadas para RESOLUCAO_BASE lógica (já descontado o zoom do
# Windows). Monitores maiores ampliam tudo proporcionalmente até ESCALA_MAX:
#   1280×720 → 1,00 · 1366×768 → 1,05 · 1536×864 → 1,20 · 1920×1080 → 1,25
RESOLUCAO_BASE = (1280, 720)
ESCALA_MAX = 1.25


def escala_por_resolucao(largura_logica: int, altura_logica: int) -> float:
    """Fator de widget scaling para a tela, em passos de 0,05, entre 1,0 e ESCALA_MAX."""
    fator = min(largura_logica / RESOLUCAO_BASE[0], altura_logica / RESOLUCAO_BASE[1])
    fator = max(1.0, min(fator, ESCALA_MAX))
    return int(fator * 20) / 20
