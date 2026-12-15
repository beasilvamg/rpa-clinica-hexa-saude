import logging
import os
import re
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
from integrations.hexa_api import lista_pacientes, remover_paciente

logger = logging.getLogger(__name__)


class RemocaoPendenteError(RuntimeError):
    """Indica que o agendamento foi confirmado, mas a fila não foi removida."""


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
    """Carrega da API Hexa os pacientes que ainda estão pendentes."""
    resposta = lista_pacientes()

    if isinstance(resposta, Mapping) and resposta.get("Mensagem"):
        raise RuntimeError(str(resposta["Mensagem"]))
    if not isinstance(resposta, Mapping):
        raise RuntimeError("A API da Hexa não retornou um objeto válido.")

    itens = resposta.get("Itens")
    if not isinstance(itens, list):
        raise RuntimeError("A API da Hexa não retornou uma lista de pacientes válida.")

    pendentes = []
    for indice, item in enumerate(itens):
        if not isinstance(item, Mapping):
            raise RuntimeError(
                f"O item {indice} retornado pela API da Hexa não é um objeto válido."
            )
        if not item.get("Removido", False):
            pendentes.append(dict(item))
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


def _clicar_elemento_pronto(navegador, localizador, tempo: int = 30):
    """Aguarda o alvo estar visível, habilitado e sem sobreposição antes do clique."""
    elemento = WebDriverWait(navegador, tempo).until(
        EC.element_to_be_clickable(localizador)
    )
    navegador.execute_script(
        "arguments[0].scrollIntoView({block: 'center', inline: 'center'});",
        elemento,
    )
    WebDriverWait(navegador, tempo).until(
        lambda driver: driver.execute_script(
            """
            const alvo = arguments[0];
            const retangulo = alvo.getBoundingClientRect();
            const topo = document.elementFromPoint(
                retangulo.left + retangulo.width / 2,
                retangulo.top + retangulo.height / 2
            );
            return topo === alvo || alvo.contains(topo);
            """,
            elemento,
        )
    )
    elemento.click()
    return elemento


def _preencher_campo(navegador, localizador, valor, tempo: int = 30):
    """Preenche um campo e espera o valor aparecer no DOM antes de prosseguir."""
    elemento = WebDriverWait(navegador, tempo).until(
        EC.element_to_be_clickable(localizador)
    )
    valor_esperado = str(valor)
    if elemento.get_attribute("value"):
        elemento.clear()
    elemento.send_keys(valor_esperado)
    WebDriverWait(navegador, tempo).until(
        lambda driver: _valor_campo_corresponde(
            localizador,
            driver.find_element(*localizador).get_attribute("value"),
            valor_esperado,
        )
    )
    return elemento


def _valor_campo_corresponde(localizador, valor_atual, valor_esperado) -> bool:
    atual = (valor_atual or "").strip()
    esperado = str(valor_esperado).strip()
    if atual == esperado:
        return True

    if localizador == (By.ID, "data"):
        formatos = ("%Y-%m-%d", "%d/%m/%Y", "%d%m%Y")
        for formato in formatos:
            try:
                data_atual = datetime.strptime(atual, formato).date()
                data_esperada = datetime.strptime(esperado, "%d/%m/%Y").date()
                return data_atual == data_esperada
            except ValueError:
                continue
    return False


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
    _clicar_elemento_pronto(navegador, (By.ID, "btn-agendar-consulta"))
    aguardarPagina(navegador)


def acessarAgendamento(navegador, protocolo: str) -> None:
    """Valida o protocolo e aguarda o formulário de agendamento."""
    _preencher_campo(navegador, (By.ID, "input-protocolo"), protocolo)
    _clicar_elemento_pronto(navegador, (By.ID, "btn-validar-protocolo"))
    aguardarPagina(navegador)


def dadosPaciente(navegador, dados: DadosAgendamento) -> None:
    """Preenche o formulário com os valores recebidos para um item da fila."""
    _preencher_campo(navegador, (By.ID, "paciente"), dados.Paciente)
    data_formatada = datetime.strptime(dados.Data, "%Y-%m-%d").strftime("%d/%m/%Y")
    _preencher_campo(navegador, (By.ID, "data"), data_formatada)
    _preencher_campo(navegador, (By.ID, "hora"), dados.Hora)

    localizador_medico = (
        By.CSS_SELECTOR,
        f'#lista-medico li[data-valor="{dados.CrmMedico}"]',
    )
    _preencher_campo(navegador, (By.ID, "medico"), dados.CrmMedico)
    WebDriverWait(navegador, 30).until(
        EC.visibility_of_element_located(localizador_medico)
    )
    _clicar_elemento_pronto(navegador, localizador_medico)
    WebDriverWait(navegador, 30).until(
        EC.invisibility_of_element_located(localizador_medico)
    )

    localizador_tipo = (
        By.XPATH,
        "//ul[@id='lista-tipo-consulta']/li[@role='option']"
        f"[normalize-space(.)={_xpath_literal(dados.TipoConsulta)}]",
    )
    _preencher_campo(navegador, (By.ID, "tipo-consulta"), dados.TipoConsulta)
    WebDriverWait(navegador, 30).until(
        EC.visibility_of_element_located(localizador_tipo)
    )
    _clicar_elemento_pronto(navegador, localizador_tipo)
    WebDriverWait(navegador, 30).until(
        EC.invisibility_of_element_located(localizador_tipo)
    )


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
    _clicar_elemento_pronto(navegador, (By.ID, "btn-agendar"))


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


def pacienteAgendado(navegador, dados: DadosAgendamento):
    """Clica na confirmação final exibida pela tela de revisão."""
    contador_inicial = _ler_contador_agendamentos(navegador)
    ids_iniciais = {
        linha.get_attribute("data-id")
        for linha in navegador.find_elements(
            By.CSS_SELECTOR,
            "#tabela-agendamentos tbody tr",
        )
        if linha.get_attribute("data-id")
    }
    _clicar_elemento_pronto(navegador, (By.ID, "btn-confirmar"))

    try:
        linha = WebDriverWait(navegador, 30).until(
            lambda driver: _verificar_resultado_confirmacao(
                driver, contador_inicial, ids_iniciais
            )
        )
    except TimeoutException as erro:
        raise TimeoutError(
            "Tempo limite aguardando a confirmacao do agendamento na tabela."
        ) from erro

    if isinstance(linha, str):
        raise RuntimeError(f"A plataforma rejeitou o agendamento: {linha}")
    _validar_agendamento_na_tabela(linha, dados)
    return linha


def _ler_contador_agendamentos(navegador) -> int:
    texto = navegador.find_element(By.CSS_SELECTOR, "#total-agendamentos").text
    numeros = re.sub(r"\D", "", texto)
    if not numeros:
        raise ValueError(f"Contador de agendamentos invalido: {texto!r}.")
    return int(numeros)


def _verificar_resultado_confirmacao(navegador, contador_inicial, ids_iniciais):
    for erro in navegador.find_elements(By.CSS_SELECTOR, "#erro-agendamento"):
        mensagem = erro.text.strip()
        if erro.is_displayed() and mensagem:
            return mensagem

    linhas_novas = []
    for linha in navegador.find_elements(By.CSS_SELECTOR, "#tabela-agendamentos tbody tr"):
        identificador = linha.get_attribute("data-id")
        if identificador and identificador not in ids_iniciais:
            linhas_novas.append(linha)
    if len(linhas_novas) > 1:
        raise ValueError("A confirmacao criou mais de um registro novo na tabela.")

    contador_atual = _ler_contador_agendamentos(navegador)
    if contador_atual > contador_inicial + 1:
        raise ValueError("O contador aumentou mais de uma unidade apos a confirmacao.")

    if len(linhas_novas) == 1:
        if contador_atual == contador_inicial + 1:
            return linhas_novas[0]
    return False


def _validar_agendamento_na_tabela(linha, dados: DadosAgendamento) -> None:
    coluna_paciente = linha.find_element(By.CSS_SELECTOR, "td:nth-child(2)")
    tipo_consulta = coluna_paciente.find_element(By.CSS_SELECTOR, "small").text
    paciente = coluna_paciente.text.replace(tipo_consulta, "", 1).strip()

    coluna_data_medico = linha.find_element(By.CSS_SELECTOR, "td:nth-child(3)")
    medico = coluna_data_medico.find_element(By.CSS_SELECTOR, "small").text.strip()
    data_hora = " ".join(coluna_data_medico.text.replace(medico, "", 1).split())
    data_formatada = datetime.strptime(dados.Data, "%Y-%m-%d").strftime("%d/%m/%Y")
    campos_validos = {
        "Paciente": " ".join(paciente.split()) == " ".join(dados.Paciente.split()),
        "Tipo de consulta": tipo_consulta.strip() == dados.TipoConsulta.strip(),
        "Data": data_formatada in data_hora,
        "Hora": dados.Hora.strip() in data_hora,
        "Medico": " ".join(medico.split()) == " ".join(dados.Medico.split()),
    }
    divergentes = [campo for campo, valido in campos_validos.items() if not valido]
    if divergentes:
        raise ValueError(
            "Os dados do novo agendamento divergem nos campos: "
            + ", ".join(divergentes)
            + "."
        )


def executar_agendamento(item: Mapping[str, Any]) -> None:
    """Executa os passos Selenium para um paciente recebido da fila."""
    dados = DadosAgendamento.from_item(item)
    url, protocolo, headless = _obter_configuracao()
    navegador = acessarPlataforma(url, headless)

    etapa_atual = "abrir o fluxo de agendamento"
    try:
        agendarConsulta(navegador)
        etapa_atual = "validar o protocolo"
        acessarAgendamento(navegador, protocolo)
        etapa_atual = "preencher os dados do paciente"
        dadosPaciente(navegador, dados)
        etapa_atual = "abrir o resumo do agendamento"
        confirmarConsulta(navegador)

        etapa_atual = "validar os dados do resumo"
        if not validarDadosPacientes(navegador, dados):
            raise ValueError(
                f"Os dados exibidos não correspondem à ordem {dados.Ordem}."
            )

        etapa_atual = "confirmar o agendamento na tabela"
        linha_confirmada = pacienteAgendado(navegador, dados)
        etapa_atual = "remover o paciente da fila da Hexa"
        try:
            resposta_remocao = remover_paciente(dados.Ordem)
        except Exception as erro:
            raise RemocaoPendenteError(
                f"Falha ao solicitar remoção da ordem {dados.Ordem}: {erro}"
            ) from erro
        if isinstance(resposta_remocao, Mapping) and resposta_remocao.get("JaRemovido"):
            logger.info(
                "A ordem %s já estava removida da fila da Hexa.",
                dados.Ordem,
            )
        elif (
            not isinstance(resposta_remocao, Mapping)
            or resposta_remocao.get("Ordem") != dados.Ordem
            or resposta_remocao.get("Removido") is not True
        ):
            mensagem = (
                resposta_remocao.get("Mensagem")
                if isinstance(resposta_remocao, Mapping)
                else None
            )
            raise RemocaoPendenteError(
                mensagem
                or f"A API Hexa não confirmou a remoção da ordem {dados.Ordem}."
            )
        else:
            logger.info("Ordem %s removida da fila da Hexa.", dados.Ordem)

        logger.info(
            "Agendamento da ordem %s confirmado na tabela com ID %s.",
            dados.Ordem,
            linha_confirmada.get_attribute("data-id"),
        )
    except RemocaoPendenteError:
        raise
    except Exception as erro:
        logger.exception(
            "Falha na etapa '%s' do processamento da ordem %s.",
            etapa_atual,
            dados.Ordem,
        )
        raise RuntimeError(f"Falha na etapa '{etapa_atual}': {erro}") from erro
    finally:
        navegador.quit()
