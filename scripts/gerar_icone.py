"""
scripts/gerar_icone.py

Gera assets/Logo_Uro_sem_Nome.ico — o ícone do executável, do instalador,
dos atalhos e das janelas do SCE — a partir do símbolo da clínica
(assets/etiqueta_logo_icone.png).

POR QUE ISSO EXISTE
    O .ico anterior tinha dois defeitos que faziam o ícone "não aparecer" na
    barra de tarefas, na área de trabalho e no Gerenciador de Tarefas:
      - os tamanhos 16/32/48 px (os que esses lugares usam) guardavam outra
        imagem: um quadrado branco com moldura vermelha, não o logotipo;
      - os tamanhos grandes eram traço preto sobre fundo transparente, que
        some em barra de tarefas escura ou papel de parede escuro.
    Aqui todos os tamanhos saem do mesmo desenho: símbolo branco num quadrado
    azul do sistema (COR_AZUL) de cantos arredondados — visível em fundo
    claro e escuro.

Uso (depois de trocar o símbolo ou a cor):
    python scripts/gerar_icone.py
    python scripts/gerar_icone.py --previa C:/caminho/previa.png
"""
import argparse
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from gui.componentes.tema import COR_AZUL, COR_BRANCO   # noqa: E402

SIMBOLO = RAIZ / "assets" / "etiqueta_logo_icone.png"
DESTINO = RAIZ / "assets" / "Logo_Uro_sem_Nome.ico"

# Tamanhos que o Windows pede: 16/20/24 (barra e Gerenciador de Tarefas em
# 100/125/150 %), 32/40/48 (área de trabalho, Alt+Tab), 64-256 (ícones grandes).
TAMANHOS = [16, 20, 24, 32, 40, 48, 64, 96, 128, 256]
BASE = 1024      # desenho em alta resolução, reduzido para cada tamanho
MARGEM = 0.16    # folga do símbolo dentro do quadrado
RAIO = 0.20      # raio dos cantos, fração do lado


def _rgba(hexa: str) -> tuple[int, int, int, int]:
    hexa = hexa.lstrip("#")
    return tuple(int(hexa[i:i + 2], 16) for i in (0, 2, 4)) + (255,)


def desenhar_base() -> Image.Image:
    """Ícone em BASE×BASE: quadrado arredondado azul com o símbolo em branco."""
    img = Image.new("RGBA", (BASE, BASE), (0, 0, 0, 0))
    ImageDraw.Draw(img).rounded_rectangle((0, 0, BASE - 1, BASE - 1), radius=int(BASE * RAIO),
                                          fill=_rgba(COR_AZUL))
    origem = Image.open(SIMBOLO).convert("RGBA")
    simbolo = Image.new("RGBA", origem.size, _rgba(COR_BRANCO))
    simbolo.putalpha(origem.getchannel("A"))           # recolore mantendo o recorte
    area = int(BASE * (1 - 2 * MARGEM))
    escala = area / max(simbolo.size)
    simbolo = simbolo.resize((round(simbolo.width * escala), round(simbolo.height * escala)), Image.LANCZOS)
    img.alpha_composite(simbolo, ((BASE - simbolo.width) // 2, (BASE - simbolo.height) // 2))
    return img


def reduzir(base: Image.Image, lado: int) -> Image.Image:
    img = base.resize((lado, lado), Image.LANCZOS)
    if lado <= 32:   # devolve a nitidez que a redução forte tira
        img = img.filter(ImageFilter.UnsharpMask(radius=0.6, percent=80, threshold=0))
    return img


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--previa", help="salva também um PNG com os tamanhos sobre fundo claro e escuro")
    a = p.parse_args()

    base = desenhar_base()
    imagens = [reduzir(base, t) for t in TAMANHOS]
    imagens[-1].save(DESTINO, sizes=[(t, t) for t in TAMANHOS], append_images=imagens[:-1])
    print(f"{DESTINO.relative_to(RAIZ)}: {len(TAMANHOS)} tamanhos ({TAMANHOS[0]}-{TAMANHOS[-1]} px)")

    if a.previa:
        previa = Image.new("RGB", (40 + sum(TAMANHOS[:7]) + 7 * 20, 2 * 90 + 20), "white")
        d = ImageDraw.Draw(previa)
        for linha, fundo in enumerate(((243, 243, 243), (32, 32, 32))):
            y = 10 + linha * 90
            d.rectangle((0, y, previa.width, y + 84), fill=fundo)
            x = 20
            for img in imagens[:7]:
                previa.paste(img, (x, y + 42 - img.height // 2), img)
                x += img.width + 20
        previa.save(a.previa)
        print(f"prévia: {a.previa}")


if __name__ == "__main__":
    main()
