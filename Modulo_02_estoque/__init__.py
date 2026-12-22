"""
Modulo_02_estoque- estoque, produtos, lotes, entradas.
Sprint 2A: Estoque Service, ProdutoRepo, FornecedoresRepo, LoteRepo.
"""
from .estoque_service import EstoqueService
from .produto_repo    import ProdutoRepo
from .lote_repo       import LoteRepo
from .nfe_parser      import NFeParser, DadosNFe, ItemNFe
from .fefo_selector   import FEFOSelector, PlanoConsumo, ItemPlano
from .danfe_entry_assistant import DanfeEntryAssistant
from .sefaz_receiver import DadosSefaz
from .plano_manual import ItemPlanoManual, PlanoManual
from .dashboard_service import DashboardService, PERIODOS_DIAS
from .cadastro_service import CadastroService, ResolucaoCodigo, Candidato, ResumoRevisao
from .codigo_repo import CodigoRepo
from Modulo_06_dados import OrigemCodigoEnum   # telas usam via MOD-02 (regra 4.1)
__all__ = [
    "EstoqueService",
    "ProdutoRepo", "LoteRepo",
    "NFeParser", "DadosNFe", "ItemNFe",
    "FEFOSelector", "PlanoConsumo", "ItemPlano",
    "DanfeEntryAssistant",
    "DadosSefaz", "ItemPlanoManual", "PlanoManual",
    "DashboardService", "PERIODOS_DIAS",
    "CadastroService", "ResolucaoCodigo", "Candidato", "ResumoRevisao", "CodigoRepo", "OrigemCodigoEnum",
]
