# Importação para criar enumerações
from enum import Enum


class OrigemExecucao(str, Enum):
    MANUAL = "MANUAL"
    AGENDADA = "AGENDADA"


class StatusExecucao(str, Enum):
    EM_ANDAMENTO = "EM_ANDAMENTO"
    SUCESSO = "SUCESSO"
    SUCESSO_PARCIAL = "SUCESSO_PARCIAL"
    FALHA = "FALHA"


class StatusItem(str, Enum):
    SUCESSO = "SUCESSO"
    FALHA = "FALHA"
    IGNORADO = "IGNORADO"
