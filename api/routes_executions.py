from datetime import datetime
from threading import Lock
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
from database.connection import get_db, SessionLocal
from database.models import Execucao, ExecucaoItem
from rpa import carregar_fila, executar_agendamento


router_execu = APIRouter(prefix="/execucoes", tags=["execucao"])
execucoes_em_andamento: set[int] = set()
execucoes_canceladas: set[int] = set()
estado_lock = Lock()


def _agora() -> datetime:
    return datetime.now().replace(microsecond=0)


def _definir_status_execucao(execucao: Execucao) -> None:
    if execucao.TotalFalha == 0:
        execucao.Status = "SUCESSO"
    elif execucao.TotalSucesso == 0:
        execucao.Status = "FALHA"
    else:
        execucao.Status = "SUCESSO_PARCIAL"


def processar_execucao(IDExecucao: int, fila: list[dict] | None = None) -> None:
    """Executa a fila em uma sessão própria e persiste cada resultado."""
    db = SessionLocal()
    try:
        execucao = db.query(Execucao).filter(
            Execucao.IDExecucao == IDExecucao
        ).first()
        if execucao is None:
            return

        itens = (
            db.query(ExecucaoItem)
            .filter(ExecucaoItem.IDExecucao == IDExecucao)
            .order_by(ExecucaoItem.Ordem)
            .all()
        )
        if fila is None:
            fila = carregar_fila()

        for item in itens:
            with estado_lock:
                cancelada = IDExecucao in execucoes_canceladas
            if cancelada:
                item.Status = "IGNORADO"
                item.MensagemErro = "Execução cancelada pelo usuário."
                item.ProcessadoEm = _agora()
                execucao.TotalFalha += 1
                continue

            item.Tentativas += 1
            try:
                dados_fila = next(
                    (
                        entrada
                        for entrada in fila
                        if entrada["Ordem"] == item.Ordem
                    ),
                    None,
                )
                if dados_fila is None:
                    raise ValueError("Item não encontrado na fila atual.")

                executar_agendamento(dados_fila)
                item.Status = "SUCESSO"
                item.MensagemErro = None
                execucao.TotalSucesso += 1
            except Exception as erro:
                item.Status = "FALHA"
                item.MensagemErro = str(erro)
                execucao.TotalFalha += 1
            finally:
                item.ProcessadoEm = _agora()
                db.commit()

        execucao.FinalizadoEm = _agora()
        execucao.DuracaoSegundos = (
            datetime.strptime(execucao.FinalizadoEm, "%Y-%m-%d %H:%M:%S")
            - datetime.strptime(execucao.IniciadoEm, "%Y-%m-%d %H:%M:%S")
        ).total_seconds()
        with estado_lock:
            cancelada = IDExecucao in execucoes_canceladas
        if cancelada:
            execucao.Status = "SUCESSO_PARCIAL" if execucao.TotalSucesso else "FALHA"
            execucao.MensagemErro = "Execução cancelada pelo usuário."
        else:
            _definir_status_execucao(execucao)
        db.commit()
    finally:
        with estado_lock:
            execucoes_em_andamento.discard(IDExecucao)
            execucoes_canceladas.discard(IDExecucao)
        db.close()


@router_execu.post("", response_model=ExecucaoIniciarResponse, status_code=202)
def iniciar_execucao(
    dados: ExecucaoCreate,
    db: Session = Depends(get_db),
    background_tasks: BackgroundTasks | None = None,
    _api_key: None = Depends(exigir_api_key),
) -> ExecucaoIniciarResponse:
    with estado_lock:
        if execucoes_em_andamento:
            raise HTTPException(
                status_code=409,
                detail="Já existe uma execução em andamento.",
            )

    fila = carregar_fila()
    if not fila:
        raise HTTPException(status_code=400, detail="Não há pacientes pendentes na fila.")

    inicio = _agora()
    execucao = Execucao(
        Origem=dados.Origem.value,
        Status="EM_ANDAMENTO",
        IniciadoEm=inicio,
        TotalItens=len(fila),
        TotalSucesso=0,
        TotalFalha=0,
    )
    db.add(execucao)
    db.flush()

    for item in fila:
        db.add(
            ExecucaoItem(
                IDExecucao=execucao.IDExecucao,
                Ordem=item["Ordem"],
                Paciente=item["Paciente"],
                Status="IGNORADO",
                Tentativas=0,
            )
        )
    db.commit()
    db.refresh(execucao)

    with estado_lock:
        execucoes_em_andamento.add(execucao.IDExecucao)
    if background_tasks is not None:
        background_tasks.add_task(processar_execucao, execucao.IDExecucao, fila)
    else:
        from concurrent.futures import ThreadPoolExecutor
        ThreadPoolExecutor(max_workers=1).submit(processar_execucao, execucao.IDExecucao, fila)
    return ExecucaoIniciarResponse(
        IDExecucao=execucao.IDExecucao,
        Status="EM_ANDAMENTO",
    )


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
    execucao = db.query(Execucao).filter(
        Execucao.IDExecucao == IDExecucao
    ).first()
    if execucao is None:
        raise HTTPException(status_code=404, detail="Execução não encontrada.")
    if execucao.Status != "EM_ANDAMENTO":
        raise HTTPException(status_code=409, detail="A execução não está em andamento.")

    with estado_lock:
        execucoes_canceladas.add(IDExecucao)
    return {"mensagem": "Cancelamento solicitado.", "IDExecucao": IDExecucao}


@router_execu.post("/{IDExecucao}/reprocessar", status_code=202)
def reprocessar_execucao(
    IDExecucao: int,
    db: Session = Depends(get_db),
    background_tasks: BackgroundTasks | None = None,
    _api_key: None = Depends(exigir_api_key),
):
    original = db.query(Execucao).filter(
        Execucao.IDExecucao == IDExecucao
    ).first()
    if original is None:
        raise HTTPException(status_code=404, detail="Execução não encontrada.")
    with estado_lock:
        if execucoes_em_andamento:
            raise HTTPException(status_code=409, detail="Já existe uma execução em andamento.")

    itens_falhos = db.query(ExecucaoItem).filter(
        ExecucaoItem.IDExecucao == IDExecucao,
        ExecucaoItem.Status == "FALHA",
    ).all()
    if not itens_falhos:
        raise HTTPException(status_code=400, detail="Não há itens com falha para reprocessar.")

    fila_atual = carregar_fila()
    fila = [
        item
        for item in fila_atual
        if item["Ordem"] in {falha.Ordem for falha in itens_falhos}
    ]
    if not fila:
        raise HTTPException(status_code=400, detail="Os itens com falha não estão mais na fila.")

    inicio = _agora()
    nova = Execucao(
        Origem=original.Origem,
        Status="EM_ANDAMENTO",
        IniciadoEm=inicio,
        TotalItens=len(fila),
        TotalSucesso=0,
        TotalFalha=0,
    )
    db.add(nova)
    db.flush()
    for item in fila:
        db.add(
            ExecucaoItem(
                IDExecucao=nova.IDExecucao,
                Ordem=item["Ordem"],
                Paciente=item["Paciente"],
                Status="IGNORADO",
                Tentativas=0,
            )
        )
    db.commit()

    with estado_lock:
        execucoes_em_andamento.add(nova.IDExecucao)
    if background_tasks is not None:
        background_tasks.add_task(processar_execucao, nova.IDExecucao, fila)
    else:
        from concurrent.futures import ThreadPoolExecutor
        ThreadPoolExecutor(max_workers=1).submit(processar_execucao, nova.IDExecucao, fila)
    return ExecucaoIniciarResponse(IDExecucao=nova.IDExecucao, Status="EM_ANDAMENTO")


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