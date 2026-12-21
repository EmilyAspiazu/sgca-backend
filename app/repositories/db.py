"""Persistencia SQL portátil. SQLite para pruebas; PostgreSQL para Docker."""
import os, sqlite3
from contextlib import contextmanager
from pathlib import Path

SCHEMA = '''
CREATE TABLE IF NOT EXISTS secuencias (nombre TEXT PRIMARY KEY, valor BIGINT NOT NULL);
CREATE TABLE IF NOT EXISTS usuarios (id TEXT PRIMARY KEY, cedula TEXT UNIQUE NOT NULL, nombre TEXT NOT NULL, correo TEXT NOT NULL UNIQUE, username TEXT UNIQUE NOT NULL, password TEXT NOT NULL, rol TEXT NOT NULL, activo INTEGER NOT NULL DEFAULT 1, fallos INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS sesiones (token TEXT PRIMARY KEY, usuario_id TEXT NOT NULL REFERENCES usuarios(id), ultima TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS parametros (clave TEXT PRIMARY KEY, valor TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS socios (id TEXT PRIMARY KEY, cedula TEXT UNIQUE NOT NULL, nombres TEXT NOT NULL, apellidos TEXT NOT NULL, nacimiento TEXT NOT NULL, direccion TEXT NOT NULL, telefono TEXT NOT NULL, correo TEXT NOT NULL, ingreso TEXT NOT NULL, estado TEXT NOT NULL, motivo TEXT, cambio TEXT);
CREATE TABLE IF NOT EXISTS cuentas (id TEXT PRIMARY KEY, socio_id TEXT NOT NULL REFERENCES socios(id), numero TEXT UNIQUE NOT NULL, tipo TEXT NOT NULL, saldo BIGINT NOT NULL DEFAULT 0 CHECK(saldo >= 0), UNIQUE(socio_id,tipo));
CREATE TABLE IF NOT EXISTS tipos_aporte (id TEXT PRIMARY KEY, nombre TEXT UNIQUE NOT NULL, monto BIGINT NOT NULL, periodicidad TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS plan (codigo TEXT PRIMARY KEY, nombre TEXT NOT NULL, tipo TEXT NOT NULL, nivel INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS creditos (id TEXT PRIMARY KEY, socio_id TEXT NOT NULL REFERENCES socios(id), monto BIGINT NOT NULL, saldo BIGINT NOT NULL, plazo INTEGER NOT NULL, destino TEXT NOT NULL, garante TEXT NOT NULL, metodo TEXT NOT NULL, tasa TEXT NOT NULL, estado TEXT NOT NULL, fecha TEXT NOT NULL, decision_usuario TEXT, decision_fecha TEXT, observacion TEXT);
CREATE TABLE IF NOT EXISTS cuotas (id TEXT PRIMARY KEY, credito_id TEXT NOT NULL REFERENCES creditos(id), numero INTEGER NOT NULL, fecha TEXT NOT NULL, capital BIGINT NOT NULL, interes BIGINT NOT NULL, saldo BIGINT NOT NULL, pagado_capital BIGINT NOT NULL DEFAULT 0, pagado_interes BIGINT NOT NULL DEFAULT 0, pagado_mora BIGINT NOT NULL DEFAULT 0, UNIQUE(credito_id,numero));
CREATE TABLE IF NOT EXISTS movimientos (id TEXT PRIMARY KEY, numero_comprobante BIGINT UNIQUE NOT NULL, cuenta_id TEXT NOT NULL REFERENCES cuentas(id), tipo TEXT NOT NULL, monto BIGINT NOT NULL, saldo BIGINT NOT NULL, fecha TEXT NOT NULL, usuario_id TEXT NOT NULL REFERENCES usuarios(id), tipo_aporte_id TEXT REFERENCES tipos_aporte(id), diario_id TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS diario (id TEXT PRIMARY KEY, fecha TEXT NOT NULL, tipo TEXT NOT NULL, concepto TEXT NOT NULL, monto BIGINT NOT NULL, usuario_id TEXT NOT NULL REFERENCES usuarios(id), respaldo TEXT NOT NULL, reverso_de TEXT UNIQUE REFERENCES diario(id), cuenta_id TEXT REFERENCES cuentas(id), credito_id TEXT REFERENCES creditos(id));
CREATE TABLE IF NOT EXISTS detalles (id TEXT PRIMARY KEY, diario_id TEXT NOT NULL REFERENCES diario(id), codigo TEXT NOT NULL REFERENCES plan(codigo), debe BIGINT NOT NULL, haber BIGINT NOT NULL);
CREATE TABLE IF NOT EXISTS pagos (diario_id TEXT PRIMARY KEY REFERENCES diario(id), cuota_id TEXT NOT NULL REFERENCES cuotas(id), capital BIGINT NOT NULL, interes BIGINT NOT NULL, mora BIGINT NOT NULL);
CREATE TABLE IF NOT EXISTS cierres (id TEXT PRIMARY KEY, fecha TEXT UNIQUE NOT NULL, contado BIGINT NOT NULL, calculado BIGINT NOT NULL, diferencia BIGINT NOT NULL, usuario_id TEXT NOT NULL REFERENCES usuarios(id));
CREATE TABLE IF NOT EXISTS bitacora (id TEXT PRIMARY KEY, usuario_id TEXT, accion TEXT NOT NULL, entidad TEXT NOT NULL, registro_id TEXT NOT NULL, anterior TEXT, fecha TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_mov_cuenta ON movimientos(cuenta_id, fecha);
CREATE INDEX IF NOT EXISTS idx_cuota_credito ON cuotas(credito_id, fecha);
'''

class Repo:
    def __init__(self, conn, pg): self.conn, self.pg = conn, pg
    def execute(self, sql, params=()):
        return self.conn.execute(sql.replace('?', '%s') if self.pg else sql, tuple(params))
    def one(self, sql, params=()):
        row = self.execute(sql, params).fetchone()
        return dict(row) if row is not None else None
    def all(self, sql, params=()): return [dict(r) for r in self.execute(sql, params).fetchall()]
    def locked(self, table, id):
        assert table in ('cuentas','creditos','cuotas','socios','usuarios','diario')
        return self.one(f'SELECT * FROM {table} WHERE id=?' + (' FOR UPDATE' if self.pg else ''), (id,))
    def insert(self, table, **data):
        self.execute(f"INSERT INTO {table} ({','.join(data)}) VALUES ({','.join('?' for _ in data)})", data.values())
    def update(self, table, id, **data):
        self.execute(f"UPDATE {table} SET {','.join(k+'=?' for k in data)} WHERE id=?", (*data.values(),id))

@contextmanager
def transaction(write=True):
    url=os.getenv('DATABASE_URL','')
    pg=url.startswith(('postgresql://','postgres://'))
    if pg:
        import psycopg
        from psycopg.rows import dict_row
        conn=psycopg.connect(url,row_factory=dict_row)
    else:
        path=os.getenv('SQLITE_PATH','sgca.db')
        conn=sqlite3.connect(path, timeout=15)
        conn.row_factory=sqlite3.Row
        conn.execute('PRAGMA foreign_keys=ON')
        conn.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
    try:
        yield Repo(conn,pg)
        conn.commit()
    except Exception:
        conn.rollback(); raise
    finally: conn.close()

def init_db():
    with transaction() as r:
        for stmt in SCHEMA.split(';'):
            if stmt.strip(): r.execute(stmt)
