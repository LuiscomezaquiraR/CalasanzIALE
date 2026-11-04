"""Inventario verificable de los datos del sistema, para trasladarlos de un
equipo a otro (scripts/exportar_datos.ps1 e importar_datos.ps1).

Imprime un JSON con:
- filas por tabla y puntos en la coleccion de Qdrant;
- cuantas producciones se descifran con DB_ENCRYPTION_KEY y coinciden con
  su hash SHA-256 (comprueba la clave y la integridad);
- cuantos mensajes del historial cifrado se descifran con ARCHIVOS_CLAVE.

Nunca imprime contenido: solo conteos. Usa la configuracion de .env (las
variables de entorno tienen prioridad, p. ej. DB_PORT para probar contra
otro puerto).

Uso, desde Desarrollo/:  python scripts/verificar_datos.py
"""

import hashlib
import json

from lectura_critica.config import DB, QDRANT
from lectura_critica.db.connection import conectar
from lectura_critica.db.historial_cifrado import PREFIJO, descifrar_texto
from lectura_critica.rag.qdrant_client import obtener_cliente

TABLAS = [
    "estudiantes_anonimizado",
    "items_saber",
    "evaluaciones",
    "respuestas_itemizadas",
    "producciones_textuales",
    "docentes",
    "users",
    "threads",
    "steps",
]


def inventario() -> dict:
    conn = conectar()
    try:
        cur = conn.cursor()
        filas = {}
        for tabla in TABLAS:
            cur.execute(f'SELECT count(*) FROM "{tabla}"')
            filas[tabla] = cur.fetchone()[0]

        cur.execute(
            "SELECT pgp_sym_decrypt(texto_original_cifrado, %s), texto_hash FROM producciones_textuales",
            (DB.encryption_key,),
        )
        producciones = cur.fetchall()
        producciones_ok = sum(hashlib.sha256(t.encode()).hexdigest() == h for t, h in producciones)

        cur.execute("SELECT output FROM steps WHERE output LIKE %s", (PREFIJO + "%",))
        historial_ok = historial_total = 0
        for (valor,) in cur.fetchall():
            historial_total += 1
            try:
                descifrar_texto(valor)
                historial_ok += 1
            except Exception:
                pass
    finally:
        conn.close()

    return {
        "filas": filas,
        "qdrant_puntos": obtener_cliente().get_collection(QDRANT.collection).points_count,
        "producciones_descifradas_con_hash_correcto": f"{producciones_ok}/{len(producciones)}",
        "historial_descifrado": f"{historial_ok}/{historial_total}",
    }


if __name__ == "__main__":
    print(json.dumps(inventario(), ensure_ascii=False, indent=1))
