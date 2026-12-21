"""
Modulo_02_estoque . dashboard_repo.py
Consultas de leitura do Dashboard (T-22) — acesso via MOD-06.

Tudo agregado no banco e devolvido como tuplas simples (sem objetos ORM),
numa única sessão por chamada: o dashboard atualiza sozinho e roda em
segundo plano (CargaFundo).
"""
from datetime import date, datetime

from sqlalchemy import text

from Modulo_06_dados import get_read_session


class DashboardRepo:

    @staticmethod
    def ler_indicadores(inicio_periodo_utc: datetime, inicio_mes_utc: datetime,
                        inicio_mes_ant_utc: datetime, fim_comparacao_ant_utc: datetime) -> dict:
        """
        Lotes com saldo, saldo por produto, consumo por produto no período,
        última saída de cada produto e as saídas do mês (atual e anterior).
        Datas em UTC naive, como o banco grava.
        """
        with get_read_session() as s:
            lotes = s.execute(text("""
                SELECT l.produto_id, p.nome, l.num_lote, l.centro_alocacao, l.data_vencimento,
                       l.quantidade_atual, l.valor_unitario
                  FROM lote l JOIN produto p ON p.id = l.produto_id
                 WHERE l.quantidade_atual > 0 AND p.ativo = 1""")).all()
            # Saldo da view: já exclui lotes vencidos (mesma regra da T-02/T-13).
            saldos = s.execute(text("""
                SELECT produto_id, nome, COALESCE(saldo_total, 0)
                  FROM vw_saldo_produtos WHERE ativo = 1""")).all()
            consumo = s.execute(text("""
                SELECT l.produto_id, SUM(m.quantidade)
                  FROM movimentacao m JOIN lote l ON l.id = m.lote_id
                 WHERE m.tipo = 'saida' AND m.data_hora >= :ini
                 GROUP BY l.produto_id"""), {"ini": inicio_periodo_utc}).all()
            ultima = s.execute(text("""
                SELECT l.produto_id, MAX(m.data_hora)
                  FROM movimentacao m JOIN lote l ON l.id = m.lote_id
                 WHERE m.tipo = 'saida'
                 GROUP BY l.produto_id""")).all()
            saidas_mes = s.execute(text("""
                SELECT COALESCE(SUM(quantidade), 0) FROM movimentacao
                 WHERE tipo = 'saida' AND data_hora >= :ini"""), {"ini": inicio_mes_utc}).scalar()
            saidas_ant = s.execute(text("""
                SELECT COALESCE(SUM(quantidade), 0) FROM movimentacao
                 WHERE tipo = 'saida' AND data_hora >= :ini AND data_hora < :fim"""),
                {"ini": inicio_mes_ant_utc, "fim": fim_comparacao_ant_utc}).scalar()
        return {
            "lotes": [tuple(r) for r in lotes],
            "saldos": [tuple(r) for r in saldos],
            "consumo": {pid: int(q or 0) for pid, q in consumo},
            "ultima_saida": {pid: dt for pid, dt in ultima},
            "saidas_mes": int(saidas_mes or 0),
            "saidas_ant": int(saidas_ant or 0),
        }

    @staticmethod
    def saidas_por_dia(inicio_utc: datetime, deslocamento_min: int) -> list[tuple[date, int]]:
        """
        Saídas somadas por dia LOCAL: o banco guarda UTC; o deslocamento
        (minutos, ex.: -180 para Brasília) leva cada registro ao dia certo.
        """
        with get_read_session() as s:
            linhas = s.execute(text("""
                SELECT DATE(DATE_ADD(data_hora, INTERVAL :desl MINUTE)) AS dia, SUM(quantidade)
                  FROM movimentacao
                 WHERE tipo = 'saida' AND data_hora >= :ini
                 GROUP BY dia"""), {"ini": inicio_utc, "desl": deslocamento_min}).all()
        return [(d, int(q or 0)) for d, q in linhas]
