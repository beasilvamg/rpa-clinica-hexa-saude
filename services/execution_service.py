from fastapi import BackgroundTasks, HTTPException
from sqlalchemy.orm import Session

from api.schemas import ExecucaoCreate, ExecucaoIniciarResponse
from services.rpa_service import (
    REMOVER_PENDENTE_PREFIX,
    data_hora_atual,
    filtrar_fila_com_remocao_pendente,
    processar_execucao,
)
from services.execution_state import (
    converter_reserva_em_execucao,
    finalizar_execucao,
    liberar_reserva_execucao,
    reservar_execucao,
    solicitar_cancelamento,
)
from database.models import Execucao, ExecucaoItem
from rpa import carregar_fila


def iniciar_execucao_servico(
    dados: ExecucaoCreate,
    db: Session,
    background_tasks: BackgroundTasks,
) -> ExecucaoIniciarResponse:
    reserva = reservar_execucao()
    if reserva is None:
        raise HTTPException(
            status_code=409,
            detail="Já existe uma execução em andamento.",
        )

    id_execucao = None
    reserva_convertida = False
    try:
        fila = filtrar_fila_com_remocao_pendente(db, carregar_fila())
        if not fila:
            raise HTTPException(
                status_code=400,
                detail="Não há pacientes pendentes na fila.",
            )

        execucao = Execucao(
            Origem="MANUAL",
            Status="EM_ANDAMENTO",
            IniciadoEm=data_hora_atual(),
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

        id_execucao = execucao.IDExecucao
        converter_reserva_em_execucao(reserva, id_execucao)
        reserva_convertida = True
        background_tasks.add_task(processar_execucao, id_execucao, fila)
        return ExecucaoIniciarResponse(
            IDExecucao=id_execucao,
            Status="EM_ANDAMENTO",
        )
    except Exception:
        db.rollback()
        if reserva_convertida and id_execucao is not None:
            finalizar_execucao(id_execucao)
        raise
    finally:
        if not reserva_convertida:
            liberar_reserva_execucao(reserva)


def cancelar_execucao_servico(IDExecucao: int, db: Session) -> dict:
    execucao = db.query(Execucao).filter(
        Execucao.IDExecucao == IDExecucao
    ).first()
    if execucao is None:
        raise HTTPException(status_code=404, detail="Execução não encontrada.")
    if execucao.Status != "EM_ANDAMENTO":
        raise HTTPException(status_code=409, detail="A execução não está em andamento.")

    solicitar_cancelamento(IDExecucao)
    return {"mensagem": "Cancelamento solicitado.", "IDExecucao": IDExecucao}


def reprocessar_execucao_servico(
    IDExecucao: int,
    db: Session,
    background_tasks: BackgroundTasks,
) -> ExecucaoIniciarResponse:
    original = db.query(Execucao).filter(
        Execucao.IDExecucao == IDExecucao
    ).first()
    if original is None:
        raise HTTPException(status_code=404, detail="Execução não encontrada.")

    reserva = reservar_execucao()
    if reserva is None:
        raise HTTPException(status_code=409, detail="Já existe uma execução em andamento.")

    id_nova = None
    reserva_convertida = False
    try:
        itens_falhos = db.query(ExecucaoItem).filter(
            ExecucaoItem.IDExecucao == IDExecucao,
            ExecucaoItem.Status == "FALHA",
        ).all()
        if not itens_falhos:
            raise HTTPException(
                status_code=400,
                detail="Não há itens com falha para reprocessar.",
            )

        itens_remocao_pendente = [
            item
            for item in itens_falhos
            if item.MensagemErro
            and item.MensagemErro.startswith(REMOVER_PENDENTE_PREFIX)
        ]
        itens_agendamento_falhos = [
            item for item in itens_falhos if item not in itens_remocao_pendente
        ]

        fila_atual = carregar_fila() if itens_agendamento_falhos else []
        ordens_falhas = {falha.Ordem for falha in itens_agendamento_falhos}
        ordens_pendentes = {item.Ordem for item in itens_remocao_pendente}
        fila = [
            item
            for item in fila_atual
            if item["Ordem"] in ordens_falhas
            and item["Ordem"] not in ordens_pendentes
        ]
        if not fila and not itens_remocao_pendente:
            raise HTTPException(
                status_code=400,
                detail="Os itens com falha não estão mais na fila.",
            )

        nova = Execucao(
            Origem=original.Origem,
            Status="EM_ANDAMENTO",
            IniciadoEm=data_hora_atual(),
            TotalItens=len(fila) + len(itens_remocao_pendente),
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
        for item in itens_remocao_pendente:
            db.add(
                ExecucaoItem(
                    IDExecucao=nova.IDExecucao,
                    Ordem=item.Ordem,
                    Paciente=item.Paciente,
                    Status="IGNORADO",
                    Tentativas=0,
                    MensagemErro=item.MensagemErro,
                )
            )
        db.commit()

        id_nova = nova.IDExecucao
        converter_reserva_em_execucao(reserva, id_nova)
        reserva_convertida = True
        background_tasks.add_task(processar_execucao, id_nova, fila)
        return ExecucaoIniciarResponse(IDExecucao=id_nova, Status="EM_ANDAMENTO")
    except Exception:
        db.rollback()
        if reserva_convertida and id_nova is not None:
            finalizar_execucao(id_nova)
        raise
    finally:
        if not reserva_convertida:
            liberar_reserva_execucao(reserva)
