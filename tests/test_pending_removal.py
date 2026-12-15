import unittest
from datetime import datetime
from unittest.mock import MagicMock, patch

from fastapi import BackgroundTasks
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import rpa
from database.connection import Base
from database.models import Execucao, ExecucaoItem
from services import execution_service, rpa_service
from services.execution_state import finalizar_execucao


class PendingRemovalTests(unittest.TestCase):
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

    def _criar_execucao(self, *, status_execucao, status_item, mensagem=None):
        execucao = Execucao(
            Origem="MANUAL",
            Status=status_execucao,
            IniciadoEm=datetime(2026, 12, 14, 18, 0),
            TotalItens=1,
            TotalSucesso=0,
            TotalFalha=1 if status_item == "FALHA" else 0,
            Itens=[
                ExecucaoItem(
                    Ordem=7,
                    Paciente="Paciente de teste",
                    Status=status_item,
                    Tentativas=0,
                    MensagemErro=mensagem,
                )
            ],
        )
        self.db.add(execucao)
        self.db.commit()
        return execucao

    @staticmethod
    def _item_fila():
        return {
            "Ordem": 7,
            "Paciente": "Paciente de teste",
            "Data": "2027-03-17",
            "Hora": "17:00",
            "CrmMedico": "445566-RJ",
            "Medico": "Dra. Exemplo",
            "TipoConsulta": "Retorno",
        }

    def test_put_failure_after_screen_confirmation_is_marked_pending(self):
        navegador = MagicMock()
        with (
            patch.object(rpa, "_obter_configuracao", return_value=("url", "protocolo", True)),
            patch.object(rpa, "acessarPlataforma", return_value=navegador),
            patch.object(rpa, "agendarConsulta"),
            patch.object(rpa, "acessarAgendamento"),
            patch.object(rpa, "dadosPaciente"),
            patch.object(rpa, "confirmarConsulta"),
            patch.object(rpa, "validarDadosPacientes", return_value=True),
            patch.object(rpa, "pacienteAgendado", return_value=MagicMock()),
            patch.object(
                rpa,
                "remover_paciente",
                return_value={"Mensagem": "API Hexa indisponível"},
            ) as remover,
        ):
            with self.assertRaises(rpa.RemocaoPendenteError):
                rpa.executar_agendamento(self._item_fila())

        remover.assert_called_once_with(7)
        navegador.quit.assert_called_once_with()

    def test_processing_persists_pending_state_after_confirmed_booking(self):
        execucao = self._criar_execucao(
            status_execucao="EM_ANDAMENTO",
            status_item="IGNORADO",
        )
        with (
            patch.object(rpa_service, "SessionLocal", side_effect=self.SessionTeste),
            patch.object(rpa_service, "execucao_cancelada", return_value=False),
            patch.object(rpa_service, "finalizar_execucao", wraps=finalizar_execucao),
            patch.object(
                rpa_service,
                "executar_agendamento",
                side_effect=rpa.RemocaoPendenteError("API Hexa indisponível"),
            ),
        ):
            rpa_service.processar_execucao(execucao.IDExecucao, [self._item_fila()])

        self.db.expire_all()
        item = self.db.query(ExecucaoItem).filter_by(IDExecucao=execucao.IDExecucao).one()
        self.assertEqual(item.Status, "FALHA")
        self.assertTrue(item.MensagemErro.startswith(rpa_service.REMOVER_PENDENTE_PREFIX))

    def test_reprocess_uses_only_put_and_treats_409_as_already_removed(self):
        original = self._criar_execucao(
            status_execucao="FALHA",
            status_item="FALHA",
            mensagem=f"{rpa_service.REMOVER_PENDENTE_PREFIX} API indisponível",
        )
        tarefas = BackgroundTasks()

        with (
            patch.object(execution_service, "carregar_fila") as carregar_fila,
            patch.object(rpa_service, "SessionLocal", side_effect=self.SessionTeste),
            patch.object(rpa_service, "execucao_cancelada", return_value=False),
            patch.object(rpa_service, "remover_paciente", return_value={
                "Mensagem": "Item já removido",
                "JaRemovido": True,
            }) as remover,
            patch.object(rpa_service, "executar_agendamento") as agendar,
        ):
            resposta = execution_service.reprocessar_execucao_servico(
                original.IDExecucao,
                self.db,
                tarefas,
            )
            self.assertEqual(len(tarefas.tasks), 1)
            tarefa = tarefas.tasks[0]
            tarefa.func(*tarefa.args, **tarefa.kwargs)

        carregar_fila.assert_not_called()
        remover.assert_called_once_with(7)
        agendar.assert_not_called()
        self.db.expire_all()
        nova = self.db.query(Execucao).filter_by(IDExecucao=resposta.IDExecucao).one()
        self.assertEqual(nova.Itens[0].Status, "SUCESSO")
        self.assertIsNone(nova.Itens[0].MensagemErro)


if __name__ == "__main__":
    unittest.main()
