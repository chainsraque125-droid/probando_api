import os
import re

import requests

# URL de la API. Cámbiala aquí o define la variable de entorno API_URL.
# Local:  http://127.0.0.1:8000
# Nube:   https://tu-api.ejemplo.com
URL = os.getenv("API_URL", "http://127.0.0.1:8000").rstrip("/")
TIMEOUT = 15

# Datos de la sesión activa (se llenan al iniciar sesión).
SESION = {"token": None, "usuario": None, "rol": None}


class SesionExpirada(Exception):
    """El token venció o ya no es válido."""


# =====================================
# UTILIDADES
# =====================================

def llamar(metodo, ruta, **kwargs):
    """Hace la petición con el token y devuelve el JSON, o None si hubo algún error."""
    headers = {}
    if SESION["token"]:
        headers["Authorization"] = f"Bearer {SESION['token']}"

    try:
        r = requests.request(metodo, f"{URL}{ruta}", timeout=TIMEOUT, headers=headers, **kwargs)
    except requests.exceptions.RequestException as exc:
        print(f"\nNo se pudo conectar con {URL}")
        print(f"  Detalle: {exc}")
        return None

    try:
        cuerpo = r.json()
    except ValueError:
        cuerpo = {}

    if r.status_code == 401 and ruta != "/login":
        SESION.update(token=None, usuario=None, rol=None)
        raise SesionExpirada()

    if r.status_code >= 400:
        print(f"\nError {r.status_code}: {cuerpo.get('mensaje', 'Error desconocido')}")
        for e in cuerpo.get("errores", []):
            print(f"  - {e.get('campo')}: {e.get('detalle')}")
        return None
    return cuerpo


def leer_numero(texto):
    while True:
        try:
            return float(input(texto).strip())
        except ValueError:
            print("  Ingresa un número válido (usa punto decimal).")


def leer_entero(texto):
    while True:
        try:
            return int(input(texto).strip())
        except ValueError:
            print("  Ingresa un número entero.")


def leer_lista(texto):
    """Lee números separados por comas o espacios, ej: 2, 4, 5.5, 7"""
    while True:
        partes = [p for p in re.split(r"[,\s;]+", input(texto).strip()) if p]
        try:
            return [float(p) for p in partes]
        except ValueError:
            print("  Solo números separados por comas (usa punto decimal).")


def leer_alfa():
    texto = input("Nivel de significancia alfa [0.05]: ").strip()
    if not texto:
        return 0.05
    try:
        return float(texto)
    except ValueError:
        print("  Valor inválido, se usará 0.05")
        return 0.05


# =====================================
# SESIÓN
# =====================================

def iniciar_sesion():
    print("\nINICIO DE SESIÓN")
    for intento in range(1, 4):
        usuario = input("Usuario: ").strip()
        password = input("Contraseña: ").strip()
        resp = llamar("POST", "/login", json={"username": usuario, "password": password})
        if resp:
            SESION.update(token=resp["access_token"], usuario=resp["username"], rol=resp["rol"])
            print(f"\nINICIO DE SESION EXITOSO ({resp['rol']})")
            return True
        print(f"  Intento {intento} de 3.")
    print("\nDemasiados intentos fallidos.")
    return False


# =====================================
# MEDICIONES Y ANÁLISIS
# =====================================

def agregar_dato():
    x = leer_numero("variable_x: ")
    y = leer_numero("variable_y: ")
    resp = llamar("POST", "/datos", json={"variable_x": x, "variable_y": y})
    if resp:
        print(f"\n{resp['mensaje']} (id = {resp['id']})")


def obtener_datos():
    resp = llamar("GET", "/datos")
    return None if resp is None else resp["datos"]


def listar_datos():
    datos = obtener_datos()
    if datos is None:
        return
    if not datos:
        print("\nNo hay mediciones guardadas.")
        return
    print("\nMEDICIONES GUARDADAS:")
    print(f"  {'ID':<6}{'variable_x':<15}{'variable_y':<15}")
    for id_, x, y in datos:
        print(f"  {id_:<6}{x:<15}{y:<15}")


def eliminar_dato():
    resp = llamar("DELETE", f"/datos/{leer_entero('ID a eliminar: ')}")
    if resp:
        print(f"\n{resp['mensaje']}")


def mostrar_resultados(r):
    print("\nRESULTADOS DEL ANÁLISIS:")
    print(f"  - Método: {r['metodo']}")
    print(f"  - Observaciones (n): {r['n']}")
    print(f"  - Coeficiente: {r['coeficiente']}")
    print(f"  - p-valor: {r['p_valor']}")
    print(f"  - Alfa: {r['alfa']}")
    print(f"  - Significativo: {'Sí' if r['significativo'] else 'No'}")
    print(f"  - Conclusión: {r['conclusion']}")


def analizar(metodo, x, y, alfa):
    resp = llamar("POST", f"/analisis/{metodo}", json={"variable_x": x, "variable_y": y, "alfa": alfa})
    if resp:
        mostrar_resultados(resp["resultados"])


def analizar_manual(metodo):
    print("\nIngresa las observaciones separadas por comas. Ej: 2, 4, 5, 7, 9")
    x = leer_lista("variable_x: ")
    y = leer_lista("variable_y: ")
    analizar(metodo, x, y, leer_alfa())


def analizar_guardados(metodo):
    datos = obtener_datos()
    if datos is None:
        return
    if len(datos) < 3:
        print("\nSe necesitan al menos 3 mediciones guardadas.")
        return
    print(f"\nUsando las {len(datos)} mediciones guardadas.")
    analizar(metodo, [f[1] for f in datos], [f[2] for f in datos], leer_alfa())


def historial():
    resp = llamar("GET", "/analisis")
    if resp is None:
        return
    lista = resp["analisis"]
    if not lista:
        print("\nNo hay análisis registrados.")
        return
    print("\nHISTORIAL DE ANÁLISIS:")
    print(f"  {'ID':<5}{'usuario':<14}{'fecha':<21}{'método':<10}{'coef.':<10}{'p-valor':<10}")
    for a in lista:
        r = a["resultados"]
        print(f"  {a['id']:<5}{a['usuario']:<14}{a['fecha']:<21}{a['metodo']:<10}"
              f"{r['coeficiente']:<10}{r['p_valor']:<10}")


# =====================================
# ADMINISTRACIÓN DE USUARIOS (solo administrador)
# =====================================

def crear_usuario():
    username = input("Nuevo usuario (3-50 caracteres): ").strip()
    password = input("Contraseña (mínimo 6 caracteres): ").strip()
    es_admin = input("¿Es administrador? (s/N): ").strip().lower() == "s"
    rol = "administrador" if es_admin else "usuario"
    resp = llamar("POST", "/usuarios", json={"username": username, "password": password, "rol": rol})
    if resp:
        print(f"\n{resp['mensaje']} (id = {resp['id']})")


def listar_usuarios():
    resp = llamar("GET", "/usuarios")
    if resp is None:
        return
    print("\nUSUARIOS:")
    print(f"  {'ID':<6}{'usuario':<22}{'rol':<15}")
    for u in resp["usuarios"]:
        print(f"  {u['id']:<6}{u['username']:<22}{u['rol']:<15}")


def eliminar_usuario():
    resp = llamar("DELETE", f"/usuarios/{leer_entero('ID del usuario a eliminar: ')}")
    if resp:
        print(f"\n{resp['mensaje']}")


# =====================================
# MENÚ
# =====================================

MENU = """
==============================
 CORRELACIÓN - MENÚ PRINCIPAL
==============================
 1. Agregar medición
 2. Listar mediciones
 4. Spearman (ingresar datos)
 5. Kendall (ingresar datos)
 6. Spearman con datos guardados
 7. Kendall con datos guardados
 8. Historial de análisis"""

MENU_ADMIN = """ 3. Eliminar medición
 9. Crear usuario
10. Listar usuarios
11. Eliminar usuario"""

ACCIONES = {
    "1": agregar_dato,
    "2": listar_datos,
    "4": lambda: analizar_manual("spearman"),
    "5": lambda: analizar_manual("kendall"),
    "6": lambda: analizar_guardados("spearman"),
    "7": lambda: analizar_guardados("kendall"),
    "8": historial,
}

ACCIONES_ADMIN = {
    "3": eliminar_dato,
    "9": crear_usuario,
    "10": listar_usuarios,
    "11": eliminar_usuario,
}


def main():
    print("BIENVENIDO AL SISTEMA")
    print(f"Conectando a: {URL}")

    if not iniciar_sesion():
        return

    while True:
        es_admin = SESION["rol"] == "administrador"
        print(MENU)
        if es_admin:
            print(MENU_ADMIN)
        print(" 0. Salir")
        print(f"\n Sesión: {SESION['usuario']} ({SESION['rol']})")

        opcion = input("Elige una opción: ").strip()
        if opcion == "0":
            print("Hasta luego.")
            break

        accion = ACCIONES.get(opcion) or (ACCIONES_ADMIN.get(opcion) if es_admin else None)
        if accion is None:
            print("Opción no válida.")
            continue

        try:
            accion()
        except SesionExpirada:
            print("\nTu sesión venció. Inicia sesión de nuevo.")
            if not iniciar_sesion():
                break


if __name__ == "__main__":
    main()
