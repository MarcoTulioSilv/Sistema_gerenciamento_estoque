"""
Modulo_02_estoque . semelhanca.py

Comparação de nomes de produto — SÓ PARA SUGERIR. Nada aqui une produtos:
a decisão é sempre de uma pessoa (entrada: "é este produto?"; revisão: TI/admin).

Por que não decidir sozinho: o nome não diz quais atributos distinguem o
item (modelo, fios, estéril, com/sem agulha, cor, aroma, forma) nem sabe
sinônimos (capilar = dialisador). Um vínculo errado mistura itens físicos sem
aparecer no total — por isso o código só aponta candidatos e DESTACA as
diferenças para quem decide.

API:
    normalizar(nome)            -> texto comparável (acentos, decimais, unidades, embalagem)
    assinatura(nome, marca)     -> Assinatura (palavras, medidas, atributos)
    identicos(a, b)             -> mesmo nome depois da normalização
    semelhanca(a, b)            -> 0..1 (palavras em comum)
    diferencas(a, b)            -> ["10ml × 20ml", "com agulha × sem agulha", ...]
    compativeis(a, b)           -> nenhuma diferença de medida/atributo e palavras parecidas
                                   (critério dos "prováveis duplicados" da revisão)
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

# Abreviações comuns nas notas → forma por extenso (comparação, não exibição).
ABREVIACOES = {
    "desc": "descartavel", "descart": "descartavel", "descarcatavel": "descartavel",
    "fisio": "fisiologico", "fis": "fisiologico", "proc": "procedimento", "cir": "cirurgica",
    "cirurgico": "cirurgica", "hig": "higienico", "higi": "higienico", "masc": "mascara",
    "perac": "peracetico", "peracetic": "peracetico", "perox": "peroxido", "peroxide": "peroxido",
    "acid": "acido", "sod": "sodica", "sodico": "sodica", "liq": "liquido", "hipo": "hipoalergenica",
    "trip": "tripla", "elast": "elastico", "hidrog": "hidrogenio", "mist": "mistura",
    "plast": "plastico", "avent": "avental", "touc": "touca", "ser": "seringa", "agulh": "agulha",
    "lenco": "lencol",
    # sinônimos conhecidos (só ajudam a SUGERIR; quem decide é uma pessoa)
    "dializador": "dialisador", "capilar": "dialisador", "adrenalina": "epinefrina",
    "micropore": "microporosa",
}
# Atributos que mudam o item (aparecer num nome e não no outro já é diferença).
ATRIBUTOS = {
    "com_agulha": "com agulha", "sem_agulha": "sem agulha",
    "esteril": "estéril", "nao_esteril": "não estéril",
    "forma_comprimido": "comprimido", "forma_injetavel": "injetável", "forma_gel": "gel",
    "forma_liquido": "líquido", "forma_po": "pó",
    "luer_s": "bico luer slip", "luer_l": "bico luer lock",
}
CORES = {"preto": "preto", "preta": "preto", "branco": "branco", "branca": "branco",
         "leitoso": "leitoso", "leitosa": "leitoso", "azul": "azul", "verde": "verde",
         "vermelho": "vermelho", "vermelha": "vermelho", "amarelo": "amarelo", "amarela": "amarelo",
         "transparente": "transparente", "cinza": "cinza", "rosa": "rosa"}
# Palavras que não distinguem itens (ligação, embalagem, genéricos).
_NEUTRAS = set("""c de da do das dos e p para com sem s n un und unid cx pct pt pc caixa pacote tam
 tamanho tipo gen generico ref cod kit uso adulto unidade frasco ampola sol solucao oral sist fech
 ls ll""".split())

_UNIDADE = r"(ml|mg|g|ui|%|cm|mm|mt|m|fr|f|fios)"


@dataclass
class Assinatura:
    palavras: set[str] = field(default_factory=set)    # descritivas (peroxido, seringa, ...)
    medidas: set[str] = field(default_factory=set)     # 5000ml, 5%, 7.5x7.5, tam6.5, 13f
    codigos: set[str] = field(default_factory=set)     # modelos: 170hr, ps180, p50
    atributos: set[str] = field(default_factory=set)   # com_agulha, esteril, forma_*
    cores: set[str] = field(default_factory=set)
    texto: str = ""                                    # normalizado, para "idêntico"
    principal: str = ""                                # 1ª palavra descritiva: o tipo do item


def _sem_acento(t: str) -> str:
    t = unicodedata.normalize("NFKD", t)
    return "".join(c for c in t if not unicodedata.combining(c))


def normalizar(nome: str) -> str:
    n = _sem_acento((nome or "").lower())
    n = re.sub(r"(\d),(\d)", r"\1.\2", n)                                    # 0,9 -> 0.9
    n = re.sub(r"([a-z])\.(?=\d)", r"\1 ", n)                                # perac.5% -> perac 5%
    n = re.sub(r"(\d)\.(?=[a-z])", r"\1 ", n)
    n = re.sub(r"\bl\s*\.\s*([sl])\b\.?", r" luer_\1 ", n)                   # L.S / L.L = bico (não litro)
    n = re.sub(r"(\d+)\s*g\s*(?=\d)", r"\1g ", n)                             # 18G1 1/2 -> 18g 1 1/2
    # atributos escritos de várias formas
    n = re.sub(r"\bc\s*/\s*(ag|agulha)\b\.?", " com_agulha ", n)
    n = re.sub(r"\b(s\s*/\s*|s\s+|sem\s+)(ag|agulha)\b\.?", " sem_agulha ", n)
    n = re.sub(r"\b(n\s*[./]\s*est|nao\s+esteril|n\s*/\s*esteril|n\.?\s*esteril)\w*\.?", " nao_esteril ", n)
    n = re.sub(r"\b(est|esteril)\b\.?", " esteril ", n)
    n = re.sub(r"\b(cpr|cp|comp|comprimidos?)\b\.?", " forma_comprimido ", n)
    n = re.sub(r"\b(inj|injetavel|amp|ampolas?|f/a)\b\.?", " forma_injetavel ", n)
    n = re.sub(r"\bgel\b", " forma_gel ", n)
    # tamanho (N.6,5 / TAM 7.5 / N° 12)
    n = re.sub(r"\b(?:n|no|nº|tam)\s*[.ºo]?\s*(\d+(?:\.\d+)?)\b", lambda m: f" tam{float(m[1]):g} ", n)
    # embalagem não distingue o item: C/100, CX C/50, PCT C/10 UN
    n = re.sub(r"\b(cx|pct|pt)\.?\s*c?\s*/?\s*\d+(\.\d+)?\s*(un|und)?\b", " ", n)
    n = re.sub(r"\bc\s*/\s*\d+\b", " ", n)
    n = re.sub(r"(\d+(?:\.\d+)?)\s*(?:cm|mm)?\s*x\s*(\d+(?:\.\d+)?)(?:\s*(?:cm|mm)\b)?",
               lambda m: f" {float(m[1]):g}x{float(m[2]):g} ", n)
    # unidades
    n = re.sub(r"(\d+(?:\.\d+)?)\s*(lts|lt|litros?|l)\b", lambda m: f"{float(m[1]) * 1000:g}ml", n)
    n = re.sub(r"(\d+(?:\.\d+)?)\s*ml\b", lambda m: f"{float(m[1]):g}ml", n)       # 0100ml -> 100ml
    n = re.sub(r"(\d+(?:\.\d+)?)\s*" + _UNIDADE + r"\b",
               lambda m: f"{float(m[1]):g}{'f' if m[2] in ('f', 'fios') else m[2]}", n)
    return re.sub(r"\s+", " ", n).strip()


def assinatura(nome: str, marca: str | None = None) -> Assinatura:
    n = normalizar(nome)
    marca_palavras = set(re.findall(r"[a-z]+", normalizar(marca or ""))) - {"de", "e", "do", "da"}
    a = Assinatura(texto=re.sub(r"[^a-z0-9.%_x ]", " ", n))
    a.texto = re.sub(r"\s+", " ", a.texto).strip()
    for t in re.findall(r"[a-z0-9.%_]+", n):
        t = t.strip(".")
        if not t:
            continue
        if t in ATRIBUTOS:
            a.atributos.add(t)
        elif re.fullmatch(r"\d+(\.\d+)?(ml|mg|g|ui|%|cm|mm|mt|m|fr|f)|\d+(\.\d+)?x\d+(\.\d+)?|tam\d+(\.\d+)?", t):
            a.medidas.add(t)
        elif re.search(r"\d", t) and re.search(r"[a-z]", t):
            a.codigos.add(t)                                   # 170hr, ps180, p50
        elif re.fullmatch(r"[\d.]+", t):
            continue                                           # número solto (ONU 2796...)
        else:
            t = ABREVIACOES.get(t, t)
            if t in CORES:
                a.cores.add(CORES[t])
            elif t not in _NEUTRAS and t not in marca_palavras and len(t) > 2:
                a.palavras.add(t)
                a.principal = a.principal or t
    return a


def identicos(a: Assinatura, b: Assinatura) -> bool:
    return bool(a.texto) and a.texto == b.texto


def semelhanca(a: Assinatura, b: Assinatura) -> float:
    if not a.palavras or not b.palavras:
        return 0.0
    return len(a.palavras & b.palavras) / len(a.palavras | b.palavras)


def _tipo_medida(m: str) -> str:
    if "x" in m:
        return "dimensão"
    if m.startswith("tam"):
        return "tamanho"
    return re.sub(r"[\d.]", "", m)


def diferencas(a: Assinatura, b: Assinatura) -> list[str]:
    """O que distingue os dois itens, para destacar a quem decide ("A × B")."""
    saida = []
    ta, tb = {}, {}
    for m in a.medidas:
        ta.setdefault(_tipo_medida(m), set()).add(m)
    for m in b.medidas:
        tb.setdefault(_tipo_medida(m), set()).add(m)
    for tipo in sorted(ta.keys() | tb.keys()):
        va, vb = ta.get(tipo, set()), tb.get(tipo, set())
        if va != vb:
            saida.append(f"{', '.join(sorted(va)) or 'sem ' + tipo} × {', '.join(sorted(vb)) or 'sem ' + tipo}")
    if a.codigos and b.codigos and a.codigos != b.codigos:     # só quando os dois têm modelo
        saida.append(f"modelo {', '.join(sorted(a.codigos)) or '—'} × {', '.join(sorted(b.codigos)) or '—'}")
    for attr in sorted(a.atributos ^ b.atributos):
        lado = "só no primeiro" if attr in a.atributos else "só no segundo"
        saida.append(f"{ATRIBUTOS[attr]} ({lado})")
    if a.cores != b.cores and a.cores and b.cores:
        saida.append(f"cor {', '.join(sorted(a.cores))} × {', '.join(sorted(b.cores))}")
    return saida


def compativeis(a: Assinatura, b: Assinatura) -> bool:
    """Sem diferença de medida/modelo/atributo/cor e com palavras parecidas (prováveis duplicados)."""
    if diferencas(a, b):
        return False
    if not a.palavras or not b.palavras:
        return False
    # o tipo do item precisa aparecer nos dois (máscara × touca não, mesmo com "descartável elástico")
    if a.principal not in b.palavras or b.principal not in a.palavras:
        return False
    inter = len(a.palavras & b.palavras)
    return inter / min(len(a.palavras), len(b.palavras)) >= 0.6 and semelhanca(a, b) >= 0.34


# ── Código de barras: zeros à esquerda ───────────────────────────────────────

def ean_sem_zeros(ean: str | None) -> str | None:
    """
    Código sem zeros à esquerda, para COMPARAR ("1189" × "00001189"). None
    para código só de zeros ("000", "0000"...), usado como preenchimento em
    produto sem EAN — esses nunca indicam o mesmo item.
    """
    e = (ean or "").strip()
    sem = e.lstrip("0")
    return sem or None


# ── Sugestão de nome para o produto unido ────────────────────────────────────

# Abreviações das notas → forma por extenso, para EXIBIÇÃO (maiúsculas, com acento).
_EXTENSO = [
    (r"\bC\s*/\s*P[OÓ]\b", "COM PÓ"), (r"\bS\s*/\s*P[OÓ]\b", "SEM PÓ"),
    (r"\bC\s*/\s*AG(ULHA)?\b\.?", "COM AGULHA"), (r"\bS\s*/\s*AG(ULHA)?\b\.?", "SEM AGULHA"),
    (r"\bN\s*[./]\s*EST\w*\.?", "NÃO ESTÉRIL"), (r"\bEST\b\.?", "ESTÉRIL"),
    (r"\bPROC\b\.?", "PROCEDIMENTO"), (r"\bDESC\b\.?", "DESCARTÁVEL"), (r"\bCIR\b\.?", "CIRÚRGICA"),
    (r"\bFISIO\b\.?", "FISIOLÓGICO"), (r"\bSOD\b\.?", "SÓDICA"), (r"\bINJ\b\.?", "INJETÁVEL"),
    (r"\bCPR?\b\.?", "COMPRIMIDO"), (r"\bLIQ\b\.?", "LÍQUIDO"), (r"\bHIG(I)?\b\.?", "HIGIÊNICO"),
    (r"\bMASC\b\.?", "MÁSCARA"), (r"\bTRIP\b\.?", "TRIPLA"), (r"\bELAST\b\.?", "ELÁSTICO"),
    (r"\bPERAC\b\.?", "PERACÉTICO "), (r"\bSIST\s*\.?\s*FECH\w*\.?", "SISTEMA FECHADO"),
    (r"\bPEROX\b\.?", "PERÓXIDO"), (r"\bHIDROG\b\.?", "HIDROGÊNIO"),
]
_TAMANHOS = {"PP", "P", "M", "G", "GG", "XG"}
_LIGACOES = {"PARA", "P/", "DE", "DA", "DO", "DAS", "DOS"}


def sugerir_nome(nome: str) -> str:
    """
    Nome "genérico" a partir do nome de um produto: sem marca/fornecedor
    (parênteses, trecho após " - "), sem embalagem (C/100, CX C/50) e com as
    abreviações por extenso. Ex.: "LUVA PROC. LATEX C/PO P C/100 (MDX)" →
    "LUVA PROCEDIMENTO LATEX COM PÓ TAM P". É só sugestão: o campo é editável.
    """
    n = (nome or "").upper().replace("*", " ")
    n = re.sub(r"\([^)]*\)", " ", n)                          # (MDX), (GEN), (SUPREME)
    n = re.sub(r"\s+-\s+.*$", " ", n)                          # " - SOFT+AID", " - B D TB"
    n = re.sub(r"\b(CX|PCT|PT)\.?\s*C?\s*/?\s*\d+[\d.,]*\s*(UN|UND)?\b\.?", " ", n)
    n = re.sub(r"\bC\s*/\s*\d+\b", " ", n)                     # C/100
    for padrao, troca in _EXTENSO:
        n = re.sub(padrao, troca, n)
    n = re.sub(r"\b(?:N|TAM)\s*[.º]?\s*(\d+(?:[.,]\d+)?)\b", lambda m: f"TAM {m[1].replace('.', ',')}", n)
    n = re.sub(r"\b0+(\d+(?:[.,]\d+)?\s*(?:ML|L|LT|MG|G|UI)\b)", r"\1", n)   # 0100ML -> 100ML
    palavras = []
    for t in re.findall(r"[^\s]+", n):
        t = t.strip(".-*")
        if not t or t in _LIGACOES:
            continue
        if t in _TAMANHOS and (not palavras or palavras[-1] != "TAM"):
            palavras += ["TAM", t]
            continue
        palavras.append(t)
    return re.sub(r"\s+", " ", " ".join(palavras)).strip()[:120]
