import logging
from datetime import datetime

from services.execution_state import execucao_cancelada, finalizar_execucao
from database.connection import SessionLocal
from database.models import Execucao, ExecucaoItem
from integrations.hexa_api import remover_paciente
from rpa import RemocaoPendenteError, carregar_fila, executar_agendamento


logger = logging.getLogger(__name__)
REMOVER_PENDENTE_PREFIX = "AGENDAMENTO_CONFIRMADO; REMOCAO_HEXA_PENDENTE:"


def data_hora_atual() -> datetime:
    return datetime.now().replace(microsecond=0)


def _definir_status_execucao(execucao: Execucao) -> None:
    if execucao.TotalFalha == 0:
        execucao.Status = "SUCESSO"
    elif execucao.TotalSucesso == 0:
        execucao.Status = "FALHA"
    else:
        execucao.Status = "SUCESSO_PARCIAL"


def _remover_paciente_pendente(ordem: int) -> None:
    resposta = remover_paciente(ordem)
    if isinstance(resposta, dict) and resposta.get("JaRemovido"):
        return
    if (
        isinstance(resposta, dict)
        and resposta.get("Ordem") == ordem
        and resposta.get("Removido") is True
    ):
        return
    mensagem = resposta.get("Mensagem") if isinstance(resposta, dict) else None
    raise RuntimeError(
        mensagem or f"A API Hexa não confirmou a remoção da ordem {ordem}."
    )


def filtrar_fila_com_remocao_pendente(db, fila: list[dict]) -> list[dict]:
    """Evita reagendar ordens cujo agendamento já foi confirmado."""
    itens_falhos = db.query(ExecucaoItem).filter(
        ExecucaoItem.Status == "FALHA",
        ExecucaoItem.MensagemErro.isnot(None),
    ).all()
    ordens_pendentes = {
        item.Ordem
        for item in itens_falhos
        if item.MensagemErro.startswith(REMOVER_PENDENTE_PREFIX)
    }
    return [item for item in fila if item["Ordem"] not in ordens_pendentes]


def processar_execucao(IDExecucao: int, fila: list[dict] | None = None) -> None:
    """Processa os pacientes da fila e registra o resultado da execução."""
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
            if execucao_cancelada(IDExecucao):
                remocao_pendente = bool(
                    item.MensagemErro
                    and item.MensagemErro.startswith(REMOVER_PENDENTE_PREFIX)
                )
                if remocao_pendente:
                    # Mantém a marca para a próxima execução repetir somente o PUT.
                    item.Status = "FALHA"
                    execucao.TotalFalha += 1
                else:
                    item.Status = "IGNORADO"
                    item.MensagemErro = "Execução cancelada pelo usuário."
                    execucao.TotalFalha += 1
                item.ProcessadoEm = data_hora_atual()
                db.commit()
                continue

            item.Tentativas += 1
            try:
                remocao_pendente = bool(
                    item.MensagemErro
                    and item.MensagemErro.startswith(REMOVER_PENDENTE_PREFIX)
                )
                if remocao_pendente:
                    _remover_paciente_pendente(item.Ordem)
                else:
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
            except RemocaoPendenteError as erro:
                item.Status = "FALHA"
                item.MensagemErro = f"{REMOVER_PENDENTE_PREFIX} {erro}"
                execucao.TotalFalha += 1
            except Exception as erro:
                item.Status = "FALHA"
                if (
                    item.MensagemErro
                    and item.MensagemErro.startswith(REMOVER_PENDENTE_PREFIX)
                ):
                    item.MensagemErro = f"{REMOVER_PENDENTE_PREFIX} {erro}"
                else:
                    item.MensagemErro = str(erro)
                execucao.TotalFalha += 1
            finally:
                item.ProcessadoEm = data_hora_atual()
                db.commit()

        finalizado_em = data_hora_atual()
        iniciado_em = datetime.strptime(
            execucao.IniciadoEm,
            "%Y-%m-%d %H:%M:%S",
        )
        execucao.DuracaoSegundos = (finalizado_em - iniciado_em).total_seconds()
        execucao.FinalizadoEm = finalizado_em
        if execucao_cancelada(IDExecucao):
            execucao.Status = "SUCESSO_PARCIAL" if execucao.TotalSucesso else "FALHA"
            execucao.MensagemErro = "Execução cancelada pelo usuário."
        else:
            _definir_status_execucao(execucao)
        db.commit()
    except Exception as erro:
        logger.exception(
            "Erro inesperado ao processar a execucao %s.",
            IDExecucao,
        )
        try:
            db.rollback()
            execucao = db.query(Execucao).filter(
                Execucao.IDExecucao == IDExecucao
            ).first()
            if execucao is None:
                logger.error(
                    "Nao foi possivel finalizar a execucao %s: registro nao encontrado.",
                    IDExecucao,
                )
            else:
                finalizado_em = data_hora_atual()
                execucao.FinalizadoEm = finalizado_em
                try:
                    iniciado_em = datetime.strptime(
                        execucao.IniciadoEm,
                        "%Y-%m-%d %H:%M:%S",
                    )
                    execucao.DuracaoSegundos = (
                        finalizado_em - iniciado_em
                    ).total_seconds()
                    execucao.MensagemErro = str(erro)
                except (TypeError, ValueError) as erro_duracao:
                    logger.exception(
                        "Nao foi possivel calcular a duracao da execucao %s.",
                        IDExecucao,
                    )
                    execucao.DuracaoSegundos = None
                    execucao.MensagemErro = (
                        f"{erro}; duracao indisponivel: {erro_duracao}"
                    )
                execucao.Status = (
                    "SUCESSO_PARCIAL" if execucao.TotalSucesso else "FALHA"
                )
                db.commit()
        except Exception:
            logger.exception(
                "Falha ao persistir a finalizacao da execucao %s.",
                IDExecucao,
            )
            try:
                db.rollback()
            except Exception:
                logger.exception(
                    "Falha ao reverter a sessao apos erro na finalizacao %s.",
                    IDExecucao,
                )
        raise
    finally:
        finalizar_execucao(IDExecucao)
        db.close()
