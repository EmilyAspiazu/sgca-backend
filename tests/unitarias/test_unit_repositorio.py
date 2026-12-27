"""Pruebas unitarias del repositorio: SQL generado, bloqueo y manejo de transacciones."""
from unittest.mock import MagicMock, patch

import pytest

from app.repositories import db


def test_execute_adapta_los_parametros_a_postgresql():
    for pg, esperado in [(True, 'SELECT * FROM t WHERE a=%s AND b=%s'), (False, 'SELECT * FROM t WHERE a=? AND b=?')]:
        conexion = MagicMock()
        db.Repo(conexion, pg).execute('SELECT * FROM t WHERE a=? AND b=?', [1, 2])
        conexion.execute.assert_called_once_with(esperado, (1, 2))


def test_insert_y_update_generan_sql_parametrizado():
    conexion = MagicMock()
    r = db.Repo(conexion, False)
    r.insert('cuentas', id='c1', saldo=0)
    conexion.execute.assert_called_with('INSERT INTO cuentas (id,saldo) VALUES (?,?)', ('c1', 0))
    r.update('cuentas', 'c1', saldo=5, tipo='AHORROS')
    conexion.execute.assert_called_with('UPDATE cuentas SET saldo=?,tipo=? WHERE id=?', (5, 'AHORROS', 'c1'))


@pytest.mark.parametrize('pg, final', [(True, ' FOR UPDATE'), (False, 'id=?')])
def test_locked_bloquea_la_fila_solo_en_postgresql(pg, final):
    conexion = MagicMock()
    db.Repo(conexion, pg).locked('cuentas', 'c1')
    assert conexion.execute.call_args.args[0].endswith(final)


def test_locked_rechaza_tablas_no_permitidas():
    with pytest.raises(AssertionError):
        db.Repo(MagicMock(), False).locked('usuarios; DROP TABLE socios', 'x')


@pytest.fixture
def sqlite(monkeypatch):
    monkeypatch.setenv('DATABASE_URL', '')
    with patch.object(db.sqlite3, 'connect') as conectar:
        yield conectar.return_value


def test_transaction_confirma_y_cierra(sqlite):
    with db.transaction():
        sqlite.commit.assert_not_called()
    sqlite.commit.assert_called_once()
    sqlite.rollback.assert_not_called()
    sqlite.close.assert_called_once()
    sqlite.execute.assert_any_call('BEGIN IMMEDIATE')


def test_transaction_revierte_si_hay_error_y_lo_propaga(sqlite):
    with pytest.raises(ValueError):
        with db.transaction():
            raise ValueError('falla')
    sqlite.commit.assert_not_called()
    sqlite.rollback.assert_called_once()
    sqlite.close.assert_called_once()


def test_transaction_usa_postgresql_segun_la_url(monkeypatch):
    monkeypatch.setenv('DATABASE_URL', 'postgresql://demo')
    with patch('psycopg.connect') as conectar, db.transaction() as r:
        assert r.pg is True
    assert conectar.call_args.args == ('postgresql://demo',)
    conectar.return_value.commit.assert_called_once()


def test_init_db_crea_las_16_tablas(monkeypatch, tmp_path):
    monkeypatch.setenv('DATABASE_URL', '')
    monkeypatch.setenv('SQLITE_PATH', str(tmp_path / 'esquema.db'))
    db.init_db()
    db.init_db()      # repetirlo no debe fallar
    with db.transaction(False) as r:
        assert len(r.all("SELECT name FROM sqlite_master WHERE type='table'")) == 16
