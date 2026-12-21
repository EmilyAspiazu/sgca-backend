from contextlib import asynccontextmanager
import sqlite3
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from app.controllers.api import router
from app.services.core import bootstrap

@asynccontextmanager
async def lifespan(app):
    bootstrap(); yield
app=FastAPI(title='SGCA - Sistema de Gestión de Caja de Ahorros',version='1.0.0',description='Backend académico T02.03. API REST por capas. Montos en USD, fechas Ecuador. Datos de demostración.',lifespan=lifespan)
app.include_router(router)
@app.get('/health',tags=['Estado'],summary='Estado del servicio',description='Comprueba que la API está en ejecución. No requiere autenticación.')
def health(): return {'status':'ok'}
@app.exception_handler(sqlite3.IntegrityError)
async def integrity_error(request:Request,exc): return JSONResponse(status_code=409,content={'detail':'Restricción de integridad o registro duplicado'})
try:
    from psycopg import IntegrityError
    app.add_exception_handler(IntegrityError,integrity_error)
except ImportError: pass
