import json
import logging
from contextlib import asynccontextmanager
from pathlib import Path

import mysql.connector
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

from auth import (
    crear_admin_inicial,
    crear_usuario,
    hashear_password,
    iniciar_sesion,
    requiere_admin,
    usuario_actual,
)
from correlacion import calcular_correlacion
from database import abrir_cursor, crear_tablas
from modelos import DatosCorrelacion, LoginEntrada, UsuarioActualizar, UsuarioCrear

logger = logging.getLogger("uvicorn.error")


@asynccontextmanager
async def ciclo_de_vida(app: FastAPI):
    try:
        crear_tablas()
        crear_admin_inicial()
    except mysql.connector.Error as exc:
        logger.error("No se pudo preparar la base de datos: %s", exc)
    yield


app = FastAPI(title="API de correlación (Spearman y Kendall)", lifespan=ciclo_de_vida)


def ok(mensaje, **extra):
    return {"estado": "success", "mensaje": mensaje, **extra}


@app.get("/", include_in_schema=False)
def inicio():
    return FileResponse(Path(__file__).with_name("index.html"))


# =====================================
# MANEJO DE ERRORES (formato uniforme)
# =====================================

def respuesta_error(codigo, mensaje, errores=None):
    return JSONResponse(
        status_code=codigo,
        content={"estado": "error", "mensaje": mensaje, "errores": errores or []},
    )


@app.exception_handler(RequestValidationError)
def error_validacion(request: Request, exc: RequestValidationError):
    errores = [
        {"campo": ".".join(str(p) for p in e["loc"][1:]) or "datos", "detalle": e["msg"]}
        for e in exc.errors()
    ]
    return respuesta_error(422, "Los datos enviados son incorrectos", errores)


@app.exception_handler(StarletteHTTPException)
def error_http(request: Request, exc: StarletteHTTPException):
    respuesta = respuesta_error(exc.status_code, str(exc.detail))
    respuesta.headers.update(exc.headers or {})
    return respuesta


@app.exception_handler(mysql.connector.Error)
def error_base_datos(request: Request, exc: mysql.connector.Error):
    logger.error("Error de base de datos: %s", exc)
    return respuesta_error(503, "Error de conexión o consulta en la base de datos")


@app.exception_handler(Exception)
def error_inesperado(request: Request, exc: Exception):
    logger.exception("Error no controlado")
    return respuesta_error(500, "Error interno del servidor")


# =====================================
# LOGIN Y USUARIOS
# =====================================

@app.post("/login", tags=["Autenticación"])
def login(datos: LoginEntrada):
    return ok("Inicio de sesión exitoso", **iniciar_sesion(datos.username, datos.password))


@app.post("/usuarios", status_code=201, tags=["Usuarios (admin)"])
def crear_usuario_api(datos: UsuarioCrear, admin: dict = Depends(requiere_admin)):
    nuevo_id = crear_usuario(datos.username, datos.password, datos.rol)
    return ok(f"Usuario '{datos.username}' creado", id=nuevo_id)


@app.get("/usuarios", dependencies=[Depends(requiere_admin)], tags=["Usuarios (admin)"])
def listar_usuarios():
    with abrir_cursor() as cursor:
        cursor.execute("SELECT id, username, rol, creado FROM usuarios_api ORDER BY id")
        filas = cursor.fetchall()
    usuarios = [{"id": f[0], "username": f[1], "rol": f[2], "creado": str(f[3])} for f in filas]
    return ok("Consulta realizada correctamente", usuarios=usuarios)


@app.put("/usuarios/{usuario_id}", tags=["Usuarios (admin)"])
def actualizar_usuario(usuario_id: int, datos: UsuarioActualizar, admin: dict = Depends(requiere_admin)):
    if usuario_id == admin["id"] and datos.rol and datos.rol != "administrador":
        raise HTTPException(400, "No puedes quitarte el rol de administrador")
    campos, valores = [], []
    if datos.rol:
        campos.append("rol = %s")
        valores.append(datos.rol)
    if datos.password:
        campos.append("password_hash = %s")
        valores.append(hashear_password(datos.password))
    with abrir_cursor() as cursor:
        cursor.execute("SELECT id FROM usuarios_api WHERE id = %s", (usuario_id,))
        if not cursor.fetchone():
            raise HTTPException(404, "Usuario no encontrado")
        cursor.execute(f"UPDATE usuarios_api SET {', '.join(campos)} WHERE id = %s", (*valores, usuario_id))
    return ok("Usuario actualizado correctamente")


@app.delete("/usuarios/{usuario_id}", tags=["Usuarios (admin)"])
def eliminar_usuario(usuario_id: int, admin: dict = Depends(requiere_admin)):
    if usuario_id == admin["id"]:
        raise HTTPException(400, "No puedes eliminar tu propio usuario")
    with abrir_cursor() as cursor:
        cursor.execute("DELETE FROM usuarios_api WHERE id = %s", (usuario_id,))
        filas = cursor.rowcount
    if filas == 0:
        raise HTTPException(404, "Usuario no encontrado")
    return ok(f"Usuario con id {usuario_id} eliminado correctamente")


# =====================================
# MEDICIONES GUARDADAS
# =====================================

class Dato_entrada(BaseModel):
    variable_x: float = Field(..., allow_inf_nan=False)
    variable_y: float = Field(..., allow_inf_nan=False)


@app.post("/datos", dependencies=[Depends(usuario_actual)], tags=["Mediciones"])
def agregar_datos(dato: Dato_entrada):
    with abrir_cursor() as cursor:
        cursor.execute(
            "INSERT INTO mediciones (variable_x, variable_y) VALUES (%s, %s)",
            (dato.variable_x, dato.variable_y),
        )
        nuevo_id = cursor.lastrowid
    return ok("guardado en mysql", id=nuevo_id, dato=dato)


@app.get("/datos", dependencies=[Depends(usuario_actual)], tags=["Mediciones"])
def obtener_datos():
    with abrir_cursor() as cursor:
        cursor.execute("SELECT id, variable_x, variable_y FROM mediciones ORDER BY id")
        registro = cursor.fetchall()
    return ok("Consulta realizada correctamente", datos=registro)


@app.delete("/datos/{dato_id}", dependencies=[Depends(requiere_admin)], tags=["Mediciones"])
def eliminar_dato(dato_id: int):
    with abrir_cursor() as cursor:
        cursor.execute("DELETE FROM mediciones WHERE id = %s", (dato_id,))
        filas_afectadas = cursor.rowcount
    if filas_afectadas == 0:
        raise HTTPException(status_code=404, detail="Registro no encontrado")
    return ok(f"Registro con id {dato_id} eliminado correctamente")


# =====================================
# ANÁLISIS DE CORRELACIÓN
# =====================================

def ejecutar(datos: DatosCorrelacion, metodo: str, usuario: dict):
    try:
        resultados = calcular_correlacion(datos.variable_x, datos.variable_y, metodo, datos.alfa)
    except Exception:
        logger.exception("Fallo al calcular %s", metodo)
        raise HTTPException(status_code=500, detail="Error durante el procesamiento estadístico")

    with abrir_cursor() as cursor:
        cursor.execute(
            "INSERT INTO analisis_api (usuario_id, metodo, parametros, resultados) VALUES (%s, %s, %s, %s)",
            (usuario["id"], metodo, json.dumps(datos.model_dump()), json.dumps(resultados)),
        )
        nuevo_id = cursor.lastrowid
    return ok("Análisis realizado correctamente", id=nuevo_id, resultados=resultados)


@app.post("/analisis/spearman", tags=["Análisis"])
def analisis_spearman(datos: DatosCorrelacion, usuario: dict = Depends(usuario_actual)):
    return ejecutar(datos, "spearman", usuario)


@app.post("/analisis/kendall", tags=["Análisis"])
def analisis_kendall(datos: DatosCorrelacion, usuario: dict = Depends(usuario_actual)):
    return ejecutar(datos, "kendall", usuario)


@app.post("/prueba-validacion", dependencies=[Depends(usuario_actual)], tags=["Análisis"])
def prueba(datos: DatosCorrelacion):
    return ok("Datos válidos", n=len(datos.variable_x))


SELECT_ANALISIS = (
    "SELECT a.id, a.usuario_id, u.username, a.metodo, a.fecha, a.parametros, a.resultados "
    "FROM analisis_api a JOIN usuarios_api u ON u.id = a.usuario_id"
)


def fila_analisis(f):
    return {
        "id": f[0],
        "usuario": f[2],
        "metodo": f[3],
        "fecha": str(f[4]),
        "parametros": json.loads(f[5]),
        "resultados": json.loads(f[6]),
    }


@app.get("/analisis", tags=["Análisis"])
def listar_analisis(usuario: dict = Depends(usuario_actual)):
    sql, params = SELECT_ANALISIS, ()
    if usuario["rol"] != "administrador":  # el usuario solo ve sus propios resultados
        sql, params = sql + " WHERE a.usuario_id = %s", (usuario["id"],)
    with abrir_cursor() as cursor:
        cursor.execute(sql + " ORDER BY a.id DESC", params)
        filas = cursor.fetchall()
    return ok("Consulta realizada correctamente", analisis=[fila_analisis(f) for f in filas])


@app.get("/analisis/{analisis_id}", tags=["Análisis"])
def ver_analisis(analisis_id: int, usuario: dict = Depends(usuario_actual)):
    with abrir_cursor() as cursor:
        cursor.execute(SELECT_ANALISIS + " WHERE a.id = %s", (analisis_id,))
        f = cursor.fetchone()
    if not f:
        raise HTTPException(404, "Análisis no encontrado")
    if usuario["rol"] != "administrador" and f[1] != usuario["id"]:
        raise HTTPException(403, "No tienes permiso para ver este análisis")
    return ok("Consulta realizada correctamente", analisis=fila_analisis(f))


@app.delete("/analisis/{analisis_id}", tags=["Análisis"])
def eliminar_analisis(analisis_id: int, admin: dict = Depends(requiere_admin)):
    with abrir_cursor() as cursor:
        cursor.execute("DELETE FROM analisis_api WHERE id = %s", (analisis_id,))
        filas = cursor.rowcount
    if filas == 0:
        raise HTTPException(404, "Análisis no encontrado")
    return ok(f"Análisis con id {analisis_id} eliminado correctamente")
