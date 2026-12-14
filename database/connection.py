from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker


DATABASE_URL = "sqlite:///database/process_history.db"

db = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})

#Configuração para salvar os resultados das escolhas dos pacientes
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=db)

Base = declarative_base()

#Fornece uma sessão
def get_db():
    db = SessionLocal()

    try:
        yield db
    finally:
        db.close()
