import unittest
from datetime import date
from decimal import Decimal
from app.services.core import amortizacion,cents,validate_cedula
from fastapi import HTTPException
class Rules(unittest.TestCase):
    def test_redondeo(self): self.assertEqual(cents(Decimal('1.005')),101)
    def test_amortizacion_frances(self):
        qs=amortizacion(12345,7,'12','FRANCES',date(2026,1,31)); self.assertEqual(sum(q[2] for q in qs),12345); self.assertEqual(qs[-1][-1],0); self.assertEqual(qs[0][1],'2026-02-28')
    def test_amortizacion_aleman(self):
        qs=amortizacion(12000,3,'12','ALEMAN',date(2026,1,1)); self.assertEqual([q[2] for q in qs],[4000]*3); self.assertEqual([q[3] for q in qs],[120,80,40]); self.assertEqual(qs[-1][-1],0)
    def test_cedula_invalida(self):
        with self.assertRaises(HTTPException):validate_cedula('0900000000')
