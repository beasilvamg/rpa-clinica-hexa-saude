import logging
import os
from datetime import datetime

from apscheduler.schedulers.background import BackgroundScheduler
from dotenv import load_dotenv

from rpa import carregar_fila
from database.connection import SessionLocal
from database.models import Execucao, ExecucaoItem
from services.execution_state import (
    converter_reserva_em_execucao,
    finalizar_execucao,
    liberar_reserva_execucao,
    reservar_execucao,
)
from services.rpa_service import filtrar_fila_com_remocao_pendente, processar_execucao


scheduler = BackgroundScheduler()
proxima_execucao = None
logger = logging.getLogger(__name__)


def programar_execucao():
    global proxima_execucao
    load_dotenv()
    if scheduler.running:
        return

    intervalo = os.getenv("RPA_SCHEDULE_INTERVAL_HOURS")
    cron = os.getenv("RPA_SCHEDULE_CRON")
    if not intervalo:
        intervalo = "0.5"

    def executar_agendada():
        reserva = reservar_execucao()
        if reserva is None:
            logger.warning("Execução agendada ignorada: o robô já está ocupado.")
            return

        db = None
        id_execucao = None
        reserva_convertida = False
        try:
            db = SessionLocal()
            fila = filtrar_fila_com_remocao_pendente(db, carregar_fila())
            if not fila:
                return
            inicio = datetime.now().replace(microsecond=0)
            execucao = Execucao(
                Origem="AGENDADA",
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
            id_execucao = execucao.IDExecucao
            converter_reserva_em_execucao(reserva, id_execucao)
            reserva_convertida = True
            processar_execucao(id_execucao, fila)
        except Exception:
            if db is not None:
                db.rollback()
            logger.exception("Falha ao executar o job agendado do RPA.")
            raise
        finally:
            try:
                if db is not None:
                    db.close()
            finally:
                if reserva_convertida and id_execucao is not None:
                    finalizar_execucao(id_execucao)
                else:
                    liberar_reserva_execucao(reserva)

    if cron:
        scheduler.add_job(executar_agendada, "cron", **_parse_cron(cron), id="rpa")
    else:
        scheduler.add_job(
            executar_agendada,
            "interval",
            hours=float(intervalo),
            id="rpa",
        )
    scheduler.start()
    job = scheduler.get_job("rpa")
    proxima_execucao = job.next_run_time.replace(tzinfo=None) if job else None


def atualizar_proxima_execucao():
    global proxima_execucao
    if not scheduler.running:
        proxima_execucao = None
        return
    job = scheduler.get_job("rpa")
    proxima_execucao = job.next_run_time.replace(tzinfo=None) if job else None


def obter_proxima_execucao():
    return proxima_execucao


def parar_scheduler():
    if scheduler.running:
        scheduler.shutdown(wait=False)


def _parse_cron(valor: str):
    partes = valor.strip().split()
    if len(partes) != 5:
        raise ValueError("RPA_SCHEDULE_CRON deve usar formato cron de 5 campos.")
    minuto, hora, dia, mes, dia_semana = partes
    return {
        "minute": minuto,
        "hour": hora,
        "day": dia,
        "month": mes,
        "day_of_week": dia_semana,
    }
