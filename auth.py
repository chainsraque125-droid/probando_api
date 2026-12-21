import hashlib
import hmac
import logging
import os
import secrets
from datetime import datetime, timedelta, timezone

import jwt
import mysql.connector
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from database import abrir_cursor  # carga también el archivo .env

logger = logging.getLogger("uvicorn.error")

ALGORITMO = "HS256"
ITERACIONES = 200_000
HORAS_TOKEN = int(os.getenv("TOKEN_HORAS", "2"))

# auto_error=False para responder con nuestro propio formato de error (401).
esquema = HTTPBearer(auto_error=False)


def _clave():
    clave = os.getenv("CLAVE_SECRETA")
    if not clave:
        raise HTTPException(status_code=500, detail="El servidor no tiene configurada CLAVE_SECRETA")
    return clave


def _no_autenticado(detalle):
    return HTTPException(401, detalle, headers={"WWW-Authenticate": "Bearer"})


# =====================================
# CONTRASEÑAS (PBKDF2-SHA256 con sal)
# =====================================

def hashear_password(password):
    sal = secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(sal), ITERACIONES)
    return f"pbkdf2_sha256${ITERACIONES}${sal}${h.hex()}"


def verificar_password(password, almacenado):
    try:
        _, iteraciones, sal, esperado = almacenado.split("$")
        h = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(sal), int(iteraciones))
    except ValueError:
        return False
    return hmac.compare_digest(h.hex(), esperado)


HASH_FALSO = hashear_password(secrets.token_hex(8))  # para no revelar si el usuario existe


# =====================================
# USUARIOS Y LOGIN
# =====================================

def crear_usuario(username, password, rol):
    try:
        with abrir_cursor() as cursor:
            cursor.execute(
                "INSERT INTO usuarios_api (username, password_hash, rol) VALUES (%s, %s, %s)",
                (username, hashear_password(password), rol),
            )
            return cursor.lastrowid
    except mysql.connector.IntegrityError:
        raise HTTPException(status_code=409, detail="Ese nombre de usuario ya existe")


def crear_admin_inicial():
    """Si no hay usuarios, crea el administrador inicial (ADMIN_USER / ADMIN_PASSWORD)."""
    with abrir_cursor() as cursor:
        cursor.execute("SELECT COUNT(*) FROM usuarios_api")
        (total,) = cursor.fetchone()
    if total:
        return
    usuario = os.getenv("ADMIN_USER", "admin")
    password = os.getenv("ADMIN_PASSWORD")
    if not password:
        password = "admin123"
        logger.warning("ADMIN_PASSWORD no definida: se usa 'admin123'. Defínela y cámbiala.")
    crear_usuario(usuario, password, "administrador")
    logger.info("Administrador inicial '%s' creado", usuario)


def iniciar_sesion(username, password):
    with abrir_cursor() as cursor:
        cursor.execute(
            "SELECT password_hash, rol FROM usuarios_api WHERE username = %s", (username,)
        )
        fila = cursor.fetchone()

    correcto = verificar_password(password, fila[0] if fila else HASH_FALSO)
    if not fila or not correcto:
        raise _no_autenticado("Usuario o contraseña incorrectos")

    token = jwt.encode(
        {
            "sub": username,
            "rol": fila[1],
            "exp": datetime.now(timezone.utc) + timedelta(hours=HORAS_TOKEN),
        },
        _clave(),
        algorithm=ALGORITMO,
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "username": username,
        "rol": fila[1],
        "expira_en_horas": HORAS_TOKEN,
    }


# =====================================
# DEPENDENCIAS: TOKEN Y ROLES
# =====================================

def usuario_actual(credenciales: HTTPAuthorizationCredentials | None = Depends(esquema)):
    if credenciales is None:
        raise _no_autenticado("Token ausente: inicia sesión")
    try:
        datos = jwt.decode(credenciales.credentials, _clave(), algorithms=[ALGORITMO])
    except jwt.InvalidTokenError:
        raise _no_autenticado("Token inválido o vencido")

    # Se lee el rol vigente en la base: si borran al usuario o le cambian el rol, se nota al instante.
    with abrir_cursor() as cursor:
        cursor.execute("SELECT id, username, rol FROM usuarios_api WHERE username = %s", (datos["sub"],))
        fila = cursor.fetchone()
    if not fila:
        raise _no_autenticado("El usuario del token ya no existe")
    return {"id": fila[0], "username": fila[1], "rol": fila[2]}


def requiere_admin(usuario: dict = Depends(usuario_actual)):
    if usuario["rol"] != "administrador":
        raise HTTPException(status_code=403, detail="Se requiere rol de administrador")
    return usuario
