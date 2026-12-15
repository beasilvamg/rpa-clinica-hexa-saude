import unittest
from contextlib import asynccontextmanager
from datetime import datetime
from unittest.mock import ANY, patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from api.auth import exigir_api_key
from api.main import app
from database.connection import Base, get_db
from database.models import Execucao, ExecucaoItem
from services.execution_state import (
    converter_reserva_em_execucao,
    execucao_cancelada,
    finalizar_execucao,
    registrar_execucao_em_andamento,
    tem_execucao_em_andamento,
)


@asynccontextmanager
async def _lifespan_vazio(_app):
    yield


class Rf02HttpTests(unittest.TestCase):
    def setUp(self):
        self._lifespan_original = app.router.lifespan_context
        self._overrides_originais = app.dependency_overrides.copy()
        app.router.lifespan_context = _lifespan_vazio

        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(bind=self.engine)
        self.SessionTeste = sessionmaker(
            autocommit=False,
            autoflush=False,
            bind=self.engine,
        )
        self.session = self.SessionTeste()
        self.ids_estado = set()

        def override_get_db():
            db = self.SessionTeste()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = override_get_db
        app.dependency_overrides[exigir_api_key] = lambda: None

        self.client = TestClient(app)
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)
        for id_execucao in self.ids_estado:
            finalizar_execucao(id_execucao)
        app.dependency_overrides.clear()
        app.dependency_overrides.update(self._overrides_originais)
        app.router.lifespan_context = self._lifespan_original
        self.session.close()
        self.engine.dispose()

    @staticmethod
    def _item_fila(ordem=1, paciente="Paciente de teste"):
        return {
            "Ordem": ordem,
            "Paciente": paciente,
            "Data": "2027-03-17",
            "Hora": "17:00",
            "CrmMedico": "445566-RJ",
            "Medico": "Dra. Exemplo",
            "TipoConsulta": "Retorno",
        }

    def _criar_execucao(
        self,
        status="FALHA",
        itens=None,
        total_sucesso=0,
        total_falha=0,
        iniciado_em=datetime(2026, 12, 13, 10, 0),
        duracao=None,
    ):
        execucao = Execucao(
            Origem="MANUAL",
            Status=status,
            IniciadoEm=iniciado_em,
            TotalItens=len(itens or []),
            TotalSucesso=total_sucesso,
            TotalFalha=total_falha,
            DuracaoSegundos=duracao,
            Itens=itens or [],
        )
        self.session.add(execucao)
        self.session.commit()
        return execucao

    def test_post_execucoes_returns_202_and_schedules_mocked_processor(self):
        fila = [self._item_fila()]
        with (
            patch("services.execution_service.carregar_fila", return_value=fila),
            patch("services.execution_service.processar_execucao") as processar,
            patch(
                "services.execution_service.converter_reserva_em_execucao",
                wraps=converter_reserva_em_execucao,
            ) as registrar,
        ):
            response = self.client.post(
                "/execucoes",
                json={"Origem": "MANUAL"},
            )

        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json()["Status"], "EM_ANDAMENTO")
        self.assertIsInstance(response.json()["IDExecucao"], int)
        self.ids_estado.add(response.json()["IDExecucao"])
        processar.assert_called_once_with(response.json()["IDExecucao"], fila)
        registrar.assert_called_once_with(ANY, response.json()["IDExecucao"])

        execucao = self.session.get(Execucao, response.json()["IDExecucao"])
        self.assertEqual(execucao.TotalItens, 1)
        self.assertEqual(len(execucao.Itens), 1)

    def test_post_execucoes_always_records_manual_origin(self):
        fila = [self._item_fila()]
        with (
            patch("services.execution_service.carregar_fila", return_value=fila),
            patch("services.execution_service.processar_execucao"),
        ):
            response = self.client.post(
                "/execucoes",
                json={"Origem": "AGENDADA"},
            )

        self.assertEqual(response.status_code, 202)
        self.ids_estado.add(response.json()["IDExecucao"])
        execucao = self.session.get(Execucao, response.json()["IDExecucao"])
        self.assertEqual(execucao.Origem, "MANUAL")

    def test_post_execucoes_returns_409_when_an_execution_is_running(self):
        id_em_andamento = 987652
        registrar_execucao_em_andamento(id_em_andamento)
        self.ids_estado.add(id_em_andamento)

        response = self.client.post(
            "/execucoes",
            json={"Origem": "MANUAL"},
        )

        self.assertEqual(response.status_code, 409)

    def test_post_execucoes_releases_reservation_when_queue_is_empty(self):
        with patch("services.execution_service.carregar_fila", return_value=[]):
            response = self.client.post(
                "/execucoes",
                json={"Origem": "MANUAL"},
            )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(tem_execucao_em_andamento())

    def test_post_execucoes_releases_reservation_when_queue_loading_fails(self):
        with patch(
            "services.execution_service.carregar_fila",
            side_effect=RuntimeError("queue unavailable"),
        ):
            with self.assertRaisesRegex(RuntimeError, "queue unavailable"):
                self.client.post(
                    "/execucoes",
                    json={"Origem": "MANUAL"},
                )

        self.assertFalse(tem_execucao_em_andamento())

    def test_get_metricas_returns_200_and_expected_structure(self):
        self._criar_execucao(
            status="SUCESSO",
            total_sucesso=2,
            duracao=10.0,
            iniciado_em=datetime(2026, 12, 13, 10, 0),
        )
        self._criar_execucao(
            status="SUCESSO_PARCIAL",
            total_sucesso=1,
            total_falha=1,
            duracao=20.0,
            iniciado_em=datetime(2026, 12, 13, 11, 0),
        )
        proxima = datetime(2026, 12, 14, 9, 30)

        with patch("api.routes_metrics.obter_proxima_execucao", return_value=proxima):
            response = self.client.get("/metricas")

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(
            set(body),
            {
                "TotalExecucoes",
                "ItensSucesso",
                "ItensFalha",
                "TaxaSucesso",
                "DuracaoMedia",
                "UltimaExecucao",
                "ProximaExecucaoAgendada",
            },
        )
        self.assertEqual(body["TotalExecucoes"], 2)
        self.assertEqual(body["ItensSucesso"], 3)
        self.assertEqual(body["ItensFalha"], 1)
        self.assertEqual(body["TaxaSucesso"], 75.0)
        self.assertEqual(body["DuracaoMedia"], 15.0)
        self.assertEqual(body["UltimaExecucao"], "2026-12-13T11:00:00")
        self.assertEqual(body["ProximaExecucaoAgendada"], "2026-12-14T09:30:00")

    def test_post_cancelar_succeeds_for_running_execution(self):
        execucao = self._criar_execucao(status="EM_ANDAMENTO")
        self.ids_estado.add(execucao.IDExecucao)

        response = self.client.post(
            f"/execucoes/{execucao.IDExecucao}/cancelar"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "mensagem": "Cancelamento solicitado.",
                "IDExecucao": execucao.IDExecucao,
            },
        )
        self.assertTrue(execucao_cancelada(execucao.IDExecucao))

    def test_post_cancelar_returns_404_for_unknown_execution(self):
        response = self.client.post("/execucoes/987654/cancelar")

        self.assertEqual(response.status_code, 404)

    def test_post_cancelar_returns_409_for_finished_execution(self):
        execucao = self._criar_execucao(status="SUCESSO")

        response = self.client.post(
            f"/execucoes/{execucao.IDExecucao}/cancelar"
        )

        self.assertEqual(response.status_code, 409)

    def test_post_reprocessar_succeeds_and_schedules_mocked_processor(self):
        original = self._criar_execucao(
            status="FALHA",
            total_falha=1,
            itens=[
                ExecucaoItem(
                    Ordem=1,
                    Paciente="Paciente de teste",
                    Status="FALHA",
                    Tentativas=1,
                )
            ],
        )
        fila = [self._item_fila()]
        with (
            patch("services.execution_service.carregar_fila", return_value=fila),
            patch("services.execution_service.processar_execucao") as processar,
            patch(
                "services.execution_service.converter_reserva_em_execucao",
                wraps=converter_reserva_em_execucao,
            ) as registrar,
        ):
            response = self.client.post(
                f"/execucoes/{original.IDExecucao}/reprocessar"
            )

        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json()["Status"], "EM_ANDAMENTO")
        novo_id = response.json()["IDExecucao"]
        self.ids_estado.add(novo_id)
        self.assertNotEqual(novo_id, original.IDExecucao)
        processar.assert_called_once_with(novo_id, fila)
        registrar.assert_called_once_with(ANY, novo_id)

        nova_execucao = self.session.get(Execucao, novo_id)
        self.assertEqual(nova_execucao.TotalItens, 1)
        self.assertEqual(nova_execucao.Itens[0].Status, "IGNORADO")

    def test_post_reprocessar_returns_404_for_unknown_execution(self):
        response = self.client.post("/execucoes/987654/reprocessar")

        self.assertEqual(response.status_code, 404)

    def test_post_reprocessar_returns_409_when_an_execution_is_running(self):
        original = self._criar_execucao(
            status="FALHA",
            total_falha=1,
            itens=[
                ExecucaoItem(
                    Ordem=1,
                    Paciente="Paciente de teste",
                    Status="FALHA",
                    Tentativas=1,
                )
            ],
        )
        id_em_andamento = 987653
        registrar_execucao_em_andamento(id_em_andamento)
        self.ids_estado.add(id_em_andamento)

        response = self.client.post(
            f"/execucoes/{original.IDExecucao}/reprocessar"
        )

        self.assertEqual(response.status_code, 409)

    def test_post_reprocessar_returns_400_when_no_failed_items_exist(self):
        original = self._criar_execucao(status="SUCESSO")

        response = self.client.post(
            f"/execucoes/{original.IDExecucao}/reprocessar"
        )

        self.assertEqual(response.status_code, 400)

    def test_post_reprocessar_returns_400_when_failed_item_is_not_in_queue(self):
        original = self._criar_execucao(
            status="FALHA",
            total_falha=1,
            itens=[
                ExecucaoItem(
                    Ordem=1,
                    Paciente="Paciente de teste",
                    Status="FALHA",
                    Tentativas=1,
                )
            ],
        )
        with patch("services.execution_service.carregar_fila", return_value=[]):
            response = self.client.post(
                f"/execucoes/{original.IDExecucao}/reprocessar"
            )

        self.assertEqual(response.status_code, 400)


if __name__ == "__main__":
    unittest.main()
