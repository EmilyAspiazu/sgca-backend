"""Pruebas del módulo de créditos (issue #3): amortización, pago parcial, orden de cuotas y mora."""
import os
import tempfile
import unittest
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app
from tests.test_api import cedula


class Creditos(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {
            'DATABASE_URL': '',
            'SQLITE_PATH': str(Path(self.tmp.name) / 'creditos.db'),
            'ADMIN_PASSWORD': 'AdminTest123',
            'CONSULTA_API_KEY': 'ConsultaTest123',
        })
        self.env.start()
        self.client = TestClient(app)
        self.client.__enter__()
        admin = self.call('POST', '/auth/login', {'username': 'admin', 'password': 'AdminTest123'})['access_token']
        self.tokens = {}
        for i, (nombre, rol) in enumerate([('cajero', 'Cajero'), ('oficial', 'Oficial de credito'),
                                           ('directivo', 'Directivo'), ('contador', 'Contador')], 300):
            self.call('POST', '/usuarios', {'cedula': cedula(i), 'nombre': nombre.title(), 'correo': nombre + '@ejemplo.test',
                                            'username': nombre, 'password': 'ClaveDemo123', 'rol': rol}, admin, 201)
            self.tokens[nombre] = self.call('POST', '/auth/login', {'username': nombre, 'password': 'ClaveDemo123'})['access_token']
        socio = self.call('POST', '/socios', {'cedula': cedula(400), 'nombres': 'Socio', 'apellidos': 'Credito',
                                              'nacimiento': '1990-05-05', 'direccion': 'Direccion ficticia',
                                              'telefono': '0990000001', 'correo': 'socio.credito@ejemplo.test'},
                          self.tokens['cajero'], 201)
        self.socio_id = socio['id']

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.env.stop()
        self.tmp.cleanup()

    def call(self, method, path, body=None, token=None, code=200):
        headers = {'Authorization': 'Bearer ' + token} if token else {}
        r = self.client.request(method, '/api/v1' + path, json=body, headers=headers)
        self.assertEqual(r.status_code, code, f'{method} {path}: {r.text[:500]}')
        return r.json()

    def credito_vigente(self, monto='1200.00', plazo=4, metodo='FRANCES'):
        cr = self.call('POST', '/creditos', {'socio_id': self.socio_id, 'monto': monto, 'plazo': plazo,
                                             'destino': 'Capital de trabajo', 'garante': 'Garante ficticio',
                                             'metodo': metodo}, self.tokens['oficial'], 201)
        self.call('PATCH', f'/creditos/{cr["id"]}/decision', {'aprobado': True, 'observacion': 'Cumple requisitos'},
                  self.tokens['directivo'])
        self.call('POST', f'/creditos/{cr["id"]}/entrega', {'respaldo': 'ENT-T'}, self.tokens['cajero'])
        cuotas = self.call('GET', f'/creditos/{cr["id"]}/amortizacion', token=self.tokens['oficial'])
        return cr['id'], cuotas

    def pagar(self, credito, cuota, monto, code=200):
        return self.call('POST', f'/creditos/{credito}/pagos', {'cuota_id': cuota['id'], 'monto': monto,
                                                                'respaldo': 'PAG-T'}, self.tokens['cajero'], code)

    def test_tabla_frances_cuota_constante(self):
        _, cuotas = self.credito_vigente('1200.00', 4, 'FRANCES')
        self.assertEqual(sum(Decimal(q['capital']) for q in cuotas), Decimal('1200.00'))
        self.assertEqual(cuotas[-1]['saldo'], '0.00')
        valores = [Decimal(q['cuota']) for q in cuotas[:-1]]
        self.assertLessEqual(max(valores) - min(valores), Decimal('0.01'))
        # Interés del primer mes: 1200 * 12% / 12 = 12.00
        self.assertEqual(cuotas[0]['interes'], '12.00')

    def test_tabla_aleman_capital_constante(self):
        _, cuotas = self.credito_vigente('1200.00', 4, 'ALEMAN')
        self.assertEqual([q['capital'] for q in cuotas], ['300.00'] * 4)
        self.assertEqual([q['interes'] for q in cuotas], ['12.00', '9.00', '6.00', '3.00'])

    def test_no_permite_pagar_cuota_fuera_de_orden(self):
        credito, cuotas = self.credito_vigente()
        error = self.pagar(credito, cuotas[1], cuotas[1]['cuota'], 409)
        self.assertIn('cuota 1', error['detail'])
        self.pagar(credito, cuotas[0], cuotas[0]['cuota'])
        self.pagar(credito, cuotas[1], cuotas[1]['cuota'])

    def test_pago_parcial_cubre_interes_antes_que_capital(self):
        credito, cuotas = self.credito_vigente()
        parcial = self.pagar(credito, cuotas[0], '5.00')
        self.assertEqual((parcial['interes'], parcial['capital'], parcial['estado']), ('5.00', '0.00', 'VIGENTE'))
        resto = Decimal(cuotas[0]['cuota']) - Decimal('5.00')
        segundo = self.pagar(credito, cuotas[0], str(resto))
        self.assertEqual(segundo['interes'], '7.00')
        self.assertEqual(segundo['capital'], cuotas[0]['capital'])
        # Ya no queda nada pendiente en la primera cuota.
        self.pagar(credito, cuotas[0], '0.01', 400)

    def test_mora_se_cobra_primero_y_bloquea_nuevo_credito(self):
        credito, cuotas = self.credito_vigente()
        vencida = date.fromisoformat(cuotas[0]['fecha']) + timedelta(days=10)
        with patch('app.services.core.today', return_value=vencida), \
             patch('app.services.reports.today', return_value=vencida):
            tabla = self.call('GET', f'/creditos/{credito}/amortizacion', token=self.tokens['oficial'])
            pendiente = Decimal(cuotas[0]['cuota'])
            esperado = (pendiente * Decimal('0.05') * 10 / 100).quantize(Decimal('0.01'))
            self.assertEqual(Decimal(tabla[0]['mora']), esperado)
            cartera = self.call('GET', '/reportes/cartera-creditos', token=self.tokens['directivo'])
            self.assertEqual((cartera[0]['cuotas_vencidas'], cartera[0]['dias_mora']), (1, 10))
            self.call('POST', '/creditos', {'socio_id': self.socio_id, 'monto': '100.00', 'plazo': 2,
                                            'destino': 'Otro destino', 'garante': 'Garante ficticio'},
                      self.tokens['oficial'], 409)
            pago = self.pagar(credito, cuotas[0], str(pendiente + esperado))
            self.assertEqual(Decimal(pago['mora']), esperado)
            self.assertEqual(pago['capital'], cuotas[0]['capital'])

    def test_cuota_que_vence_hoy_no_bloquea_nuevo_credito(self):
        _, cuotas = self.credito_vigente()
        nuevo = {'socio_id': self.socio_id, 'monto': '100.00', 'plazo': 2, 'destino': 'Otro destino',
                 'garante': 'Garante ficticio'}
        vence = date.fromisoformat(cuotas[0]['fecha'])
        with patch('app.services.core.today', return_value=vence):
            self.call('POST', '/creditos', nuevo, self.tokens['oficial'], 201)
        with patch('app.services.core.today', return_value=vence + timedelta(days=1)):
            self.call('POST', '/creditos', nuevo, self.tokens['oficial'], 409)

    def test_credito_se_cancela_al_pagar_todas_las_cuotas(self):
        credito, cuotas = self.credito_vigente('300.00', 3, 'ALEMAN')
        for q in cuotas:
            ultimo = self.pagar(credito, q, q['cuota'])
        self.assertEqual((ultimo['estado'], ultimo['saldo']), ('CANCELADO', '0.00'))
        self.pagar(credito, cuotas[0], '1.00', 409)

    def test_monto_mayor_al_maximo_rechazado(self):
        self.call('POST', '/creditos', {'socio_id': self.socio_id, 'monto': '10000.01', 'plazo': 12,
                                        'destino': 'Vehiculo', 'garante': 'Garante ficticio'}, self.tokens['oficial'], 409)


if __name__ == '__main__':
    unittest.main()
