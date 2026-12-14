#uvicorn api.main:app --reload
from fastapi import FastAPI

app = FastAPI(title="API de Orquestração do RPA - Clínica Hexa Saúde", 
              description="API responsável por iniciar, acompanhar e consultar as execuções do RPA.",
    version="1.0.0")

# Roteadores
from api.routes_executions import router_execu
from api.routes_metrics import router_metri

app.include_router(router_execu)
app.include_router(router_metri)
