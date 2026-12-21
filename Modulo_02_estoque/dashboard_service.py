"""
Modulo_02_estoque . dashboard_service.py
DashboardService — números do Dashboard (T-22, RF-24): indicadores, listas
e séries dos gráficos.

O repositório devolve agregados crus; as regras ficam aqui, em funções puras
(montar_indicadores, montar_consumo), testáveis sem banco.

Regras (as mesmas das outras telas):
  - "Saldo" de produto vem da vw_saldo_produtos, que exclui lotes vencidos.
  - Valor de lote = quantidade_atual × valor_unitario. "Valor em estoque"
    não inclui lotes vencidos (esses aparecem à parte).
  - Sem estoque: produto ativo com saída no período e saldo zero.
  - Estoque parado: produto ativo com saldo e nenhuma saída no período.
  - Cobertura: saldo ÷ consumo médio diário do período (só quem tem saldo
    e consumo); lista os que acabam em menos de COBERTURA_LIMITE_DIAS.
  - O banco guarda UTC; dias e meses são os de Brasília.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal

from fuso_horario import BRASILIA, hoje_brasilia, inicio_do_dia_utc, para_horario_brasilia

from .dashboard_repo import DashboardRepo

PERIODOS_DIAS = (30, 90, 180)
SEMANAS_VENCIMENTO = 12
COBERTURA_LIMITE_DIAS = 30
COBERTURA_REFERENCIA_DIAS = 7
TOP_CONSUMIDOS = 10
_MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]


@dataclass
class LoteDash:
    produto: str
    lote: str
    centro: str
    vencimento: date
    quantidade: int
    valor: Decimal
    dias: int               # até o vencimento (negativo = vencido há |dias|)


@dataclass
class ProdutoDash:
    produto_id: int
    nome: str
    saldo: int
    valor: Decimal = Decimal(0)
    consumo: int = 0                    # saídas no período
    ultima_saida: date | None = None    # dia de Brasília
    cobertura_dias: float | None = None


@dataclass
class SemanaVencimento:
    inicio: date
    fim: date
    lotes: int
    valor: Decimal
    faixa: str              # "ate7" | "ate30" | "depois"


@dataclass
class PontoConsumo:
    rotulo: str
    inicio: date
    fim: date
    quantidade: int
    parcial: bool           # período ainda em curso


@dataclass
class DadosIndicadores:
    hoje: date
    periodo_dias: int
    valor_estoque: Decimal
    vencidos: list[LoteDash]
    vence_30: list[LoteDash]
    sem_estoque: list[ProdutoDash]
    parado: list[ProdutoDash]
    cobertura: list[ProdutoDash]        # acabam em < COBERTURA_LIMITE_DIAS, do mais urgente
    mais_consumidos: list[ProdutoDash]  # TOP_CONSUMIDOS, do maior consumo
    semanas: list[SemanaVencimento]
    saidas_mes: int
    saidas_mes_anterior: int            # mesmos dias do mês anterior
    mes_anterior: str                   # "nov"
    atualizado_em: datetime = field(default_factory=lambda: datetime.now(BRASILIA))

    @property
    def valor_vencidos(self) -> Decimal:
        return sum((l.valor for l in self.vencidos), Decimal(0))

    @property
    def valor_vence_30(self) -> Decimal:
        return sum((l.valor for l in self.vence_30), Decimal(0))

    @property
    def valor_parado(self) -> Decimal:
        return sum((p.valor for p in self.parado), Decimal(0))


# ── Regras (funções puras) ──────────────────────────────────────────────────

def _limites_mes(hoje: date) -> tuple[date, date, date]:
    """(início do mês, início do mês anterior, dia seguinte ao mesmo dia no mês anterior)."""
    ini_mes = hoje.replace(day=1)
    ini_ant = (ini_mes - timedelta(days=1)).replace(day=1)
    fim_ant = min(ini_ant + (hoje - ini_mes) + timedelta(days=1), ini_mes)
    return ini_mes, ini_ant, fim_ant


def montar_indicadores(bruto: dict, hoje: date, periodo_dias: int) -> DadosIndicadores:
    """Aplica as regras do dashboard sobre o retorno de DashboardRepo.ler_indicadores."""
    vencidos, vence_30 = [], []
    valor_estoque = Decimal(0)
    valor_por_produto: dict[int, Decimal] = {}
    semanas = [SemanaVencimento(hoje + timedelta(days=7 * i), hoje + timedelta(days=7 * i + 6), 0, Decimal(0),
                                "ate7" if 7 * i < 7 else ("ate30" if 7 * i < 30 else "depois"))
               for i in range(SEMANAS_VENCIMENTO)]
    for pid, nome, num_lote, centro, venc, qtd, vunit in bruto["lotes"]:
        valor = Decimal(qtd) * Decimal(vunit or 0)
        centro_txt = getattr(centro, "value", centro) or ""
        if venc is not None and venc < hoje:
            vencidos.append(LoteDash(nome, num_lote or "S/L", centro_txt, venc, int(qtd), valor, (venc - hoje).days))
            continue
        valor_estoque += valor
        valor_por_produto[pid] = valor_por_produto.get(pid, Decimal(0)) + valor
        if venc is None:
            continue
        dias = (venc - hoje).days
        if dias <= 30:
            vence_30.append(LoteDash(nome, num_lote or "S/L", centro_txt, venc, int(qtd), valor, dias))
        if dias < 7 * SEMANAS_VENCIMENTO:
            semana = semanas[dias // 7]
            semana.lotes += 1
            semana.valor += valor
    vencidos.sort(key=lambda l: l.vencimento)
    vence_30.sort(key=lambda l: l.vencimento)

    consumo, ultima = bruto["consumo"], bruto["ultima_saida"]
    produtos = []
    for pid, nome, saldo in bruto["saldos"]:
        dt = ultima.get(pid)
        p = ProdutoDash(pid, nome, int(saldo or 0), valor_por_produto.get(pid, Decimal(0)),
                        consumo.get(pid, 0), para_horario_brasilia(dt).date() if dt else None)
        if p.saldo > 0 and p.consumo > 0:
            p.cobertura_dias = p.saldo / (p.consumo / periodo_dias)
        produtos.append(p)

    por_nome = lambda p: (p.nome or "").lower()
    sem_estoque = sorted((p for p in produtos if p.saldo <= 0 and p.consumo > 0), key=por_nome)
    parado = sorted((p for p in produtos if p.saldo > 0 and p.consumo == 0),
                    key=lambda p: (-p.valor, por_nome(p)))
    cobertura = sorted((p for p in produtos
                        if p.cobertura_dias is not None and p.cobertura_dias < COBERTURA_LIMITE_DIAS),
                       key=lambda p: (p.cobertura_dias, por_nome(p)))
    mais = sorted((p for p in produtos if p.consumo > 0), key=lambda p: (-p.consumo, por_nome(p)))[:TOP_CONSUMIDOS]

    _, ini_ant, _ = _limites_mes(hoje)
    return DadosIndicadores(
        hoje=hoje, periodo_dias=periodo_dias, valor_estoque=valor_estoque,
        vencidos=vencidos, vence_30=vence_30, sem_estoque=sem_estoque, parado=parado,
        cobertura=cobertura, mais_consumidos=mais, semanas=semanas,
        saidas_mes=bruto["saidas_mes"], saidas_mes_anterior=bruto["saidas_ant"],
        mes_anterior=_MESES[ini_ant.month - 1],
    )


def montar_consumo(por_dia: list[tuple[date, int]], hoje: date, periodo_dias: int) -> list[PontoConsumo]:
    """Saídas por semana (30/90 dias, a última termina hoje) ou por mês (180 dias, 6 meses)."""
    qtd = dict(por_dia)
    pontos = []
    if periodo_dias >= 180:
        ini = hoje.replace(day=1)
        meses = []
        for _ in range(6):
            meses.append(ini)
            ini = (ini - timedelta(days=1)).replace(day=1)
        for m in reversed(meses):
            prox = (m + timedelta(days=32)).replace(day=1)
            total = sum(q for d, q in qtd.items() if m <= d < prox)
            pontos.append(PontoConsumo(_MESES[m.month - 1], m, prox - timedelta(days=1), total, m.month == hoje.month))
    else:
        n = math.ceil(periodo_dias / 7)
        ini = hoje - timedelta(days=7 * n - 1)
        for k in range(n):
            a = ini + timedelta(days=7 * k)
            b = a + timedelta(days=6)
            total = sum(q for d, q in qtd.items() if a <= d <= b)
            pontos.append(PontoConsumo(a.strftime("%d/%m"), a, b, total, k == n - 1))
    return pontos


def _inicio_periodo(hoje: date, periodo_dias: int) -> date:
    if periodo_dias >= 180:   # 6 meses de calendário (o gráfico é mensal)
        ini = hoje.replace(day=1)
        for _ in range(5):
            ini = (ini - timedelta(days=1)).replace(day=1)
        return ini
    return hoje - timedelta(days=periodo_dias - 1)


# ── Serviço ─────────────────────────────────────────────────────────────────

class DashboardService:

    @staticmethod
    def indicadores(periodo_dias: int = 90) -> DadosIndicadores:
        if periodo_dias not in PERIODOS_DIAS:
            raise ValueError(f"Período inválido: {periodo_dias} dias.")
        hoje = hoje_brasilia()
        ini_mes, ini_ant, fim_ant = _limites_mes(hoje)
        bruto = DashboardRepo.ler_indicadores(
            inicio_do_dia_utc(hoje - timedelta(days=periodo_dias - 1)),
            inicio_do_dia_utc(ini_mes), inicio_do_dia_utc(ini_ant), inicio_do_dia_utc(fim_ant))
        return montar_indicadores(bruto, hoje, periodo_dias)

    @staticmethod
    def consumo(periodo_dias: int = 90) -> list[PontoConsumo]:
        if periodo_dias not in PERIODOS_DIAS:
            raise ValueError(f"Período inválido: {periodo_dias} dias.")
        hoje = hoje_brasilia()
        deslocamento = int(datetime.now(BRASILIA).utcoffset().total_seconds() // 60)
        por_dia = DashboardRepo.saidas_por_dia(
            inicio_do_dia_utc(_inicio_periodo(hoje, periodo_dias)), deslocamento)
        return montar_consumo(por_dia, hoje, periodo_dias)
