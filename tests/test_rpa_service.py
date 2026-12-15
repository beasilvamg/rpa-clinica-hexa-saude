import unittest
from datetime import datetime
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from database.connection import Base
from database.models import Execucao, ExecucaoItem
from services import rpa_service


class ProcessarExecucaoPersistenceTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(bind=self.engine)
        self.SessionTeste = sessionmaker(bind=self.engine)
        self.db = self.SessionTeste()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def _criar_execucao(self, iniciado_em, ordens):
        execucao = Execucao(
            Origem="MANUAL",
            Status="EM_ANDAMENTO",
            IniciadoEm=iniciado_em,
            TotalItens=len(ordens),
            TotalSucesso=0,
            TotalFalha=0,
            Itens=[
                ExecucaoItem(
                    Ordem=ordem,
                    Paciente=f"Paciente {ordem}",
                    Status="IGNORADO",
                    Tentativas=0,
                )
                for ordem in ordens
            ],
        )
        self.db.add(execucao)
        self.db.commit()
        return execucao

    @staticmethod
    def _fila(*ordens):
        return [
            {
                "Ordem": ordem,
                "Paciente": f"Paciente {ordem}",
            }
            for ordem in ordens
        ]

    def _abrir_sessao_de_processamento(self):
        return self.SessionTeste()

    def test_cancelamento_preserva_sucesso_e_registra_item_nao_processado(self):
        execucao = self._criar_execucao("2026-12-14 10:00:00", [1, 2])

        with (
            patch.object(
                rpa_service,
                "SessionLocal",
                side_effect=self._abrir_sessao_de_processamento,
            ),
            patch.object(
                rpa_service,
                "execucao_cancelada",
                side_effect=[False, True, True],
            ),
            patch.object(rpa_service, "finalizar_execucao") as finalizar,
            patch.object(rpa_service, "executar_agendamento") as agendar,
        ):
            rpa_service.processar_execucao(execucao.IDExecucao, self._fila(1, 2))

        self.db.expire_all()
        persistida = self.db.get(Execucao, execucao.IDExecucao)
        itens = {
            item.Ordem: item
            for item in self.db.query(ExecucaoItem)
            .filter_by(IDExecucao=execucao.IDExecucao)
            .all()
        }

        self.assertEqual(persistida.Status, "SUCESSO_PARCIAL")
        self.assertEqual(persistida.TotalSucesso, 1)
        self.assertEqual(persistida.TotalFalha, 1)
        self.assertEqual(itens[1].Status, "SUCESSO")
        self.assertEqual(itens[2].Status, "IGNORADO")
        self.assertIn("cancelada", itens[2].MensagemErro)
        self.assertIsNotNone(itens[2].ProcessadoEm)
        agendar.assert_called_once_with(self._fila(1, 2)[0])
        finalizar.assert_called_once_with(execucao.IDExecucao)

    def test_erro_inesperado_finaliza_execucao_e_persiste_mensagem(self):
        execucao = self._criar_execucao("2026-12-14 10:00:00", [1])

        with (
            patch.object(
                rpa_service,
                "SessionLocal",
                side_effect=self._abrir_sessao_de_processamento,
            ),
            patch.object(rpa_service, "finalizar_execucao") as finalizar,
            patch.object(
                rpa_service,
                "carregar_fila",
                side_effect=RuntimeError("falha ao carregar a fila"),
            ),
        ):
            with self.assertRaisesRegex(RuntimeError, "falha ao carregar a fila"):
                rpa_service.processar_execucao(execucao.IDExecucao)

        self.db.expire_all()
        persistida = self.db.get(Execucao, execucao.IDExecucao)
        self.assertEqual(persistida.Status, "FALHA")
        self.assertIsNotNone(persistida.FinalizadoEm)
        self.assertIsNotNone(persistida.DuracaoSegundos)
        self.assertIn("falha ao carregar a fila", persistida.MensagemErro)
        finalizar.assert_called_once_with(execucao.IDExecucao)

    def test_data_inicio_invalida_deixa_duracao_none_e_preserva_item_sucesso(self):
        execucao = self._criar_execucao("data-invalida", [1])

        with (
            patch.object(
                rpa_service,
                "SessionLocal",
                side_effect=self._abrir_sessao_de_processamento,
            ),
            patch.object(rpa_service, "execucao_cancelada", return_value=False),
            patch.object(rpa_service, "finalizar_execucao") as finalizar,
            patch.object(rpa_service, "executar_agendamento"),
        ):
            with self.assertRaises(ValueError):
                rpa_service.processar_execucao(execucao.IDExecucao, self._fila(1))

        self.db.expire_all()
        persistida = self.db.get(Execucao, execucao.IDExecucao)
        item = self.db.query(ExecucaoItem).filter_by(
            IDExecucao=execucao.IDExecucao
        ).one()

        self.assertEqual(persistida.Status, "SUCESSO_PARCIAL")
        self.assertEqual(persistida.TotalSucesso, 1)
        self.assertEqual(persistida.DuracaoSegundos, None)
        self.assertIsNotNone(persistida.FinalizadoEm)
        self.assertIn("duracao indisponivel", persistida.MensagemErro)
        self.assertEqual(item.Status, "SUCESSO")
        self.assertEqual(item.Tentativas, 1)
        finalizar.assert_called_once_with(execucao.IDExecucao)


if __name__ == "__main__":
    unittest.main()
