import hashlib
from datetime import datetime

from lectura_critica.config import DB


TIPO_EVALUACION_PRODUCCION = "Produccion textual"


def registrar_estudiante_y_evaluacion(cur, codigo: str, curso: str) -> int:
    """Crea el estudiante anonimizado (PROD_xxxxxxxx) y su evaluacion de
    tipo "Produccion textual"; devuelve id_evaluacion. Lo comparten la
    ingesta por lotes desde Drive y el aprendizaje desde el frontend."""
    cur.execute(
        "INSERT INTO estudiantes_anonimizado (codigo_anonimizado, curso) VALUES (%s, %s) RETURNING id_estudiante",
        (codigo, curso),
    )
    id_estudiante = cur.fetchone()[0]
    cur.execute(
        """
        INSERT INTO evaluaciones (id_estudiante, periodo_academico, fecha_evaluacion, tipo_evaluacion)
        VALUES (%s, %s, %s, %s)
        RETURNING id_evaluacion
        """,
        (id_estudiante, 1, datetime.now(), TIPO_EVALUACION_PRODUCCION),
    )
    return cur.fetchone()[0]


def guardar_produccion_textual(
    cur,
    id_evaluacion: int,
    componente_evaluado: str,
    texto_original: str,
    calificacion_componente: float,
    fecha_ocr_procesado,
) -> int:
    """Guarda el texto ORIGINAL (no anonimizado) cifrado en PostgreSQL.

    Este es el puente entre las dos mitades de la base de conocimiento: el
    texto completo queda aqui, cifrado y con hash de integridad; solo los
    fragmentos ya anonimizados llegan a Qdrant para busqueda semantica."""
    hash_texto = hashlib.sha256(texto_original.encode()).hexdigest()
    cur.execute(
        """
        INSERT INTO producciones_textuales
            (id_evaluacion, componente_evaluado, texto_original_cifrado,
             texto_hash, calificacion_componente, fecha_ocr_procesado)
        VALUES (%s, %s, pgp_sym_encrypt(%s, %s), %s, %s, %s)
        RETURNING id_produccion
        """,
        (
            id_evaluacion,
            componente_evaluado,
            texto_original,
            DB.encryption_key,
            hash_texto,
            calificacion_componente,
            fecha_ocr_procesado,
        ),
    )
    return cur.fetchone()[0]


def leer_produccion_textual(cur, id_produccion: int) -> str | None:
    cur.execute(
        "SELECT pgp_sym_decrypt(texto_original_cifrado, %s) FROM producciones_textuales WHERE id_produccion = %s",
        (DB.encryption_key, id_produccion),
    )
    fila = cur.fetchone()
    return fila[0] if fila else None
