"""Controladores REST: autorización, contratos HTTP y delegación al servicio."""
import os, hmac
from datetime import date
from typing import Literal
from fastapi import APIRouter, Depends, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from app.models import schemas as m
from app.services import core as s, reports as rep
router=APIRouter(prefix='/api/v1')
bearer=HTTPBearer(auto_error=False)
def token(credentials:HTTPAuthorizationCredentials|None=Depends(bearer)):
    if not credentials: s.error(401,'Token requerido')
    return credentials.credentials
def roles(*allowed):
    def require(t=Depends(token)):
        u=s.auth(t)
        if u['rol'] not in allowed: s.error(403,'Perfil no autorizado')
        return u
    return require
admin=roles('Administrador'); cajero=roles('Cajero'); contador=roles('Contador'); oficial=roles('Oficial de credito'); directivo=roles('Directivo')
all_roles=roles('Administrador','Cajero','Contador','Oficial de credito','Directivo')
@router.post('/auth/login',tags=['Autenticación'])
def login(data:m.Login): return s.login(data)
@router.post('/auth/logout',tags=['Autenticación'])
def logout(t=Depends(token)): return s.logout(t)
@router.get('/auth/me',tags=['Autenticación'])
def me(u=Depends(all_roles)): return u
@router.post('/usuarios',status_code=201,tags=['Configuración'])
def usuario(data:m.Usuario,u=Depends(admin)): return s.create_user(data,u)
@router.get('/usuarios',tags=['Configuración'])
def usuarios(u=Depends(admin)):
    return s.list_users()
@router.patch('/usuarios/{id}',tags=['Configuración'])
def usuario_edit(id:str,data:m.UsuarioEdit,u=Depends(admin)): return s.edit_user(id,data,u)
@router.get('/parametros',tags=['Configuración'])
def parametros(u=Depends(admin)):
    return s.get_params()
@router.put('/parametros',tags=['Configuración'])
def parametros_edit(data:m.Parametros,u=Depends(admin)): return s.set_params(data,u)
@router.post('/plan-cuentas',status_code=201,tags=['Configuración'])
def plan(data:m.Plan,u=Depends(contador)): return s.add_plan(data,u)
@router.get('/plan-cuentas',tags=['Configuración'])
def plan_list(u=Depends(contador)):
    return s.list_plan()
@router.get('/bitacora',tags=['Configuración'])
def bitacora(u=Depends(roles('Administrador','Contador'))):
    return s.list_audit()
@router.post('/socios',status_code=201,tags=['Socios'])
def alta(data:m.Socio,u=Depends(cajero)): return s.create_socio(data,u)
@router.get('/socios',tags=['Socios'])
def socios(q:str='',u=Depends(roles('Cajero','Administrador','Oficial de credito'))):
    return s.find_socios(q)
@router.patch('/socios/{id}/estado',tags=['Socios'])
def estado(id:str,data:m.Estado,u=Depends(admin)):return s.cambio_estado(id,data,u)
@router.get('/socios/{id}/cuentas',tags=['Socios'])
def cuentas(id:str,u=Depends(roles('Cajero','Administrador','Oficial de credito'))):
    return s.list_cuentas(id)
@router.post('/tipos-aporte',status_code=201,tags=['Ahorros y aportaciones'])
def tipo(data:m.TipoAporte,u=Depends(admin)):return s.add_tipo(data,u)
@router.get('/tipos-aporte',tags=['Ahorros y aportaciones'])
def tipos(u=Depends(roles('Administrador','Cajero'))):
    return s.list_tipos()
@router.post('/movimientos',status_code=201,tags=['Ahorros y aportaciones'],responses={409:{'description':'Saldo insuficiente o regla de negocio'},404:{'description':'Cuenta no encontrada'}})
def movimiento(data:m.Movimiento,u=Depends(cajero)):return s.movimiento(data,u)
@router.get('/movimientos/{id}/comprobante',tags=['Ahorros y aportaciones'],response_class=Response)
def comprobante(id:str,u=Depends(cajero)):return Response(rep.recibo(id),media_type='application/pdf',headers={'Content-Disposition':'attachment; filename=comprobante.pdf'})
@router.get('/cuentas/movimientos',tags=['Consulta externa'],responses={400:{'description':'Formato inválido'},401:{'description':'Token inválido'},404:{'description':'No pertenece a cédula'}})
def consulta(cedula:str,cuenta:str,t=Depends(token)):
    api=os.getenv('CONSULTA_API_KEY','')
    if not api or not hmac.compare_digest(api,t): s.error(401,'Token de consulta inválido')
    return s.consulta(cedula,cuenta)
@router.post('/creditos',status_code=201,tags=['Créditos'])
def solicitud(data:m.Credito,u=Depends(oficial)):return s.solicitar(data,u)
@router.get('/creditos',tags=['Créditos'])
def creditos(u=Depends(roles('Oficial de credito','Directivo','Cajero'))):
    return s.list_creditos()
@router.patch('/creditos/{id}/decision',tags=['Créditos'])
def decision(id:str,data:m.Decision,u=Depends(directivo)):return s.decision(id,data,u)
@router.get('/creditos/{id}/amortizacion',tags=['Créditos'])
def amortizacion(id:str,u=Depends(roles('Oficial de credito','Cajero','Directivo'))):return s.tabla(id)
@router.post('/creditos/{id}/entrega',tags=['Créditos'])
def entrega(id:str,data:m.Entrega,u=Depends(cajero)):return s.entregar(id,data,u)
@router.post('/creditos/{id}/pagos',tags=['Créditos'])
def pago(id:str,data:m.Pago,u=Depends(cajero)):return s.pagar(id,data,u)
@router.post('/caja/transacciones',status_code=201,tags=['Ingresos y egresos'])
def caja(data:m.Caja,u=Depends(cajero)):return s.caja(data,u)
@router.post('/caja/transacciones/{id}/reverso',tags=['Ingresos y egresos'])
def reverso(id:str,u=Depends(contador)):return s.reversar(id,u)
@router.post('/caja/cierres',tags=['Ingresos y egresos'])
def cierre(data:m.Cierre,u=Depends(cajero)):return s.cierre(data,u)
@router.get('/reportes/{tipo}',tags=['Reportes'])
def reporte(tipo:Literal['libro-diario','historial-ahorros','cartera-creditos','resumen-aportaciones'],desde:date=date(2000,1,1),hasta:date|None=None,socio_id:str|None=None,formato:Literal['json','pdf','xlsx']='json',u=Depends(all_roles)):
    allowed={'libro-diario':['Contador'],'historial-ahorros':['Cajero'],'cartera-creditos':['Directivo'],'resumen-aportaciones':['Directivo']}
    if u['rol'] not in allowed[tipo]: s.error(403,'Perfil no autorizado')
    rows=rep.report(tipo,desde.isoformat(),(hasta or s.today()).isoformat(),socio_id)
    if formato=='pdf':return Response(rep.pdf_table(tipo,rows),media_type='application/pdf',headers={'Content-Disposition':'attachment; filename=reporte.pdf'})
    if formato=='xlsx':return Response(rep.xlsx(rows),media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':'attachment; filename=reporte.xlsx'})
    return rows
