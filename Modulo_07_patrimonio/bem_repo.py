"""
MOD-07 · Modulo_07_patrimonio · bem_repo.py
Repositório de bens patrimoniais e movimentações — acesso via MOD-06.
"""
import logging
from datetime import date, datetime

from sqlalchemy import func, or_
from sqlalchemy.orm import joinedload

from Modulo_06_dados import (
    get_session, get_read_session,
    BemPatrimonial, Localizacao, MovimentacaoBem, BaixaBem, ManutencaoBem,
    SituacaoBemEnum, TipoMovimentacaoBemEnum, MotivoBaixaEnum,
)
from .dto import FiltroBens, DadosBem

logger = logging.getLogger(__name__)

# Prefixo do registro de manutenção gravado pelo retorno de manutenção externa
# — a linha do tempo da T-25 já mostra o retorno pela movimentação.
PREFIXO_RETORNO = "Retorno de manutenção externa: "

# Situações que contam como patrimônio ativo nas listagens e relatórios.
_SITUACOES_ATIVAS = (SituacaoBemEnum.ativo, SituacaoBemEnum.em_manutencao)


class BemRepo:

    @staticmethod
    def listar(filtro: FiltroBens | None = None) -> list[BemPatrimonial]:
        filtro = filtro or FiltroBens()
        with get_read_session() as s:
            q = s.query(BemPatrimonial).options(joinedload(BemPatrimonial.localizacao))

            if filtro.texto:
                alvo = f"%{filtro.texto.strip()}%"
                q = q.filter(or_(
                    BemPatrimonial.tombo.ilike(alvo),
                    BemPatrimonial.descricao.ilike(alvo),
                ))
            if filtro.localizacao_id is not None:
                q = q.filter(BemPatrimonial.localizacao_id == filtro.localizacao_id)
            if filtro.localizacao_ids:
                q = q.filter(BemPatrimonial.localizacao_id.in_(filtro.localizacao_ids))
            if filtro.situacao:
                q = q.filter(BemPatrimonial.situacao == SituacaoBemEnum(filtro.situacao))
            elif filtro.apenas_ativos:
                # Em manutenção continua sendo patrimônio ativo — só está fora (migração 012).
                q = q.filter(BemPatrimonial.situacao.in_(_SITUACOES_ATIVAS))

            if filtro.ordenar_por == "localizacao":
                q = q.join(Localizacao).order_by(Localizacao.setor, Localizacao.sala)
            elif filtro.ordenar_por == "descricao":
                q = q.order_by(BemPatrimonial.descricao)
            else:
                q = q.order_by(BemPatrimonial.tombo)

            if filtro.limite:
                q = q.limit(filtro.limite)

            itens = q.all()
            s.expunge_all()
            return itens

    @staticmethod
    def buscar_por_id(id_: int) -> BemPatrimonial | None:
        with get_read_session() as s:
            obj = (s.query(BemPatrimonial)
                   .options(joinedload(BemPatrimonial.localizacao))
                   .filter(BemPatrimonial.id == id_)
                   .first())
            if obj:
                s.expunge(obj)
            return obj

    @staticmethod
    def buscar_por_tombo(tombo: str) -> BemPatrimonial | None:
        # Trim + case-insensitive: o tombo pode chegar de leitor de código de
        # barras ou digitação manual, com espaços/caixa inconsistentes.
        alvo = tombo.strip().lower()
        with get_read_session() as s:
            obj = (s.query(BemPatrimonial)
                   .options(joinedload(BemPatrimonial.localizacao))
                   .filter(func.lower(func.trim(BemPatrimonial.tombo)) == alvo)
                   .first())
            if obj:
                s.expunge(obj)
            return obj

    @staticmethod
    def criar(session, tombo: str, dados: DadosBem, usuario_id: int) -> BemPatrimonial:
        """
        Cria o bem e registra a movimentação de cadastro na MESMA sessão já
        aberta pelo chamador — participa da transação do TomboGenerator
        (SELECT ... FOR UPDATE em configuracao), não abre a própria.
        """
        bem = BemPatrimonial(
            tombo=tombo,
            descricao=dados.descricao,
            marca_modelo=dados.marca_modelo,
            data_aquisicao=dados.data_aquisicao,
            valor_aquisicao=dados.valor_aquisicao,
            nota_fiscal=dados.nota_fiscal,
            localizacao_id=dados.localizacao_id,
            observacao=dados.observacao,
            criado_por=usuario_id,
        )
        session.add(bem)
        session.flush()  # gera bem.id

        mov = MovimentacaoBem(
            bem_id=bem.id,
            tipo=TipoMovimentacaoBemEnum.cadastro,
            localizacao_destino_id=dados.localizacao_id,
            usuario_id=usuario_id,
            data_hora=datetime.utcnow(),
        )
        session.add(mov)
        session.flush()
        _ = bem.localizacao  # carrega o relacionamento antes de desanexar
        session.expunge(bem)
        return bem

    @staticmethod
    def atualizar(bem_id: int, dados: DadosBem) -> BemPatrimonial | None:
        # Só campos descritivos — localizacao_id nunca muda aqui (é transferir()).
        with get_session() as s:
            bem = s.get(BemPatrimonial, bem_id)
            if not bem:
                return None
            bem.descricao = dados.descricao
            bem.marca_modelo = dados.marca_modelo
            bem.data_aquisicao = dados.data_aquisicao
            bem.valor_aquisicao = dados.valor_aquisicao
            bem.nota_fiscal = dados.nota_fiscal
            bem.observacao = dados.observacao
            s.flush()
            _ = bem.localizacao
            s.expunge(bem)
            return bem

    @staticmethod
    def transferir(session, bem_id: int, localizacao_destino_id: int, motivo: str, usuario_id: int) -> BemPatrimonial | None:
        """
        Participa da MESMA sessão já aberta pelo chamador (mesmo padrão de
        criar/baixar) — permite ao service compor a transferência e o
        registro de log de auditoria (T-30) numa única transação.
        """
        bem = session.get(BemPatrimonial, bem_id)
        if not bem:
            return None
        origem_id = bem.localizacao_id
        bem.localizacao_id = localizacao_destino_id

        mov = MovimentacaoBem(
            bem_id=bem.id,
            tipo=TipoMovimentacaoBemEnum.transferencia,
            localizacao_origem_id=origem_id,
            localizacao_destino_id=localizacao_destino_id,
            motivo=motivo,
            usuario_id=usuario_id,
            data_hora=datetime.utcnow(),
        )
        session.add(mov)
        session.flush()
        session.expire(bem, ["localizacao"])  # recarrega para refletir o novo destino
        _ = bem.localizacao
        session.expunge(bem)
        return bem

    @staticmethod
    def baixar(
        session,
        bem_id: int,
        motivo: MotivoBaixaEnum,
        data_baixa: date,
        documento_id: int,
        usuario_id: int,
        documento: str | None = None,
        numero_mtr: str | None = None,
        numero_laudo: str | None = None,
        observacao: str | None = None,
    ) -> BemPatrimonial | None:
        """
        Participa da MESMA sessão já aberta pelo chamador — mesma transação
        de DocumentoBaixaRepo.criar (RNF-20/AD-22): sem baixa sem anexo, sem
        anexo órfão. `documento_id` já vem resolvido (o anexo é inserido
        antes, pelo serviço).
        """
        bem = session.get(BemPatrimonial, bem_id)
        if not bem:
            return None

        baixa = BaixaBem(
            bem_id=bem.id,
            motivo=motivo,
            documento=documento,
            numero_mtr=numero_mtr,
            numero_laudo=numero_laudo,
            documento_id=documento_id,
            data_baixa=data_baixa,
            observacao=observacao,
            usuario_id=usuario_id,
            registrado_em=datetime.utcnow(),
        )
        session.add(baixa)

        bem.situacao = SituacaoBemEnum.baixado

        mov = MovimentacaoBem(
            bem_id=bem.id,
            tipo=TipoMovimentacaoBemEnum.baixa,
            motivo=motivo.value,
            usuario_id=usuario_id,
            data_hora=datetime.utcnow(),
        )
        session.add(mov)
        session.flush()
        _ = bem.localizacao
        session.expunge(bem)
        return bem

    @staticmethod
    def registrar_saida_manutencao(session, bem_id: int, quando: datetime, comentario: str,
                                   usuario_id: int) -> BemPatrimonial | None:
        """
        Bem sai da clínica para manutenção (migração 012). Mesma sessão do
        chamador (o serviço grava o log na mesma transação). Append-only
        (RN-11): uma movimentação 'saida_manutencao' com origem = localização
        do bem; a localização vigente NÃO muda (RN-10) — é para onde ele volta.
        """
        bem = session.get(BemPatrimonial, bem_id)
        if not bem:
            return None
        bem.situacao = SituacaoBemEnum.em_manutencao
        session.add(MovimentacaoBem(
            bem_id=bem.id, tipo=TipoMovimentacaoBemEnum.saida_manutencao,
            localizacao_origem_id=bem.localizacao_id, motivo=comentario,
            usuario_id=usuario_id, data_hora=quando,
        ))
        session.flush()
        _ = bem.localizacao
        session.expunge(bem)
        return bem

    @staticmethod
    def registrar_retorno_manutencao(session, bem_id: int, quando: datetime, dia: date,
                                     comentario: str, usuario_id: int) -> BemPatrimonial | None:
        """
        Bem volta da manutenção: situação 'ativo', movimentação
        'retorno_manutencao' (destino = localização vigente) e o serviço
        entra no histórico de manutenção (manutencao_bem, RN-23) — assim a
        "última manutenção" e a T-29 passam a mostrá-lo.
        """
        bem = session.get(BemPatrimonial, bem_id)
        if not bem:
            return None
        bem.situacao = SituacaoBemEnum.ativo
        session.add(MovimentacaoBem(
            bem_id=bem.id, tipo=TipoMovimentacaoBemEnum.retorno_manutencao,
            localizacao_destino_id=bem.localizacao_id, motivo=comentario,
            usuario_id=usuario_id, data_hora=quando,
        ))
        session.add(ManutencaoBem(
            bem_id=bem.id, data_manutencao=dia,
            descricao=f"{PREFIXO_RETORNO}{comentario}"[:500],
            usuario_id=usuario_id, registrado_em=datetime.utcnow(),
        ))
        session.flush()
        _ = bem.localizacao
        session.expunge(bem)
        return bem

    @staticmethod
    def buscar_ultima_movimentacao(bem_id: int, tipo: TipoMovimentacaoBemEnum) -> MovimentacaoBem | None:
        """Movimentação mais recente do tipo dado (ex.: a saída em aberto, o último retorno)."""
        with get_read_session() as s:
            mov = (s.query(MovimentacaoBem)
                   .options(joinedload(MovimentacaoBem.usuario))
                   .filter(MovimentacaoBem.bem_id == bem_id, MovimentacaoBem.tipo == tipo)
                   .order_by(MovimentacaoBem.data_hora.desc(), MovimentacaoBem.id.desc())
                   .first())
            if mov:
                s.expunge(mov)
            return mov

    @staticmethod
    def buscar_saida_manutencao_aberta(bem_id: int) -> MovimentacaoBem | None:
        """Última saída para manutenção do bem — a que está em aberto quando situacao='em_manutencao'."""
        return BemRepo.buscar_ultima_movimentacao(bem_id, TipoMovimentacaoBemEnum.saida_manutencao)

    @staticmethod
    def buscar_baixa(bem_id: int) -> BaixaBem | None:
        """Dados da baixa (motivo, MTR, laudo etc.) de um bem já baixado — para exibição em T-25."""
        with get_read_session() as s:
            baixa = s.query(BaixaBem).filter_by(bem_id=bem_id).first()
            if baixa:
                s.expunge(baixa)
            return baixa

    @staticmethod
    def listar_com_ultima_manutencao(
        filtro: FiltroBens | None = None,
    ) -> list[tuple[BemPatrimonial, date | None]]:
        """
        Mesma filtragem de listar(), mas em par com a data da última
        manutenção — LEFT JOIN com MAX(data_manutencao) agrupado, consulta
        única (RNF-21/AD-24), sem subconsulta por linha.
        """
        filtro = filtro or FiltroBens()
        with get_read_session() as s:
            ultima = (
                s.query(
                    ManutencaoBem.bem_id.label("bem_id"),
                    func.max(ManutencaoBem.data_manutencao).label("ultima"),
                )
                .group_by(ManutencaoBem.bem_id)
                .subquery()
            )

            q = (s.query(BemPatrimonial, ultima.c.ultima)
                 .options(joinedload(BemPatrimonial.localizacao))
                 .outerjoin(ultima, ultima.c.bem_id == BemPatrimonial.id))

            if filtro.texto:
                alvo = f"%{filtro.texto.strip()}%"
                q = q.filter(or_(
                    BemPatrimonial.tombo.ilike(alvo),
                    BemPatrimonial.descricao.ilike(alvo),
                ))
            if filtro.localizacao_id is not None:
                q = q.filter(BemPatrimonial.localizacao_id == filtro.localizacao_id)
            if filtro.localizacao_ids:
                q = q.filter(BemPatrimonial.localizacao_id.in_(filtro.localizacao_ids))
            if filtro.situacao:
                q = q.filter(BemPatrimonial.situacao == SituacaoBemEnum(filtro.situacao))
            elif filtro.apenas_ativos:
                # Em manutenção continua sendo patrimônio ativo — só está fora (migração 012).
                q = q.filter(BemPatrimonial.situacao.in_(_SITUACOES_ATIVAS))

            q = q.order_by(BemPatrimonial.tombo)
            if filtro.limite:
                q = q.limit(filtro.limite)

            linhas = q.all()
            for bem, _ in linhas:
                s.expunge(bem)
            return [(bem, ultima_data) for bem, ultima_data in linhas]

    @staticmethod
    def historico(bem_id: int) -> list[MovimentacaoBem]:
        with get_read_session() as s:
            itens = (s.query(MovimentacaoBem)
                     .options(
                         joinedload(MovimentacaoBem.localizacao_origem),
                         joinedload(MovimentacaoBem.localizacao_destino),
                         joinedload(MovimentacaoBem.usuario),
                     )
                     .filter(MovimentacaoBem.bem_id == bem_id)
                     .order_by(MovimentacaoBem.data_hora)
                     .all())
            s.expunge_all()
            return itens

    @staticmethod
    def historico_movimentacao(
        data_ini: datetime, data_fim: datetime,
        localizacao_ids: list[int] | None = None,
    ) -> list[MovimentacaoBem]:
        """
        Movimentações de TODOS os bens num período (T-27, RF-35) — diferente
        de historico(bem_id), que já sabe de qual bem se trata, aqui é
        necessário carregar o próprio bem (joinedload) para o relatório saber
        de quem é cada linha. `localizacao_ids` casa origem OU destino em
        qualquer uma das localizações selecionadas (multi-seleção em T-27).
        """
        with get_read_session() as s:
            q = (s.query(MovimentacaoBem)
                 .options(
                     joinedload(MovimentacaoBem.bem),
                     joinedload(MovimentacaoBem.localizacao_origem),
                     joinedload(MovimentacaoBem.localizacao_destino),
                     joinedload(MovimentacaoBem.usuario),
                 )
                 .filter(MovimentacaoBem.data_hora.between(data_ini, data_fim)))
            if localizacao_ids:
                q = q.filter(or_(
                    MovimentacaoBem.localizacao_origem_id.in_(localizacao_ids),
                    MovimentacaoBem.localizacao_destino_id.in_(localizacao_ids),
                ))
            itens = q.order_by(MovimentacaoBem.data_hora).all()
            s.expunge_all()
            return itens

    @staticmethod
    def listar_baixas(data_ini: date, data_fim: date,
                      localizacao_ids: list[int] | None = None) -> list[BaixaBem]:
        """
        Baixas registradas num período (T-27, RF-35). `localizacao_ids`
        filtra pela localização ATUAL do bem (baixa não zera
        bem_patrimonial.localizacao_id — o bem continua "lotado" ali, só
        sai da situação ativa).
        """
        with get_read_session() as s:
            q = (s.query(BaixaBem)
                 .join(BemPatrimonial, BaixaBem.bem_id == BemPatrimonial.id)
                 .options(joinedload(BaixaBem.bem), joinedload(BaixaBem.usuario))
                 .filter(BaixaBem.data_baixa.between(data_ini, data_fim)))
            if localizacao_ids:
                q = q.filter(BemPatrimonial.localizacao_id.in_(localizacao_ids))
            itens = q.order_by(BaixaBem.data_baixa).all()
            s.expunge_all()
            return itens

    @staticmethod
    def marcar_etiqueta_impressa(bem_ids: list[int], quando: datetime) -> None:
        # RF-28/AP-07 — atualização em lote após gerar_etiquetas ter sucesso.
        # Não é movimentação (RN-11): emitir etiqueta não move nem altera o
        # bem, só registra que a identidade física foi impressa.
        if not bem_ids:
            return
        with get_session() as s:
            (s.query(BemPatrimonial)
             .filter(BemPatrimonial.id.in_(bem_ids))
             .update({BemPatrimonial.etiqueta_impressa_em: quando}, synchronize_session=False))
