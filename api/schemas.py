from datetime import datetime
from typing import Optional
# Importa a classe base do Pydantic
from pydantic import BaseModel, ConfigDict, Field, field_serializer
from .enums import OrigemExecucao, StatusExecucao, StatusItem


# Remove as frações, mantendo o tipo datetime esperado pelo contrato da API.
def _formatar_data_hora(valor: Optional[datetime]) -> Optional[datetime]:
    if valor is None:
        return None
    return valor.replace(microsecond=0)


# Configura a estrutura base dos schemas
class SchemaBase(BaseModel):
    model_config = ConfigDict(
        from_attributes=True
    )


# Define os dados recebidos para iniciar uma execução
class ExecucaoCreate(SchemaBase):
    Origem: OrigemExecucao = OrigemExecucao.MANUAL


# Define a resposta imediata ao iniciar uma execução
class ExecucaoIniciarResponse(SchemaBase):
    IDExecucao: int
    Status: StatusExecucao


# Define os dados gerais de uma execução
class ExecucaoResponse(SchemaBase):
    IDExecucao: int
    Origem: OrigemExecucao
    Status: StatusExecucao
    IniciadoEm: datetime
    FinalizadoEm: Optional[datetime] = None
    DuracaoSegundos: Optional[float] = None
    TotalItens: int
    TotalSucesso: int
    TotalFalha: int
    MensagemErro: Optional[str] = None

    # Formata os horários da execução ao gerar o JSON da resposta.
    @field_serializer("IniciadoEm", "FinalizadoEm", when_used="json")
    def serializar_datas_execucao(
        self,
        valor: Optional[datetime],
    ) -> Optional[datetime]:
        return _formatar_data_hora(valor)


#Define os dados de cada paciente processado na execução
class ExecucaoItemResponse(SchemaBase):
    IDExecucaoItem: int
    IDExecucao: int
    Ordem: int
    Paciente: str
    Status: StatusItem
    Tentativas: int
    MensagemErro: Optional[str] = None
    EvidenciaCaminho: Optional[str] = None
    ProcessadoEm: Optional[datetime] = None

    # Aplica o mesmo padrão ao horário de processamento do item.
    @field_serializer("ProcessadoEm", when_used="json")
    def serializar_data_processamento(
        self,
        valor: Optional[datetime],
    ) -> Optional[datetime]:
        return _formatar_data_hora(valor)


#Define a resposta completa de uma execução com seus itens
class ExecucaoDetalheResponse(ExecucaoResponse):
    Itens: list[ExecucaoItemResponse] = Field(default_factory=list)


#Define os indicadores retornados pelo endpoint de métricas
class MetricasResponse(SchemaBase):
    TotalExecucoes: int
    ItensSucesso: int
    ItensFalha: int
    TaxaSucesso: float
    DuracaoMedia: float
    UltimaExecucao: Optional[datetime] = None
    ProximaExecucaoAgendada: Optional[datetime] = None

    # Mantém as datas das métricas no mesmo padrão das execuções.
    @field_serializer(
        "UltimaExecucao",
        "ProximaExecucaoAgendada",
        when_used="json",
    )
    def serializar_datas_metricas(
        self,
        valor: Optional[datetime],
    ) -> Optional[datetime]:
        return _formatar_data_hora(valor)
