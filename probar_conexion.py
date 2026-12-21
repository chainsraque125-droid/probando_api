from database import obtener_conexion

conn = obtener_conexion()
print("Conectado:", conn.is_connected())
conn.close()