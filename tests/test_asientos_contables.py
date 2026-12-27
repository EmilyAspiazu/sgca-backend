import unittest
from unittest.mock import Mock, patch
from fastapi import HTTPException
from app.services.core import journal


class PruebasUnitariasContables(unittest.TestCase):

    def setUp(self):
        self.repo = Mock()
        self.usuario = {"id": "usuario-test"}

    def test_asiento_no_balanceado(self):
        entradas = [
            ("1101", 10000, 0),
            ("2101", 0, 9000)
        ]

        with self.assertRaises(HTTPException) as contexto:
            journal(
                self.repo, self.usuario, "DEPOSITO",
                "Prueba", 10000, "TEST", entradas
            )

        self.assertEqual(contexto.exception.status_code, 500)
        self.repo.one.assert_not_called()
        self.repo.insert.assert_not_called()

    def test_asiento_con_caja_cerrada(self):
        self.repo.one.return_value = {"id": "cierre-test"}

        entradas = [
            ("1101", 10000, 0),
            ("2101", 0, 10000)
        ]

        with self.assertRaises(HTTPException) as contexto:
            journal(
                self.repo, self.usuario, "DEPOSITO",
                "Prueba", 10000, "TEST", entradas
            )

        self.assertEqual(contexto.exception.status_code, 409)
        self.repo.one.assert_called_once()
        self.repo.insert.assert_not_called()

    def test_asiento_balanceado(self):
        self.repo.one.side_effect = [
            None,
            {"codigo": "1101"},
            {"codigo": "2101"}
        ]

        entradas = [
            ("1101", 10000, 0),
            ("2101", 0, 10000)
        ]

        with patch("app.services.core.uid",
                   side_effect=["diario-1", "detalle-1", "detalle-2"]):
            with patch("app.services.core.audit") as auditoria:
                resultado = journal(
                    self.repo, self.usuario, "DEPOSITO",
                    "Prueba", 10000, "TEST", entradas
                )

        self.assertEqual(resultado, "diario-1")
        self.assertEqual(self.repo.insert.call_count, 3)

        # Validacion de los datos del asiento principal
        registro = self.repo.insert.call_args_list[0]

        self.assertEqual(registro.args[0], "diario")
        self.assertEqual(registro.kwargs["id"], "diario-1")
        self.assertEqual(registro.kwargs["monto"], 10000)
        self.assertEqual(registro.kwargs["tipo"], "DEPOSITO")
        self.assertEqual(registro.kwargs["usuario_id"], "usuario-test")

        self.repo.insert.assert_any_call(
            "detalles", id="detalle-1", diario_id="diario-1",
            codigo="1101", debe=10000, haber=0
        )

        self.repo.insert.assert_any_call(
            "detalles", id="detalle-2", diario_id="diario-1",
            codigo="2101", debe=0, haber=10000
        )

        auditoria.assert_called_once_with(
            self.repo, self.usuario, "CREAR", "diario", "diario-1"
        )


if __name__ == "__main__":
    unittest.main()