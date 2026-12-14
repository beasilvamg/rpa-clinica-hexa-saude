import os
from datetime import datetime

from apscheduler.schedulers.background import BackgroundScheduler
from dotenv import load_dotenv

from api.routes_executions import processar_execucao
from rpa import carregar_fila
from database.connection import SessionLocal
from database.models import Execucao, ExecucaoItem


scheduler = BackgroundScheduler()
proxima_execucao = None


def programar_execucao():
    global proxima_execucao
    load_dotenv()
    if scheduler.running:
        return

    intervalo = os.getenv("RPA_SCHEDULE_INTERVAL_HOURS")
    cron = os.getenv("RPA_SCHEDULE_CRON")
    if not intervalo and not cron:
        return

    def executar_agendada():
        db = SessionLocal()
        try:
            fila = carregar_fila()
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
            processar_execucao(execucao.IDExecucao, fila)
        finally:
            db.close()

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
