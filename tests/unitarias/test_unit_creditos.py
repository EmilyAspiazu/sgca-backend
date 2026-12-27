"""Pruebas unitarias de créditos: amortización, mora, solicitud, decisión, entrega y pago."""
from datetime import date
from decimal import Decimal

import pytest

from app.models import schemas as m
from app.services import core


def solicitud(**cambios):
    return m.Credito(**{'socio_id': 's1', 'monto': '1200.00', 'plazo': 4, 'destino': 'Negocio',
                        'garante': 'Garante', 'metodo': 'FRANCES', **cambios})


# --- amortizacion y addmonths ------------------------------------------------
def test_frances_reparte_todo_el_capital_con_cuota_constante():
    filas = core.amortizacion(120000, 4, '12', 'FRANCES', date(2026, 1, 15))
    assert sum(f[2] for f in filas) == 120000
    assert filas[-1][4] == 0
    # Cuota teórica: 1200 * 0.01 / (1 - 1.01^-4) = 307.54; la última absorbe el redondeo.
    assert [f[2] + f[3] for f in filas[:-1]] == [30754] * 3
    assert abs(filas[-1][2] + filas[-1][3] - 30754) <= 2


def test_aleman_capital_constante_e_interes_decreciente():
    filas = core.amortizacion(120000, 4, '12', 'ALEMAN', date(2026, 1, 15))
    assert [f[2] for f in filas] == [30000] * 4
    assert [f[3] for f in filas] == [1200, 900, 600, 300]


def test_tasa_cero_no_genera_interes_ni_divide_para_cero():
    filas = core.amortizacion(1000, 3, '0', 'FRANCES', date(2026, 1, 15))
    assert [f[2] for f in filas] == [333, 333, 334]
    assert all(f[3] == 0 for f in filas)


@pytest.mark.parametrize('inicio, meses, esperado', [
    (date(2026, 1, 31), 1, date(2026, 2, 28)),
    (date(2028, 1, 31), 1, date(2028, 2, 29)),
    (date(2026, 11, 30), 2, date(2027, 1, 30)),
    (date(2026, 12, 1), 12, date(2027, 12, 1)),
])
def test_addmonths_ajusta_fin_de_mes_y_cambio_de_anio(inicio, meses, esperado):
    assert core.addmonths(inicio, meses) == esperado


# --- mora --------------------------------------------------------------------
def cuota(**cambios):
    return {'id': 'q1', 'credito_id': 'c1', 'numero': 1, 'fecha': '2026-06-05', 'capital': 10000, 'interes': 500,
            'pagado_capital': 0, 'pagado_interes': 0, 'pagado_mora': 0, **cambios}


@pytest.mark.parametrize('cambios, esperado', [
    ({}, 53),                                                  # 105.00 * 0.05% * 10 días = 0.525 -> 0.53
    ({'fecha': '2026-06-15'}, 0),                              # vence hoy: aún no hay mora
    ({'fecha': '2026-07-15'}, 0),                              # cuota futura
    ({'pagado_mora': 20}, 33),                                 # descuenta la mora ya cobrada
    ({'pagado_mora': 99}, 0),                                  # nunca es negativa
    ({'pagado_capital': 6000, 'pagado_interes': 500}, 20),     # solo sobre lo pendiente: 40.00
])
def test_mora(repo, cambios, esperado):
    assert core.mora(cuota(**cambios), {'tasa_mora': '0.05'}) == esperado


# --- solicitar y decision ----------------------------------------------------
def test_solicitar_guarda_en_centavos_con_la_tasa_vigente(repo, usuario):
    repo.fila('socios', id='s1', estado='Activo')
    r = core.solicitar(solicitud(), usuario)
    guardado, = repo.insertados('creditos')
    assert (guardado['monto'], guardado['saldo'], guardado['tasa']) == (120000, 120000, '12')
    assert guardado['estado'] == 'SOLICITADO'
    assert r == {'id': guardado['id'], 'estado': 'SOLICITADO', 'monto': '1200.00'}


def test_solicitar_acepta_el_maximo_y_rechaza_un_centavo_mas(repo, usuario, rechaza):
    repo.fila('socios', id='s1', estado='Activo')
    assert core.solicitar(solicitud(monto='10000.00'), usuario)['monto'] == '10000.00'
    with rechaza(409, 'excede máximo'):
        core.solicitar(solicitud(monto='10000.01'), usuario)
    assert len(repo.insertados('creditos')) == 1


@pytest.mark.parametrize('estado', ['Inactivo', 'Retirado'])
def test_solicitar_rechaza_socio_no_activo(repo, usuario, rechaza, estado):
    repo.fila('socios', id='s1', estado=estado)
    with rechaza(409, 'no activo'):
        core.solicitar(solicitud(), usuario)


def test_solicitar_rechaza_socio_en_mora_e_inexistente(repo, usuario, rechaza):
    with rechaza(404):
        core.solicitar(solicitud(), usuario)
    repo.fila('socios', id='s1', estado='Activo')
    repo.one('FROM cuotas q JOIN creditos', {'id': 'vencida'})
    with rechaza(409, 'en mora'):
        core.solicitar(solicitud(), usuario)
    assert repo.insertados('creditos') == []


@pytest.mark.parametrize('aprobado, estado', [(True, 'APROBADO'), (False, 'RECHAZADO')])
def test_decision_cambia_estado_y_registra_responsable(repo, usuario, aprobado, estado):
    repo.fila('creditos', id='c1', estado='SOLICITADO')
    r = core.decision('c1', m.Decision(aprobado=aprobado, observacion='Revisado'), usuario)
    assert r['estado'] == estado
    cambio, = repo.actualizados('creditos')
    assert (cambio['estado'], cambio['decision_usuario'], cambio['observacion']) == (estado, 'u1', 'Revisado')


def test_decision_solo_una_vez(repo, usuario, rechaza):
    repo.fila('creditos', id='c1', estado='APROBADO')
    with rechaza(409):
        core.decision('c1', m.Decision(aprobado=False, observacion='Tarde'), usuario)
    assert repo.actualizados('creditos') == []


# --- entregar y tabla --------------------------------------------------------
def credito(**cambios):
    return {'id': 'c1', 'estado': 'APROBADO', 'monto': 120000, 'saldo': 120000, 'plazo': 4, 'tasa': '12',
            'metodo': 'ALEMAN', **cambios}


def test_entregar_genera_cuotas_asiento_y_estado_vigente(repo, usuario):
    repo.fila('creditos', **credito())
    r = core.entregar('c1', m.Entrega(respaldo='ENT-1'), usuario)
    assert r['estado'] == 'VIGENTE'
    assert repo.asiento() == {('1.2.01', 120000, 0), ('1.1.01', 0, 120000)}
    cuotas = repo.insertados('cuotas')
    assert [q['fecha'] for q in cuotas] == ['2026-07-15', '2026-08-15', '2026-09-15', '2026-10-15']
    assert [q['capital'] for q in cuotas] == [30000] * 4
    assert repo.actualizados('creditos') == [{'estado': 'VIGENTE'}]


def test_entregar_exige_credito_aprobado(repo, usuario, rechaza):
    repo.fila('creditos', **credito(estado='SOLICITADO'))
    with rechaza(409, 'no aprobado'):
        core.entregar('c1', m.Entrega(respaldo='ENT-1'), usuario)
    assert repo.insertados('cuotas') == [] and repo.insertados('diario') == []


def test_tabla_simula_cuotas_si_el_credito_no_se_ha_entregado(repo):
    repo.one('FROM creditos WHERE id', credito())
    filas = core.tabla('c1')
    assert len(filas) == 4
    assert (filas[0]['capital'], filas[0]['interes'], filas[0]['cuota'], filas[0]['mora']) == \
        ('300.00', '12.00', '312.00', '0.00')


def test_tabla_usa_cuotas_guardadas_y_calcula_mora(repo):
    repo.one('FROM creditos WHERE id', credito())
    repo.all('FROM cuotas WHERE credito_id', [cuota(saldo=20000)])
    fila, = core.tabla('c1')
    assert (fila['cuota'], fila['saldo'], fila['mora']) == ('105.00', '200.00', '0.53')


# --- pagar -------------------------------------------------------------------
def pagar(monto, usuario):
    return core.pagar('c1', m.Pago(cuota_id='q1', monto=Decimal(monto), respaldo='PAG-1'), usuario)


@pytest.fixture
def vigente(repo):
    repo.fila('creditos', **credito(estado='VIGENTE', saldo=30000))
    repo.fila('cuotas', **cuota())
    return repo


def test_pagar_cubre_mora_luego_interes_y_luego_capital(vigente, usuario):
    vigente.one('SELECT id FROM cuotas', {'id': 'q2'})
    r = pagar('100.00', usuario)
    assert (r['mora'], r['interes'], r['capital'], r['saldo']) == ('0.53', '5.00', '94.47', '205.53')
    assert vigente.asiento() == {('1.1.01', 10000, 0), ('4.1.02', 0, 53), ('4.1.01', 0, 500), ('1.2.01', 0, 9447)}
    assert vigente.actualizados('cuotas') == [{'pagado_mora': 53, 'pagado_interes': 500, 'pagado_capital': 9447}]
    assert vigente.actualizados('creditos') == [{'saldo': 20553, 'estado': 'VIGENTE'}]


def test_pago_minimo_solo_cubre_mora_y_omite_lineas_en_cero(vigente, usuario):
    vigente.one('SELECT id FROM cuotas', {'id': 'q1'})
    r = pagar('0.50', usuario)
    assert (r['mora'], r['interes'], r['capital']) == ('0.50', '0.00', '0.00')
    assert vigente.asiento() == {('1.1.01', 50, 0), ('4.1.02', 0, 50)}


def test_pagar_la_ultima_cuota_cancela_el_credito(repo, usuario):
    repo.fila('creditos', **credito(estado='VIGENTE', saldo=10000))
    repo.fila('cuotas', **cuota(fecha='2026-06-20'))
    r = pagar('105.00', usuario)
    assert (r['estado'], r['saldo']) == ('CANCELADO', '0.00')


def test_pagar_rechaza_exceso_de_un_centavo(vigente, usuario, rechaza):
    with rechaza(400, 'excede'):
        pagar('105.54', usuario)          # pendiente exacto: 100.00 + 5.00 + 0.53
    assert vigente.insertados('pagos') == []


def test_pagar_exige_orden_de_cuotas(vigente, usuario, rechaza):
    vigente.one('SELECT numero FROM cuotas', {'numero': 1})
    with rechaza(409, 'primero la cuota 1'):
        pagar('10.00', usuario)


@pytest.mark.parametrize('estado, credito_de_la_cuota', [('CANCELADO', 'c1'), ('VIGENTE', 'otro')])
def test_pagar_rechaza_credito_no_vigente_o_cuota_ajena(repo, usuario, rechaza, estado, credito_de_la_cuota):
    repo.fila('creditos', **credito(estado=estado))
    repo.fila('cuotas', **cuota(credito_id=credito_de_la_cuota))
    with rechaza(409, 'inválido'):
        pagar('10.00', usuario)
