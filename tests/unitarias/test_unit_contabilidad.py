"""Pruebas unitarias de contabilidad: caja, reversos, cierre diario y parámetros.

El asiento descuadrado y la caja cerrada se prueban en tests/test_asientos_contables.py.
"""
import pytest

from app.models import schemas as m
from app.services import core


def test_journal_exige_cuenta_contable_existente(repo, usuario, rechaza):
    repo.one('FROM plan', None)
    with rechaza(404, 'Cuenta contable'):
        core.journal(repo.mock, usuario, 'INGRESO', 'Prueba', 100, 'DOC', [('9.9', 100, 0), ('9.8', 0, 100)])


def test_journal_guarda_cabecera_detalles_y_auditoria(repo, usuario):
    id = core.journal(repo.mock, usuario, 'INGRESO', 'Prueba', 100, 'DOC', [('1.1.01', 100, 0), ('4.2.01', 0, 100)],
                      cuenta='cta')
    cabecera, = repo.insertados('diario')
    assert (cabecera['id'], cabecera['monto'], cabecera['usuario_id'], cabecera['cuenta_id']) == (id, 100, 'u1', 'cta')
    assert {d['diario_id'] for d in repo.insertados('detalles')} == {id}
    assert [b['registro_id'] for b in repo.insertados('bitacora')] == [id]


def test_next_receipt_incrementa_antes_de_leer(repo):
    assert core.next_receipt(repo.mock) == 7
    assert [c[0] for c in repo.mock.method_calls] == ['execute', 'one']
    assert 'valor=valor+1' in repo.mock.execute.call_args.args[0]


def transaccion(tipo='INGRESO', cuenta='4.2.01'):
    return m.Caja(tipo=tipo, concepto='Venta de libretas', monto='15.50', codigo_contraparte=cuenta, respaldo='R-1')


@pytest.mark.parametrize('tipo, cuenta, asiento', [
    ('INGRESO', '4.2.01', {('1.1.01', 1550, 0), ('4.2.01', 0, 1550)}),
    ('EGRESO', '5.1.01', {('1.1.01', 0, 1550), ('5.1.01', 1550, 0)}),
])
def test_caja_registra_partida_doble(repo, usuario, tipo, cuenta, asiento):
    assert core.caja(transaccion(tipo, cuenta), usuario)['monto'] == '15.50'
    assert repo.asiento() == asiento


@pytest.mark.parametrize('cuenta, texto', [('1.1.01', 'Caja'), ('1.2.01', 'reservada'), ('2.1.01', 'reservada'),
                                           ('3.1.01', 'reservada')])
def test_caja_rechaza_contrapartidas_controladas(repo, usuario, rechaza, cuenta, texto):
    with rechaza(400, texto):
        core.caja(transaccion(cuenta=cuenta), usuario)
    repo.mock.insert.assert_not_called()


# --- reversar ----------------------------------------------------------------
def diario(repo, **cambios):
    repo.all('FROM detalles', [{'codigo': '1.1.01', 'debe': 5000, 'haber': 0},
                               {'codigo': '2.1.01', 'debe': 0, 'haber': 5000}])
    return repo.fila('diario', **{'id': 'd1', 'tipo': 'INGRESO', 'concepto': 'DEPOSITO', 'monto': 5000,
                                  'reverso_de': None, 'cuenta_id': None, 'credito_id': None, **cambios})


@pytest.mark.parametrize('tipo, saldo_final, tipo_reverso', [('INGRESO', 3000, 'EGRESO'), ('EGRESO', 13000, 'INGRESO')])
def test_reversar_movimiento_invierte_asiento_y_ajusta_saldo(repo, usuario, tipo, saldo_final, tipo_reverso):
    diario(repo, tipo=tipo, cuenta_id='cta')
    repo.fila('cuentas', id='cta', saldo=8000)
    core.reversar('d1', usuario)
    assert repo.asiento() == {('1.1.01', 0, 5000), ('2.1.01', 5000, 0)}
    assert repo.actualizados('cuentas') == [{'saldo': saldo_final}]
    cabecera, = repo.insertados('diario')
    assert (cabecera['tipo'], cabecera['reverso_de']) == (tipo_reverso, 'd1')
    movimiento, = repo.insertados('movimientos')
    assert (movimiento['tipo'], movimiento['saldo'], movimiento['numero_comprobante']) == ('REVERSO', saldo_final, 7)


def test_reversar_deposito_ya_gastado_se_rechaza(repo, usuario, rechaza):
    diario(repo, cuenta_id='cta')
    repo.fila('cuentas', id='cta', saldo=4999)
    with rechaza(409, 'No hay saldo'):
        core.reversar('d1', usuario)
    assert repo.actualizados('cuentas') == []


def test_no_se_reversa_dos_veces_ni_un_reverso(repo, usuario, rechaza):
    diario(repo, reverso_de='d0')
    with rechaza(409, 'ya revertida'):
        core.reversar('d1', usuario)
    diario(repo)
    repo.one('FROM diario WHERE reverso_de', {'id': 'd2'})
    with rechaza(409, 'ya revertida'):
        core.reversar('d1', usuario)


def test_reversar_pago_devuelve_valores_a_la_cuota_y_reactiva_credito(repo, usuario):
    diario(repo, credito_id='c1')
    repo.fila('creditos', id='c1', saldo=0, estado='CANCELADO')
    repo.fila('cuotas', id='q1', pagado_capital=4500, pagado_interes=450, pagado_mora=50)
    repo.one('FROM pagos WHERE diario_id', {'cuota_id': 'q1', 'capital': 4500, 'interes': 450, 'mora': 50})
    core.reversar('d1', usuario)
    assert repo.actualizados('cuotas') == [{'pagado_capital': 0, 'pagado_interes': 0, 'pagado_mora': 0}]
    assert repo.actualizados('creditos') == [{'saldo': 4500, 'estado': 'VIGENTE'}]


def test_reversar_desembolso_elimina_cuotas_solo_si_no_hay_pagos(repo, usuario, rechaza):
    diario(repo, tipo='EGRESO', credito_id='c1')
    repo.fila('creditos', id='c1', saldo=5000, estado='VIGENTE')
    core.reversar('d1', usuario)
    repo.mock.execute.assert_any_call('DELETE FROM cuotas WHERE credito_id=?', ('c1',))
    assert repo.actualizados('creditos') == [{'estado': 'APROBADO'}]
    repo.mock.execute.reset_mock()
    repo.one('FROM pagos p JOIN cuotas', {'diario_id': 'p1'})
    with rechaza(409, 'con pagos'):
        core.reversar('d1', usuario)
    repo.mock.execute.assert_not_called()


# --- cierre y plan de cuentas ------------------------------------------------
@pytest.mark.parametrize('contado, diferencia', [('100.00', '0.00'), ('98.75', '-1.25'), ('100.50', '0.50')])
def test_cierre_calcula_sobrante_o_faltante(repo, usuario, contado, diferencia):
    repo.one('FROM detalles', {'total': 10000})
    r = core.cierre(m.Cierre(contado=contado), usuario)
    assert (r['calculado'], r['diferencia']) == ('100.00', diferencia)
    guardado, = repo.insertados('cierres')
    assert (guardado['fecha'], core.money(guardado['diferencia'])) == ('2026-06-15', diferencia)


def test_cierre_unico_por_dia(repo, usuario, rechaza):
    repo.one('FROM cierres', {'id': 'x'})
    with rechaza(409, 'Ya existe cierre'):
        core.cierre(m.Cierre(contado='1.00'), usuario)
    assert repo.insertados('cierres') == []


def test_add_plan_valida_duplicado_y_nivel(repo, usuario, rechaza):
    datos = {'codigo': '4.2.02', 'nombre': 'Multas', 'tipo': 'ingreso', 'nivel': 3}
    with rechaza(409, 'ya existe'):
        core.add_plan(m.Plan(**datos), usuario)
    repo.one('FROM plan', None)
    with rechaza(400, 'Nivel'):
        core.add_plan(m.Plan(**{**datos, 'nivel': 2}), usuario)
    assert repo.insertados('plan') == []
    assert core.add_plan(m.Plan(**datos), usuario) == datos
    assert repo.insertados('plan') == [datos]


# --- parámetros y listados ---------------------------------------------------
def test_set_params_guarda_cada_clave_y_audita_el_valor_anterior(repo, usuario):
    datos = m.Parametros(nombre='Caja', ruc='0' * 13, tasa_credito='15', tasa_ahorro='0', tasa_mora='0.1',
                         aporte_minimo='5', credito_maximo='8000')
    core.set_params(datos, usuario)
    guardados = dict(c.args[1] for c in repo.mock.execute.call_args_list)
    assert guardados == {'nombre': 'Caja', 'ruc': '0' * 13, 'tasa_credito': '15', 'tasa_ahorro': '0',
                         'tasa_mora': '0.1', 'aporte_minimo': '5', 'credito_maximo': '8000'}
    assert '"tasa_credito": "12"' in repo.insertados('bitacora')[0]['anterior']


def test_get_params_convierte_filas_en_diccionario(repo):
    assert core.get_params() == {'tasa_credito': '12', 'tasa_mora': '0.05', 'credito_maximo': '10000'}


def test_list_creditos_muestra_importes_en_dolares(repo):
    repo.all('FROM creditos', [{'id': 'c1', 'monto': 120000, 'saldo': 30050, 'estado': 'VIGENTE'}])
    assert core.list_creditos() == [{'id': 'c1', 'monto': '1200.00', 'saldo': '300.50', 'estado': 'VIGENTE'}]


def test_list_plan_y_list_audit_consultan_su_tabla(repo):
    repo.all('FROM plan ORDER BY codigo', [{'codigo': '1.1.01'}])
    repo.all('FROM bitacora ORDER BY fecha DESC', [{'id': 'b1'}])
    assert core.list_plan() == [{'codigo': '1.1.01'}]
    assert core.list_audit() == [{'id': 'b1'}]
