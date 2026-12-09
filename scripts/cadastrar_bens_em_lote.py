"""
scripts/cadastrar_bens_em_lote.py
Utilitário administrativo (TI) — cadastra N cópias do mesmo item numa
localização (ex.: 20 bancos de plástico no depósito), sem repetir o
cadastro manual na T-24 um a um.

Não reimplementa a regra de cadastro: chama
`PatrimonioService.cadastrar_bem` uma vez por unidade, igual à T-24 —
cada bem recebe tombo próprio (RF-26, sequência com lock de linha),
grava movimentacao_bem tipo='cadastro' e passa pela mesma checagem de
permissão (acesso ao subsistema) que a tela usa. Cadastro é operação
aditiva e reversível por baixa — por isso, diferente de
mesclar_localizacoes.py, este script não exige "SIM" pra aplicar.

Uso:
    python scripts/cadastrar_bens_em_lote.py --listar-localizacoes
    python scripts/cadastrar_bens_em_lote.py --listar-usuarios
    python scripts/cadastrar_bens_em_lote.py --descricao "Banco plástico" \
        --localizacao-id 5 --quantidade 20 --usuario-id 3 --dry-run
    python scripts/cadastrar_bens_em_lote.py --descricao "Banco plástico" \
        --localizacao-id 5 --quantidade 20 --usuario-id 3
"""
import argparse
import logging
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from Modulo_06_dados import get_read_session, Localizacao, Usuario
from Modulo_07_patrimonio import PatrimonioService
from Modulo_07_patrimonio.dto import DadosBem
from Modulo_07_patrimonio.excecoes import (
    LocalizacaoNaoEncontradaError, TomboDuplicadoError,
)
from Modulo_07_patrimonio.autorizacao import resolver_usuario_autorizado
from Modulo_07_patrimonio.excecoes import PermissaoNegadaError

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
logger = logging.getLogger("cadastrar_bens_em_lote")

servico = PatrimonioService()


def listar_localizacoes() -> None:
    with get_read_session() as s:
        locs = s.query(Localizacao).order_by(Localizacao.setor, Localizacao.sala).all()
        print(f"{'id':>4}  {'ativo':5}  setor / sala")
        print("-" * 60)
        for loc in locs:
            print(f"{loc.id:>4}  {str(loc.ativo):5}  {loc.setor} / {loc.sala}")


def listar_usuarios() -> None:
    with get_read_session() as s:
        usuarios = s.query(Usuario).order_by(Usuario.nome).all()
        print(f"{'id':>4}  {'ativo':5}  {'perfil':8}  {'patrim.':7}  nome (login)")
        print("-" * 70)
        for u in usuarios:
            print(f"{u.id:>4}  {str(u.ativo):5}  {u.perfil.value:8}  "
                  f"{str(u.acesso_patrimonio):7}  {u.nome} ({u.login})")


def _validar_comuns(localizacao_id: int, usuario_id: int, quantidade: int) -> Localizacao:
    if quantidade < 1:
        print("Quantidade precisa ser pelo menos 1.")
        sys.exit(1)
    with get_read_session() as s:
        loc = s.get(Localizacao, localizacao_id)
        if not loc:
            raise LocalizacaoNaoEncontradaError(f"Localização {localizacao_id} não encontrada.")
        if not loc.ativo:
            print(f"Aviso: localização {localizacao_id} ({loc.setor}/{loc.sala}) está INATIVA.")
    # Mesma checagem que cadastrar_bem faria — aqui só pra poder abortar
    # ANTES do loop em vez de falhar no meio dele.
    resolver_usuario_autorizado(usuario_id)
    return loc


def dry_run(descricao: str, localizacao_id: int, quantidade: int, usuario_id: int,
            marca_modelo: str | None = None) -> None:
    loc = _validar_comuns(localizacao_id, usuario_id, quantidade)
    sufixo_marca = f" ({marca_modelo})" if marca_modelo else ""
    print(f"Cadastraria {quantidade} unidade(s) de '{descricao}'{sufixo_marca} em "
          f"{loc.setor}/{loc.sala} (localização {localizacao_id}), cada uma com tombo próprio.")
    print("Nada foi gravado (--dry-run).")


def aplicar(descricao: str, localizacao_id: int, quantidade: int, usuario_id: int,
            marca_modelo: str | None, valor_aquisicao: Decimal | None,
            nota_fiscal: str | None, observacao: str | None) -> None:
    loc = _validar_comuns(localizacao_id, usuario_id, quantidade)
    dados = DadosBem(
        descricao=descricao,
        localizacao_id=localizacao_id,
        marca_modelo=marca_modelo,
        valor_aquisicao=valor_aquisicao,
        nota_fiscal=nota_fiscal,
        observacao=observacao,
    )

    sufixo_marca = f" ({marca_modelo})" if marca_modelo else ""
    print(f"Cadastrando {quantidade} unidade(s) de '{descricao}'{sufixo_marca} em {loc.setor}/{loc.sala}...")
    tombos_criados: list[str] = []
    falhas = 0
    for i in range(1, quantidade + 1):
        try:
            bem = servico.cadastrar_bem(dados, usuario_id)
            tombos_criados.append(bem.tombo)
            logger.info("  [%s/%s] OK — tombo %s", i, quantidade, bem.tombo)
        except (LocalizacaoNaoEncontradaError, PermissaoNegadaError):
            raise  # erro de configuração, não vale insistir nas próximas
        except TomboDuplicadoError:
            falhas += 1
            logger.error("  [%s/%s] Falha ao emitir tombo (colisão). Pulando.", i, quantidade)

    print(f"\nConcluído: {len(tombos_criados)} bem(ns) cadastrado(s), {falhas} falha(s).")
    if tombos_criados:
        print("Tombos: " + ", ".join(tombos_criados))


def _parse_valor(valor: str | None) -> Decimal | None:
    if not valor:
        return None
    try:
        return Decimal(valor.replace(",", "."))
    except InvalidOperation:
        print(f"Valor de aquisição inválido: '{valor}'.")
        sys.exit(1)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--listar-localizacoes", action="store_true",
                         help="Lista localizações com id, ativo, setor e sala.")
    parser.add_argument("--listar-usuarios", action="store_true",
                         help="Lista usuários com id, perfil e acesso ao patrimônio.")
    parser.add_argument("--descricao", help="Descrição igual para todas as unidades.")
    parser.add_argument("--localizacao-id", type=int, help="Id da localização (ver --listar-localizacoes).")
    parser.add_argument("--quantidade", type=int, help="Número de unidades a cadastrar.")
    parser.add_argument("--usuario-id", type=int, help="Id do usuário executando (ver --listar-usuarios).")
    parser.add_argument("--marca-modelo", default=None, help="Marca/modelo igual para todas as unidades.")
    parser.add_argument("--valor-aquisicao", default=None, help="Valor unitário, ex.: 150.00")
    parser.add_argument("--nota-fiscal", default=None)
    parser.add_argument("--observacao", default=None)
    parser.add_argument("--dry-run", action="store_true", help="Mostra o que seria feito, sem gravar.")
    args = parser.parse_args()

    from Modulo_06_dados.database import init_db
    init_db()

    if args.listar_localizacoes:
        listar_localizacoes()
        return
    if args.listar_usuarios:
        listar_usuarios()
        return

    faltando = [nome for nome, valor in [
        ("--descricao", args.descricao), ("--localizacao-id", args.localizacao_id),
        ("--quantidade", args.quantidade), ("--usuario-id", args.usuario_id),
    ] if valor is None]
    if faltando:
        parser.error(f"faltam argumentos obrigatórios: {', '.join(faltando)}")

    try:
        if args.dry_run:
            dry_run(args.descricao, args.localizacao_id, args.quantidade, args.usuario_id,
                    args.marca_modelo)
        else:
            aplicar(args.descricao, args.localizacao_id, args.quantidade, args.usuario_id,
                    args.marca_modelo, _parse_valor(args.valor_aquisicao),
                    args.nota_fiscal, args.observacao)
    except (LocalizacaoNaoEncontradaError, PermissaoNegadaError) as exc:
        print(f"Abortado: {exc}")
        sys.exit(1)


if __name__ == "__main__":
    main()
