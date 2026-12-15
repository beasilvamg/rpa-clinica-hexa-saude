from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from api.auth import exigir_api_key
from api.schemas import (
    ExecucaoCreate,
    ExecucaoDetalheResponse,
    ExecucaoIniciarResponse,
    ExecucaoResponse,
)
from services.execution_service import (
    cancelar_execucao_servico,
    iniciar_execucao_servico,
    reprocessar_execucao_servico,
)
from database.connection import get_db
from database.models import Execucao


router_execu = APIRouter(prefix="/execucoes", tags=["execucao"])
@router_execu.post("", response_model=ExecucaoIniciarResponse, status_code=202)
def iniciar_execucao(
    dados: ExecucaoCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    _api_key: None = Depends(exigir_api_key),
) -> ExecucaoIniciarResponse:
    return iniciar_execucao_servico(dados, db, background_tasks)


@router_execu.get("", response_model=list[ExecucaoResponse])
def listar_execucoes(
    db: Session = Depends(get_db),
    limite: int = Query(default=50, ge=1, le=500),
    deslocamento: int = Query(default=0, ge=0),
    status: Optional[str] = Query(default=None),
    origem: Optional[str] = Query(default=None),
) -> list[Execucao]:
    """Retorna o histórico com as execuções mais recentes primeiro."""
    consulta = db.query(Execucao)
    if status:
        consulta = consulta.filter(Execucao.Status == status)
    if origem:
        consulta = consulta.filter(Execucao.Origem == origem)
    return consulta.order_by(
        Execucao.IniciadoEm.desc(),
        Execucao.IDExecucao.desc(),
    ).offset(deslocamento).limit(limite).all()


@router_execu.post("/{IDExecucao}/cancelar")
def cancelar_execucao(
    IDExecucao: int,
    db: Session = Depends(get_db),
    _api_key: None = Depends(exigir_api_key),
):
    return cancelar_execucao_servico(IDExecucao, db)


@router_execu.post("/{IDExecucao}/reprocessar", status_code=202)
def reprocessar_execucao(
    IDExecucao: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    _api_key: None = Depends(exigir_api_key),
):
    return reprocessar_execucao_servico(IDExecucao, db, background_tasks)


@router_execu.get("/{IDExecucao}", response_model=ExecucaoDetalheResponse)
def detalhar_execucao(
    IDExecucao: int,
    db: Session = Depends(get_db),
) -> Execucao:
    """Retorna a execução e seus itens, ou 404 se o identificador não existir."""
    execucao = (
        db.query(Execucao)
        .filter(Execucao.IDExecucao == IDExecucao)
        .first()
    )

    if execucao is None:
        raise HTTPException(
            status_code=404,
            detail=f"Execução {IDExecucao} não encontrada.",
        )

    return execucao
