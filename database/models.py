from datetime import datetime

from sqlalchemy import (Column, Integer, String, Float, Text, ForeignKey, Enum)
from sqlalchemy.orm import relationship, validates
from database.connection import Base


#Tabela Execucao
class Execucao(Base):
    __tablename__ = "Execucao"
    IDExecucao = Column(Integer, primary_key=True, index=True)

    Origem = Column(
        Enum("MANUAL", "AGENDADA", name="origem_execucao"),
        nullable=False
    )

    Status = Column(
        Enum(
            "EM_ANDAMENTO",
            "SUCESSO",
            "SUCESSO_PARCIAL",
            "FALHA",
            name="status_execucao"
        ),
        nullable=False
    )

    IniciadoEm = Column(String(19), nullable=False)

    FinalizadoEm = Column(String(19), nullable=True)

    DuracaoSegundos = Column(Float, nullable=True)

    TotalItens = Column(Integer, default=0, nullable=False)

    TotalSucesso = Column(Integer, default=0, nullable=False)

    TotalFalha = Column(Integer, default=0, nullable=False)

    MensagemErro = Column(Text, nullable=True)

    @staticmethod
    def _normalizar_data(valor):
        if isinstance(valor, datetime):
            return valor.replace(microsecond=0).strftime("%Y-%m-%d %H:%M:%S")
        if isinstance(valor, str):
            return valor.replace("T", " ", 1)[:19]
        return valor

    @validates("IniciadoEm", "FinalizadoEm")
    def validar_datas_execucao(self, chave, valor):
        return self._normalizar_data(valor)


#Relacionamento entre a tabela Execucao e ExecucaoItem
    Itens = relationship("ExecucaoItem", back_populates="Execucao", cascade="all, delete-orphan")

#Tabela ExecucaoItem
class ExecucaoItem(Base):
    __tablename__ = "Execucao_Itens"

    IDExecucaoItem = Column(Integer, primary_key=True, index=True)

    IDExecucao = Column(Integer, ForeignKey("Execucao.IDExecucao"), nullable=False)

    #Posição do paciente na fila recebida pela API.
    Ordem = Column(Integer, nullable=False)

    Paciente = Column(String, nullable=False)

    Status = Column(
        Enum(
            "SUCESSO",
            "FALHA",
            "IGNORADO",
            name="status_item"
        ),
        nullable=False
    )

    Tentativas = Column(Integer, default=0, nullable=False)

    MensagemErro = Column(Text, nullable=True)

    EvidenciaCaminho = Column(String, nullable=True)

    ProcessadoEm = Column(String(19), nullable=True)

    @validates("ProcessadoEm")
    def validar_data_processamento(self, chave, valor):
        if isinstance(valor, datetime):
            return valor.replace(microsecond=0).strftime("%Y-%m-%d %H:%M:%S")
        if isinstance(valor, str):
            return valor.replace("T", " ", 1)[:19]
        return valor


    #Relacionamento inverso da tabelas
    Execucao = relationship("Execucao", back_populates="Itens")
