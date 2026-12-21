"""Pruebas de contabilidad y reportes (issue #4): asientos, reversos, cierre y exportación."""
import os
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.main import app
from app.repositories.db import transaction
from tests.test_api import cedula


class Contabilidad(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {
            'DATABASE_URL': '',
            'SQLITE_PATH': str(Path(self.tmp.name) / 'contabilidad.db'),
            'ADMIN_PASSWORD': 'AdminTest123',
            'CONSULTA_API_KEY': 'ConsultaTest123',
        })
        self.env.start()
        self.client = TestClient(app)
        self.client.__enter__()
        admin = self.call('POST', '/auth/login', {'username': 'admin', 'password': 'AdminTest123'})['access_token']
        t = {}
        for i, (nombre, rol) in enumerate([('cajero', 'Cajero'), ('oficial', 'Oficial de credito'),
                                           ('directivo', 'Directivo'), ('contador', 'Contador')], 500):
            self.call('POST', '/usuarios', {'cedula': cedula(i), 'nombre': nombre.title(), 'correo': nombre + '@ejemplo.test',
                                            'username': nombre, 'password': 'ClaveDemo123', 'rol': rol}, admin, 201)
            t[nombre] = self.call('POST', '/auth/login', {'username': nombre, 'password': 'ClaveDemo123'})['access_token']
        self.ca, self.of, self.di, self.co = t['cajero'], t['oficial'], t['directivo'], t['contador']
        socio = self.call('POST', '/socios', {'cedula': cedula(600), 'nombres': 'Socio', 'apellidos': 'Contable',
                                              'nacimiento': '1988-03-03', 'direccion': 'Direccion ficticia',
                                              'telefono': '0990000002', 'correo': 'socio.contable@ejemplo.test'}, self.ca, 201)
        self.socio_id = socio['id']
        self.ahorro = next(c['numero'] for c in socio['cuentas'] if c['tipo'] == 'AHORROS')

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.env.stop()
        self.tmp.cleanup()

    def call(self, method, path, body=None, token=None, code=200):
        headers = {'Authorization': 'Bearer ' + token} if token else {}
        r = self.client.request(method, '/api/v1' + path, json=body, headers=headers)
        self.assertEqual(r.status_code, code, f'{method} {path}: {r.text[:500]}')
        return r.json() if 'application/json' in r.headers.get('content-type', '') else r.content

    def deposito(self, monto, tipo='DEPOSITO', code=201):
        return self.call('POST', '/movimientos', {'numero_cuenta': self.ahorro, 'tipo': tipo, 'monto': monto,
                                                  'respaldo': 'DOC-T'}, self.ca, code)

    def saldo_ahorro(self):
        cuentas = self.call('GET', f'/socios/{self.socio_id}/cuentas', token=self.ca)
        return next(c['saldo'] for c in cuentas if c['tipo'] == 'AHORROS')

    def credito_entregado(self):
        cr = self.call('POST', '/creditos', {'socio_id': self.socio_id, 'monto': '300.00', 'plazo': 3,
                                             'destino': 'Capital de trabajo', 'garante': 'Garante ficticio',
                                             'metodo': 'ALEMAN'}, self.of, 201)
        self.call('PATCH', f'/creditos/{cr["id"]}/decision', {'aprobado': True, 'observacion': 'Aprobado'}, self.di)
        entrega = self.call('POST', f'/creditos/{cr["id"]}/entrega', {'respaldo': 'ENT-T'}, self.ca)
        return cr['id'], entrega['diario']

    def assert_asientos_balanceados(self):
        with transaction(False) as r:
            descuadrados = r.all('SELECT diario_id FROM detalles GROUP BY diario_id HAVING SUM(debe)<>SUM(haber)')
            self.assertEqual(descuadrados, [])

    def test_reverso_de_deposito_restaura_saldo_y_genera_contraasiento(self):
        mov = self.deposito('50.00')
        rev = self.call('POST', f'/caja/transacciones/{mov["comprobante"]}/reverso', token=self.co)
        self.assertEqual(self.saldo_ahorro(), '0.00')
        with transaction(False) as r:
            original = {(x['codigo'], x['debe'], x['haber']) for x in r.all('SELECT * FROM detalles WHERE diario_id=?', (mov['comprobante'],))}
            contra = {(x['codigo'], x['haber'], x['debe']) for x in r.all('SELECT * FROM detalles WHERE diario_id=?', (rev['id'],))}
            self.assertEqual(original, contra)
            self.assertEqual(r.one('SELECT tipo FROM movimientos WHERE diario_id=?', (rev['id'],))['tipo'], 'REVERSO')
        # No se puede reversar dos veces ni reversar un reverso.
        self.call('POST', f'/caja/transacciones/{mov["comprobante"]}/reverso', token=self.co, code=409)
        self.call('POST', f'/caja/transacciones/{rev["id"]}/reverso', token=self.co, code=409)
        self.assert_asientos_balanceados()

    def test_reverso_de_pago_devuelve_la_cuota_a_pendiente(self):
        credito, _ = self.credito_entregado()
        cuotas = self.call('GET', f'/creditos/{credito}/amortizacion', token=self.of)
        pago = self.call('POST', f'/creditos/{credito}/pagos', {'cuota_id': cuotas[0]['id'], 'monto': cuotas[0]['cuota'],
                                                               'respaldo': 'PAG-T'}, self.ca)
        self.call('POST', f'/caja/transacciones/{pago["diario"]}/reverso', token=self.co)
        cuotas = self.call('GET', f'/creditos/{credito}/amortizacion', token=self.of)
        self.assertEqual((cuotas[0]['pagado_capital'], cuotas[0]['pagado_interes']), ('0.00', '0.00'))
        cartera = self.call('GET', '/reportes/cartera-creditos', token=self.di)
        self.assertEqual(cartera[0]['saldo'], '300.00')
        self.assert_asientos_balanceados()

    def test_reverso_de_desembolso(self):
        credito, diario = self.credito_entregado()
        self.call('POST', f'/caja/transacciones/{diario}/reverso', token=self.co)
        estado = next(c['estado'] for c in self.call('GET', '/creditos', token=self.of) if c['id'] == credito)
        self.assertEqual(estado, 'APROBADO')
        with transaction(False) as r:
            self.assertIsNone(r.one('SELECT id FROM cuotas WHERE credito_id=?', (credito,)))
        # Con pagos registrados el desembolso ya no se puede reversar.
        credito2, diario2 = self.credito_entregado()
        cuotas = self.call('GET', f'/creditos/{credito2}/amortizacion', token=self.of)
        self.call('POST', f'/creditos/{credito2}/pagos', {'cuota_id': cuotas[0]['id'], 'monto': '1.00', 'respaldo': 'P'}, self.ca)
        self.call('POST', f'/caja/transacciones/{diario2}/reverso', token=self.co, code=409)

    def test_contrapartida_reservada_o_inexistente(self):
        base = {'tipo': 'INGRESO', 'concepto': 'Prueba', 'monto': '10.00', 'respaldo': 'R'}
        for codigo in ('1.1.01', '1.2.01', '2.1.01', '3.1.01'):
            self.call('POST', '/caja/transacciones', {**base, 'codigo_contraparte': codigo}, self.ca, 400)
        self.call('POST', '/caja/transacciones', {**base, 'codigo_contraparte': '9.9.99'}, self.ca, 404)
        self.call('POST', '/caja/transacciones', {**base, 'codigo_contraparte': '4.2.01'}, self.ca, 201)
        self.call('POST', '/caja/transacciones', {**base, 'tipo': 'EGRESO', 'codigo_contraparte': '5.1.01'}, self.ca, 201)
        self.assert_asientos_balanceados()

    def test_cierre_calcula_diferencia_y_bloquea_operaciones(self):
        self.deposito('100.00')
        self.call('POST', '/caja/transacciones', {'tipo': 'EGRESO', 'concepto': 'Papeleria', 'monto': '15.50',
                                                  'codigo_contraparte': '5.1.01', 'respaldo': 'F-1'}, self.ca, 201)
        cierre = self.call('POST', '/caja/cierres', {'contado': '84.00'}, self.ca)
        self.assertEqual((cierre['calculado'], cierre['diferencia']), ('84.50', '-0.50'))
        self.call('POST', '/caja/cierres', {'contado': '84.00'}, self.ca, 409)
        self.deposito('1.00', code=409)
        self.call('POST', '/caja/transacciones', {'tipo': 'INGRESO', 'concepto': 'Tarde', 'monto': '1.00',
                                                  'codigo_contraparte': '4.2.01', 'respaldo': 'R'}, self.ca, 409)

    def test_libro_diario_exportable_y_con_permisos(self):
        self.deposito('25.00')
        self.deposito('5.25', tipo='RETIRO')
        filas = self.call('GET', '/reportes/libro-diario', token=self.co)
        self.assertEqual(len(filas), 4)
        self.assertEqual(sum(float(f['debe']) for f in filas), sum(float(f['haber']) for f in filas))
        libro = load_workbook(BytesIO(self.call('GET', '/reportes/libro-diario?formato=xlsx', token=self.co))).active
        encabezados = [c.value for c in libro[1]]
        self.assertEqual(encabezados, ['id', 'fecha', 'concepto', 'codigo', 'debe', 'haber'])
        debe = [libro.cell(row=i, column=5).value for i in range(2, libro.max_row + 1)]
        self.assertTrue(all(isinstance(v, (int, float)) for v in debe), debe)
        self.assertAlmostEqual(sum(debe), 30.25)
        self.assertTrue(self.call('GET', '/reportes/libro-diario?formato=pdf', token=self.co).startswith(b'%PDF'))
        self.call('GET', '/reportes/libro-diario', token=self.ca, code=403)
        self.call('GET', '/reportes/cartera-creditos', token=self.co, code=403)
        self.call('GET', '/reportes/libro-diario?desde=2026-12-31&hasta=2026-01-01', token=self.co, code=400)


if __name__ == '__main__':
    unittest.main()
