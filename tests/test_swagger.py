"""Verifica que todas las operaciones publicadas en Swagger estén documentadas (issue #5)."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app


class Swagger(unittest.TestCase):
    def test_operaciones_documentadas(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {
                'DATABASE_URL': '', 'SQLITE_PATH': str(Path(tmp) / 'swagger.db'),
                'ADMIN_PASSWORD': 'AdminTest123', 'CONSULTA_API_KEY': 'ConsultaTest123'}):
            with TestClient(app) as c:
                self.assertEqual(c.get('/docs').status_code, 200)
                spec = c.get('/openapi.json').json()
        sin_doc = []
        for ruta, metodos in spec['paths'].items():
            for metodo, op in metodos.items():
                if not op.get('summary') or not op.get('description'):
                    sin_doc.append(f'{metodo.upper()} {ruta}')
                if ruta.startswith('/api/v1/') and ruta != '/api/v1/auth/login':
                    self.assertIn('401', op['responses'], f'{metodo.upper()} {ruta} no documenta 401')
        self.assertEqual(sin_doc, [], 'Operaciones sin resumen o descripción')


if __name__ == '__main__':
    unittest.main()
