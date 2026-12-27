"""Pruebas unitarias de socios, aportaciones, depósitos, retiros y consulta de saldo."""
from datetime import date

import pytest

from app.models import schemas as m
from app.services import core

CEDULA = '1710034065'


def socio(**cambios):
    return m.Socio(**{'cedula': CEDULA, 'nombres': 'Ana', 'apellidos': 'Paz', 'nacimiento': '1995-01-01',
                      'direccion': 'Guayaquil', 'telefono': '0990000000', 'correo': 'ana@ejemplo.test',
                      'ingreso': '2026-06-15', **cambios})


def test_create_socio_abre_ahorros_y_aportaciones_en_cero(repo, usuario):
    r = core.create_socio(socio(), usuario)
    cuentas = repo.insertados('cuentas')
    assert [(c['tipo'], c['numero'][:3], c['saldo']) for c in cuentas] == [('AHORROS', 'AH-', 0), ('APORTACIONES', 'AP-', 0)]
    assert {c['socio_id'] for c in cuentas} == {r['id']}
    assert repo.insertados('socios')[0]['estado'] == 'Activo'


@pytest.mark.parametrize('cambios', [{'nacimiento': date(2026, 6, 15)}, {'ingreso': date(2026, 6, 16)}])
def test_create_socio_rechaza_fechas_invalidas(repo, usuario, rechaza, cambios):
    with rechaza(400, 'Fechas'):
        core.create_socio(socio(**cambios), usuario)


def test_create_socio_duplicado(repo, usuario, rechaza):
    repo.one('FROM socios WHERE cedula', {'id': 's0'})
    with rechaza(409, 'registrada'):
        core.create_socio(socio(), usuario)
    assert repo.insertados('cuentas') == []


def test_cambio_estado_guarda_motivo_y_valor_anterior(repo, usuario):
    repo.fila('socios', id='s1', estado='Activo')
    core.cambio_estado('s1', m.Estado(estado='Retirado', motivo='Renuncia'), usuario)
    cambio, = repo.actualizados('socios')
    assert (cambio['estado'], cambio['motivo']) == ('Retirado', 'Renuncia')
    assert '"estado": "Activo"' in repo.insertados('bitacora')[0]['anterior']


def test_add_tipo_guarda_centavos_y_evita_duplicados(repo, usuario, rechaza):
    datos = m.TipoAporte(nombre='Mensual', monto='10.50', periodicidad='Mensual')
    assert core.add_tipo(datos, usuario)['monto'] == '10.50'
    assert repo.insertados('tipos_aporte')[0]['monto'] == 1050
    repo.one('FROM tipos_aporte WHERE nombre', {'id': 't1'})
    with rechaza(409, 'ya existe'):
        core.add_tipo(datos, usuario)


# --- movimientos -------------------------------------------------------------
@pytest.fixture
def cuenta(repo):
    def crear(tipo='AHORROS', saldo=10000, estado='Activo'):
        repo.one('FROM cuentas WHERE numero', {'id': 'cta', 'socio_id': 's1'})
        repo.fila('cuentas', id='cta', numero='AH-1', tipo=tipo, saldo=saldo)
        repo.fila('socios', id='s1', estado=estado)
    return crear


def mover(usuario, tipo, monto, aporte=None):
    return core.movimiento(m.Movimiento(numero_cuenta='AH-1', tipo=tipo, monto=monto, tipo_aporte_id=aporte,
                                        respaldo='DOC'), usuario)


@pytest.mark.parametrize('tipo, saldo, asiento', [
    ('DEPOSITO', 12550, {('1.1.01', 2550, 0), ('2.1.01', 0, 2550)}),
    ('RETIRO', 7450, {('1.1.01', 0, 2550), ('2.1.01', 2550, 0)}),
])
def test_movimiento_actualiza_saldo_y_asiento(repo, cuenta, usuario, tipo, saldo, asiento):
    cuenta()
    r = mover(usuario, tipo, '25.50')
    assert r['saldo'] == core.money(saldo)
    assert repo.actualizados('cuentas') == [{'saldo': saldo}]
    assert repo.asiento() == asiento
    registro, = repo.insertados('movimientos')
    assert (registro['monto'], registro['saldo'], registro['numero_comprobante']) == (2550, saldo, 7)


def test_retiro_permite_vaciar_la_cuenta_pero_no_un_centavo_mas(repo, cuenta, usuario, rechaza):
    cuenta(saldo=10000)
    with rechaza(409, 'insuficiente'):
        mover(usuario, 'RETIRO', '100.01')
    assert repo.actualizados('cuentas') == [] and repo.insertados('diario') == []
    assert mover(usuario, 'RETIRO', '100.00')['saldo'] == '0.00'


def test_socio_inactivo_no_deposita_pero_si_retira_ahorros(cuenta, usuario, rechaza):
    cuenta(estado='Inactivo')
    with rechaza(409, 'no activo'):
        mover(usuario, 'DEPOSITO', '1.00')
    assert mover(usuario, 'RETIRO', '1.00')['saldo'] == '99.00'


def test_aportacion_exige_tipo_valido(repo, cuenta, usuario, rechaza):
    cuenta('APORTACIONES')
    with rechaza(400, 'Debe indicar'):
        mover(usuario, 'DEPOSITO', '10.00')
    with rechaza(404, 'Tipo de aporte'):
        mover(usuario, 'DEPOSITO', '10.00', 't9')
    repo.one('FROM tipos_aporte WHERE id', {'id': 't1'})
    mover(usuario, 'DEPOSITO', '10.00', 't1')
    assert repo.asiento() == {('1.1.01', 1000, 0), ('3.1.01', 0, 1000)}


def test_ahorros_no_acepta_tipo_de_aportacion(cuenta, usuario, rechaza):
    cuenta()
    with rechaza(400, 'no válido para ahorros'):
        mover(usuario, 'DEPOSITO', '10.00', 't1')


def test_retiro_de_aportaciones_solo_para_retirado_sin_creditos(repo, cuenta, usuario, rechaza):
    cuenta('APORTACIONES', estado='Activo')
    with rechaza(409, 'no permitido'):
        mover(usuario, 'RETIRO', '10.00')
    cuenta('APORTACIONES', estado='Retirado')
    assert mover(usuario, 'RETIRO', '10.00')['saldo'] == '90.00'
    repo.one('FROM creditos WHERE socio_id', {'id': 'c1'})
    with rechaza(409, 'no permitido'):
        mover(usuario, 'RETIRO', '10.00')


# --- consulta ----------------------------------------------------------------
def test_consulta_devuelve_saldo_y_movimientos(repo):
    repo.one('FROM cuentas c JOIN socios', {'id': 'cta', 'nombres': 'Ana', 'apellidos': 'Paz', 'saldo': 2550})
    repo.all('FROM movimientos', [{'id': 'm1', 'fecha': 'f', 'tipo': 'DEPOSITO', 'monto': 2550, 'saldo': 2550}])
    r = core.consulta(CEDULA, 'AH-1')
    assert (r['nombreSocio'], r['saldoActual'], r['movimientos'][0]['monto']) == ('Ana Paz', '25.50', '25.50')
    assert repo.mock.one.call_args.args[1] == ('AH-1', CEDULA)


@pytest.mark.parametrize('numero', ['XX-1', 'AH-', 'AH-' + '9' * 28])
def test_consulta_rechaza_numero_mal_formado(repo, rechaza, numero):
    with rechaza(400, 'Número de cuenta'):
        core.consulta(CEDULA, numero)


def test_consulta_de_cuenta_ajena(repo, rechaza):
    with rechaza(404, 'no pertenece'):
        core.consulta(CEDULA, 'AH-1')


# --- listados ----------------------------------------------------------------
def test_find_socios_busca_sin_distinguir_mayusculas(repo):
    repo.all('FROM socios', [{'id': 's1'}])
    assert core.find_socios('PAZ') == [{'id': 's1'}]
    assert repo.mock.all.call_args.args[1] == ('%PAZ%', '%paz%', '%paz%')


def test_list_cuentas_formatea_saldo_y_exige_socio(repo, rechaza):
    with rechaza(404):
        core.list_cuentas('s1')
    repo.one('FROM socios', {'id': 's1'})
    repo.all('FROM cuentas', [{'id': 'cta', 'saldo': 2550}])
    assert core.list_cuentas('s1') == [{'id': 'cta', 'saldo': '25.50'}]


def test_list_tipos_formatea_monto(repo):
    repo.all('FROM tipos_aporte', [{'id': 't1', 'monto': 1050}])
    assert core.list_tipos() == [{'id': 't1', 'monto': '10.50'}]
