"""
Modulo_02_estoque . codigo_repo.py
Repositório dos códigos (EAN) dos produtos e das uniões de duplicatas — MOD-06.

Um produto (o item) tem vários códigos (produto_codigo). Toda operação que
move lote ou código entre produtos acontece numa única transação e deixa
registro suficiente para ser desfeita (produto_uniao.detalhe).
"""
from __future__ import annotations

import logging
from datetime import datetime

from sqlalchemy import func

from Modulo_06_dados import (
    get_read_session, get_session, Lote, OrigemCodigoEnum, Produto, ProdutoCodigo, ProdutoParDescartado,
    ProdutoUniao, Usuario,
)

logger = logging.getLogger(__name__)


class CodigoRepo:

    # ── Leitura ──────────────────────────────────────────────────────────

    @staticmethod
    def produto_do_ean(ean: str) -> Produto | None:
        """Produto dono do EAN (qualquer um dos seus códigos)."""
        with get_read_session() as s:
            p = (s.query(Produto)
                 .join(ProdutoCodigo, ProdutoCodigo.produto_id == Produto.id)
                 .filter(ProdutoCodigo.ean == (ean or "").strip())
                 .first())
            if p:
                s.expunge(p)
            return p

    @staticmethod
    def ean_em_uso(ean: str, excluir_produto_id: int | None = None) -> bool:
        with get_read_session() as s:
            q = s.query(ProdutoCodigo.id).filter(ProdutoCodigo.ean == (ean or "").strip())
            if excluir_produto_id:
                q = q.filter(ProdutoCodigo.produto_id != excluir_produto_id)
            return q.first() is not None

    @staticmethod
    def buscar_codigo(ean: str) -> ProdutoCodigo | None:
        with get_read_session() as s:
            c = s.query(ProdutoCodigo).filter(ProdutoCodigo.ean == (ean or "").strip()).first()
            if c:
                s.expunge(c)
            return c

    @staticmethod
    def resumo_por_produto() -> dict[int, dict]:
        """Por produto: EAN de todos os códigos, se está pendente de revisão e se foi unido a outro."""
        with get_read_session() as s:
            saida: dict[int, dict] = {}
            for pid, pendente, unido in s.query(Produto.id, Produto.revisao_pendente, Produto.unido_em_id).all():
                saida[pid] = {"eans": [], "pendente": bool(pendente), "unido_em": unido}
            for pid, ean in s.query(ProdutoCodigo.produto_id, ProdutoCodigo.ean).order_by(ProdutoCodigo.id).all():
                if pid in saida:
                    saida[pid]["eans"].append(ean)
            return saida

    @staticmethod
    def listar_codigos(produto_id: int) -> list[dict]:
        """Códigos do produto com os fornecedores que já entregaram cada um (dos lotes)."""
        with get_read_session() as s:
            codigos = (s.query(ProdutoCodigo)
                       .filter(ProdutoCodigo.produto_id == produto_id)
                       .order_by(ProdutoCodigo.id).all())
            ids_usuarios = {c.vinculado_por for c in codigos if c.vinculado_por} | \
                           {c.conferido_por for c in codigos if c.conferido_por}
            nomes = dict(s.query(Usuario.id, Usuario.nome).filter(Usuario.id.in_(ids_usuarios or [0])).all())
            fornecedores: dict[int, list[str]] = {}
            for cid, forn in (s.query(Lote.codigo_id, Lote.fornecedor)
                              .filter(Lote.codigo_id.in_([c.id for c in codigos] or [0]),
                                      Lote.fornecedor.isnot(None), Lote.fornecedor != "")
                              .distinct().all()):
                fornecedores.setdefault(cid, []).append(forn)
            return [{
                "id": c.id, "ean": c.ean, "nome_original": c.nome_original, "marca": c.marca,
                "origem": c.origem.value, "vinculado_por": c.vinculado_por, "vinculado_em": c.vinculado_em,
                "vinculado_por_nome": nomes.get(c.vinculado_por), "conferido_por": c.conferido_por,
                "conferido_por_nome": nomes.get(c.conferido_por), "conferido_em": c.conferido_em,
                "fornecedores": sorted(fornecedores.get(c.id, []), key=str.lower),
            } for c in codigos]

    @staticmethod
    def produtos_ativos_para_comparar() -> list[tuple[int, str, str | None]]:
        with get_read_session() as s:
            return [tuple(r) for r in s.query(Produto.id, Produto.nome, Produto.marca)
                    .filter(Produto.ativo == True, Produto.unido_em_id.is_(None)).all()]

    @staticmethod
    def codigos_de_ativos() -> list[tuple[int, str]]:
        """(produto_id, ean) de todos os códigos de produtos ativos — comparação de zeros à esquerda."""
        with get_read_session() as s:
            return [tuple(r) for r in s.query(ProdutoCodigo.produto_id, ProdutoCodigo.ean)
                    .join(Produto, Produto.id == ProdutoCodigo.produto_id)
                    .filter(Produto.ativo == True, Produto.unido_em_id.is_(None)).all()]

    @staticmethod
    def contar_revisao() -> tuple[int, int]:
        """(produtos pendentes de revisão, vínculos ainda não conferidos)."""
        with get_read_session() as s:
            pendentes = (s.query(func.count(Produto.id))
                         .filter(Produto.ativo == True, Produto.revisao_pendente == True).scalar())
            nao_conferidos = (s.query(func.count(ProdutoCodigo.id))
                              .join(Produto, Produto.id == ProdutoCodigo.produto_id)
                              .filter(ProdutoCodigo.conferido_em.is_(None), Produto.ativo == True).scalar())
            return int(pendentes or 0), int(nao_conferidos or 0)

    @staticmethod
    def listar_pendentes() -> list[Produto]:
        with get_read_session() as s:
            itens = (s.query(Produto).filter(Produto.ativo == True, Produto.revisao_pendente == True)
                     .order_by(Produto.criado_em.desc()).all())
            s.expunge_all()
            return itens

    @staticmethod
    def listar_vinculos_nao_conferidos() -> list[dict]:
        with get_read_session() as s:
            linhas = (s.query(ProdutoCodigo, Produto.nome)
                      .join(Produto, Produto.id == ProdutoCodigo.produto_id)
                      .filter(ProdutoCodigo.conferido_em.is_(None), Produto.ativo == True)
                      .order_by(ProdutoCodigo.vinculado_em.desc()).all())
            nomes = dict(s.query(Usuario.id, Usuario.nome)
                         .filter(Usuario.id.in_({c.vinculado_por for c, _ in linhas if c.vinculado_por} or [0])).all())
            return [{"codigo_id": c.id, "ean": c.ean, "nome_original": c.nome_original,
                     "produto_id": c.produto_id, "produto_nome": nome, "origem": c.origem.value,
                     "vinculado_por": c.vinculado_por, "vinculado_por_nome": nomes.get(c.vinculado_por),
                     "vinculado_em": c.vinculado_em}
                    for c, nome in linhas]

    @staticmethod
    def pares_descartados() -> set[tuple[int, int]]:
        with get_read_session() as s:
            return {(a, b) for a, b in s.query(ProdutoParDescartado.produto_a_id,
                                               ProdutoParDescartado.produto_b_id).all()}

    @staticmethod
    def descartar_par(produto_a: int, produto_b: int, usuario_id: int) -> None:
        a, b = sorted((produto_a, produto_b))
        if a == b:
            raise ValueError("Par inválido.")
        with get_session() as s:
            existe = (s.query(ProdutoParDescartado.id)
                      .filter(ProdutoParDescartado.produto_a_id == a, ProdutoParDescartado.produto_b_id == b).first())
            if not existe:
                s.add(ProdutoParDescartado(produto_a_id=a, produto_b_id=b, descartado_por=usuario_id,
                                           descartado_em=datetime.utcnow()))

    @staticmethod
    def reabrir_par(produto_a: int, produto_b: int) -> None:
        a, b = sorted((produto_a, produto_b))
        with get_session() as s:
            s.query(ProdutoParDescartado).filter(ProdutoParDescartado.produto_a_id == a,
                                                 ProdutoParDescartado.produto_b_id == b).delete()

    @staticmethod
    def listar_unioes(limite: int = 100) -> list[dict]:
        with get_read_session() as s:
            itens = s.query(ProdutoUniao).order_by(ProdutoUniao.feito_em.desc()).limit(limite).all()
            ids_p = {u.origem_id for u in itens} | {u.destino_id for u in itens}
            ids_u = {u.usuario_id for u in itens} | {u.desfeito_por for u in itens if u.desfeito_por}
            nomes_p = dict(s.query(Produto.id, Produto.nome).filter(Produto.id.in_(ids_p or [0])).all())
            nomes_u = dict(s.query(Usuario.id, Usuario.nome).filter(Usuario.id.in_(ids_u or [0])).all())
            return [{"id": u.id, "origem_id": u.origem_id, "origem_nome": nomes_p.get(u.origem_id, "—"),
                     "destino_id": u.destino_id, "destino_nome": nomes_p.get(u.destino_id, "—"),
                     "usuario_nome": nomes_u.get(u.usuario_id, "—"), "feito_em": u.feito_em,
                     "desfeito_em": u.desfeito_em, "desfeito_por_nome": nomes_u.get(u.desfeito_por),
                     "lotes": len(u.detalhe.get("lotes", [])), "codigos": len(u.detalhe.get("codigos", []))}
                    for u in itens]

    @staticmethod
    def detalhes_para_uniao(produto_id: int) -> dict:
        """Dados para quem decide a união: EAN, fornecedores (dos lotes), saldo e mínimo.
        `codigos`: cada EAN com o nome com que chegou, os fornecedores e o saldo dos lotes
        que entraram por ele (a janela de união mostra o produto unido com esses códigos)."""
        with get_read_session() as s:
            p = s.get(Produto, produto_id)
            if not p:
                raise ValueError("Produto não encontrado.")
            cods = (s.query(ProdutoCodigo).filter(ProdutoCodigo.produto_id == p.id)
                    .order_by(ProdutoCodigo.id).all())
            eans = [c.ean for c in cods]
            por_codigo: dict[int, dict] = {c.id: {"saldo": 0, "fornecedores": set()} for c in cods}
            for cid, forn, qtd in (s.query(Lote.codigo_id, Lote.fornecedor, Lote.quantidade_atual)
                                   .filter(Lote.produto_id == p.id, Lote.codigo_id.isnot(None)).all()):
                if cid in por_codigo:
                    por_codigo[cid]["saldo"] += int(qtd or 0)
                    if forn:
                        por_codigo[cid]["fornecedores"].add(forn)
            codigos = [{"ean": c.ean, "nome_original": c.nome_original,
                        "fornecedores": sorted(por_codigo[c.id]["fornecedores"], key=str.lower),
                        "saldo": por_codigo[c.id]["saldo"]} for c in cods]
            forn = sorted({f for (f,) in s.query(Lote.fornecedor).filter(Lote.produto_id == p.id,
                                                                          Lote.fornecedor.isnot(None)).distinct()},
                          key=str.lower)
            saldo = s.query(func.coalesce(func.sum(Lote.quantidade_atual), 0)).filter(Lote.produto_id == p.id).scalar()
            return {"id": p.id, "nome": p.nome, "eans": eans, "fornecedores": forn, "saldo": int(saldo or 0),
                    "estoque_minimo": p.estoque_minimo, "ativo": p.ativo, "codigos": codigos}

    # ── Escrita ──────────────────────────────────────────────────────────

    @staticmethod
    def criar_produto_com_codigo(dados: dict, origem: OrigemCodigoEnum, usuario_id: int | None,
                                 conferido: bool) -> Produto:
        """Produto novo + o código do seu EAN, na mesma transação."""
        with get_session() as s:
            p = Produto(**dados)
            s.add(p)
            s.flush()
            agora = datetime.utcnow()
            s.add(ProdutoCodigo(produto_id=p.id, ean=p.ean, nome_original=p.nome, marca=p.marca,
                                origem=origem, vinculado_por=usuario_id, vinculado_em=agora,
                                conferido_por=usuario_id if conferido else None,
                                conferido_em=agora if conferido else None))
            s.flush()
            s.refresh(p)
            s.expunge(p)
            return p

    @staticmethod
    def trocar_ean_principal(produto_id: int, ean_antigo: str, ean_novo: str) -> None:
        """Edição do EAN na T-05: o código principal acompanha o produto."""
        with get_session() as s:
            c = (s.query(ProdutoCodigo)
                 .filter(ProdutoCodigo.produto_id == produto_id, ProdutoCodigo.ean == ean_antigo).first())
            if c:
                c.ean = ean_novo

    @staticmethod
    def vincular(produto_id: int, ean: str, nome_original: str, marca: str | None,
                 origem: OrigemCodigoEnum, usuario_id: int, conferido: bool) -> int:
        with get_session() as s:
            agora = datetime.utcnow()
            c = ProdutoCodigo(produto_id=produto_id, ean=ean.strip(), nome_original=nome_original.strip(),
                              marca=marca, origem=origem, vinculado_por=usuario_id, vinculado_em=agora,
                              conferido_por=usuario_id if conferido else None,
                              conferido_em=agora if conferido else None)
            s.add(c)
            s.flush()
            return c.id

    @staticmethod
    def conferir(codigo_id: int, usuario_id: int) -> None:
        with get_session() as s:
            c = s.get(ProdutoCodigo, codigo_id)
            if not c:
                raise ValueError("Código não encontrado.")
            c.conferido_por, c.conferido_em = usuario_id, datetime.utcnow()

    @staticmethod
    def confirmar_produto(produto_id: int) -> None:
        with get_session() as s:
            p = s.get(Produto, produto_id)
            if not p:
                raise ValueError("Produto não encontrado.")
            p.revisao_pendente = False

    @staticmethod
    def separar_codigo(codigo_id: int, usuario_id: int) -> int:
        """
        Desfaz um vínculo: o código vira um produto próprio (com o nome original)
        e leva os lotes que entraram por ele. Devolve o id do produto novo.
        """
        with get_session() as s:
            c = s.get(ProdutoCodigo, codigo_id)
            if not c:
                raise ValueError("Código não encontrado.")
            atual = s.get(Produto, c.produto_id)
            restantes = (s.query(func.count(ProdutoCodigo.id))
                         .filter(ProdutoCodigo.produto_id == atual.id).scalar())
            if restantes <= 1:
                raise ValueError("É o único código do produto — não há o que separar.")
            if atual.ean == c.ean:
                raise ValueError("É o EAN principal do produto — separe os outros códigos.")
            novo = Produto(nome=c.nome_original[:120], ean=c.ean, marca=c.marca,
                           fornecedor=atual.fornecedor, estoque_minimo=0, ativo=True,
                           controla_validade=atual.controla_validade, controla_lote=atual.controla_lote,
                           revisao_pendente=False)
            s.add(novo)
            s.flush()
            c.produto_id = novo.id
            c.conferido_por, c.conferido_em = usuario_id, datetime.utcnow()
            s.query(Lote).filter(Lote.codigo_id == c.id).update({Lote.produto_id: novo.id},
                                                                synchronize_session=False)
            return novo.id

    @staticmethod
    def unir(origem_id: int, destino_id: int, estoque_minimo: int, usuario_id: int,
             novo_nome: str | None = None) -> int:
        """Une ORIGEM em DESTINO: lotes e códigos passam ao destino; origem fica inativa."""
        if origem_id == destino_id:
            raise ValueError("Escolha dois produtos diferentes.")
        with get_session() as s:
            origem, destino = s.get(Produto, origem_id), s.get(Produto, destino_id)
            if not origem or not destino:
                raise ValueError("Produto não encontrado.")
            if not origem.ativo or not destino.ativo:
                raise ValueError("Os dois produtos precisam estar ativos.")
            lotes = [i for (i,) in s.query(Lote.id).filter(Lote.produto_id == origem.id).all()]
            codigos = [i for (i,) in s.query(ProdutoCodigo.id).filter(ProdutoCodigo.produto_id == origem.id).all()]
            uniao = ProdutoUniao(origem_id=origem.id, destino_id=destino.id, usuario_id=usuario_id,
                                 feito_em=datetime.utcnow(), minimo_anterior=destino.estoque_minimo,
                                 minimo_origem=origem.estoque_minimo,
                                 detalhe={"lotes": lotes, "codigos": codigos,
                                          "origem_ativo": origem.ativo,
                                          "origem_revisao_pendente": origem.revisao_pendente,
                                          "destino_nome_anterior": destino.nome})
            s.add(uniao)
            if lotes:
                s.query(Lote).filter(Lote.id.in_(lotes)).update({Lote.produto_id: destino.id},
                                                                synchronize_session=False)
            if codigos:
                s.query(ProdutoCodigo).filter(ProdutoCodigo.id.in_(codigos)).update(
                    {ProdutoCodigo.produto_id: destino.id}, synchronize_session=False)
            destino.estoque_minimo = estoque_minimo
            if novo_nome:
                destino.nome = novo_nome
            origem.ativo = False
            origem.unido_em_id = destino.id
            origem.revisao_pendente = False
            s.flush()
            return uniao.id

    @staticmethod
    def desfazer_uniao(uniao_id: int, usuario_id: int) -> None:
        """Devolve à origem exatamente os lotes e códigos que a união moveu."""
        with get_session() as s:
            u = s.get(ProdutoUniao, uniao_id)
            if not u:
                raise ValueError("União não encontrada.")
            if u.desfeito_em:
                raise ValueError("Esta união já foi desfeita.")
            origem, destino = s.get(Produto, u.origem_id), s.get(Produto, u.destino_id)
            if origem.unido_em_id != destino.id:
                raise ValueError("A origem foi alterada depois da união — desfaça as uniões mais recentes antes.")
            lotes, codigos = u.detalhe.get("lotes", []), u.detalhe.get("codigos", [])
            if lotes:
                s.query(Lote).filter(Lote.id.in_(lotes)).update({Lote.produto_id: origem.id},
                                                                synchronize_session=False)
            if codigos:
                s.query(ProdutoCodigo).filter(ProdutoCodigo.id.in_(codigos)).update(
                    {ProdutoCodigo.produto_id: origem.id}, synchronize_session=False)
            destino.estoque_minimo = u.minimo_anterior
            if u.detalhe.get("destino_nome_anterior"):
                destino.nome = u.detalhe["destino_nome_anterior"]
            origem.ativo = bool(u.detalhe.get("origem_ativo", True))
            origem.unido_em_id = None
            origem.revisao_pendente = bool(u.detalhe.get("origem_revisao_pendente", False))
            u.desfeito_por, u.desfeito_em = usuario_id, datetime.utcnow()
