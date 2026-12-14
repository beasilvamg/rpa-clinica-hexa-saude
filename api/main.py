#uvicorn api.main:app --reload
import os
from contextlib import asynccontextmanager
from dotenv import load_dotenv

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from database.connection import Base, db
from api.scheduler import programar_execucao, parar_scheduler

from api.routes_executions import router_execu
from api.routes_metrics import router_metri

load_dotenv()


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=db)
    programar_execucao()
    yield
    parar_scheduler()


app = FastAPI(
    title="API de Orquestração do RPA - Clínica Hexa Saúde",
    description="API responsável por iniciar, acompanhar e consultar as execuções do RPA.",
    version="1.0.0",
    lifespan=lifespan,
)

origins = [
    origem.strip()
    for origem in os.getenv("RPA_CORS_ORIGINS", "*").split(",")
    if origem.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=origins != ["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router_execu)
app.include_router(router_metri)


@app.get("/health", tags=["sistema"])
def health():
    with db.connect() as connection:
        connection.exec_driver_sql("SELECT 1")
    return {"status": "ok"}
