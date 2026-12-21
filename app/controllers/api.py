"""Controladores REST: autorización, contratos HTTP y delegación al servicio.

Cada endpoint declara un resumen, una descripción y sus respuestas de error para que
Swagger (/docs) documente quién puede usarlo y qué devuelve.
"""
import os, hmac
from datetime import date
from typing import Literal
from fastapi import APIRouter, Depends, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from app.models import schemas as m
from app.services import core as s, reports as rep

router = APIRouter(prefix='/api/v1')
bearer = HTTPBearer(auto_error=False, description='Token obtenido en POST /api/v1/auth/login (pegar sin la palabra Bearer).')


def token(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
    if not credentials: s.error(401, 'Token requerido')
    return credentials.credentials


def roles(*allowed):
    def require(t=Depends(token)):
        u = s.auth(t)
        if u['rol'] not in allowed: s.error(403, 'Perfil no autorizado')
        return u
    return require


admin = roles('Administrador'); cajero = roles('Cajero'); contador = roles('Contador')
oficial = roles('Oficial de credito'); directivo = roles('Directivo')
all_roles = roles('Administrador', 'Cajero', 'Contador', 'Oficial de credito', 'Directivo')

# Respuestas de error reutilizables en la documentación OpenAPI.
E401 = {401: {'description': 'Token ausente, inválido o sesión expirada (15 min de inactividad)'}}
E403 = {403: {'description': 'El perfil del usuario no está autorizado'}}
E404 = {404: {'description': 'Registro no encontrado'}}
E409 = {409: {'description': 'Conflicto con una regla de negocio o registro duplicado'}}
E400 = {400: {'description': 'Datos con formato válido pero rechazados por validación de negocio'}}
SEG = {**E401, **E403}
PDF = {200: {'description': 'Archivo PDF', 'content': {'application/pdf': {}}}}

# --- Autenticación ---------------------------------------------------------
@router.post('/auth/login', tags=['Autenticación'], summary='Iniciar sesión',
             description='Valida usuario y contraseña (PBKDF2) y devuelve un token de sesión. '
                         'Tras 5 intentos fallidos la cuenta queda bloqueada (RNF-02).',
             responses={**E401})
def login(data: m.Login): return s.login(data)


@router.post('/auth/logout', tags=['Autenticación'], summary='Cerrar sesión',
             description='Invalida el token actual.', responses={**E401})
def logout(t=Depends(token)): return s.logout(t)


@router.get('/auth/me', tags=['Autenticación'], summary='Usuario autenticado',
            description='Devuelve los datos del usuario dueño del token (sin contraseña).', responses={**E401})
def me(u=Depends(all_roles)): return u

# --- Configuración ---------------------------------------------------------
@router.post('/usuarios', status_code=201, tags=['Configuración'], summary='Crear usuario',
             description='Perfil: Administrador. Registra un usuario con cédula válida y rol (RF-01, RF-02).',
             responses={**SEG, **E400, **E409})
def usuario(data: m.Usuario, u=Depends(admin)): return s.create_user(data, u)


@router.get('/usuarios', tags=['Configuración'], summary='Listar usuarios',
            description='Perfil: Administrador.', responses={**SEG})
def usuarios(u=Depends(admin)): return s.list_users()


@router.patch('/usuarios/{id}', tags=['Configuración'], summary='Editar o desactivar usuario',
              description='Perfil: Administrador. Permite cambiar nombre, correo, rol, contraseña o desactivar; '
                          'reactivar o cambiar la contraseña desbloquea la cuenta.',
              responses={**SEG, **E400, **E404})
def usuario_edit(id: str, data: m.UsuarioEdit, u=Depends(admin)): return s.edit_user(id, data, u)


@router.get('/parametros', tags=['Configuración'], summary='Consultar parámetros',
            description='Perfil: Administrador. Tasas, aporte mínimo y crédito máximo vigentes (RF-04).', responses={**SEG})
def parametros(u=Depends(admin)): return s.get_params()


@router.put('/parametros', tags=['Configuración'], summary='Actualizar parámetros',
            description='Perfil: Administrador. Reemplaza los parámetros generales; queda registrado en bitácora.',
            responses={**SEG})
def parametros_edit(data: m.Parametros, u=Depends(admin)): return s.set_params(data, u)


@router.post('/plan-cuentas', status_code=201, tags=['Configuración'], summary='Agregar cuenta contable',
             description='Perfil: Contador. El nivel debe coincidir con la cantidad de segmentos del código (RF-03).',
             responses={**SEG, **E400, **E409})
def plan(data: m.Plan, u=Depends(contador)): return s.add_plan(data, u)


@router.get('/plan-cuentas', tags=['Configuración'], summary='Listar plan de cuentas',
            description='Perfil: Contador.', responses={**SEG})
def plan_list(u=Depends(contador)): return s.list_plan()


@router.get('/bitacora', tags=['Configuración'], summary='Consultar bitácora de auditoría',
            description='Perfiles: Administrador, Contador. Últimas 500 acciones con el valor anterior (RNF-04).',
            responses={**SEG})
def bitacora(u=Depends(roles('Administrador', 'Contador'))): return s.list_audit()

# --- Socios ----------------------------------------------------------------
@router.post('/socios', status_code=201, tags=['Socios'], summary='Registrar socio',
             description='Perfil: Cajero. Valida cédula ecuatoriana única y crea automáticamente sus cuentas '
                         'de ahorros (AH) y aportaciones (AP) (RF-05 a RF-08).',
             responses={**SEG, **E400, **E409})
def alta(data: m.Socio, u=Depends(cajero)): return s.create_socio(data, u)


@router.get('/socios', tags=['Socios'], summary='Buscar socios',
            description='Perfiles: Cajero, Administrador, Oficial de crédito. Busca por cédula, nombres o apellidos (máx. 100).',
            responses={**SEG})
def socios(q: str = '', u=Depends(roles('Cajero', 'Administrador', 'Oficial de credito'))): return s.find_socios(q)


@router.patch('/socios/{id}/estado', tags=['Socios'], summary='Cambiar estado del socio',
              description='Perfil: Administrador. Activo, Inactivo o Retirado, con motivo (RF-09).',
              responses={**SEG, **E404})
def estado(id: str, data: m.Estado, u=Depends(admin)): return s.cambio_estado(id, data, u)


@router.get('/socios/{id}/cuentas', tags=['Socios'], summary='Cuentas del socio',
            description='Perfiles: Cajero, Administrador, Oficial de crédito. Saldos de ahorros y aportaciones.',
            responses={**SEG, **E404})
def cuentas(id: str, u=Depends(roles('Cajero', 'Administrador', 'Oficial de credito'))): return s.list_cuentas(id)

# --- Ahorros y aportaciones ------------------------------------------------
@router.post('/tipos-aporte', status_code=201, tags=['Ahorros y aportaciones'], summary='Crear tipo de aportación',
             description='Perfil: Administrador (RF-10).', responses={**SEG, **E409})
def tipo(data: m.TipoAporte, u=Depends(admin)): return s.add_tipo(data, u)


@router.get('/tipos-aporte', tags=['Ahorros y aportaciones'], summary='Listar tipos de aportación',
            description='Perfiles: Administrador, Cajero.', responses={**SEG})
def tipos(u=Depends(roles('Administrador', 'Cajero'))): return s.list_tipos()


@router.post('/movimientos', status_code=201, tags=['Ahorros y aportaciones'], summary='Registrar depósito o retiro',
             description='Perfil: Cajero. Actualiza el saldo, genera el asiento contable y el número de comprobante '
                         'en una sola transacción. Los depósitos en aportaciones requieren tipo_aporte_id; '
                         'los retiros de aportaciones solo se permiten a socios retirados sin créditos (RF-11 a RF-15).',
             responses={**SEG, **E400, 404: {'description': 'Cuenta no encontrada'},
                        409: {'description': 'Saldo insuficiente, socio no activo o caja cerrada'}})
def movimiento(data: m.Movimiento, u=Depends(cajero)): return s.movimiento(data, u)


@router.get('/movimientos/{id}/comprobante', tags=['Ahorros y aportaciones'], response_class=Response,
            summary='Descargar comprobante PDF', description='Perfil: Cajero. Comprobante numerado del movimiento (RF-15).',
            responses={**PDF, **SEG, **E404})
def comprobante(id: str, u=Depends(cajero)):
    return Response(rep.recibo(id), media_type='application/pdf',
                    headers={'Content-Disposition': 'attachment; filename=comprobante.pdf'})

# --- Consulta externa ------------------------------------------------------
@router.get('/cuentas/movimientos', tags=['Consulta externa'], summary='Consultar saldo y últimos 3 movimientos',
            description='Servicio para sistemas externos (RF-16). Autorizar con la clave CONSULTA_API_KEY, no con el '
                        'token de usuario. La cuenta debe pertenecer a la cédula indicada.',
            responses={400: {'description': 'Cédula o número de cuenta con formato inválido'},
                       401: {'description': 'Clave de consulta inválida'},
                       404: {'description': 'La cuenta no existe o no pertenece a la cédula'}})
def consulta(cedula: str, cuenta: str, t=Depends(token)):
    api = os.getenv('CONSULTA_API_KEY', '')
    if not api or not hmac.compare_digest(api, t): s.error(401, 'Token de consulta inválido')
    return s.consulta(cedula, cuenta)

# --- Créditos --------------------------------------------------------------
@router.post('/creditos', status_code=201, tags=['Créditos'], summary='Solicitar crédito',
             description='Perfil: Oficial de crédito. Requiere socio activo, sin cuotas vencidas y monto menor o igual '
                         'al máximo configurado (RF-17, RF-18).',
             responses={**SEG, **E404, **E409})
def solicitud(data: m.Credito, u=Depends(oficial)): return s.solicitar(data, u)


@router.get('/creditos', tags=['Créditos'], summary='Listar créditos',
            description='Perfiles: Oficial de crédito, Directivo, Cajero.', responses={**SEG})
def creditos(u=Depends(roles('Oficial de credito', 'Directivo', 'Cajero'))): return s.list_creditos()


@router.patch('/creditos/{id}/decision', tags=['Créditos'], summary='Aprobar o rechazar solicitud',
              description='Perfil: Directivo. Solo aplica a créditos en estado SOLICITADO (RF-19).',
              responses={**SEG, **E404, **E409})
def decision(id: str, data: m.Decision, u=Depends(directivo)): return s.decision(id, data, u)


@router.get('/creditos/{id}/amortizacion', tags=['Créditos'], summary='Tabla de amortización',
            description='Perfiles: Oficial de crédito, Cajero, Directivo. Método francés o alemán; incluye lo pagado '
                        'y la mora calculada a la fecha (RF-20, RF-23).',
            responses={**SEG, **E404})
def amortizacion(id: str, u=Depends(roles('Oficial de credito', 'Cajero', 'Directivo'))): return s.tabla(id)


@router.post('/creditos/{id}/entrega', tags=['Créditos'], summary='Desembolsar crédito',
             description='Perfil: Cajero. Solo créditos APROBADOS; genera las cuotas y el asiento de desembolso (RF-21).',
             responses={**SEG, **E404, **E409})
def entrega(id: str, data: m.Entrega, u=Depends(cajero)): return s.entregar(id, data, u)


@router.post('/creditos/{id}/pagos', tags=['Créditos'], summary='Pagar cuota',
             description='Perfil: Cajero. El pago se aplica primero a mora, luego a interés y al final a capital. '
                         'Las cuotas deben pagarse en orden (RF-22).',
             responses={**SEG, **E400, **E404, 409: {'description': 'Cuota anterior pendiente, crédito no vigente o caja cerrada'}})
def pago(id: str, data: m.Pago, u=Depends(cajero)): return s.pagar(id, data, u)

# --- Ingresos y egresos ----------------------------------------------------
@router.post('/caja/transacciones', status_code=201, tags=['Ingresos y egresos'], summary='Registrar ingreso o egreso de caja',
             description='Perfil: Cajero. Asiento balanceado contra la cuenta contable indicada (RF-24, RF-25).',
             responses={**SEG, **E400, **E404, **E409})
def caja(data: m.Caja, u=Depends(cajero)): return s.caja(data, u)


@router.post('/caja/transacciones/{id}/reverso', tags=['Ingresos y egresos'], summary='Reversar transacción',
             description='Perfil: Contador. Genera el contraasiento y deshace el efecto en saldos, cuotas o desembolso. '
                         'Una transacción solo se reversa una vez (RF-26).',
             responses={**SEG, **E404, **E409})
def reverso(id: str, u=Depends(contador)): return s.reversar(id, u)


@router.post('/caja/cierres', tags=['Ingresos y egresos'], summary='Cierre diario de caja',
             description='Perfil: Cajero. Compara el efectivo contado con el saldo contable de Caja; después del cierre '
                         'no se aceptan más operaciones ese día (RF-27).',
             responses={**SEG, **E409})
def cierre(data: m.Cierre, u=Depends(cajero)): return s.cierre(data, u)

# --- Reportes --------------------------------------------------------------
@router.get('/reportes/{tipo}', tags=['Reportes'], summary='Generar reporte (JSON, PDF o XLSX)',
            description='Perfiles por reporte: libro-diario → Contador; historial-ahorros → Cajero (requiere socio_id); '
                        'cartera-creditos y resumen-aportaciones → Directivo (RF-28 a RF-32).',
            responses={200: {'description': 'Filas del reporte o archivo descargable',
                             'content': {'application/json': {}, 'application/pdf': {},
                                         'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet': {}}},
                       **SEG, 400: {'description': 'Rango de fechas inválido o falta socio_id'}, **E404})
def reporte(tipo: Literal['libro-diario', 'historial-ahorros', 'cartera-creditos', 'resumen-aportaciones'],
            desde: date = date(2000, 1, 1), hasta: date | None = None, socio_id: str | None = None,
            formato: Literal['json', 'pdf', 'xlsx'] = 'json', u=Depends(all_roles)):
    allowed = {'libro-diario': ['Contador'], 'historial-ahorros': ['Cajero'],
               'cartera-creditos': ['Directivo'], 'resumen-aportaciones': ['Directivo']}
    if u['rol'] not in allowed[tipo]: s.error(403, 'Perfil no autorizado')
    rows = rep.report(tipo, desde.isoformat(), (hasta or s.today()).isoformat(), socio_id)
    if formato == 'pdf':
        return Response(rep.pdf_table(tipo, rows), media_type='application/pdf',
                        headers={'Content-Disposition': 'attachment; filename=reporte.pdf'})
    if formato == 'xlsx':
        return Response(rep.xlsx(rows), media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                        headers={'Content-Disposition': 'attachment; filename=reporte.xlsx'})
    return rows
