"""Historial de conversaciones de Chainlit cifrado en reposo.

Chainlit guarda cada mensaje (tabla steps, columnas input/output) y el
nombre de cada conversacion (threads.name, que arma con el primer mensaje
del docente) en texto plano. Esos mensajes incluyen el plan de mejora, que
cita literalmente el texto del estudiante: aunque este anonimizado, es
informacion de un menor de edad que no debe poder leerse con solo abrir la
base de datos o un respaldo de ella.

Esta subclase cifra esos campos al ESCRIBIR (AES-256-GCM, la misma clave de
lectura_critica/cifrado.py) y los descifra al LEER, asi que el docente ve
su historial normal y la base solo guarda texto cifrado. Se intercepta en
los puntos por donde pasa todo en chainlit 2.12 (verificado en su codigo):
- escritura: create_step (update_step lo llama) y update_thread;
- lectura: get_all_user_threads (lo usan get_thread y list_threads, asi
  que la busqueda del panel lateral sigue funcionando sobre texto ya
  descifrado), get_step y get_favorite_steps.

Un valor sin el prefijo se devuelve tal cual: las filas anteriores a este
cambio se siguen leyendo (y migrar_historial() las cifra).
"""

import base64
import json

from chainlit.data.sql_alchemy import SQLAlchemyDataLayer

from lectura_critica.cifrado import cifrar_bytes, descifrar_bytes

PREFIJO = "enc1:"
_CAMPOS_STEP = ("input", "output")


def cifrar_texto(texto):
    if not isinstance(texto, str) or not texto or texto.startswith(PREFIJO):
        return texto
    return PREFIJO + base64.b64encode(cifrar_bytes(texto.encode("utf-8"))).decode("ascii")


def descifrar_texto(texto):
    if not isinstance(texto, str) or not texto.startswith(PREFIJO):
        return texto
    return descifrar_bytes(base64.b64decode(texto[len(PREFIJO) :])).decode("utf-8")


def _descifrar_step(step: dict) -> dict:
    for campo in _CAMPOS_STEP:
        if campo in step:
            step[campo] = descifrar_texto(step[campo])
    return step


def _descifrar_nombre_en_metadata(metadata):
    # threads.metadata es jsonb; segun el driver llega como dict o como el
    # texto JSON (asyncpg, el que usa Chainlit, lo entrega como texto).
    if isinstance(metadata, str):
        try:
            datos = json.loads(metadata)
        except json.JSONDecodeError:
            return metadata
        if isinstance(datos, dict) and "name" in datos:
            datos["name"] = descifrar_texto(datos["name"])
            return json.dumps(datos)
        return metadata
    if isinstance(metadata, dict) and "name" in metadata:
        metadata["name"] = descifrar_texto(metadata["name"])
    return metadata


class SQLAlchemyDataLayerCifrado(SQLAlchemyDataLayer):
    async def create_step(self, step_dict):
        copia = dict(step_dict)
        for campo in _CAMPOS_STEP:
            if campo in copia:
                copia[campo] = cifrar_texto(copia[campo])
        await super().create_step(copia)

    async def update_thread(self, thread_id, name=None, user_id=None, metadata=None, tags=None):
        if metadata and "name" in metadata:
            # Chainlit usa metadata["name"] como nombre si no recibe name, y
            # ademas guarda metadata entera como JSON: se cifra en ambos lados.
            metadata = {**metadata, "name": cifrar_texto(metadata["name"])}
        await super().update_thread(thread_id, cifrar_texto(name), user_id, metadata, tags)

    async def get_all_user_threads(self, user_id=None, thread_id=None):
        hilos = await super().get_all_user_threads(user_id=user_id, thread_id=thread_id)
        for hilo in hilos or []:
            hilo["name"] = descifrar_texto(hilo.get("name"))
            hilo["metadata"] = _descifrar_nombre_en_metadata(hilo.get("metadata"))
            for step in hilo.get("steps") or []:
                _descifrar_step(step)
        return hilos

    async def get_step(self, step_id):
        step = await super().get_step(step_id)
        return _descifrar_step(step) if step else step

    async def get_favorite_steps(self, user_id):
        return [_descifrar_step(s) for s in await super().get_favorite_steps(user_id)]


def migrar_historial(conn, simular: bool = False) -> dict:
    """Cifra las filas que quedaron en texto plano antes de este cambio
    (conexion psycopg2). Idempotente: lo ya cifrado no se toca."""
    cur = conn.cursor()
    cur.execute('SELECT id, "input", "output" FROM steps')
    steps = 0
    for id_, entrada, salida in cur.fetchall():
        nueva_e, nueva_s = cifrar_texto(entrada), cifrar_texto(salida)
        if (nueva_e, nueva_s) != (entrada, salida):
            cur.execute('UPDATE steps SET "input" = %s, "output" = %s WHERE id = %s', (nueva_e, nueva_s, id_))
            steps += 1
    cur.execute('SELECT id, "name", "metadata" FROM threads')
    hilos = 0
    for id_, nombre, metadata in cur.fetchall():
        meta = metadata if isinstance(metadata, dict) else json.loads(metadata or "{}")
        nueva_meta = {**meta, "name": cifrar_texto(meta["name"])} if "name" in meta else meta
        if cifrar_texto(nombre) != nombre or nueva_meta != meta:
            cur.execute(
                'UPDATE threads SET "name" = %s, "metadata" = %s WHERE id = %s',
                (cifrar_texto(nombre), json.dumps(nueva_meta), id_),
            )
            hilos += 1
    if simular:
        conn.rollback()
    else:
        conn.commit()
    return {"steps_cifrados": steps, "hilos_cifrados": hilos, "simulado": simular}
