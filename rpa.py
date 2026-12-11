#Passos iniciais do RPA Hexa
from selenium import webdriver as wd
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.common.exceptions import TimeoutException, WebDriverException

from datetime import datetime
import time
import os
from dotenv import load_dotenv

from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

load_dotenv()
URL = os.getenv("K_URL")

if not URL:
    raise ValueError("URL não encontrada no arquivo .env")

op = Options()
op.page_load_strategy = "eager"
op.add_experimental_option("detach", True)
op.add_argument("--start-maximized")


# Aguardar carregamento completo da página
def aguardarPagina(navegador, tempo=30):
    WebDriverWait(navegador, tempo).until(
        lambda driver: driver.execute_script(
            "return document.readyState"
        ) == "complete"
    )


#Acessar plataforma
def acessarPlataforma(tentativas=3):

    for tentativa in range(1, tentativas + 1):
        navegador = None

        try:
            print(f"Tentativa {tentativa} de {tentativas}")
            navegador = wd.Chrome(options=op)
            navegador.set_page_load_timeout(30)
            navegador.get(URL)
            aguardarPagina(navegador)
            print("Plataforma acessada com sucesso!")

            return navegador

        except (TimeoutException, WebDriverException) as erro:
            print(f"Falha ao acessar a plataforma: {erro}")
            if navegador:
                try:
                    navegador.quit()
                    print("Navegador encerrado.")
                except WebDriverException:
                    pass

            if tentativa < tentativas:
                print("Nova tentativa em 3 segundos...")
                time.sleep(3)

    print("Não foi possível acessar a plataforma.")
    return None


# Agendar consulta
def agendarConsulta(navegador):

    btnAgendar = WebDriverWait(navegador, 30).until(EC.element_to_be_clickable((By.ID, "btn-agendar-consulta")))
    btnAgendar.click()
    aguardarPagina(navegador)
    print("Tela de protocolo carregada!")


# Acessar agendamento com protocolo
def acessarAgendamento(navegador):

    protocolo = os.getenv("K_PROTOCOLO")

    if not protocolo:
        raise ValueError("Protocolo não encontrado no arquivo .env")

    campoProtocolo = WebDriverWait(navegador, 30).until(
    EC.element_to_be_clickable((By.ID, "input-protocolo"))
    )
    campoProtocolo.send_keys(protocolo)

    btnValidar = WebDriverWait(navegador, 30).until(EC.element_to_be_clickable((By.ID, "btn-validar-protocolo")))
    btnValidar.click()

    aguardarPagina(navegador)
    print("Formulário de agendamento carregado!")


#Preencher dados do paciente
def dadosPaciente(navegador, paciente, data, hora, crm_medico, tipo_consulta):

    campoPaciente = WebDriverWait(navegador, 30).until(EC.presence_of_element_located((By.ID, "paciente")))
    campoPaciente.send_keys(paciente)

    campoData = navegador.find_element(By.ID, "data")
    dataConvertida = datetime.strptime(data, "%Y-%m-%d")
    dataFormatada = dataConvertida.strftime("%d/%m/%Y")
    campoData.send_keys(dataFormatada)

    campoHora = navegador.find_element(By.ID, "hora")
    campoHora.send_keys(hora)


    campoMedico = WebDriverWait(navegador, 30).until(
        EC.element_to_be_clickable((By.ID, "medico"))
    )
    campoMedico.send_keys(crm_medico)

    opcaoMedico = WebDriverWait(navegador, 30).until(
        EC.element_to_be_clickable(
            (By.CSS_SELECTOR, f'#lista-medico li[data-valor="{crm_medico}"]')
        )
    )
    opcaoMedico.click()


    tipoConsulta = WebDriverWait(navegador, 30).until(
        EC.element_to_be_clickable((By.ID, "tipo-consulta"))
    )
    tipoConsulta.send_keys(tipo_consulta)

    tipoConsulta = WebDriverWait(navegador, 30).until(
        EC.element_to_be_clickable(
            (
                By.XPATH,
                f'//ul[@id="lista-tipo-consulta"]/li[@role="option"][normalize-space(.)="{tipo_consulta}"]'
            )
        )
    )
    tipoConsulta.click()


#Realizar agendamento
def confirmarConsulta(navegador):

    btnConfConsulta = WebDriverWait(navegador, 30).until(
        EC.element_to_be_clickable((By.ID, "btn-agendar"))
    )

    btnConfConsulta.click()

    print("Botão Agendar clicado!")


#Validar dados apresentados no modal
def validarDadosPacientes(navegador, paciente, data, hora, crm_medico, tipo_consulta):

    #Aguardar o modal aparecer
    WebDriverWait(navegador, 30).until(
        EC.visibility_of_element_located((By.ID, "resumo-agendamento"))
    )

    #Ler dados apresentados no modal
    dadosModal = {
        "Paciente": navegador.find_element(By.ID, "resumo-paciente").text.strip(),
        "Data": navegador.find_element(By.ID, "resumo-data").text.strip(),
        "Hora": navegador.find_element(By.ID, "resumo-hora").text.strip(),
        "Médico": navegador.find_element(By.ID, "resumo-medico").text.strip(),
        "Tipo de consulta": navegador.find_element(By.ID, "resumo-tipo").text.strip()
    }

    #Formatar a data esperada
    dataFormatada = datetime.strptime(data, "%Y-%m-%d").strftime("%d/%m/%Y")

    # Organizar dados esperados
    dadosEsperados = {
        "Paciente": paciente,
        "Data": dataFormatada,
        "Hora": hora,
        "Médico": crm_medico,
        "Tipo de consulta": tipo_consulta
    }

    # Comparar os dados
    resultados = {}

    for campo, valorEsperado in dadosEsperados.items():

        valorEncontrado = dadosModal[campo]

        if campo == "Médico":
            resultados[campo] = valorEsperado in valorEncontrado
        else:
            resultados[campo] = valorEncontrado == valorEsperado

    # Exibir resultado de cada comparação
    print("\nResultado da validação:")

    for campo, valido in resultados.items():
        print(f"{campo}: {'OK' if valido else 'DIVERGENTE'}")

    # Retornar resultado geral
    return all(resultados.values())


# Confirmar paciente agendado
def pacienteAgendado(navegador):

    btnConfirmar = WebDriverWait(navegador, 30).until(
        EC.element_to_be_clickable((By.ID, "btn-confirmar"))
    )

    btnConfirmar.click()

    print("Confirmação do agendamento realizada!")


#Executar automação
navegador = acessarPlataforma()

if navegador:
    agendarConsulta(navegador)

    acessarAgendamento(navegador)

    dadosPaciente(
        navegador,
        "",
        "",
        "",
        "",
        "",
    )

    confirmarConsulta(navegador)

    resultado = validarDadosPacientes(
        navegador,
        "",
        "",
        "",
        "",
        "",
    )

    print("Dados validados!" if resultado else "Dados divergentes!")

    if resultado:
        print("Dados validados!")
        pacienteAgendado(navegador)
    else:
        print("Dados divergentes! Agendamento não confirmado.")