"""
Modulo_04_notificacoes · scheduler.py
Sprint 5 — Scheduler APScheduler: job diário de notificações.

Design (conforme DAS 5.2):
  - BackgroundScheduler in-process, sem daemon externo.
  - Um único job diário 'notificacoes_diarias' que executa:
      1. verificar_vencimentos()   (RF-10, RF-11, RF-12)
      2. alertar_lotes_vencidos()  (RF-22)
  - Horário configurável via tabela configuracao (chave 'notif_horario').
  - Falha em qualquer alerta individual não interrompe os demais.
  - job_log registra cada execução (sucesso ou falha).

Várias estações (o agendador roda em cada SCE aberto):
  - Cada job roda sob uma trava do MySQL (trava_global): se outra estação
    já está executando, esta desiste na hora.
  - Antes de executar, confere no job_log se o job já rodou hoje com
    sucesso (dia de Brasília); se sim, não repete.
  - Ao abrir, a estação recupera o que ficou para trás no dia: se o
    horário já passou e ninguém executou (nenhum SCE aberto na hora),
    executa agora. Só o próprio dia — o que não rodou em dias anteriores
    (ex.: relatório semanal de segunda aberto só na terça) não é recuperado.

Uso em main.py / app.py:
    from Modulo_04_notificacoes.scheduler import NotificacaoScheduler
    scheduler = NotificacaoScheduler()
    scheduler.iniciar()          # chamado uma vez no startup
    ...
    scheduler.parar()            # chamado no shutdown da aplicação
"""
import logging
from datetime import datetime, date, time, timedelta

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger
from fuso_horario import BRASILIA, hoje_brasilia, inicio_do_dia_utc
from Modulo_04_notificacoes import NotificacaoService
from Modulo_04_notificacoes.job_log_repo import JobLogRepo
from Modulo_06_dados import (
    get_read_session, Configuracao, RelatorioAgendamento, trava_global,
)

logger = logging.getLogger(__name__)

_JOB_ID = "notificacoes_diarias"
_ATRASO_RECUPERACAO_S = 30      # espera a abertura do app antes de recuperar o dia
_TOLERANCIA_ATRASO_S = 3600     # job que acorda atrasado (máquina suspensa) ainda roda


class NotificacaoScheduler:
    """
    Encapsula o BackgroundScheduler do APScheduler para o job de notificações.
    Instanciar uma única vez e manter referência viva enquanto o app rodar.
    """

    def __init__(self):
        self._scheduler = BackgroundScheduler(timezone="America/Sao_Paulo")
        self._iniciado = False

    # ── Ciclo de vida ──────────────────────────────────────────────────────

    def iniciar(self):
        if self._scheduler.running:
            return

        # 1. Adiciona o Job diário de Notificações Vitais (lotes vencendo/vencidos)
        h, m = self._ler_horario_configurado()
        self._registrar_job(h, m)
        
        # 2. Varre o banco e adiciona os jobs dos Relatórios configurados
        self.atualizar_relatorios_em_tempo_real()

        # 3. Recupera o que ficou para trás hoje (nenhum SCE aberto no horário)
        self._scheduler.add_job(
            _recuperar_execucoes_do_dia,
            DateTrigger(run_date=datetime.now(BRASILIA) + timedelta(seconds=_ATRASO_RECUPERACAO_S)),
            id="recuperar_execucoes_do_dia",
            replace_existing=True,
        )

        self._scheduler.start()
        self._iniciado = True
        logger.info("Scheduler iniciado com sucesso.")

    def atualizar_relatorios_em_tempo_real(self):
        """Lê a tabela relatorio_agendamento e cria jobs estritamente nos dias necessários."""
        try:
            from Modulo_06_dados import get_read_session, RelatorioAgendamento
            with get_read_session() as s:
                agendamentos = s.query(RelatorioAgendamento).all()
                
                for ag in agendamentos:
                    job_id = f"relatorio_{ag.tipo_relatorio.value}"
                    
                    # Se está desabilitado, removemos do scheduler. Ele NUNCA vai acordar.
                    if not ag.habilitado:
                        if self._scheduler.get_job(job_id):
                            self._scheduler.remove_job(job_id)
                        continue
                        
                    hora = ag.horario.hour
                    minuto = ag.horario.minute
                    
                    if ag.periodicidade.value == "diario":
                        # Acorda todo dia no horário marcado
                        trigger = CronTrigger(hour=hora, minute=minuto)
                        
                    elif ag.periodicidade.value == "semanal":
                        # Acorda APENAS nas Segundas-feiras (mon) no horário marcado
                        trigger = CronTrigger(day_of_week='mon', hour=hora, minute=minuto)
                        
                    elif ag.periodicidade.value == "mensal":
                        # Acorda APENAS no dia 1º de cada mês no horário marcado
                        trigger = CronTrigger(day='1', hour=hora, minute=minuto)
                        
                    else:
                        continue

                    # Adiciona ou atualiza o Job no motor do APScheduler
                    self._scheduler.add_job(
                        _executar_job_relatorio,
                        trigger,
                        args=[ag.tipo_relatorio.value],
                        id=job_id,
                        replace_existing=True,
                        coalesce=True,
                        misfire_grace_time=_TOLERANCIA_ATRASO_S,
                    )
                    
            logger.info("⏰ APScheduler otimizado: Relatórios agendados apenas para os dias úteis.")
        except Exception as exc:
            logger.error(f"Erro ao otimizar agendamentos no scheduler: {exc}")


    def parar(self) -> None:
        """Para o scheduler graciosamente no encerramento da aplicação."""
        if self._iniciado:
            self._scheduler.shutdown(wait=False)
            self._iniciado = False
            logger.info("NotificacaoScheduler encerrado.")

    def reconfigurar_horario(self, hora: int, minuto: int) -> None:
        """
        Atualiza o horário do job sem reiniciar o scheduler.
        Chamado por T-20 (configuração de agendamento — Sprint 6).
        """
        if not self._iniciado:
            return
        self._registrar_job(hora, minuto)
        logger.info(
            "Horário do job de notificações reconfigurado para %02d:%02d.", hora, minuto)

    def executar_agora(self) -> None:
        """
        Executa o job imediatamente (fora do horário agendado).
        Útil para TI testar as notificações via T-20.
        """
        logger.info("Execução manual do job de notificações iniciada.")
        _executar_job_notificacoes(manual=True)

    # ── Internos ───────────────────────────────────────────────────────────

    def _registrar_job(self, hora: int, minuto: int) -> None:
        """Adiciona ou substitui o job cron no scheduler."""
        self._scheduler.add_job(
            func         = _executar_job_notificacoes,
            trigger      = CronTrigger(hour=hora, minute=minuto),
            id           = _JOB_ID,
            replace_existing = True,
            coalesce     = True,
            misfire_grace_time = _TOLERANCIA_ATRASO_S,   # tolera até 1h de atraso (RN-02)
        )

    @staticmethod
    def _ler_horario_configurado() -> tuple[int, int]:
        """
        Lê 'notif_horario' da tabela configuracao (formato 'HH:MM').
        Retorna (hora, minuto). Padrão: (7, 0).
        """
        try:
            with get_read_session() as s:
                cfg = s.query(Configuracao).filter_by(chave="notif_horario").first()
                if cfg and cfg.valor:
                    partes = cfg.valor.strip().split(":")
                    return int(partes[0]), int(partes[1])
        except Exception as exc:
            logger.warning("Erro ao ler horário de notificações: %s — usando 07:00.", exc)
        return 7, 0


# ── Função executada pelo APScheduler (fora da classe para evitar referência) ──

def _executado_hoje(job_nome: str) -> bool:
    """O job já rodou com sucesso hoje (dia de Brasília), nesta ou noutra estação?"""
    return JobLogRepo.executou_com_sucesso_desde(job_nome, inicio_do_dia_utc(hoje_brasilia()))


def _executar_job_notificacoes(manual: bool = False) -> None:
    """
    Corpo do job diário. Sob trava entre estações; fora da execução manual
    (TI testando), não repete se já rodou hoje.
    """
    with trava_global(f"sce_{_JOB_ID}") as minha:
        if not minha:
            logger.info("Job de notificações: outra estação está executando; esta desiste.")
            return
        if not manual and _executado_hoje(_JOB_ID):
            logger.info("Job de notificações: já executado hoje; nada a fazer.")
            return

        logger.info("=== Job notificações diárias iniciado ===")
        inicio = datetime.utcnow()
        sucesso = True

        # 1. Alertas de vencimento próximo (marcos de 30, 15 e 7 dias)
        try:
            resumo_venc = NotificacaoService.verificar_vencimentos()
            logger.info("Vencimentos: %s", resumo_venc)
        except Exception as exc:
            sucesso = False
            logger.error("Erro inesperado em verificar_vencimentos: %s", exc)

        # 2. Alerta consolidado de lotes vencidos (RF-22)
        try:
            resumo_vencidos = NotificacaoService.alertar_lotes_vencidos()
            logger.info("Vencidos: %s", resumo_vencidos)
        except Exception as exc:
            sucesso = False
            logger.error("Erro inesperado em alertar_lotes_vencidos: %s", exc)

        duracao = (datetime.utcnow() - inicio).total_seconds()
        # Marca do dia: com sucesso, as outras estações não repetem hoje. Com
        # falha, a recuperação da próxima abertura tenta de novo (os próprios
        # alertas não reenviam o que já saiu).
        JobLogRepo.registrar(_JOB_ID, sucesso, f"{'manual' if manual else 'agendado'} {duracao:.1f}s")
        logger.info("=== Job notificações diárias concluído em %.1fs ===", duracao)


def _vence_hoje(periodicidade: str, dia: date) -> bool:
    """O relatório tem envio marcado para `dia` (mesma regra dos CronTrigger)?"""
    if periodicidade == "diario":
        return True
    if periodicidade == "semanal":
        return dia.weekday() == 0      # segunda-feira
    if periodicidade == "mensal":
        return dia.day == 1
    return False


def _recuperar_execucoes_do_dia() -> None:
    """
    Ao abrir o SCE: executa o que já devia ter rodado hoje e não rodou em
    nenhuma estação. Cada job confere trava e job_log, então não duplica.
    """
    agora = datetime.now(BRASILIA)
    hoje = agora.date()
    try:
        h, m = NotificacaoScheduler._ler_horario_configurado()
        if agora.time() >= time(h, m) and not _executado_hoje(_JOB_ID):
            logger.info("Recuperação: notificações de hoje não executadas; executando agora.")
            _executar_job_notificacoes()
    except Exception as exc:
        logger.error("Recuperação das notificações falhou: %s", exc)

    try:
        with get_read_session() as s:
            pendentes = [
                ag.tipo_relatorio.value
                for ag in s.query(RelatorioAgendamento).all()
                if ag.habilitado and ag.horario is not None
                and _vence_hoje(ag.periodicidade.value, hoje)
                and agora.time() >= ag.horario
            ]
    except Exception as exc:
        logger.error("Recuperação dos relatórios falhou ao ler agendamentos: %s", exc)
        return
    for tipo in pendentes:
        if not _executado_hoje(f"relatorio_{tipo}"):
            logger.info("Recuperação: relatório %s de hoje não enviado; enviando agora.", tipo)
            _executar_job_relatorio(tipo)


def _executar_job_relatorio(tipo_relatorio_str: str) -> None:
    """
    Disparado pelo APScheduler no dia/horário do agendamento (ou pela
    recuperação ao abrir). Sob trava entre estações e uma vez por dia.
    Importação local: Modulo_03_relatorios importa GmailClient de
    Modulo_04_notificacoes, e Modulo_04_notificacoes/__init__.py importa este
    módulo — import no topo do arquivo criaria import circular.
    """
    from Modulo_03_relatorios import RelatorioService

    job_nome = f"relatorio_{tipo_relatorio_str}"
    with trava_global(f"sce_{job_nome}") as minha:
        if not minha:
            logger.info("Relatório %s: outra estação está enviando; esta desiste.", tipo_relatorio_str)
            return
        if _executado_hoje(job_nome):
            logger.info("Relatório %s: já enviado hoje; nada a fazer.", tipo_relatorio_str)
            return

        try:
            with get_read_session() as s:
                ag = s.query(RelatorioAgendamento).filter_by(tipo_relatorio=tipo_relatorio_str).first()
                habilitado = bool(ag and ag.habilitado)
                periodicidade = ag.periodicidade.value if ag else None
        except Exception as exc:
            logger.error("Relatório %s: erro ao ler o agendamento: %s", tipo_relatorio_str, exc)
            return

        # Última checagem de segurança
        if not habilitado:
            logger.info("Relatório %s foi desabilitado. Abortando envio.", tipo_relatorio_str)
            return

        logger.info("=== Iniciando job de envio do relatório: %s ===", tipo_relatorio_str)
        fim = date.today()
        if periodicidade == "diario":
            ini = fim - timedelta(days=1)
        elif periodicidade == "mensal":
            ini = fim - timedelta(days=30)
        else:  # Semanal ou default
            ini = fim - timedelta(days=7)
        try:
            # Cada gerar_e_enviar_* atualiza ultimo_envio (UTC) quando o envio dá certo.
            if tipo_relatorio_str == "movimentacao":
                RelatorioService.gerar_e_enviar_movimentacao(ini, fim)
            elif tipo_relatorio_str == "estoque_atual":
                RelatorioService.gerar_e_enviar_estoque_atual()
            elif tipo_relatorio_str == "a_vencer":
                RelatorioService.gerar_e_enviar_a_vencer()
            elif tipo_relatorio_str == "lotes_vencidos":
                RelatorioService.gerar_e_enviar_lotes_vencidos()
        except Exception as exc:
            logger.error("Erro ao gerar/enviar relatório '%s': %s", tipo_relatorio_str, exc)
            JobLogRepo.registrar(job_nome, False, str(exc))
            return

        JobLogRepo.registrar(job_nome, True, f"periodicidade={periodicidade}")
        logger.info("Relatório %s enviado com sucesso.", tipo_relatorio_str)
