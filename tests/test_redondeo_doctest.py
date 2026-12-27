"""
Pruebas de redondeo de valores monetarios.

>>> from decimal import Decimal
>>> from app.services.core import cents

>>> cents(Decimal("2.345"))
235

>>> cents(Decimal("12.349"))
1235

>>> cents(Decimal("0.00"))
0
"""

import doctest

if __name__ == "__main__":
    doctest.testmod(verbose=True)