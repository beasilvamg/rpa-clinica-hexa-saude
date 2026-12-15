import asyncio
import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import Mock, patch

from api import main, scheduler as scheduler_module
from database.connection import Base
from database.models import Execucao
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from services.execution_state import (
    finalizar_execucao,
    liberar_reserva_execucao,
    reservar_execucao,
    tem_execucao_em_andamento,
)


class SchedulerConfigurationTests(unittest.TestCase):
    def setUp(self):
        self.scheduler = Mock()
        self.scheduler.running = False
        self.scheduler.get_job.return_value = SimpleNamespace(
            next_run_time=datetime(2026, 12, 14, 12, 30)
        )
        self.scheduler.start.side_effect = lambda: setattr(
            self.scheduler, "running", True
        )
        self.scheduler.shutdown.side_effect = lambda **_kwargs: setattr(
            self.scheduler, "running", False
        )
        self.scheduler_patcher = patch.object(
            scheduler_module, "scheduler", self.scheduler
        )
        self.scheduler_patcher.start()
        self.addCleanup(self.scheduler_patcher.stop)
        self.env_patcher = patch.dict("os.environ", {}, clear=True)
        self.env_patcher.start()
        self.addCleanup(self.env_patcher.stop)
        self.dotenv_patcher = patch.object(scheduler_module, "load_dotenv")
        self.dotenv_patcher.start()
        self.addCleanup(self.dotenv_patcher.stop)
        scheduler_module.proxima_execucao = None
        self.addCleanup(setattr, scheduler_module, "proxima_execucao", None)

    def test_uses_default_interval_of_thirty_minutes(self):
        scheduler_module.programar_execucao()

        self.scheduler.add_job.assert_called_once()
        args, kwargs = self.scheduler.add_job.call_args
        self.assertEqual(args[1], "interval")
        self.assertEqual(kwargs["hours"], 0.5)
        self.scheduler.start.assert_called_once_with()

    def test_uses_custom_interval(self):
        import os

        os.environ["RPA_SCHEDULE_INTERVAL_HOURS"] = "2"
        scheduler_module.programar_execucao()

        kwargs = self.scheduler.add_job.call_args.kwargs
        self.assertEqual(self.scheduler.add_job.call_args.args[1], "interval")
        self.assertEqual(kwargs["hours"], 2.0)

    def test_cron_takes_precedence_over_custom_interval(self):
        import os

        os.environ["RPA_SCHEDULE_INTERVAL_HOURS"] = "2"
        os.environ["RPA_SCHEDULE_CRON"] = "15 8 * * 1-5"
        scheduler_module.programar_execucao()

        args, kwargs = self.scheduler.add_job.call_args
        self.assertEqual(args[1], "cron")
        self.assertEqual(
            kwargs,
            {
                "minute": "15",
                "hour": "8",
                "day": "*",
                "month": "*",
                "day_of_week": "1-5",
                "id": "rpa",
            },
        )


class SchedulerLifespanTests(unittest.TestCase):
    def test_lifespan_starts_and_stops_scheduler(self):
        async def run_lifespan():
            async with main.lifespan(main.app):
                self.assertTrue(programar.called)
                self.assertFalse(parar.called)

        with (
            patch.object(main.Base.metadata, "create_all") as create_all,
            patch.object(main, "programar_execucao") as programar,
            patch.object(main, "parar_scheduler") as parar,
        ):
            asyncio.run(run_lifespan())

        create_all.assert_called_once_with(bind=main.db)
        programar.assert_called_once_with()
        parar.assert_called_once_with()


class ScheduledExecutionJobTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(bind=self.engine)
        self.session = sessionmaker(bind=self.engine)()

        self.scheduler = Mock()
        self.scheduler.running = False
        self.scheduler_patcher = patch.object(
            scheduler_module, "scheduler", self.scheduler
        )
        self.scheduler_patcher.start()
        self.env_patcher = patch.dict("os.environ", {}, clear=True)
        self.env_patcher.start()
        self.dotenv_patcher = patch.object(scheduler_module, "load_dotenv")
        self.dotenv_patcher.start()
        self.session_factory_patcher = patch.object(
            scheduler_module, "SessionLocal", return_value=self.session
        )
        self.session_factory_patcher.start()

    def tearDown(self):
        self.dotenv_patcher.stop()
        self.session_factory_patcher.stop()
        self.env_patcher.stop()
        self.scheduler_patcher.stop()
        for execucao in self.session.query(Execucao).all():
            finalizar_execucao(execucao.IDExecucao)
        self.session.close()
        self.engine.dispose()

    def _job(self):
        scheduler_module.programar_execucao()
        return self.scheduler.add_job.call_args.args[0]

    def test_skips_job_and_logs_warning_when_robot_is_busy(self):
        reservation = reservar_execucao()
        carregar_fila_patcher = patch.object(scheduler_module, "carregar_fila")
        carregar_fila = carregar_fila_patcher.start()
        self.addCleanup(carregar_fila_patcher.stop)

        try:
            with self.assertLogs(scheduler_module.logger, level="WARNING") as logs:
                self._job()()
            carregar_fila.assert_not_called()
            self.assertIn("robô já está ocupado", logs.output[0])
            self.assertTrue(tem_execucao_em_andamento())
        finally:
            liberar_reserva_execucao(reservation)

    def test_empty_queue_releases_reservation(self):
        with patch.object(scheduler_module, "carregar_fila", return_value=[]):
            self._job()()

        self.assertFalse(tem_execucao_em_andamento())
        self.assertEqual(self.session.query(Execucao).count(), 0)

    def test_error_releases_reservation(self):
        with patch.object(
            scheduler_module,
            "carregar_fila",
            side_effect=RuntimeError("queue unavailable"),
        ):
            with self.assertLogs(scheduler_module.logger, level="ERROR"):
                with self.assertRaisesRegex(RuntimeError, "queue unavailable"):
                    self._job()()

        self.assertFalse(tem_execucao_em_andamento())

    def test_scheduled_execution_is_recorded_as_agendada(self):
        fila = [
            {
                "Ordem": 7,
                "Paciente": "Paciente de homologação",
            }
        ]
        with (
            patch.object(scheduler_module, "carregar_fila", return_value=fila),
            patch.object(scheduler_module, "processar_execucao") as processar,
        ):
            self._job()()

        execucao = self.session.query(Execucao).one()
        self.assertEqual(execucao.Origem, "AGENDADA")
        processar.assert_called_once_with(execucao.IDExecucao, fila)
        self.assertFalse(tem_execucao_em_andamento())
