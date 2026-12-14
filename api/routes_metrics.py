from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from api.schemas import MetricasResponse
from api.scheduler import obter_proxima_execucao
from database.connection import get_db
from database.models import Execucao


router_metri = APIRouter(prefix="/metricas", tags=["metricas"])


@router_metri.get("", response_model=MetricasResponse)
def consultar_metricas(db: Session = Depends(get_db)) -> MetricasResponse:
    """Calcula as execuções persisti"""
    total_execucoes = db.query(func.count(Execucao.IDExecucao)).scalar() or 0

    itens_sucesso = (
        db.query(func.coalesce(func.sum(Execucao.TotalSucesso), 0)).scalar() or 0
    )
    itens_falha = (
        db.query(func.coalesce(func.sum(Execucao.TotalFalha), 0)).scalar() or 0
    )

    itens_processados = itens_sucesso + itens_falha
    taxa_sucesso = (
        (itens_sucesso / itens_processados * 100.0)
        if itens_processados > 0
        else 0.0
    )

    duracao_media = (
        db.query(func.coalesce(func.avg(Execucao.DuracaoSegundos), 0.0))
        .filter(Execucao.DuracaoSegundos.is_not(None))
        .scalar()
        or 0.0
    )

    ultima_execucao = (
        db.query(func.max(Execucao.IniciadoEm)).scalar()
    )

    return MetricasResponse(
        TotalExecucoes=total_execucoes,
        ItensSucesso=itens_sucesso,
        ItensFalha=itens_falha,
        TaxaSucesso=taxa_sucesso,
        DuracaoMedia=duracao_media,
        UltimaExecucao=ultima_execucao,
        ProximaExecucaoAgendada=obter_proxima_execucao(),
    )


