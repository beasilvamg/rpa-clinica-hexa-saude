#Passos iniciais do RPA Hexa
from selenium import webdriver as wd
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.common.exceptions import TimeoutException, WebDriverException

import time
import os
from dotenv import load_dotenv

from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

URL = "https://hexasaude.kogui.com.br"

op = Options()
op.add_experimental_option("detach", True)
op.add_argument("--start-maximized")


#Acessar plataforma
def acessarPlataforma(tentativas=3):

    for tentativa in range(1, tentativas + 1):
        navegador = None

        try:
            print(f"Tentativa {tentativa} de {tentativas}")
            navegador = wd.Chrome(options=op)
            navegador.set_page_load_timeout(30)
            navegador.get(URL)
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


#Agendar consulta
def agendarConsulta(navegador):
    btnAgendar = navegador.find_element(By.ID, "btn-agendar-consulta")
    btnAgendar.click()

    print("Botão Agendar Consulta clicado!")


#Acessar agendamento com protocolo
def acessarAgendamento(navegador):
    load_dotenv()

    protocolo = os.getenv("KOGUI_PROTOCOLO")

    if not protocolo:
        raise ValueError("Protocolo não encontrado no arquivo .env")

    espera = WebDriverWait(navegador, 15)

    campoProtocolo = espera.until(EC.visibility_of_element_located((By.ID, "input-protocolo")))
    campoProtocolo.send_keys(protocolo)

    btnValidar = espera.until(EC.element_to_be_clickable((By.ID, "btn-validar-protocolo")))
    btnValidar.click()

    print("Protocolo enviado para validação!")


#Executar automação
navegador = acessarPlataforma()

if navegador:
    agendarConsulta(navegador)
    acessarAgendamento(navegador)

    