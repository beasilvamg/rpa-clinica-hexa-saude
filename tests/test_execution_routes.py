import unittest
from datetime import datetime

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from api.main import app
from api.routes_executions import detalhar_execucao, listar_execucoes
from api.schemas import ExecucaoDetalheResponse, ExecucaoResponse
from database.connection import Base
from database.models import Execucao, ExecucaoItem


class ExecutionRouteTests(unittest.TestCase):
    def setUp(self):
        # Cada teste usa um banco em memória para não alterar o histórico local.
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(bind=self.engine)
        self.session = sessionmaker(bind=self.engine)()

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    def test_list_returns_executions_newest_first(self):
        older = Execucao(
            Origem="MANUAL",
            Status="SUCESSO",
            IniciadoEm=datetime(2026, 12, 12, 10, 0),
        )
        newer = Execucao(
            Origem="AGENDADA",
            Status="FALHA",
            IniciadoEm=datetime(2026, 12, 13, 10, 0),
        )
        self.session.add_all([older, newer])
        self.session.commit()

        result = listar_execucoes(
            self.session,
            limite=50,
            deslocamento=0,
            status=None,
            origem=None,
        )

        self.assertEqual(
            [execution.IDExecucao for execution in result],
            [newer.IDExecucao, older.IDExecucao],
        )
        self.assertIsInstance(ExecucaoResponse.model_validate(result[0]), ExecucaoResponse)

    def test_detail_returns_execution_and_items(self):
        execution = Execucao(
            Origem="MANUAL",
            Status="SUCESSO",
            IniciadoEm=datetime(2026, 12, 13, 10, 0),
            TotalItens=1,
            TotalSucesso=1,
            Itens=[
                ExecucaoItem(
                    Ordem=1,
                    Paciente="Paciente de teste",
                    Status="SUCESSO",
                    Tentativas=1,
                )
            ],
        )
        self.session.add(execution)
        self.session.commit()

        result = detalhar_execucao(execution.IDExecucao, self.session)
        response = ExecucaoDetalheResponse.model_validate(result)

        self.assertEqual(response.IDExecucao, execution.IDExecucao)
        self.assertEqual(len(response.Itens), 1)
        self.assertEqual(response.Itens[0].Paciente, "Paciente de teste")

    def test_detail_returns_404_for_unknown_execution(self):
        with self.assertRaises(HTTPException) as error:
            detalhar_execucao(999, self.session)

        self.assertEqual(error.exception.status_code, 404)

    def test_execution_json_omits_fractional_seconds(self):
        response = ExecucaoDetalheResponse(
            IDExecucao=1,
            Origem="MANUAL",
            Status="SUCESSO",
            IniciadoEm=datetime(2026, 12, 13, 10, 0, 0, 123456),
            FinalizadoEm=None,
            DuracaoSegundos=1.0,
            TotalItens=1,
            TotalSucesso=1,
            TotalFalha=0,
            Itens=[
                {
                    "IDExecucaoItem": 1,
                    "IDExecucao": 1,
                    "Ordem": 1,
                    "Paciente": "Paciente de teste",
                    "Status": "SUCESSO",
                    "Tentativas": 1,
                    "ProcessadoEm": datetime(2026, 12, 13, 10, 0, 1, 654321),
                }
            ],
        )
        response_json = response.model_dump_json()

        self.assertIn('"IniciadoEm":"2026-12-13T10:00:00"', response_json)
        self.assertIn('"ProcessadoEm":"2026-12-13T10:00:01"', response_json)

    def test_execution_routes_are_registered_in_the_app(self):
        # OpenAPI mostra os caminhos incluídos mesmo quando FastAPI os agrupa internamente.
        registered_paths = app.openapi()["paths"]

        self.assertIn("/execucoes", registered_paths)
        self.assertIn("/execucoes/{IDExecucao}", registered_paths)
        self.assertIn("get", registered_paths["/execucoes"])
        self.assertIn("get", registered_paths["/execucoes/{IDExecucao}"])


if __name__ == "__main__":
    unittest.main()
