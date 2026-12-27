"""Pruebas unitarias de reportes y exportación. El SQL se valida en las pruebas de integración."""
from datetime import date
from io import BytesIO
from unittest.mock import patch

import pytest
import reportlab.platypus
from openpyxl import load_workbook

from app.controllers import api
from app.services import reports

RANGO = ('2026-06-01', '2026-06-30')


def test_report_rechaza_rango_invertido_y_tipo_desconocido(repo, rechaza):
    with rechaza(400, 'Rango'):
        reports.report('libro-diario', '2026-06-02', '2026-06-01')
    with rechaza(404, 'no existe'):
        reports.report('otro', *RANGO)


def test_report_acepta_un_solo_dia(repo):
    assert reports.report('libro-diario', '2026-06-15', '2026-06-15') == []


def test_libro_diario_convierte_centavos_y_filtra_por_rango(repo):
    repo.all('FROM diario', [{'id': 'd1', 'codigo': '1.1.01', 'debe': 1550, 'haber': 0}])
    assert reports.report('libro-diario', *RANGO) == [{'id': 'd1', 'codigo': '1.1.01', 'debe': '15.50', 'haber': '0.00'}]
    assert repo.mock.all.call_args.args[1] == RANGO


def test_historial_exige_socio_con_cuenta(repo, rechaza):
    with rechaza(400, 'socio_id'):
        reports.report('historial-ahorros', *RANGO)
    with rechaza(404):
        reports.report('historial-ahorros', *RANGO, socio_id='s1')


def test_historial_devuelve_solo_los_campos_publicos(repo):
    repo.one('FROM cuentas', {'id': 'cta'})
    repo.all('FROM movimientos', [{'id': 'm1', 'fecha': 'f', 'tipo': 'DEPOSITO', 'monto': 100, 'saldo': 250,
                                   'usuario_id': 'u1'}])
    assert reports.report('historial-ahorros', *RANGO, socio_id='s1') == [
        {'fecha': 'f', 'tipo': 'DEPOSITO', 'monto': '1.00', 'saldo': '2.50', 'id': 'm1'}]


def test_cartera_resume_cuotas_vencidas_dias_y_mora(repo):
    base = {'capital': 10000, 'interes': 500, 'pagado_capital': 0, 'pagado_interes': 0, 'pagado_mora': 0}
    repo.all('FROM creditos', [{'id': 'c1', 'socio_id': 's1', 'estado': 'VIGENTE', 'saldo': 20000}])
    repo.all('FROM cuotas', [{**base, 'fecha': '2026-05-06'}, {**base, 'fecha': '2026-06-05'}])
    fila, = reports.report('cartera-creditos', *RANGO)
    # 40 y 10 días: 105.00 * 0.05% * días = 2.10 + 0.53
    assert (fila['cuotas_vencidas'], fila['dias_mora'], fila['mora'], fila['saldo']) == (2, 40, '2.63', '200.00')


def test_cartera_al_dia_no_reporta_mora(repo):
    repo.all('FROM creditos', [{'id': 'c1', 'socio_id': 's1', 'estado': 'VIGENTE', 'saldo': 20000}])
    fila, = reports.report('cartera-creditos', *RANGO)
    assert (fila['cuotas_vencidas'], fila['dias_mora'], fila['mora']) == (0, 0, '0.00')


def test_resumen_de_aportaciones_suma_el_total(repo):
    repo.all('FROM socios', [{'id': 's1', 'nombres': 'Ana', 'apellidos': 'Paz', 'cuenta_id': 'a'},
                             {'id': 's2', 'nombres': 'Luis', 'apellidos': 'Mora', 'cuenta_id': 'b'}])
    saldos = {'a': {'saldo': 1000}, 'b': None}
    repo.mock.one.side_effect = lambda sql, p: saldos[p[0]]
    filas = reports.report('resumen-aportaciones', *RANGO)
    assert [(f['nombre'], f['saldo']) for f in filas] == [('Ana Paz', '10.00'), ('Luis Mora', '0.00'),
                                                          ('Total acumulado', '10.00')]


# --- exportación -------------------------------------------------------------
def test_xlsx_guarda_importes_numericos_y_neutraliza_formulas():
    hoja = load_workbook(BytesIO(reports.xlsx([{'concepto': '=1+1', 'debe': '15.50', 'codigo': '1.1.01'}]))).active
    assert [c.value for c in hoja[1]] == ['concepto', 'debe', 'codigo']
    concepto, debe, codigo = hoja[2]
    assert (concepto.value, concepto.data_type) == ('=1+1', 's')
    assert (debe.value, debe.data_type) == (15.5, 'n')
    assert codigo.value == '1.1.01'


def textos_del_pdf(titulo, filas):
    """Devuelve (bytes, textos de las celdas) espiando la tabla que recibe ReportLab."""
    with patch('reportlab.platypus.Table', wraps=reportlab.platypus.Table) as tabla:
        contenido = reports.pdf_table(titulo, filas)
    return contenido, [[celda.text for celda in fila] for fila in tabla.call_args.args[0]]


def test_pdf_table_incluye_cabecera_y_datos_escapados():
    contenido, celdas = textos_del_pdf('Libro <diario>', [{'concepto': 'A & B <x>', 'debe': '15.50'}])
    assert contenido.startswith(b'%PDF')
    assert celdas == [['concepto', 'debe'], ['A &amp; B &lt;x&gt;', '15.50']]


def test_pdf_table_sin_filas_lo_indica():
    assert textos_del_pdf('Vacío', [])[1] == [['Resultado'], ['Sin registros']]


def test_recibo_contiene_los_datos_del_movimiento(repo, rechaza):
    with rechaza(404):
        reports.recibo('m0')
    repo.one('FROM movimientos m JOIN', {'numero_comprobante': 7, 'diario_id': 'd1', 'nombres': 'Ana', 'apellidos': 'Paz',
                                         'numero': 'AH-1', 'fecha': 'hoy', 'tipo': 'DEPOSITO', 'monto': 1550, 'saldo': 2000})
    with patch.object(reports, 'pdf_table', return_value=b'%PDF') as pdf:
        assert reports.recibo('m1') == b'%PDF'
    campos = {f['Campo']: f['Valor'] for f in pdf.call_args.args[1]}
    assert (campos['No. comprobante'], campos['Socio'], campos['Monto USD'], campos['Saldo USD']) == \
        (7, 'Ana Paz', '15.50', '20.00')


@pytest.mark.parametrize('formato, tipo_mime, firma', [
    ('pdf', 'application/pdf', b'%PDF'),
    ('xlsx', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', b'PK'),
])
def test_endpoint_reporte_entrega_el_formato_pedido(formato, tipo_mime, firma):
    with patch.object(reports, 'report', return_value=[{'a': '1.00'}]):
        r = api.reporte('libro-diario', date(2026, 6, 1), date(2026, 6, 30), None, formato, {'rol': 'Contador'})
    assert r.media_type == tipo_mime and r.body.startswith(firma)


def test_endpoint_reporte_exige_el_perfil_del_reporte(rechaza):
    with patch.object(reports, 'report') as servicio, rechaza(403, 'no autorizado'):
        api.reporte('libro-diario', date(2026, 6, 1), None, None, 'json', {'rol': 'Cajero'})
    servicio.assert_not_called()
