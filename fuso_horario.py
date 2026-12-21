"""
fuso_horario.py — conversão de datetime do banco (UTC) para horário de
Brasília, na exibição ao usuário.

CONTEXTO
    Toda conexão MySQL do projeto força `SET time_zone = '+00:00'`
    (Modulo_06_dados/database.py) e todo timestamp gravado em Python usa
    `datetime.utcnow()` — o banco inteiro guarda UTC "naive" (sem tzinfo),
    de propósito, para não depender do fuso do servidor físico. Esse é o
    lado certo para ficar em UTC; o lado que precisa converter é a
    EXIBIÇÃO, nunca o armazenamento.

    Este módulo não depende de nada do projeto (nem GUI, nem
    Modulo_06_dados) — pode ser importado livremente por qualquer camada
    (telas, serviços, geração de relatório, o processo HTTP do
    ColetaWebService) sem violar a separação entre GUI e acesso a dados.

USO
    Este módulo só CONVERTE (para_horario_brasilia). Cada chamador
    continua responsável pelo próprio `.strftime(...)`, preservando o
    formato que já usava — só passa a chamar sobre o datetime convertido,
    não sobre o valor cru do banco.

        texto = f"{para_horario_brasilia(item.conferido_em):%d/%m/%Y %H:%M}"
        # ou, com fallback para valor ausente:
        texto = formatar(item.conferido_em, "%d/%m/%Y %H:%M")
"""
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

UTC = ZoneInfo("UTC")
BRASILIA = ZoneInfo("America/Sao_Paulo")


def para_horario_brasilia(dt: datetime | None) -> datetime | None:
    """
    Converte um datetime do banco (UTC, naive na prática) para horário de
    Brasília, aware. None passa direto. Também aceita um datetime já aware
    em outro fuso (não deveria ocorrer neste projeto, mas fica correto).
    """
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(BRASILIA)


def data_local_para_utc(dia: date) -> datetime:
    """
    Data escolhida pelo usuário (calendário de Brasília) → datetime UTC naive
    para gravar. Hoje vira o instante atual (mantém a ordem real dos eventos
    do dia); outra data vira meio-dia de Brasília — longe da virada do dia,
    para a data exibida nunca escorregar para a véspera ou o dia seguinte.
    """
    if dia == datetime.now(BRASILIA).date():
        return datetime.utcnow()
    return datetime.combine(dia, time(12, 0), BRASILIA).astimezone(UTC).replace(tzinfo=None)


def inicio_do_dia_utc(dia: date) -> datetime:
    """Meia-noite de Brasília do dia, em UTC naive — para filtrar "hoje" no banco."""
    return datetime.combine(dia, time.min, BRASILIA).astimezone(UTC).replace(tzinfo=None)


def hoje_brasilia() -> date:
    return datetime.now(BRASILIA).date()


def formatar(dt: datetime | None, padrao_strftime: str, vazio: str = "—") -> str:
    """Atalho para para_horario_brasilia(dt).strftime(padrao_strftime),
    com fallback textual quando dt é None."""
    convertido = para_horario_brasilia(dt)
    return convertido.strftime(padrao_strftime) if convertido else vazio
