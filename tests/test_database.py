
from datetime import datetime
from database.connection import SessionLocal
from database.models import Execucao, ExecucaoItem


def main():
    db = SessionLocal()
    pacientes = [
        {
            "Ordem": 1,
            "Paciente": "Renato Pires Pacheco"
        },
        {
            "Ordem": 2,
            "Paciente": "Maria Oliveira"
        },
        {
            "Ordem": 3,
            "Paciente": "João Santos"
        }
    ]

    try:
        nova_execucao = Execucao(
            Origem="MANUAL",
            Status="SUCESSO",
            IniciadoEm=datetime.now(),
            FinalizadoEm=datetime.now(),
            TotalItens=len(pacientes),
            TotalSucesso=len(pacientes),
            TotalFalha=0
        )

        db.add(nova_execucao)
        db.flush()

        for paciente in pacientes:
            db.add(
                ExecucaoItem(
                    IDExecucao=nova_execucao.IDExecucao,
                    Ordem=paciente["Ordem"],
                    Paciente=paciente["Paciente"],
                    Status="SUCESSO",
                    Tentativas=1,
                    ProcessadoEm=datetime.now()
                )
            )

        db.commit()

        execucao = db.query(Execucao).filter(
            Execucao.IDExecucao == nova_execucao.IDExecucao
        ).first()

        print("\n--- Dados da execução ---")
        print(f"ID: {execucao.IDExecucao}")
        print(f"Origem: {execucao.Origem}")
        print(f"Status: {execucao.Status}")
        print(f"Total de itens: {execucao.TotalItens}")

        print("\n--- Itens da execução ---")

        for item in execucao.Itens:
            print(f"ID do item: {item.IDExecucaoItem}")
            print(f"ID da execução: {item.IDExecucao}")
            print(f"Paciente: {item.Paciente}")
            print(f"Status: {item.Status}")

        print("\nTeste concluído!")

    finally:
        db.close()


if __name__ == "__main__":
    main()
