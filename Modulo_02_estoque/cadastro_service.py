"""
Modulo_02_estoque . cadastro_service.py
CadastroService — um produto, vários EAN (migração 014).

  - resolver_codigo: o que fazer com o EAN lido numa entrada (conhecido,
    idêntico, parecidos ou nenhum) — só SUGERE; quem decide é uma pessoa.
  - vincular_codigo: liga um EAN novo a um produto existente (quem dá a
    entrada), registrado como "não conferido" até admin/TI conferirem.
  - Revisão (admin/TI): contagem para o aviso da T-02, fila (pendentes,
    vínculos não conferidos, prováveis duplicados), conferir, confirmar,
    separar código, unir duplicatas e desfazer união.

Permissão verificada aqui (PermissionGuard), não só na tela.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

from Modulo_01_autenticacao import PermissionGuard
from Modulo_06_dados import OrigemCodigoEnum

from .codigo_repo import CodigoRepo
from .produto_repo import ProdutoRepo
from . import semelhanca

logger = logging.getLogger(__name__)

MAX_CANDIDATOS = 3
SEMELHANCA_MINIMA = 0.25      # abaixo disso não vale a pena sugerir


@dataclass
class Candidato:
    produto_id: int
    nome: str
    identico: bool
    semelhanca: float
    diferencas: list[str] = field(default_factory=list)   # para destacar a quem decide
    mesmo_codigo: bool = False     # mesmo EAN sem os zeros à esquerda ("1189" × "00001189")


@dataclass
class ResolucaoCodigo:
    situacao: str                      # "conhecido" | "identico" | "parecidos" | "nenhum"
    produto: object | None = None      # o dono do EAN, quando "conhecido"
    candidatos: list[Candidato] = field(default_factory=list)


@dataclass
class ResumoRevisao:
    pendentes: int
    vinculos_nao_conferidos: int

    @property
    def total(self) -> int:
        return self.pendentes + self.vinculos_nao_conferidos


def _exigir(usuario_id: int, recurso: str) -> None:
    from Modulo_05_admin import UsuarioService   # import local: evita ciclo MOD-02 ↔ MOD-05
    usuario = UsuarioService.buscar(usuario_id)
    if not usuario or not usuario.ativo:
        raise PermissionError("Usuário inválido.")
    PermissionGuard.exigir_permissao(usuario.perfil.value, recurso)


def _produtos_com_mesmo_codigo(eans: list[str], excluir: set[int]) -> set[int]:
    """Produtos ativos cujo EAN, sem zeros à esquerda, é igual a algum dos `eans` (códigos só de zeros não contam)."""
    alvos = {semelhanca.ean_sem_zeros(e) for e in eans} - {None}
    if not alvos:
        return set()
    return {pid for pid, ean in CodigoRepo.codigos_de_ativos()
            if pid not in excluir and semelhanca.ean_sem_zeros(ean) in alvos}


def _candidatos(nome: str, marca: str | None, excluir: set[int] = frozenset(),
                eans: list[str] | None = None) -> list[Candidato]:
    alvo = semelhanca.assinatura(nome, marca)
    mesmo_codigo = _produtos_com_mesmo_codigo(eans or [], set(excluir))
    saida = []
    for pid, outro_nome, outra_marca in CodigoRepo.produtos_ativos_para_comparar():
        if pid in excluir:
            continue
        outra = semelhanca.assinatura(outro_nome, outra_marca)
        ident = semelhanca.identicos(alvo, outra)
        sim = 1.0 if ident else semelhanca.semelhanca(alvo, outra)
        if pid in mesmo_codigo or ident or sim >= SEMELHANCA_MINIMA:
            saida.append(Candidato(pid, outro_nome, ident, sim, semelhanca.diferencas(alvo, outra),
                                   mesmo_codigo=pid in mesmo_codigo))
    # mesmo código primeiro; depois idênticos; depois sem diferença; depois mais parecidos
    saida.sort(key=lambda c: (not c.mesmo_codigo, not c.identico, bool(c.diferencas), -c.semelhanca, c.nome.lower()))
    return saida[:MAX_CANDIDATOS]


class CadastroService:

    # ── Entrada (quem dá a entrada) ───────────────────────────────────────

    @staticmethod
    def resolver_codigo(ean: str, nome: str, marca: str | None = None) -> ResolucaoCodigo:
        """
        EAN lido numa entrada:
          conhecido  — já é código de um produto: segue sem perguntar;
          identico   — EAN novo, mas há produto com o MESMO nome normalizado;
          parecidos  — EAN novo; até 3 candidatos com as diferenças destacadas;
          nenhum     — EAN novo sem nada parecido: cadastro novo.
        """
        dono = CodigoRepo.produto_do_ean(ean) if ean else None
        if dono:
            return ResolucaoCodigo("conhecido", produto=dono)
        if not (nome or "").strip():
            return ResolucaoCodigo("nenhum")
        candidatos = _candidatos(nome, marca, eans=[ean] if ean else None)
        if candidatos and (candidatos[0].identico or candidatos[0].mesmo_codigo):
            return ResolucaoCodigo("identico", candidatos=candidatos)
        if candidatos:
            return ResolucaoCodigo("parecidos", candidatos=candidatos)
        return ResolucaoCodigo("nenhum")

    @staticmethod
    def vincular_codigo(produto_id: int, ean: str, nome_original: str, usuario_id: int,
                        origem: OrigemCodigoEnum = OrigemCodigoEnum.manual,
                        marca: str | None = None) -> int:
        """Liga um EAN novo a um produto existente. Nasce "não conferido" (aviso a admin/TI)."""
        _exigir(usuario_id, "vincular_codigo")
        ean = (ean or "").strip()
        if not ean:
            raise ValueError("EAN é obrigatório para vincular.")
        if CodigoRepo.ean_em_uso(ean):
            raise ValueError(f"O EAN '{ean}' já pertence a um produto.")
        produto = ProdutoRepo.buscar_por_id(produto_id)
        if not produto or not produto.ativo:
            raise ValueError("Produto não encontrado ou inativo.")
        codigo_id = CodigoRepo.vincular(produto_id, ean, nome_original or produto.nome, marca,
                                        origem, usuario_id, conferido=False)
        logger.info("EAN %s vinculado ao produto %s (usuário %s, origem %s)",
                    ean, produto_id, usuario_id, origem.value)
        return codigo_id

    # ── Revisão (admin/TI) ────────────────────────────────────────────────

    @staticmethod
    def resumo_revisao() -> ResumoRevisao:
        """Para o aviso da T-02 e o cartão da T-11 (sem permissão: só contagem)."""
        pendentes, nao_conferidos = CodigoRepo.contar_revisao()
        return ResumoRevisao(pendentes, nao_conferidos)

    @staticmethod
    def codigos_do_produto(produto_id: int) -> list[dict]:
        """Nomes originais, EAN e fornecedores de cada EAN — pop-up da T-03."""
        return CodigoRepo.listar_codigos(produto_id)

    @staticmethod
    def resumo_codigos() -> dict[int, dict]:
        """T-03: todos os EAN de cada produto (busca e "+N"), pendente e unido."""
        return CodigoRepo.resumo_por_produto()

    @staticmethod
    def pendentes(usuario_id: int):
        _exigir(usuario_id, "revisar_cadastro")
        return CodigoRepo.listar_pendentes()

    @staticmethod
    def vinculos_nao_conferidos(usuario_id: int) -> list[dict]:
        _exigir(usuario_id, "revisar_cadastro")
        return CodigoRepo.listar_vinculos_nao_conferidos()

    @staticmethod
    def candidatos_para_produto(usuario_id: int, produto_id: int) -> list[Candidato]:
        """Para um pendente: com quais produtos ele parece (sugestão de união)."""
        _exigir(usuario_id, "revisar_cadastro")
        p = ProdutoRepo.buscar_por_id(produto_id)
        if not p:
            raise ValueError("Produto não encontrado.")
        return _candidatos(p.nome, p.marca, excluir={p.id},
                           eans=[c["ean"] for c in CodigoRepo.listar_codigos(p.id)])

    @staticmethod
    def provaveis_duplicados(usuario_id: int, limite: int = 200) -> list[tuple[Candidato, Candidato]]:
        """
        Pares de produtos ativos sem diferença de medida/modelo/atributo e com
        palavras parecidas (inclui nomes idênticos). Só sugestão.
        """
        _exigir(usuario_id, "revisar_cadastro")
        produtos = CodigoRepo.produtos_ativos_para_comparar()
        descartados = CodigoRepo.pares_descartados()
        # mesmo código sem zeros à esquerda ("1189" × "00001189"), mesmo com nomes diferentes
        por_codigo: dict[str, set[int]] = {}
        for pid, ean in CodigoRepo.codigos_de_ativos():
            chave = semelhanca.ean_sem_zeros(ean)
            if chave:
                por_codigo.setdefault(chave, set()).add(pid)
        mesmo_codigo = {tuple(sorted((x, y))) for ids in por_codigo.values() if len(ids) > 1
                        for x in ids for y in ids if x < y}
        assin = [(pid, nome, semelhanca.assinatura(nome, marca)) for pid, nome, marca in produtos]
        pares = []
        for i in range(len(assin)):
            for j in range(i + 1, len(assin)):
                (pa, na, a), (pb, nb, b) = assin[i], assin[j]
                chave = tuple(sorted((pa, pb)))
                if chave in descartados:
                    continue          # "Não é o mesmo" já decidido
                cod = chave in mesmo_codigo
                ident = semelhanca.identicos(a, b)
                if cod or ident or semelhanca.compativeis(a, b):
                    sim = 1.0 if ident else semelhanca.semelhanca(a, b)
                    pares.append((Candidato(pa, na, ident, sim, mesmo_codigo=cod),
                                  Candidato(pb, nb, ident, sim, mesmo_codigo=cod)))
        pares.sort(key=lambda par: (not par[0].mesmo_codigo, not par[0].identico, -par[0].semelhanca,
                                    par[0].nome.lower()))
        return pares[:limite]

    @staticmethod
    def descartar_par(usuario_id: int, produto_a: int, produto_b: int) -> None:
        """"Não é o mesmo": o par sai dos prováveis duplicados e não volta."""
        _exigir(usuario_id, "revisar_cadastro")
        CodigoRepo.descartar_par(produto_a, produto_b, usuario_id)
        logger.info("Par %s × %s marcado 'não é o mesmo' por %s", produto_a, produto_b, usuario_id)

    @staticmethod
    def reabrir_par(usuario_id: int, produto_a: int, produto_b: int) -> None:
        _exigir(usuario_id, "revisar_cadastro")
        CodigoRepo.reabrir_par(produto_a, produto_b)
        logger.info("Par %s × %s reaberto por %s", produto_a, produto_b, usuario_id)

    @staticmethod
    def contar_provaveis_duplicados(usuario_id: int) -> int:
        return len(CadastroService.provaveis_duplicados(usuario_id))

    @staticmethod
    def conferir_vinculo(usuario_id: int, codigo_id: int) -> None:
        _exigir(usuario_id, "revisar_cadastro")
        CodigoRepo.conferir(codigo_id, usuario_id)
        logger.info("Vínculo de código %s conferido por %s", codigo_id, usuario_id)

    @staticmethod
    def confirmar_produto(usuario_id: int, produto_id: int) -> None:
        """Pendente revisado e mantido como produto próprio."""
        _exigir(usuario_id, "revisar_cadastro")
        CodigoRepo.confirmar_produto(produto_id)
        logger.info("Produto %s confirmado como item próprio por %s", produto_id, usuario_id)

    @staticmethod
    def separar_codigo(usuario_id: int, codigo_id: int) -> int:
        """Vínculo errado: o código vira produto próprio e leva os lotes que entraram por ele."""
        _exigir(usuario_id, "revisar_cadastro")
        novo_id = CodigoRepo.separar_codigo(codigo_id, usuario_id)
        logger.info("Código %s separado em novo produto %s por %s", codigo_id, novo_id, usuario_id)
        return novo_id

    @staticmethod
    def sugerir_nome(nome: str) -> str:
        """Nome genérico sugerido para o produto unido (sem marca/embalagem, abreviações por extenso)."""
        return semelhanca.sugerir_nome(nome)

    @staticmethod
    def unir(usuario_id: int, origem_id: int, destino_id: int, estoque_minimo: int,
             novo_nome: str | None = None) -> int:
        """
        Une a duplicata ORIGEM no produto DESTINO (o que fica). O mínimo e o nome
        do produto unido são escolhidos por quem une; os nomes originais seguem
        guardados em cada código (EAN) e o nome anterior volta ao desfazer.
        """
        _exigir(usuario_id, "unir_produtos")
        if estoque_minimo is None or estoque_minimo < 0:
            raise ValueError("Informe o estoque mínimo que fica (inteiro ≥ 0).")
        if novo_nome is not None:
            novo_nome = " ".join(novo_nome.split())
            if not novo_nome:
                raise ValueError("Informe o nome do produto unido.")
            if len(novo_nome) > 120:
                raise ValueError("Nome do produto unido: no máximo 120 caracteres.")
        uniao_id = CodigoRepo.unir(origem_id, destino_id, estoque_minimo, usuario_id, novo_nome)
        logger.info("Produto %s unido em %s (união %s) por %s", origem_id, destino_id, uniao_id, usuario_id)
        return uniao_id

    @staticmethod
    def unioes(usuario_id: int, limite: int = 100):
        _exigir(usuario_id, "revisar_cadastro")
        return CodigoRepo.listar_unioes(limite)

    @staticmethod
    def detalhes_para_uniao(usuario_id: int, produto_id: int) -> dict:
        _exigir(usuario_id, "revisar_cadastro")
        return CodigoRepo.detalhes_para_uniao(produto_id)

    @staticmethod
    def carregar_revisao(usuario_id: int) -> dict:
        """Tudo que a tela de revisão mostra, numa chamada (roda em segundo plano)."""
        _exigir(usuario_id, "revisar_cadastro")
        pendentes = CodigoRepo.listar_pendentes()
        return {
            "a_conferir": CodigoRepo.listar_vinculos_nao_conferidos(),
            "pendentes": [(p, _candidatos(p.nome, p.marca, excluir={p.id},
                                          eans=[c["ean"] for c in CodigoRepo.listar_codigos(p.id)]))
                          for p in pendentes],
            "duplicados": CadastroService.provaveis_duplicados(usuario_id),
            "unioes": CodigoRepo.listar_unioes(),
        }

    @staticmethod
    def desfazer_uniao(usuario_id: int, uniao_id: int) -> None:
        _exigir(usuario_id, "desfazer_uniao")
        CodigoRepo.desfazer_uniao(uniao_id, usuario_id)
        logger.info("União %s desfeita por %s", uniao_id, usuario_id)
