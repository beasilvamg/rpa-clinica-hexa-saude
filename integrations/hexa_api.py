import os
from typing import Any
from urllib.parse import quote

import requests
from dotenv import load_dotenv


def _obter_configuracao() -> tuple[str, str]:
    """Carrega a URL e o protocolo da configuração local do projeto."""
    load_dotenv()
    url = os.getenv("K_URL")
    protocolo = os.getenv("K_PROTOCOLO")

    if not url:
        raise ValueError("URL da API Hexa não configurada em K_URL.")
    if not protocolo:
        raise ValueError("Protocolo da API Hexa não configurado em K_PROTOCOLO.")

    return url.rstrip("/"), quote(protocolo, safe="")


def _ler_resposta(resposta: requests.Response) -> dict[str, Any]:
    """Converte a resposta HTTP para um dicionário previsível para o RPA."""
    try:
        dados = resposta.json()
    except ValueError:
        dados = None

    if isinstance(dados, dict):
        return dados

    mensagem = resposta.text.strip() or f"Resposta HTTP {resposta.status_code}."
    return {"Mensagem": mensagem}


def lista_pacientes() -> dict[str, Any]:
    """Consulta a fila de pacientes candidatos na API Hexa Saúde."""
    try:
        url, protocolo = _obter_configuracao()
        resposta = requests.get(
            f"{url}/api/listagem-paciente-candidato/{protocolo}",
            timeout=30,
        )
        return _ler_resposta(resposta)
    except (requests.RequestException, ValueError) as erro:
        return {"Mensagem": f"Falha ao consultar a fila da Hexa: {erro}"}


def remover_paciente(ordem: int) -> dict[str, Any]:
    """Solicita à API Hexa a remoção lógica de um paciente da fila."""
    if isinstance(ordem, bool) or not isinstance(ordem, int) or ordem < 1:
        return {"Mensagem": "A ordem do paciente deve ser um inteiro positivo."}

    try:
        url, protocolo = _obter_configuracao()
        resposta = requests.put(
            f"{url}/api/listagem-paciente-candidato/{protocolo}/remover/{ordem}",
            timeout=30,
        )

        if resposta.status_code == 409:
            dados = _ler_resposta(resposta)
            return {
                "JaRemovido": True,
                "Mensagem": dados.get("Mensagem", "O paciente já foi removido."),
            }

        return _ler_resposta(resposta)
    except (requests.RequestException, ValueError) as erro:
        return {"Mensagem": f"Falha ao remover paciente da fila da Hexa: {erro}"}


def resetar_lista(manter_agendamentos: bool = False) -> dict[str, Any]:
    """Reseta a lista na API Hexa, com opção de manter agendamentos existentes."""
    try:
        url, protocolo = _obter_configuracao()
        resposta = requests.put(
            f"{url}/api/listagem-paciente-candidato/{protocolo}/resetar",
            params={"manter_agendamentos": manter_agendamentos},
            timeout=30,
        )
        return _ler_resposta(resposta)
    except (requests.RequestException, ValueError) as erro:
        return {"Mensagem": f"Falha ao resetar a lista da Hexa: {erro}"}
