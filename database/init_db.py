#Registra os modelos e cria as tabelas
from database.connection import Base, db

def criar_tabelas():
    Base.metadata.create_all(bind=db)

    print("Tabelas criadas com sucesso!")


if __name__ == "__main__":
    criar_tabelas()
