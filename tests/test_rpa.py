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

    def test_field_is_not_finished_until_dom_contains_typed_value(self):
        import rpa

        class CampoFake:
            def __init__(self):
                self.value = ""
                self.clear_calls = 0

            def clear(self):
                self.clear_calls += 1
                self.value = ""

            def send_keys(self, valor):
                self.value = valor

            def get_attribute(self, nome):
                return self.value if nome == "value" else None

        class NavegadorFake:
            def __init__(self, campo):
                self.campo = campo

            def find_element(self, *_localizador):
                return self.campo

        class WaitFake:
            def __init__(self, driver, _tempo):
                self.driver = driver

            def until(self, condicao):
                resultado = condicao(self.driver)
                if not resultado:
                    raise AssertionError("O campo ainda não refletiu o valor digitado.")
                return resultado

        campo = CampoFake()
        navegador = NavegadorFake(campo)
        with (
            patch.object(rpa, "WebDriverWait", WaitFake),
            patch.object(rpa.EC, "element_to_be_clickable", return_value=lambda _driver: campo),
        ):
            resultado = rpa._preencher_campo(
                navegador,
                (rpa.By.ID, "campo-teste"),
                "valor de teste",
            )

        self.assertIs(resultado, campo)
        self.assertEqual(campo.value, "valor de teste")
        self.assertEqual(campo.clear_calls, 0)

    def test_date_field_accepts_native_iso_value_for_expected_local_date(self):
        import rpa

        localizador = (rpa.By.ID, "data")
        self.assertTrue(
            rpa._valor_campo_corresponde(
                localizador,
                "2027-03-23",
                "23/03/2027",
            )
        )
        self.assertFalse(
            rpa._valor_campo_corresponde(
                localizador,
                "2027-03-24",
                "23/03/2027",
            )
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
            patch.object(
                rpa,
                "remover_paciente",
                return_value={"Ordem": 1, "Removido": True},
            ) as remover,
        ):
            rpa.executar_agendamento(item)

        confirmar.assert_called_once_with(navegador, rpa.DadosAgendamento.from_item(item))
        remover.assert_called_once_with(item["Ordem"])
        navegador.quit.assert_called_once_with()

    def test_confirmation_accepts_new_matching_row_and_incremented_counter(self):
        import rpa

        dados = rpa.DadosAgendamento(
            Ordem=1,
            Paciente="Paciente de teste",
            Data="2027-03-17",
            Hora="17:00",
            CrmMedico="445566-RJ",
            Medico="Dra. Exemplo",
            TipoConsulta="Retorno",
        )
        linha = _LinhaAgendamento(
            "novo-id",
            "Paciente de teste",
            "Retorno",
            "17/03/2027 17:00",
            "Dra. Exemplo",
        )
        navegador = _NavegadorFake([], "4")
        botao = MagicMock()
        botao.click.side_effect = lambda: navegador.linhas.append(linha)

        class WaitFake:
            def __init__(self, driver, timeout):
                self.driver = driver

            def until(self, condicao):
                resultado = condicao(self.driver)
                if not resultado:
                    from selenium.common.exceptions import TimeoutException
                    raise TimeoutException()
                return resultado

        with (
            patch.object(rpa, "_ler_contador_agendamentos", side_effect=[3, 4]),
            patch.object(rpa, "WebDriverWait", WaitFake),
            patch.object(rpa.EC, "element_to_be_clickable", return_value=lambda driver: botao),
        ):
            resultado = rpa.pacienteAgendado(navegador, dados)

        self.assertIs(resultado, linha)
        botao.click.assert_called_once_with()

    def test_confirmation_raises_platform_error_message(self):
        import rpa

        erro = MagicMock()
        erro.text = "Horário indisponível"
        erro.is_displayed.return_value = True
        navegador = _NavegadorFake([], "3", erros=[erro])

        self.assertEqual(
            rpa._verificar_resultado_confirmacao(navegador, 3, set()),
            "Horário indisponível",
        )

    def test_confirmation_propagates_platform_error_as_failure(self):
        import rpa

        dados = rpa.DadosAgendamento(
            Ordem=1,
            Paciente="Paciente de teste",
            Data="2027-03-17",
            Hora="17:00",
            CrmMedico="445566-RJ",
            Medico="Dra. Exemplo",
            TipoConsulta="Retorno",
        )
        erro = MagicMock()
        erro.text = "Horário indisponível"
        erro.is_displayed.return_value = True
        navegador = _NavegadorFake([], "3", erros=[erro])
        botao = MagicMock()

        class WaitFake:
            def __init__(self, driver, timeout):
                self.driver = driver

            def until(self, condicao):
                return condicao(self.driver)

        with (
            patch.object(rpa, "_ler_contador_agendamentos", return_value=3),
            patch.object(rpa, "WebDriverWait", WaitFake),
            patch.object(rpa.EC, "element_to_be_clickable", return_value=lambda driver: botao),
        ):
            with self.assertRaisesRegex(RuntimeError, "Horário indisponível"):
                rpa.pacienteAgendado(navegador, dados)

        botao.click.assert_called_once_with()

    def test_confirmation_times_out_when_row_and_counter_do_not_change(self):
        import rpa
        from selenium.common.exceptions import TimeoutException

        dados = rpa.DadosAgendamento(
            Ordem=1,
            Paciente="Paciente de teste",
            Data="2027-03-17",
            Hora="17:00",
            CrmMedico="445566-RJ",
            Medico="Dra. Exemplo",
            TipoConsulta="Retorno",
        )
        navegador = _NavegadorFake([], "3")
        botao = MagicMock()

        class WaitFake:
            def __init__(self, driver, timeout):
                self.driver = driver

            def until(self, condicao):
                resultado = condicao(self.driver)
                if not resultado:
                    raise TimeoutException()
                return resultado

        with (
            patch.object(rpa, "_ler_contador_agendamentos", return_value=3),
            patch.object(rpa, "WebDriverWait", WaitFake),
            patch.object(rpa.EC, "element_to_be_clickable", return_value=lambda driver: botao),
        ):
            with self.assertRaisesRegex(TimeoutError, "Tempo limite"):
                rpa.pacienteAgendado(navegador, dados)

        botao.click.assert_called_once_with()

    def test_confirmation_rejects_row_with_mismatched_patient_data(self):
        import rpa

        dados = rpa.DadosAgendamento(
            Ordem=1,
            Paciente="Paciente esperado",
            Data="2027-03-17",
            Hora="17:00",
            CrmMedico="445566-RJ",
            Medico="Dra. Exemplo",
            TipoConsulta="Retorno",
        )
        linha = _LinhaAgendamento(
            "novo-id",
            "Outro paciente",
            "Retorno",
            "17/03/2027 17:00",
            "Dra. Exemplo",
        )
        with self.assertRaisesRegex(ValueError, "Paciente"):
            rpa._validar_agendamento_na_tabela(linha, dados)

    def test_confirmation_rejects_each_mismatched_table_field(self):
        import rpa

        dados = rpa.DadosAgendamento(
            Ordem=1,
            Paciente="Paciente esperado",
            Data="2027-03-17",
            Hora="17:00",
            CrmMedico="445566-RJ",
            Medico="Dra. Exemplo",
            TipoConsulta="Retorno",
        )
        divergencias = (
            ("Tipo de consulta", "Consulta inicial", "17/03/2027 17:00", "Dra. Exemplo"),
            ("Data", "Retorno", "18/03/2027 17:00", "Dra. Exemplo"),
            ("Hora", "Retorno", "17/03/2027 18:00", "Dra. Exemplo"),
            ("Medico", "Retorno", "17/03/2027 17:00", "Dr. Diferente"),
        )

        for campo, tipo, data_hora, medico in divergencias:
            with self.subTest(campo=campo):
                linha = _LinhaAgendamento(
                    "novo-id",
                    "Paciente esperado",
                    tipo,
                    data_hora,
                    medico,
                )
                with self.assertRaisesRegex(ValueError, campo):
                    rpa._validar_agendamento_na_tabela(linha, dados)

    def test_confirmation_rejects_counter_increase_over_one_without_new_row(self):
        import rpa

        navegador = _NavegadorFake([], "5")
        with patch.object(rpa, "_ler_contador_agendamentos", return_value=5):
            with self.assertRaisesRegex(ValueError, "mais de uma unidade"):
                rpa._verificar_resultado_confirmacao(navegador, 3, set())


class _CelulaFake:
    def __init__(self, texto, small=None):
        self.text = texto
        self.small = small

    def find_element(self, by, selector):
        if selector != "small" or self.small is None:
            raise AssertionError(f"Seletor inesperado: {selector}")
        return _CelulaFake(self.small)


class _LinhaAgendamento:
    def __init__(self, identificador, paciente, tipo_consulta, data_hora, medico):
        self.identificador = identificador
        self.celulas = {
            "td:nth-child(2)": _CelulaFake(
                f"{paciente}\n{tipo_consulta}",
                tipo_consulta,
            ),
            "td:nth-child(3)": _CelulaFake(
                f"{data_hora}\n{medico}",
                medico,
            ),
        }

    def get_attribute(self, nome):
        return self.identificador if nome == "data-id" else None

    def find_element(self, by, selector):
        return self.celulas[selector]


class _NavegadorFake:
    def __init__(self, linhas, contador, erros=None):
        self.linhas = linhas
        self.contador = contador
        self.erros = erros or []

    def find_elements(self, by, selector):
        if selector == "#tabela-agendamentos tbody tr":
            return self.linhas
        if selector == "#erro-agendamento":
            return self.erros
        raise AssertionError(f"Seletor inesperado: {selector}")

    def execute_script(self, _script, *_args):
        return True



if __name__ == "__main__":
    unittest.main()
