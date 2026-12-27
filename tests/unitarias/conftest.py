"""Piezas comunes de las pruebas unitarias.

El servicio se prueba aislado: `transaction` se reemplaza por un repositorio simulado
(unittest.mock), así que no hay base de datos ni HTTP. La fecha también es fija.
"""
from contextlib import contextmanager
from datetime import date
from unittest.mock import MagicMock

import pytest

from app.repositories.db import Repo
from app.services import core, reports

HOY = date(2026, 6, 15)
AHORA = '2026-06-15T10:00:00-05:00'
PARAMETROS = {'tasa_credito': '12', 'tasa_mora': '0.05', 'credito_maximo': '10000'}


class RepoSimulado:
    """Envuelve un MagicMock de Repo y permite programar respuestas por fragmento de SQL."""

    def __init__(self):
        self.mock = MagicMock(spec=Repo)
        self._one, self._all, self._filas = [], [], {}
        self.mock.one.side_effect = lambda sql, p=(): self._buscar(self._one, sql, None)
        self.mock.all.side_effect = lambda sql, p=(): self._buscar(self._all, sql, [])
        self.mock.locked.side_effect = lambda tabla, id: self._filas.get((tabla, id))
        # Valores por defecto: toda cuenta contable existe y hay parámetros vigentes.
        self.one('FROM plan', {'codigo': 'x'})
        self.one('FROM secuencias', {'valor': 7})
        self.all('FROM parametros', [{'clave': k, 'valor': v} for k, v in PARAMETROS.items()])

    @staticmethod
    def _buscar(reglas, sql, defecto):
        return next((valor for texto, valor in reversed(reglas) if texto in sql), defecto)

    def one(self, fragmento, fila): self._one.append((fragmento, fila))
    def all(self, fragmento, filas): self._all.append((fragmento, filas))
    def fila(self, tabla, **datos): self._filas[(tabla, datos['id'])] = datos; return datos

    def insertados(self, tabla):
        return [c.kwargs for c in self.mock.insert.call_args_list if c.args[0] == tabla]

    def actualizados(self, tabla):
        return [c.kwargs for c in self.mock.update.call_args_list if c.args[0] == tabla]

    def asiento(self):
        """Detalles contables registrados como {(código, debe, haber)}."""
        return {(d['codigo'], d['debe'], d['haber']) for d in self.insertados('detalles')}


@pytest.fixture
def repo(monkeypatch):
    simulado = RepoSimulado()

    @contextmanager
    def transaccion(write=True):
        yield simulado.mock

    for modulo in (core, reports):
        monkeypatch.setattr(modulo, 'transaction', transaccion)
        monkeypatch.setattr(modulo, 'today', lambda: HOY)
    monkeypatch.setattr(core, 'now', lambda: AHORA)
    return simulado


@pytest.fixture
def usuario():
    return {'id': 'u1', 'rol': 'Cajero'}


@pytest.fixture
def rechaza():
    """Verifica que se lance HTTPException con el código y el texto esperados."""
    from contextlib import contextmanager as cm
    from fastapi import HTTPException

    @cm
    def _rechaza(codigo, texto=''):
        with pytest.raises(HTTPException) as e:
            yield
        assert e.value.status_code == codigo
        assert texto in e.value.detail
    return _rechaza
