"""Contratos de entrada de la API: validación antes de la lógica de negocio."""
from datetime import date, datetime
from zoneinfo import ZoneInfo
from decimal import Decimal
from typing import Literal
from pydantic import BaseModel, Field, field_validator

Rol=Literal['Administrador','Cajero','Oficial de credito','Contador','Directivo']
class Input(BaseModel):
    model_config={'extra':'forbid','str_strip_whitespace':True}
class Login(Input):
    username:str=Field(min_length=1,max_length=60)
    password:str=Field(min_length=1,max_length=128)
class Usuario(Input):
    cedula:str; nombre:str=Field(min_length=2); correo:str; username:str=Field(min_length=3,max_length=60); password:str=Field(min_length=10,max_length=128); rol:Rol
class UsuarioEdit(Input):
    nombre:str|None=None; correo:str|None=None; activo:bool|None=None; rol:Rol|None=None; password:str|None=Field(default=None,min_length=10,max_length=128)
class Socio(Input):
    cedula:str; nombres:str=Field(min_length=2); apellidos:str=Field(min_length=2); nacimiento:date; direccion:str=Field(min_length=3); telefono:str=Field(min_length=7,max_length=20); correo:str; ingreso:date=Field(default_factory=lambda:datetime.now(ZoneInfo("America/Guayaquil")).date())
class Estado(Input):
    estado:Literal['Activo','Inactivo','Retirado']; motivo:str=Field(min_length=3)
class TipoAporte(Input):
    nombre:str=Field(min_length=2); monto:Decimal=Field(gt=0,max_digits=14,decimal_places=2); periodicidad:str=Field(min_length=2)
class Plan(Input):
    codigo:str=Field(pattern=r'^\d+(\.\d+)*$'); nombre:str=Field(min_length=2); tipo:Literal['activo','pasivo','patrimonio','ingreso','gasto']; nivel:int=Field(ge=1)
class Parametros(Input):
    nombre:str=Field(min_length=2); ruc:str=Field(pattern=r'^\d{13}$'); tasa_credito:Decimal=Field(ge=0,le=100); tasa_ahorro:Decimal=Field(ge=0,le=100); tasa_mora:Decimal=Field(ge=0,le=10); aporte_minimo:Decimal=Field(gt=0); credito_maximo:Decimal=Field(gt=0)
class Movimiento(Input):
    numero_cuenta:str; tipo:Literal['DEPOSITO','RETIRO']; monto:Decimal=Field(gt=0,max_digits=14,decimal_places=2); tipo_aporte_id:str|None=None; respaldo:str=Field(min_length=1,max_length=200)
class Credito(Input):
    socio_id:str; monto:Decimal=Field(gt=0,max_digits=14,decimal_places=2); plazo:int=Field(ge=1,le=120); destino:str=Field(min_length=3); garante:str=Field(min_length=3); metodo:Literal['FRANCES','ALEMAN']='FRANCES'
class Decision(Input):
    aprobado:bool; observacion:str=Field(min_length=3)
class Entrega(Input):
    respaldo:str=Field(min_length=1,max_length=200)
class Pago(Input):
    cuota_id:str; monto:Decimal=Field(gt=0,max_digits=14,decimal_places=2); respaldo:str=Field(min_length=1,max_length=200)
class Caja(Input):
    tipo:Literal['INGRESO','EGRESO']; concepto:str=Field(min_length=3); monto:Decimal=Field(gt=0,max_digits=14,decimal_places=2); codigo_contraparte:str; respaldo:str=Field(min_length=1,max_length=200)
class Cierre(Input):
    contado:Decimal=Field(ge=0,max_digits=14,decimal_places=2)
