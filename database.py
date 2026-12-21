import os
from contextlib import contextmanager
from pathlib import Path

import mysql.connector
from dotenv import load_dotenv

load_dotenv(Path(__file__).with_name(".env"))

DB_CONFIG = {
    "host": os.getenv("DB_HOST", "cedar.cloud.layerbase.dev"),
    "port": int(os.getenv("DB_PORT", "31402")),
    "user": os.getenv("DB_USER", "root"),
    "password": os.getenv("DB_PASSWORD", "sw8f63HVBPVKYOqzEuqLfFAg"),
    "database": os.getenv("DB_NAME", "correlacion"),
    "connection_timeout": 10,
}

# SSL opcional (Aiven, TiDB Cloud, etc.).
# DB_SSL_CA = ruta a un archivo .pem con el certificado de la CA del proveedor.
# DB_SSL_DISABLED = true para desactivar SSL (solo si tu proveedor lo permite).
if os.getenv("DB_SSL_CA"):
    DB_CONFIG["ssl_ca"] = os.getenv("DB_SSL_CA")
    DB_CONFIG["ssl_verify_cert"] = True
if os.getenv("DB_SSL_DISABLED", "").lower() in ("1", "true", "yes"):
    DB_CONFIG["ssl_disabled"] = True


def obtener_conexion():
    return mysql.connector.connect(**DB_CONFIG)


@contextmanager
def abrir_cursor():
    """Entrega un cursor; confirma si todo sale bien y siempre cierra la conexión."""
    conn = obtener_conexion()
    try:
        cursor = conn.cursor()
        try:
            yield cursor
            conn.commit()
        finally:
            cursor.close()
    finally:
        conn.close()


def crear_tablas():
    with abrir_cursor() as cursor:
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS mediciones (
                id INT AUTO_INCREMENT PRIMARY KEY,
                variable_x DOUBLE NOT NULL,
                variable_y DOUBLE NOT NULL
            )
            """
        )

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS usuarios_api (
                id INT AUTO_INCREMENT PRIMARY KEY,
                username VARCHAR(50) NOT NULL UNIQUE,
                password_hash VARCHAR(255) NOT NULL,
                rol VARCHAR(20) NOT NULL DEFAULT 'usuario',
                creado DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS analisis_api (
                id INT AUTO_INCREMENT PRIMARY KEY,
                usuario_id INT NOT NULL,
                metodo VARCHAR(20) NOT NULL,
                fecha DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                parametros LONGTEXT NOT NULL,
                resultados LONGTEXT NOT NULL,
                FOREIGN KEY (usuario_id) REFERENCES usuarios_api(id) ON DELETE CASCADE
            )
            """
        )
