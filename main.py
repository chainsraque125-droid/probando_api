import logging
import re
from html import escape
from urllib.parse import parse_qs
from contextlib import asynccontextmanager
from pathlib import Path
 
import mysql.connector
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException
 
from correlacion import calcular_correlacion
from database import abrir_cursor, crear_tablas
from modelos import DatosCorrelacion
 
logger = logging.getLogger("uvicorn.error")
 
 
@asynccontextmanager
async def ciclo_de_vida(app: FastAPI):
    try:
        crear_tablas()
    except mysql.connector.Error as exc:
        logger.error("No se pudo preparar la base de datos: %s", exc)
    yield
 
 
app = FastAPI(title="API de correlacion con MYSQL", lifespan=ciclo_de_vida)
 
 
@app.get("/", include_in_schema=False)
def inicio():
    return FileResponse(Path(__file__).with_name("index.html"))
 
 
class Dato_entrada(BaseModel):
    variable_x: float = Field(..., allow_inf_nan=False)
    variable_y: float = Field(..., allow_inf_nan=False)
 
 
@app.post("/datos")
def agregar_datos(dato: Dato_entrada):
    with abrir_cursor() as cursor:
        cursor.execute(
            "INSERT INTO mediciones (variable_x, variable_y) VALUES (%s, %s)",
            (dato.variable_x, dato.variable_y),
        )
        nuevo_id = cursor.lastrowid
    return {"mensaje": "guardado en mysql", "id": nuevo_id, "dato": dato}
 
 
@app.get("/datos")
def obtener_datos():
    with abrir_cursor() as cursor:
        cursor.execute("SELECT id, variable_x, variable_y FROM mediciones ORDER BY id")
        registro = cursor.fetchall()
    return {"datos": registro}
 
 
@app.post("/prueba-validacion")
def prueba(datos: DatosCorrelacion):
    return {"mensaje": "Datos válidos", "n": len(datos.variable_x)}
 
 
@app.delete("/datos/{dato_id}")
def eliminar_dato(dato_id: int):
    with abrir_cursor() as cursor:
        cursor.execute("DELETE FROM mediciones WHERE id = %s", (dato_id,))
        filas_afectadas = cursor.rowcount
 
    if filas_afectadas == 0:
        raise HTTPException(status_code=404, detail="Registro no encontrado")
 
    return {"mensaje": f"Registro con id {dato_id} eliminado correctamente"}
 
 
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
 
 
def ejecutar(datos: DatosCorrelacion, metodo: str):
    try:
        resultados = calcular_correlacion(
            datos.variable_x, datos.variable_y, metodo, datos.alfa
        )
    except Exception:
        logger.exception("Fallo al calcular %s", metodo)
        raise HTTPException(status_code=500, detail="Error durante el procesamiento estadístico")
    return {
        "estado": "success",
        "mensaje": "Análisis realizado correctamente",
        "resultados": resultados,
    }
 
 
@app.post("/analisis/spearman")
def analisis_spearman(datos: DatosCorrelacion):
    return ejecutar(datos, "spearman")
 
 
@app.post("/analisis/kendall")
def analisis_kendall(datos: DatosCorrelacion):
    return ejecutar(datos, "kendall")


# =====================================
# FORMULARIO HTML (index.html, sin JavaScript)
# =====================================

def pagina(contenido):
    return HTMLResponse(
        "<!DOCTYPE html><html lang='es'><head><meta charset='UTF-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        "<title>Resultado</title></head><body>"
        f"{contenido}<p><a href='/'>Volver</a></p></body></html>"
    )


@app.post("/calcular", response_class=HTMLResponse, include_in_schema=False)
async def calcular_formulario(request: Request):
    campos = parse_qs((await request.body()).decode("utf-8"))

    def valor(nombre, defecto=""):
        return campos.get(nombre, [defecto])[0].strip()

    def lista(texto):
        return [float(p) for p in re.split(r"[,\s;]+", texto) if p]

    metodo = valor("metodo", "spearman")
    if metodo not in ("spearman", "kendall"):
        metodo = "spearman"

    try:
        datos = DatosCorrelacion(
            variable_x=lista(valor("variable_x")),
            variable_y=lista(valor("variable_y")),
            alfa=float(valor("alfa", "0.05") or 0.05),
        )
    except ValueError as exc:
        if hasattr(exc, "errors"):
            detalle = "; ".join(e["msg"] for e in exc.errors())
        else:
            detalle = "Escribe solo números separados por comas (usa punto decimal)."
        return pagina(f"<h1>Error</h1><p>{escape(detalle)}</p>")

    r = calcular_correlacion(datos.variable_x, datos.variable_y, metodo, datos.alfa)
    return pagina(
        "<h1>Resultado</h1>"
        f"<p>Método: {escape(r['metodo'])}</p>"
        f"<p>Observaciones (n): {r['n']}</p>"
        f"<p>Coeficiente: {r['coeficiente']}</p>"
        f"<p>p-valor: {r['p_valor']}</p>"
        f"<p>Alfa: {r['alfa']}</p>"
        f"<p>Significativo: {'Sí' if r['significativo'] else 'No'}</p>"
        f"<p>Conclusión: {escape(r['conclusion'])}</p>"
    )
