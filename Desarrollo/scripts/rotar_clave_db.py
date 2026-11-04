"""Rota DB_ENCRYPTION_KEY: vuelve a cifrar con una clave nueva el texto
original de producciones_textuales y actualiza .env.

Pensado para cuando la clave actual pudo haberse expuesto (por ejemplo, un
.env que estuvo en una carpeta sincronizada a la nube). Todo ocurre en UNA
transaccion: si la verificacion falla, no cambia nada. Orden:

1. Re-cifra cada fila con la clave nueva (pgp_sym_decrypt con la vieja,
   pgp_sym_encrypt con la nueva) dentro de la transaccion.
2. Verifica, todavia dentro de la transaccion, que cada fila se descifra
   con la clave nueva y que su SHA-256 coincide con texto_hash.
3. Escribe .env.nuevo con la clave nueva, hace COMMIT y solo entonces
   reemplaza .env. Si algo falla despues del COMMIT, .env.nuevo queda en
   disco con la clave buena.

Uso, desde Desarrollo/ con el entorno agentesIA activo:

    python scripts/rotar_clave_db.py --simular   # hace todo y ROLLBACK, no toca .env
    python scripts/rotar_clave_db.py             # rota de verdad
"""

import hashlib
import os
import secrets
import sys
from pathlib import Path

from lectura_critica.config import DB
from lectura_critica.db.connection import conectar

RUTA_ENV = Path(".env")


def _env_con_clave(texto_env: str, clave: str) -> str:
    lineas = texto_env.splitlines()
    indices = [i for i, linea in enumerate(lineas) if linea.startswith("DB_ENCRYPTION_KEY=")]
    if len(indices) != 1:
        raise RuntimeError(f".env debe tener exactamente una linea DB_ENCRYPTION_KEY= (tiene {len(indices)}).")
    lineas[indices[0]] = f"DB_ENCRYPTION_KEY={clave}"
    return "\n".join(lineas) + "\n"


def main() -> None:
    simular = "--simular" in sys.argv
    if not DB.encryption_key:
        sys.exit("DB_ENCRYPTION_KEY esta vacia en .env; no hay nada que rotar.")
    clave_nueva = secrets.token_urlsafe(32)
    env_nuevo = _env_con_clave(RUTA_ENV.read_text(encoding="utf-8"), clave_nueva)

    conn = conectar()
    try:
        cur = conn.cursor()
        cur.execute(
            """
            UPDATE producciones_textuales
            SET texto_original_cifrado = pgp_sym_encrypt(pgp_sym_decrypt(texto_original_cifrado, %s), %s)
            """,
            (DB.encryption_key, clave_nueva),
        )
        filas = cur.rowcount
        cur.execute(
            "SELECT pgp_sym_decrypt(texto_original_cifrado, %s), texto_hash FROM producciones_textuales",
            (clave_nueva,),
        )
        verificadas = sum(1 for texto, h in cur.fetchall() if hashlib.sha256(texto.encode()).hexdigest() == h)
        print(f"Filas re-cifradas: {filas} | verificadas con la clave nueva: {verificadas}")
        if verificadas != filas:
            raise RuntimeError("La verificacion no cuadra; se revierte todo.")

        if simular:
            conn.rollback()
            print("SIMULACION: se hizo ROLLBACK, la base de datos y .env no cambiaron.")
            return

        ruta_nueva = RUTA_ENV.with_name(".env.nuevo")
        ruta_nueva.write_text(env_nuevo, encoding="utf-8")
        conn.commit()
        os.replace(ruta_nueva, RUTA_ENV)
        print("Clave rotada y .env actualizado. Reinicia Chainlit para que la use.")
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    main()
