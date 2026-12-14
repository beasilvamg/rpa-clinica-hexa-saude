import importlib
import os
import unittest
from unittest.mock import MagicMock, patch


class RpaTests(unittest.TestCase):
    def test_import_does_not_open_browser_or_require_environment(self):
        with patch.dict(os.environ, {"K_URL": "", "K_PROTOCOLO": ""}):
            with patch("selenium.webdriver.Chrome") as chrome:
                rpa = importlib.import_module("rpa")
                importlib.reload(rpa)

        chrome.assert_not_called()

    def test_queue_item_is_converted_to_agendamento_data(self):
        import rpa

        item = {
            "Ordem": 4,
            "Paciente": "Paciente de teste",
            "Data": "2027-03-17",
            "Hora": "17:00",
            "CrmMedico": "445566-RJ",
            "Medico": "Dra. Exemplo",
            "TipoConsulta": "Retorno",
            "Removido": False,
        }

        dados = rpa.DadosAgendamento.from_item(item)

        self.assertEqual(dados.Ordem, 4)
        self.assertEqual(dados.Paciente, "Paciente de teste")
        self.assertEqual(dados.CrmMedico, "445566-RJ")

    def test_queue_item_missing_required_field_is_rejected(self):
        import rpa

        with self.assertRaisesRegex(ValueError, "TipoConsulta"):
            rpa.DadosAgendamento.from_item(
                {
                    "Ordem": 1,
                    "Paciente": "Paciente de teste",
                    "Data": "2027-03-17",
                    "Hora": "17:00",
                    "CrmMedico": "445566-RJ",
                    "Medico": "Dra. Exemplo",
                }
            )

    def test_browser_is_closed_after_patient_processing(self):
        import rpa

        navegador = MagicMock()
        item = {
            "Ordem": 1,
            "Paciente": "Paciente de teste",
            "Data": "2027-03-17",
            "Hora": "17:00",
            "CrmMedico": "445566-RJ",
            "Medico": "Dra. Exemplo",
            "TipoConsulta": "Retorno",
        }

        with (
            patch.object(rpa, "_obter_configuracao", return_value=("https://example.test", "protocolo-teste", False)),
            patch.object(rpa, "acessarPlataforma", return_value=navegador),
            patch.object(rpa, "validarDadosPacientes", return_value=True),
            patch.object(rpa, "agendarConsulta"),
            patch.object(rpa, "acessarAgendamento"),
            patch.object(rpa, "dadosPaciente"),
            patch.object(rpa, "confirmarConsulta"),
            patch.object(rpa, "pacienteAgendado") as confirmar,
        ):
            rpa.executar_agendamento(item)

        confirmar.assert_called_once_with(navegador)
        navegador.quit.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
