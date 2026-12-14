import unittest
from datetime import datetime

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from api.routes_metrics import consultar_metricas
from database.connection import Base
from database.models import Execucao


class MetricsRouteTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(bind=self.engine)
        self.session = sessionmaker(bind=self.engine)()

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    def test_calculates_metrics_from_persisted_executions(self):
        self.session.add_all(
            [
                Execucao(
                    Origem="MANUAL",
                    Status="SUCESSO",
                    IniciadoEm=datetime(2026, 12, 13, 10, 0),
                    DuracaoSegundos=10.0,
                    TotalItens=2,
                    TotalSucesso=2,
                    TotalFalha=0,
                ),
                Execucao(
                    Origem="AGENDADA",
                    Status="SUCESSO_PARCIAL",
                    IniciadoEm=datetime(2026, 12, 13, 11, 0),
                    DuracaoSegundos=30.0,
                    TotalItens=3,
                    TotalSucesso=2,
                    TotalFalha=1,
                ),
            ]
        )
        self.session.commit()

        result = consultar_metricas(self.session)

        self.assertEqual(result.TotalExecucoes, 2)
        self.assertEqual(result.ItensSucesso, 4)
        self.assertEqual(result.ItensFalha, 1)
        self.assertEqual(result.TaxaSucesso, 80.0)
        self.assertEqual(result.DuracaoMedia, 20.0)
        self.assertEqual(result.UltimaExecucao, datetime(2026, 12, 13, 11, 0))
        self.assertIsNone(result.ProximaExecucaoAgendada)

    def test_returns_zero_metrics_when_database_is_empty(self):
        result = consultar_metricas(self.session)

        self.assertEqual(result.TotalExecucoes, 0)
        self.assertEqual(result.ItensSucesso, 0)
        self.assertEqual(result.ItensFalha, 0)
        self.assertEqual(result.TaxaSucesso, 0.0)
        self.assertEqual(result.DuracaoMedia, 0.0)
        self.assertIsNone(result.UltimaExecucao)
        self.assertIsNone(result.ProximaExecucaoAgendada)

    def test_metrics_json_omits_fractional_seconds(self):
        from api.schemas import MetricasResponse

        response = MetricasResponse(
            TotalExecucoes=1,
            ItensSucesso=1,
            ItensFalha=0,
            TaxaSucesso=100.0,
            DuracaoMedia=12.0,
            UltimaExecucao=datetime(2026, 12, 13, 11, 0, 0, 123456),
            ProximaExecucaoAgendada=None,
        )

        self.assertIn(
            '"UltimaExecucao":"2026-12-13T11:00:00"',
            response.model_dump_json(),
        )


if __name__ == "__main__":
    unittest.main()
