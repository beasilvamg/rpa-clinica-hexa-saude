import logging
import os
import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Mapping

from dotenv import load_dotenv
from selenium import webdriver as wd
from selenium.common.exceptions import TimeoutException, WebDriverException
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class DadosAgendamento:
    """Representa os campos de um paciente recebidos da fila da plataforma."""

    Ordem: int
    Paciente: str
    Data: str
    Hora: str
    CrmMedico: str
    Medico: str
    TipoConsulta: str

    @classmethod
    def from_item(cls, item: Mapping[str, Any]) -> "DadosAgendamento":
        campos_obrigatorios = (
            "Ordem",
            "Paciente",
            "Data",
            "Hora",
            "CrmMedico",
            "Medico",
            "TipoConsulta",
        )
        campos_ausentes = [campo for campo in campos_obrigatorios if campo not in item]

        if campos_ausentes:
            raise ValueError(
                "Item da fila sem campos obrigatórios: "
                + ", ".join(campos_ausentes)
            )

        return cls(**{campo: item[campo] for campo in campos_obrigatorios})


def _obter_configuracao() -> tuple[str, str, bool]:
    """Lê a configuração somente quando o robô for executado."""
    load_dotenv()
    url = os.getenv("K_URL")
    protocolo = os.getenv("K_PROTOCOLO")
    headless = os.getenv("K_HEADLESS", "false").strip().lower() in {
        "1",
        "true",
        "yes",
        "sim",
    }

    if not url:
        raise ValueError("URL não encontrada na variável de ambiente K_URL.")
    if not protocolo:
        raise ValueError(
            "Protocolo não encontrado na variável de ambiente K_PROTOCOLO."
        )

    return url, protocolo, headless


def carregar_fila() -> list[dict[str, Any]]:
    """Carrega os itens pendentes do arquivo configurado em RPA_QUEUE_FILE."""
    load_dotenv()
    caminho = os.getenv("RPA_QUEUE_FILE", os.path.join("tests", "patients.json"))

    with open(caminho, "r", encoding="utf-8") as arquivo:
        fila = json.load(arquivo)

    itens = fila.get("Itens", [])
    pendentes = [
        dict(item)
        for item in itens
        if not item.get("Removido", False)
    ]
    return pendentes


def _criar_opcoes_navegador(headless: bool) -> Options:
    """Cria opções novas para cada navegador, sem manter janelas destacadas."""
    opcoes = Options()
    opcoes.page_load_strategy = "eager"

    if headless:
        opcoes.add_argument("--headless=new")
        opcoes.add_argument("--window-size=1920,1080")
    else:
        opcoes.add_argument("--start-maximized")

    return opcoes


def aguardarPagina(navegador, tempo: int = 30) -> None:
    """Aguarda o DOM ficar pronto antes de interagir com os elementos."""
    WebDriverWait(navegador, tempo).until(
        lambda driver: driver.execute_script("return document.readyState")
        in ("interactive", "complete")
    )


def acessarPlataforma(url: str, headless: bool = False):
    """Abre a plataforma e fecha o navegador se a navegação falhar."""
    navegador = wd.Chrome(options=_criar_opcoes_navegador(headless))

    try:
        navegador.set_page_load_timeout(30)
        navegador.get(url)
        aguardarPagina(navegador)
    except (TimeoutException, WebDriverException):
        navegador.quit()
        raise

    return navegador


def agendarConsulta(navegador) -> None:
    """Abre o fluxo de agendamento pela landing page."""
    botao_agendar = WebDriverWait(navegador, 30).until(
        EC.element_to_be_clickable((By.ID, "btn-agendar-consulta"))
    )
    botao_agendar.click()
    aguardarPagina(navegador)


def acessarAgendamento(navegador, protocolo: str) -> None:
    """Valida o protocolo e aguarda o formulário de agendamento."""
    campo_protocolo = WebDriverWait(navegador, 30).until(
        EC.element_to_be_clickable((By.ID, "input-protocolo"))
    )
    campo_protocolo.send_keys(protocolo)

    botao_validar = WebDriverWait(navegador, 30).until(
        EC.element_to_be_clickable((By.ID, "btn-validar-protocolo"))
    )
    botao_validar.click()
    aguardarPagina(navegador)


def dadosPaciente(navegador, dados: DadosAgendamento) -> None:
    """Preenche o formulário com os valores recebidos para um item da fila."""
    campo_paciente = WebDriverWait(navegador, 30).until(
        EC.presence_of_element_located((By.ID, "paciente"))
    )
    campo_paciente.send_keys(dados.Paciente)

    data_formatada = datetime.strptime(dados.Data, "%Y-%m-%d").strftime("%d/%m/%Y")
    navegador.find_element(By.ID, "data").send_keys(data_formatada)
    navegador.find_element(By.ID, "hora").send_keys(dados.Hora)

    campo_medico = WebDriverWait(navegador, 30).until(
        EC.element_to_be_clickable((By.ID, "medico"))
    )
    campo_medico.send_keys(dados.CrmMedico)

    opcao_medico = WebDriverWait(navegador, 30).until(
        EC.element_to_be_clickable(
            (
                By.CSS_SELECTOR,
                f'#lista-medico li[data-valor="{dados.CrmMedico}"]',
            )
        )
    )
    opcao_medico.click()

    campo_tipo_consulta = WebDriverWait(navegador, 30).until(
        EC.element_to_be_clickable((By.ID, "tipo-consulta"))
    )
    campo_tipo_consulta.send_keys(dados.TipoConsulta)

    opcao_tipo_consulta = WebDriverWait(navegador, 30).until(
        EC.element_to_be_clickable(
            (
                By.XPATH,
                "//ul[@id='lista-tipo-consulta']/li[@role='option']"
                f"[normalize-space(.)={_xpath_literal(dados.TipoConsulta)}]",
            )
        )
    )
    opcao_tipo_consulta.click()


def _xpath_literal(valor: str) -> str:
    """Escapa valores de texto para uso seguro em uma expressão XPath."""
    if "'" not in valor:
        return f"'{valor}'"
    if '"' not in valor:
        return f'"{valor}"'

    partes = valor.split("'")
    return "concat(" + ', "\'", '.join(f"'{parte}'" for parte in partes) + ")"


def confirmarConsulta(navegador) -> None:
    """Abre o resumo do agendamento para conferir os dados antes de confirmar."""
    botao_agendar = WebDriverWait(navegador, 30).until(
        EC.element_to_be_clickable((By.ID, "btn-agendar"))
    )
    botao_agendar.click()


def validarDadosPacientes(navegador, dados: DadosAgendamento) -> bool:
    """Compara o resumo mostrado na tela com os dados originais da fila."""
    WebDriverWait(navegador, 30).until(
        EC.visibility_of_element_located((By.ID, "resumo-agendamento"))
    )

    dados_modal = {
        "Paciente": navegador.find_element(By.ID, "resumo-paciente").text.strip(),
        "Data": navegador.find_element(By.ID, "resumo-data").text.strip(),
        "Hora": navegador.find_element(By.ID, "resumo-hora").text.strip(),
        "Médico": navegador.find_element(By.ID, "resumo-medico").text.strip(),
        "Tipo de consulta": navegador.find_element(By.ID, "resumo-tipo").text.strip(),
    }
    data_formatada = datetime.strptime(dados.Data, "%Y-%m-%d").strftime("%d/%m/%Y")
    resultados = {
        "Paciente": dados_modal["Paciente"] == dados.Paciente,
        "Data": dados_modal["Data"] == data_formatada,
        "Hora": dados_modal["Hora"] == dados.Hora,
        "Médico": (
            dados.CrmMedico in dados_modal["Médico"]
            or dados.Medico in dados_modal["Médico"]
        ),
        "Tipo de consulta": dados_modal["Tipo de consulta"] == dados.TipoConsulta,
    }

    for campo, valido in resultados.items():
        logger.info(
            "Validação do resumo da ordem %s: %s=%s",
            dados.Ordem,
            campo,
            "OK" if valido else "DIVERGENTE",
        )

    return all(resultados.values())


def pacienteAgendado(navegador) -> None:
    """Clica na confirmação final exibida pela tela de revisão."""
    botao_confirmar = WebDriverWait(navegador, 30).until(
        EC.element_to_be_clickable((By.ID, "btn-confirmar"))
    )
    botao_confirmar.click()


def executar_agendamento(item: Mapping[str, Any]) -> None:
    """Executa os passos Selenium para um paciente recebido da fila."""
    dados = DadosAgendamento.from_item(item)
    url, protocolo, headless = _obter_configuracao()
    navegador = acessarPlataforma(url, headless)

    try:
        agendarConsulta(navegador)
        acessarAgendamento(navegador, protocolo)
        dadosPaciente(navegador, dados)
        confirmarConsulta(navegador)

        if not validarDadosPacientes(navegador, dados):
            raise ValueError(
                f"Os dados exibidos não correspondem à ordem {dados.Ordem}."
            )

        pacienteAgendado(navegador)
        logger.info(
            "Confirmação enviada para a ordem %s; o resultado final da tela "
            "ainda precisa ser verificado antes de remover o item da fila.",
            dados.Ordem,
        )
    finally:
        navegador.quit()
