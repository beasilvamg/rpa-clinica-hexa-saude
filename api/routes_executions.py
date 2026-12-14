from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from api.schemas import ExecucaoDetalheResponse, ExecucaoResponse
from database.connection import get_db
from database.models import Execucao


router_execu = APIRouter(prefix="/execucoes", tags=["execucao"])


@router_execu.get("", response_model=list[ExecucaoResponse])
def listar_execucoes(db: Session = Depends(get_db)) -> list[Execucao]:
    """Retorna o histórico com as execuções mais recentes primeiro."""
    return (
        db.query(Execucao)
        .order_by(Execucao.IniciadoEm.desc(), Execucao.IDExecucao.desc())
        .all()
    )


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