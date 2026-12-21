"""
Modulo_04_notificacoes · notificacao_service.py
Sprint 5 — NotificacaoService: alertas automáticos de vencimento e estoque baixo.

Responsabilidades:
  - Verificar lotes próximos ao vencimento (30d, 15d, 7d) e vencidos.
  - Controlar duplicidade via notificacao_log: cada lote é avisado uma vez
    por marco (30, 15, 7 dias); o consolidado de vencidos sai uma vez por dia.
  - Disparar alerta imediato de estoque baixo após retirada (RF-13).
  - Registrar sucesso/falha em notificacao_log e job_log.

Chamado por:
  - Scheduler (job diário) → verificar_vencimentos() e alertar_lotes_vencidos()
  - EstoqueService.registrar_retirada() → alertar_estoque_baixo()
"""
import logging
from datetime import date, datetime, time, timedelta

from sqlalchemy import func
from sqlalchemy.orm import joinedload

from Modulo_06_dados import (
    get_session, get_read_session,
    Lote, Produto, NotificacaoLog, JobLog,
    TipoAlertaEnum,
)
from Modulo_04_notificacoes.gmail_client import GmailClient
from Modulo_04_notificacoes.job_log_repo import JobLogRepo
from fuso_horario import BRASILIA, UTC

logger = logging.getLogger(__name__)


class NotificacaoService:
    """
    Serviço de notificações por e-mail (RF-10, RF-11, RF-12, RF-13, RF-22).
    Todos os métodos são estáticos — sem estado entre chamadas.
    """

    # ── Marcos de vencimento e seus ENUMs ────────────────────────────────────
    _MARCOS: list[tuple[int, TipoAlertaEnum]] = [
        (7,  TipoAlertaEnum.vencimento_7),
        (15,  TipoAlertaEnum.vencimento_15),
        (30, TipoAlertaEnum.vencimento_30),
    ]

    # ─────────────────────────────────────────────────────────────────────────
    # API pública
    # ─────────────────────────────────────────────────────────────────────────

    @staticmethod
    def verificar_vencimentos() -> dict:
        """
        RF-10, RF-11, RF-12 — Avisa os lotes que entraram num marco de
        vencimento (30, 15 ou 7 dias). Cada lote é avisado uma vez por marco;
        os avisos do dia saem num único e-mail consolidado. Se o envio falha,
        os lotes ficam pendentes e entram na próxima execução.

        Retorna resumo: {"enviados": int, "ignorados": int, "erros": int}
        (enviados/erros contam lotes; ignorados = lotes já avisados no marco).
        """
        hoje = date.today()
        resumo = {"enviados": 0, "ignorados": 0, "erros": 0}
        maior_marco = NotificacaoService._MARCOS[-1][0]

        try:
            with get_read_session() as s:
                lotes = (
                    s.query(Lote)
                    .join(Produto)
                    .filter(
                        Lote.quantidade_atual > 0,
                        Lote.data_vencimento.isnot(None),
                        Lote.data_vencimento >= hoje,
                        Lote.data_vencimento <= hoje + timedelta(days=maior_marco),
                        Produto.ativo == True,
                    )
                    .order_by(Lote.data_vencimento.asc())
                    .all()
                )
                # Materializar para uso fora da sessão
                dados_lotes = [
                    {
                        "id":              l.id,
                        "num_lote":        l.num_lote,
                        "data_vencimento": l.data_vencimento,
                        "produto_nome":    l.produto.nome,
                        "quantidade":      l.quantidade_atual,
                    }
                    for l in lotes
                ]
        except Exception as exc:
            logger.error("Erro ao consultar lotes para verificação de vencimento: %s", exc)
            NotificacaoService._registrar_job_log(
                "verificar_vencimentos", sucesso=False, detalhe=str(exc))
            return resumo

        # (lote, marco) já avisados com sucesso — uma consulta para todos.
        ja_avisados = NotificacaoService._marcos_ja_avisados([d["id"] for d in dados_lotes])
        pendentes: list[dict] = []
        for dados in dados_lotes:
            dias = (dados["data_vencimento"] - hoje).days
            marco, tipo = NotificacaoService._marco_do_lote(dias)
            if (dados["id"], tipo) in ja_avisados:
                resumo["ignorados"] += 1
                continue
            pendentes.append({**dados, "dias_restantes": dias, "marco": marco, "tipo": tipo})

        if not pendentes:
            logger.info("verificar_vencimentos: nenhum lote entrou em marco novo. %s", resumo)
            NotificacaoService._registrar_job_log(
                "verificar_vencimentos", sucesso=True,
                detalhe=f"Nenhum aviso novo (já avisados={resumo['ignorados']}).")
            return resumo

        ok, erro = NotificacaoService._enviar_consolidado_vencimento(pendentes)
        agora = datetime.utcnow()
        NotificacaoService._registrar_notificacoes_em_lote([
            NotificacaoLog(lote_id=d["id"], tipo_alerta=d["tipo"], enviado_em=agora,
                           sucesso=ok, erro_msg=erro)
            for d in pendentes
        ])
        resumo["enviados" if ok else "erros"] = len(pendentes)
        logger.info("verificar_vencimentos: %s", resumo)
        NotificacaoService._registrar_job_log(
            "verificar_vencimentos", sucesso=ok,
            detalhe=f"lotes={len(pendentes)} enviado={ok}" + (f" erro={erro}" if erro else ""))
        return resumo

    @staticmethod
    def _marco_do_lote(dias_restantes: int) -> tuple[int, TipoAlertaEnum]:
        """Marco mais urgente que o lote já atingiu (7 antes de 15, 15 antes de 30)."""
        for dias_marco, tipo in NotificacaoService._MARCOS:
            if dias_restantes <= dias_marco:
                return dias_marco, tipo
        raise ValueError(f"{dias_restantes} dias: fora dos marcos de vencimento.")

    @staticmethod
    def alertar_lotes_vencidos() -> dict:
        """
        RF-22 — Envia e-mail diário consolidado com todos os lotes vencidos em estoque.
        Só envia se existirem lotes vencidos.

        Retorna resumo: {"lotes_vencidos": int, "enviado": bool}
        """
        hoje = date.today()
        resumo = {"lotes_vencidos": 0, "enviado": False}

        try:
            with get_read_session() as s:
                lotes = (
                    s.query(Lote)
                    .join(Produto)
                    .filter(
                        Lote.quantidade_atual > 0,
                        Lote.data_vencimento < hoje,
                        Produto.ativo == True,
                        Lote.data_vencimento.isnot(None)
                    )
                    .order_by(Lote.data_vencimento.asc())
                    .all()
                )
                dados_lotes = [
                    {
                        "produto_nome":    l.produto.nome,
                        "num_lote":        l.num_lote,
                        "data_vencimento": l.data_vencimento,
                        "quantidade":      l.quantidade_atual,
                        "id":              l.id,
                    }
                    for l in lotes
                ]
        except Exception as exc:
            logger.error("Erro ao consultar lotes vencidos: %s", exc)
            NotificacaoService._registrar_job_log(
                "alertar_lotes_vencidos", sucesso=False, detalhe=str(exc))
            return resumo

        resumo["lotes_vencidos"] = len(dados_lotes)
        if resumo["lotes_vencidos"] == 0:
            logger.info("alertar_lotes_vencidos: nenhum lote vencido em estoque.")
            NotificacaoService._registrar_job_log(
                "alertar_lotes_vencidos", sucesso=True,
                detalhe="Nenhum lote vencido.")
            
            return resumo

        # Uma vez por dia: se o consolidado já saiu hoje (outra estação ou
        # execução manual), não envia de novo.
        if NotificacaoService._vencidos_enviado_hoje():
            logger.info("alertar_lotes_vencidos: consolidado já enviado hoje.")
            NotificacaoService._registrar_job_log(
                "alertar_lotes_vencidos", sucesso=True,
                detalhe=f"Já enviado hoje (lotes={len(dados_lotes)}).")
            return resumo

        tipo = TipoAlertaEnum.vencido
        ok, erro = NotificacaoService._enviar_consolidado_vencidos(dados_lotes)
        # Registra um log por lote — grava tudo numa única transação.
        agora = datetime.utcnow()
        registros = [
            NotificacaoLog(
                lote_id     = d["id"],
                tipo_alerta = tipo,
                enviado_em  = agora,
                sucesso     = ok,
                erro_msg    = erro,
            )
            for d in dados_lotes
        ]
        NotificacaoService._registrar_notificacoes_em_lote(registros)

        resumo["enviado"] = ok
        logger.info("alertar_lotes_vencidos: %d lote(s), enviado=%s", len(dados_lotes), ok)
        NotificacaoService._registrar_job_log(
            "alertar_lotes_vencidos", sucesso=ok,
            detalhe=f"lotes={len(dados_lotes)} enviado={ok}" + (f" erro={erro}" if erro else ""))
        return resumo

    @staticmethod
    def alertar_estoque_baixo(produto_id: int) -> bool:
        """
        RF-13, RN-03 — Dispara alerta imediato de estoque baixo após retirada.
        Chamado por EstoqueService.registrar_retirada() quando retorna True.

        Retorna True se o e-mail foi enviado com sucesso.
        """
        try:
            with get_read_session() as s:
                produto = s.get(Produto, produto_id)
                if produto is None:
                    logger.warning("alertar_estoque_baixo: produto %s não encontrado.", produto_id)
                    return False
                saldo = sum(
                    l.quantidade_atual for l in produto.lotes
                    if l.quantidade_atual > 0
                )
                dados = {
                    "produto_nome":    produto.nome,
                    "estoque_minimo":  produto.estoque_minimo,
                    "saldo_atual":     saldo,
                }
        except Exception as exc:
            logger.error("Erro ao consultar produto %s para alerta: %s", produto_id, exc)
            return False

        ok, erro = NotificacaoService._enviar_alerta_estoque_baixo(dados)

        # Registra em notificacao_log usando lote mais antigo com saldo como referência
        try:
            with get_read_session() as s:
                lote_ref = (
                    s.query(Lote)
                    .filter(
                        Lote.produto_id == produto_id,
                        Lote.quantidade_atual > 0,
                    )
                    .order_by(Lote.data_vencimento.asc())
                    .first()
                )
                if lote_ref:
                    NotificacaoService._registrar_notificacao(
                        lote_ref.id, TipoAlertaEnum.estoque_baixo,
                        sucesso=ok, erro_msg=erro)
        except Exception as exc:
            logger.error("Erro ao registrar log de estoque baixo: %s", exc)

        return ok

    # ─────────────────────────────────────────────────────────────────────────
    # Controle de duplicidade
    # ─────────────────────────────────────────────────────────────────────────

    @staticmethod
    def _inicio_do_dia_utc(dia: date) -> datetime:
        """Meia-noite de Brasília do dia, em UTC sem fuso (o banco guarda UTC)."""
        return (datetime.combine(dia, time.min, tzinfo=BRASILIA)
                .astimezone(UTC).replace(tzinfo=None))

    @staticmethod
    def _marcos_ja_avisados(lote_ids: list[int]) -> set[tuple[int, TipoAlertaEnum]]:
        """(lote, marco) com aviso enviado com sucesso, em qualquer data."""
        if not lote_ids:
            return set()
        tipos = [tipo for _, tipo in NotificacaoService._MARCOS]
        try:
            with get_read_session() as s:
                linhas = (
                    s.query(NotificacaoLog.lote_id, NotificacaoLog.tipo_alerta)
                    .filter(
                        NotificacaoLog.lote_id.in_(lote_ids),
                        NotificacaoLog.tipo_alerta.in_(tipos),
                        NotificacaoLog.sucesso == True,
                    )
                    .distinct()
                    .all()
                )
                return {(lote_id, tipo) for lote_id, tipo in linhas}
        except Exception as exc:
            logger.error("Erro ao verificar duplicidade de notificações: %s", exc)
            return set()   # Em caso de erro, permite o envio (preferência segura)

    @staticmethod
    def _vencidos_enviado_hoje() -> bool:
        """O consolidado de vencidos já saiu com sucesso hoje (dia de Brasília)?"""
        try:
            with get_read_session() as s:
                existe = (
                    s.query(NotificacaoLog.id)
                    .filter(
                        NotificacaoLog.tipo_alerta == TipoAlertaEnum.vencido,
                        NotificacaoLog.sucesso == True,
                        NotificacaoLog.enviado_em >= NotificacaoService._inicio_do_dia_utc(date.today()),
                    )
                    .first()
                )
                return existe is not None
        except Exception as exc:
            logger.error("Erro ao verificar envio de vencidos de hoje: %s", exc)
            return False   # Em caso de erro, permite o envio (preferência segura)

    # ─────────────────────────────────────────────────────────────────────────
    # Montagem e envio de e-mails
    # ─────────────────────────────────────────────────────────────────────────

    @staticmethod
    def _enviar_consolidado_vencimento(lotes: list[dict]) -> tuple[bool, str | None]:
        """Monta e envia o e-mail do dia com os lotes que entraram em marco."""
        assunto = (f"SCE ⚠ {len(lotes)} lote(s) próximo(s) do vencimento — "
                   f"{date.today().strftime('%d/%m/%Y')}")
        corpo = _html_consolidado_vencimento(lotes)
        try:
            GmailClient.enviar(assunto=assunto, corpo_html=corpo)
            logger.info("Alerta consolidado de vencimento enviado: %d lote(s).", len(lotes))
            return True, None
        except Exception as exc:
            logger.error("Falha ao enviar alerta consolidado de vencimento: %s", exc)
            return False, str(exc)[:255]

    @staticmethod
    def _enviar_consolidado_vencidos(dados_lotes: list[dict]) -> tuple[bool, str | None]:
        """Monta e envia e-mail consolidado com todos os lotes vencidos."""
        assunto = f"SCE 🔴 {len(dados_lotes)} lote(s) VENCIDO(S) em estoque — {date.today().strftime('%d/%m/%Y')}"
        corpo = _html_consolidado_vencidos(dados_lotes)
        try:
            GmailClient.enviar(assunto=assunto, corpo_html=corpo)
            logger.info("Alerta consolidado de vencidos enviado: %d lote(s).", len(dados_lotes))
            return True, None
        except Exception as exc:
            logger.error("Falha ao enviar alerta consolidado de vencidos: %s", exc)
            return False, str(exc)[:255]

    @staticmethod
    def _enviar_alerta_estoque_baixo(dados: dict) -> tuple[bool, str | None]:
        """Monta e envia e-mail de alerta de estoque baixo."""
        assunto = f"SCE ⚠ Estoque baixo — {dados['produto_nome']}"
        corpo = _html_estoque_baixo(
            produto_nome   = dados["produto_nome"],
            saldo_atual    = dados["saldo_atual"],
            estoque_minimo = dados["estoque_minimo"],
        )
        try:
            GmailClient.enviar(assunto=assunto, corpo_html=corpo)
            logger.info("Alerta de estoque baixo enviado: %s", dados["produto_nome"])
            return True, None
        except Exception as exc:
            logger.error("Falha ao enviar alerta de estoque baixo: %s", exc)
            return False, str(exc)[:255]

    # ─────────────────────────────────────────────────────────────────────────
    # Persistência em log
    # ─────────────────────────────────────────────────────────────────────────

    @staticmethod
    def _registrar_notificacao(
        lote_id: int,
        tipo_alerta: TipoAlertaEnum,
        sucesso: bool,
        erro_msg: str | None = None,
    ) -> None:
        """Insere registro em notificacao_log."""
        try:
            with get_session() as s:
                s.add(NotificacaoLog(
                    lote_id     = lote_id,
                    tipo_alerta = tipo_alerta,
                    enviado_em  = datetime.utcnow(),
                    sucesso     = sucesso,
                    erro_msg    = erro_msg,
                ))
        except Exception as exc:
            logger.error("Erro ao registrar notificacao_log: %s", exc)

    @staticmethod
    def _registrar_notificacoes_em_lote(registros: list[NotificacaoLog]) -> None:
        """Insere vários registros de notificacao_log numa única transação."""
        if not registros:
            return
        try:
            with get_session() as s:
                s.add_all(registros)
        except Exception as exc:
            logger.error("Erro ao registrar notificacao_log em lote: %s", exc)

    @staticmethod
    def _registrar_job_log(
        job_nome: str, sucesso: bool, detalhe: str | None = None
    ) -> None:
        """Insere registro em job_log (rastreabilidade do scheduler)."""
        try:
            with get_session() as s:
                s.add(JobLog(
                    job_nome     = job_nome,
                    executado_em = datetime.utcnow(),
                    sucesso      = sucesso,
                    detalhe      = (detalhe or "")[:255],
                ))
        except Exception as exc:
            logger.error("Erro ao registrar job_log: %s", exc)

    #__________ Leitura para telas (T-18/T-19) ___________________________________________
    @staticmethod
    def listar_notificacoes_no_periodo(inicio: datetime, fim: datetime, limite: int = 200) -> list[NotificacaoLog]:
        with get_read_session() as s:
            itens = (s.query(NotificacaoLog)
                     .options(joinedload(NotificacaoLog.lote).joinedload(Lote.produto))
                     .filter(NotificacaoLog.enviado_em.between(inicio, fim))
                     .order_by(NotificacaoLog.enviado_em.desc())
                     .limit(limite)
                     .all())
            s.expunge_all()
            return itens

    @staticmethod
    def listar_job_logs_no_periodo(inicio: datetime, fim: datetime, limite: int = 100) -> list[JobLog]:
        return JobLogRepo.listar_no_periodo(inicio, fim, limite)

    @staticmethod
    def listar_job_logs_por_nome(job_nome: str, limite: int = 10) -> list[JobLog]:
        return JobLogRepo.listar_por_job(job_nome, limite)


# ─────────────────────────────────────────────────────────────────────────────
# Templates HTML dos e-mails
# ─────────────────────────────────────────────────────────────────────────────

_HTML_BASE = """\
<!DOCTYPE html>
<html lang="pt-BR">
<head><meta charset="utf-8">
<style>
  body  {{ font-family: Arial, sans-serif; background:#F2F1ED; margin:0; padding:20px; }}
  .card {{ background:#ffffff; border-radius:8px; padding:24px 28px;
           max-width:560px; margin:0 auto; border:1px solid #E8E6DE; }}
  .hdr  {{ background:{cor_hdr}; color:#fff; border-radius:6px;
           padding:14px 20px; margin-bottom:20px; }}
  .hdr h2 {{ margin:0; font-size:16px; }}
  .hdr p  {{ margin:4px 0 0; font-size:12px; opacity:.85; }}
  table {{ width:100%; border-collapse:collapse; margin:14px 0; }}
  th    {{ background:#F2F1ED; text-align:left; padding:7px 10px;
           font-size:11px; color:#5F5E5A; text-transform:uppercase; }}
  td    {{ padding:7px 10px; font-size:13px; color:#3d3d3a;
           border-bottom:1px solid #F5F4F0; }}
  .badge {{ display:inline-block; padding:2px 10px; border-radius:10px;
            font-size:11px; font-weight:bold; }}
  .rodape {{ font-size:11px; color:#888780; margin-top:20px; text-align:center; }}
</style>
</head>
<body><div class="card">{conteudo}</div></body>
</html>
"""


def _html_consolidado_vencimento(lotes: list[dict]) -> str:
    """E-mail do dia: lotes que entraram num marco, agrupados do mais urgente."""
    secoes = []
    for dias_marco, _ in NotificacaoService._MARCOS:
        do_marco = [d for d in lotes if d["marco"] == dias_marco]
        if not do_marco:
            continue
        urgente = dias_marco <= 7
        cor, fundo = ("#A32D2D", "#FCEBEB") if urgente else ("#854F0B", "#FAEEDA")
        linhas = "".join(
            f"<tr>"
            f"<td>{d['produto_nome']}</td>"
            f"<td>{d['num_lote']}</td>"
            f"<td>{d['data_vencimento'].strftime('%d/%m/%Y')}</td>"
            f"<td><span class=\"badge\" style=\"background:{fundo};color:{cor}\">"
            f"{d['dias_restantes']} dia(s)</span></td>"
            f"<td>{d['quantidade']}</td>"
            f"</tr>"
            for d in do_marco
        )
        secoes.append(f"""
    <h3 style="font-size:14px;color:{cor};margin:18px 0 4px">
      Vencem em até {dias_marco} dias ({len(do_marco)} lote(s))</h3>
    <table>
      <tr><th>Produto</th><th>Lote</th><th>Vencimento</th><th>Faltam</th><th>Qtd</th></tr>
      {linhas}
    </table>""")
    mais_urgente = min(d["marco"] for d in lotes)
    cor_hdr = "#A32D2D" if mais_urgente <= 7 else "#BA7517"
    conteudo = f"""
    <div class="hdr" style="background:{cor_hdr}">
      <h2>⚠ Lotes próximos do vencimento</h2>
      <p>SCE — Sistema de Controle de Estoque · {date.today().strftime('%d/%m/%Y')}</p>
    </div>
    <p><strong>{len(lotes)} lote(s)</strong> entraram hoje num marco de vencimento
       (30, 15 ou 7 dias). Cada lote é avisado uma vez por marco.</p>
    {"".join(secoes)}
    <p>Providencie a utilização ou descarte conforme protocolo.</p>
    <p class="rodape">E-mail automático gerado pelo SCE. Verifique o dashboard T-22 para detalhes.</p>
    """
    return _HTML_BASE.format(cor_hdr=cor_hdr, conteudo=conteudo)


def _html_consolidado_vencidos(dados_lotes: list[dict]) -> str:
    linhas = "".join(
        f"<tr>"
        f"<td>{d['produto_nome']}</td>"
        f"<td>{d['num_lote']}</td>"
        f"<td>{d['data_vencimento'].strftime('%d/%m/%Y')}</td>"
        f"<td>{(date.today() - d['data_vencimento']).days}d</td>"
        f"<td>{d['quantidade']}</td>"
        f"</tr>"
        for d in dados_lotes
    )
    conteudo = f"""
    <div class="hdr" style="background:#A32D2D">
      <h2>🔴 Lotes Vencidos em Estoque</h2>
      <p>SCE — Sistema de Controle de Estoque · {date.today().strftime('%d/%m/%Y')}</p>
    </div>
    <p><strong>{len(dados_lotes)} lote(s) com data de vencimento ultrapassada</strong>
       ainda possuem saldo em estoque. Ação imediata necessária.</p>
    <table>
      <tr>
        <th>Produto</th><th>Lote</th><th>Vencimento</th>
        <th>Há quanto tempo</th><th>Qtd</th>
      </tr>
      {linhas}
    </table>
    <p>Proceda com a baixa ou descarte conforme protocolo da clínica.</p>
    <p class="rodape">E-mail automático gerado pelo SCE. Verifique o dashboard T-22 para detalhes.</p>
    """
    return _HTML_BASE.format(cor_hdr="#A32D2D", conteudo=conteudo)


def _html_estoque_baixo(
    produto_nome: str, saldo_atual: int, estoque_minimo: int
) -> str:
    conteudo = f"""
    <div class="hdr" style="background:#BA7517">
      <h2>⚠ Estoque Baixo</h2>
      <p>SCE — Sistema de Controle de Estoque</p>
    </div>
    <p>O produto abaixo atingiu ou ficou abaixo do estoque mínimo configurado:</p>
    <table>
      <tr><th>Produto</th><td><strong>{produto_nome}</strong></td></tr>
      <tr><th>Saldo atual</th>
          <td><span class="badge" style="background:#FAEEDA;color:#854F0B">
            {saldo_atual} unidade(s)
          </span></td></tr>
      <tr><th>Estoque mínimo</th><td>{estoque_minimo} unidade(s)</td></tr>
    </table>
    <p>Providencie a reposição do estoque.</p>
    <p class="rodape">E-mail automático gerado pelo SCE em {date.today().strftime('%d/%m/%Y')}.</p>
    """
    return _HTML_BASE.format(cor_hdr="#BA7517", conteudo=conteudo)