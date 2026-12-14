import unittest
from datetime import datetime

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from database.connection import Base
from database.models import Execucao, ExecucaoItem


class ExecucaoModelTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(bind=self.engine)
        self.Session = sessionmaker(bind=self.engine)
        self.session = self.Session()

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    def test_persists_execution_and_related_items(self):
        execucao = Execucao(
            Origem="MANUAL",
            Status="SUCESSO_PARCIAL",
            IniciadoEm=datetime(2026, 12, 13, 12, 0),
            TotalItens=2,
            TotalSucesso=1,
            TotalFalha=1,
            Itens=[
                ExecucaoItem(
                    Ordem=1,
                    Paciente="Paciente com sucesso",
                    Status="SUCESSO",
                    Tentativas=1,
                ),
                ExecucaoItem(
                    Ordem=2,
                    Paciente="Paciente com falha",
                    Status="FALHA",
                    Tentativas=2,
                    MensagemErro="Erro no agendamento",
                ),
            ],
        )

        self.session.add(execucao)
        self.session.commit()
        id_execucao = execucao.IDExecucao
        self.session.expire_all()

        persistida = self.session.get(Execucao, id_execucao)

        self.assertIsNotNone(persistida)
        self.assertEqual(persistida.TotalItens, 2)
        self.assertEqual(persistida.TotalSucesso, 1)
        self.assertEqual(persistida.TotalFalha, 1)
        self.assertEqual(
            sorted(
                (item.Ordem, item.Paciente, item.Status)
                for item in persistida.Itens
            ),
            [
                (1, "Paciente com sucesso", "SUCESSO"),
                (2, "Paciente com falha", "FALHA"),
            ],
        )

    def test_datetime_columns_do_not_store_microseconds(self):
        execucao = Execucao(
            Origem="MANUAL",
            Status="SUCESSO",
            IniciadoEm=datetime(2026, 12, 13, 12, 55, 13, 555839),
            FinalizadoEm=datetime(2026, 12, 13, 12, 56, 20, 123456),
            Itens=[
                ExecucaoItem(
                    Ordem=1,
                    Paciente="Paciente",
                    Status="SUCESSO",
                    ProcessadoEm=datetime(2026, 12, 13, 12, 56, 21, 987654),
                )
            ],
        )

        self.session.add(execucao)
        self.session.commit()

        iniciado = self.session.execute(
            text("SELECT IniciadoEm FROM Execucao")
        ).scalar_one()
        finalizado = self.session.execute(
            text("SELECT FinalizadoEm FROM Execucao")
        ).scalar_one()
        processado = self.session.execute(
            text("SELECT ProcessadoEm FROM Execucao_Itens")
        ).scalar_one()

        self.assertEqual(iniciado, "2026-12-13 12:55:13")
        self.assertEqual(finalizado, "2026-12-13 12:56:20")
        self.assertEqual(processado, "2026-12-13 12:56:21")

    def test_deleting_execution_cascades_to_its_items(self):
        execucao = Execucao(
            Origem="AGENDADA",
            Status="FALHA",
            IniciadoEm=datetime(2026, 12, 13, 12, 0),
            Itens=[
                ExecucaoItem(
                    Ordem=1,
                    Paciente="Paciente",
                    Status="FALHA",
                )
            ],
        )
        self.session.add(execucao)
        self.session.commit()
        id_execucao = execucao.IDExecucao

        self.session.delete(execucao)
        self.session.commit()

        self.assertIsNone(self.session.get(Execucao, id_execucao))
        self.assertEqual(self.session.query(ExecucaoItem).count(), 0)


if __name__ == "__main__":
    unittest.main()
