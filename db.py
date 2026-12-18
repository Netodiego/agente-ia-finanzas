"""
Persistencia en SQLite: los datos sobreviven al cierre de la aplicación.
Tablas: movimientos (ingresos y gastos) y presupuestos (por categoría y mes).
"""
import sqlite3
from contextlib import contextmanager

import config

_db_path = config.DB_PATH

ESQUEMA = """
CREATE TABLE IF NOT EXISTS movimientos (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    fecha       TEXT    NOT NULL,              -- YYYY-MM-DD
    tipo        TEXT    NOT NULL CHECK (tipo IN ('ingreso', 'gasto')),
    monto       REAL    NOT NULL CHECK (monto > 0),
    categoria   TEXT    NOT NULL,
    descripcion TEXT    DEFAULT '',
    origen      TEXT    DEFAULT 'chat',        -- chat | csv
    creado_en   TEXT    DEFAULT (datetime('now', 'localtime'))
);
CREATE TABLE IF NOT EXISTS presupuestos (
    categoria TEXT NOT NULL,
    mes       TEXT NOT NULL,                   -- YYYY-MM
    monto     REAL NOT NULL CHECK (monto > 0),
    PRIMARY KEY (categoria, mes)
);
"""


def usar_db(ruta: str):
    """Cambia la base de datos activa (el evaluador usa una BD temporal por caso)."""
    global _db_path
    _db_path = ruta
    inicializar()


def ruta_actual() -> str:
    return _db_path


@contextmanager
def conexion():
    con = sqlite3.connect(_db_path)
    con.row_factory = sqlite3.Row
    try:
        yield con
        con.commit()
    finally:
        con.close()


def inicializar():
    with conexion() as con:
        con.executescript(ESQUEMA)


def consultar(sql: str, params: tuple = ()) -> list[dict]:
    with conexion() as con:
        return [dict(fila) for fila in con.execute(sql, params).fetchall()]


def ejecutar(sql: str, params: tuple = ()) -> int:
    """Ejecuta INSERT/UPDATE/DELETE y devuelve el id insertado o filas afectadas."""
    with conexion() as con:
        cur = con.execute(sql, params)
        return cur.lastrowid if sql.strip().upper().startswith("INSERT") else cur.rowcount


def huella() -> dict:
    """Resumen del estado de la BD (lo usa el evaluador para saber si algo cambió)."""
    mov = consultar("SELECT COUNT(*) n, COALESCE(SUM(monto),0) s FROM movimientos")[0]
    pre = consultar("SELECT COUNT(*) n, COALESCE(SUM(monto),0) s FROM presupuestos")[0]
    return {"movimientos": mov["n"], "suma_mov": round(mov["s"], 2),
            "presupuestos": pre["n"], "suma_pre": round(pre["s"], 2)}


inicializar()
