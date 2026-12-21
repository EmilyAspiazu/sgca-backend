import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from app.main import app
from tests.test_api import cedula

class ValidacionEmily(unittest.TestCase):
    def test_socios_y_saldo(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {
            "DATABASE_URL": "",
            "SQLITE_PATH": str(Path(tmp) / "prueba_emily.db"),
            "ADMIN_PASSWORD": "AdminTest123",
            "CONSULTA_API_KEY": "ConsultaTest123"
        }):
            with TestClient(app) as cliente:
                def peticion(metodo, ruta, datos=None, token=None, estado=200):
                    headers = {"Authorization": f"Bearer {token}"} if token else {}
                    r = cliente.request(metodo, "/api/v1" + ruta,
                                        json=datos, headers=headers)
                    self.assertEqual(r.status_code, estado, r.text)
                    return r.json()

                peticion("GET", "/auth/me", estado=401)

                admin = peticion("POST", "/auth/login", {
                    "username": "admin", "password": "AdminTest123"
                })["access_token"]

                peticion("POST", "/usuarios", {
                    "cedula": cedula(10),
                    "nombre": "Cajero Prueba",
                    "correo": "cajero@ejemplo.test",
                    "username": "cajero",
                    "password": "ClaveDemo123",
                    "rol": "Cajero"
                }, admin, 201)

                cajero = peticion("POST", "/auth/login", {
                    "username": "cajero",
                    "password": "ClaveDemo123"
                })["access_token"]

                usuario = peticion("GET", "/auth/me", token=cajero)
                self.assertEqual(usuario["rol"], "Cajero")
                self.assertNotIn("password", usuario)

                datos = {
                    "cedula": cedula(101),
                    "nombres": "Socio",
                    "apellidos": "Prueba",
                    "nacimiento": "1995-01-01",
                    "direccion": "Guayaquil",
                    "telefono": "0990000000",
                    "correo": "socio@ejemplo.test"
                }

                peticion("POST", "/socios", datos, admin, 403)
                socio = peticion("POST", "/socios", datos, cajero, 201)
                peticion("POST", "/socios", datos, cajero, 409)

                cuentas = {c["tipo"]: c for c in socio["cuentas"]}
                self.assertEqual(set(cuentas), {"AHORROS", "APORTACIONES"})
                self.assertTrue(all(c["saldo"] == "0.00" for c in cuentas.values()))

                ahorro = cuentas["AHORROS"]["numero"]
                deposito = {
                    "numero_cuenta": ahorro,
                    "tipo": "DEPOSITO",
                    "monto": "100.00",
                    "respaldo": "PRUEBA-EMILY"
                }

                peticion("POST", "/movimientos", deposito, cajero, 201)

                peticion("POST", "/movimientos", {
                    **deposito,
                    "tipo": "RETIRO",
                    "monto": "150.00"
                }, cajero, 409)

                actual = peticion("GET", f"/socios/{socio['id']}/cuentas",
                                  token=cajero)

                saldos = {c["tipo"]: c["saldo"] for c in actual}
                self.assertEqual(saldos, {
                    "AHORROS": "100.00",
                    "APORTACIONES": "0.00"
                })

                print("PASS: el retiro rechazado no modificó los saldos")

if __name__ == "__main__":
    unittest.main()
