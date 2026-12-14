import json as js

# Ler os dados do arquivo JSON
with open("tests/patients.json", "r", encoding="utf-8") as arquivo:
    dados = js.load(arquivo)


# Exibir um resumo da listagem
print("\n===== LISTAGEM DE PACIENTES =====")

print(f"Total de pacientes: {dados['Total']}")
print(f"Pendentes: {dados['Pendentes']}")
print(f"Removidos: {dados['Removidos']}")

print("\n===== PACIENTES PENDENTES =====")

for paciente in dados["Itens"]:
    if not paciente["Removido"]:
        print(f"\nOrdem: {paciente['Ordem']}")
        print(f"Paciente: {paciente['Paciente']}")
        print(f"Data: {paciente['Data']}")
        print(f"Horário: {paciente['Hora']}")
        print(f"Tipo Médico: {(paciente['Medico'])}")
        print(f"Tipo CRM: {(paciente['CrmMedico'])}")
        print(f"Consulta: {(paciente['TipoConsulta'])}")
