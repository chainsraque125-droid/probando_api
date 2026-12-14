import hashlib
import hmac
import os
import secrets
import sqlite3

DB_PATH = os.getenv("DB_PATH", "usuarios.db")
ITERACIONES = 200_000


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS usuarios (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                usuario TEXT NOT NULL UNIQUE,
                psw_hash TEXT NOT NULL
            )
            """
        )


def hashear_password(password: str) -> str:
    sal = secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(sal), ITERACIONES)
    return f"{sal}${h.hex()}"


def password_correcta(password: str, guardado: str) -> bool:
    sal, h_guardado = guardado.split("$")
    h = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(sal), ITERACIONES)
    return hmac.compare_digest(h.hex(), h_guardado)


def crear_usuario(usuario: str, password: str):
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO usuarios (usuario, psw_hash) VALUES (?, ?)",
            (usuario, hashear_password(password)),
        )


def validar_usuario(usuario: str, password: str) -> bool:
    with get_conn() as conn:
        fila = conn.execute(
            "SELECT psw_hash FROM usuarios WHERE usuario = ?", (usuario,)
        ).fetchone()
    if fila is None:
        # Hash de relleno para que el tiempo de respuesta no delate si el usuario existe
        password_correcta(password, hashear_password("relleno"))
        return False
    return password_correcta(password, fila["psw_hash"])
