"""Consultas reutilizables sobre el desempeño de un estudiante.

Portadas desde Repositorio de datos/CONSULTAS_SQL_UTILES.sql, seccion 7
("CONSULTAS PARA AGENTES LANGGRAPH") mas las de la seccion 2 en las que
se apoya. Son la capa de acceso a datos estructurados que usara el nodo
generar_plan (objetivo 2, aun sin implementar).
"""


def obtener_desempenio_general(cur, codigo_anonimizado: str) -> dict | None:
    cur.execute(
        """
        SELECT codigo_anonimizado, curso, total_correctas, total_intentos, porcentaje_acierto
        FROM desempenio_individual
        WHERE codigo_anonimizado = %s
        """,
        (codigo_anonimizado,),
    )
    fila = cur.fetchone()
    if fila is None:
        return None
    columnas = ["codigo_anonimizado", "curso", "total_correctas", "total_intentos", "porcentaje_acierto"]
    return dict(zip(columnas, fila))


def obtener_desempenio_por_componente(cur, codigo_anonimizado: str) -> list[dict]:
    cur.execute(
        """
        SELECT
            i.componente,
            COUNT(ri.id_respuesta) AS total_items,
            COUNT(CASE WHEN ri.es_correcta = TRUE THEN 1 END) AS correctas,
            ROUND(
                100.0 * COUNT(CASE WHEN ri.es_correcta = TRUE THEN 1 END)
                / NULLIF(COUNT(ri.id_respuesta), 0), 2
            ) AS porcentaje_acierto
        FROM estudiantes_anonimizado e
        JOIN evaluaciones ev ON e.id_estudiante = ev.id_estudiante
        JOIN respuestas_itemizadas ri ON ev.id_evaluacion = ri.id_evaluacion
        JOIN items_saber i ON ri.id_item = i.id_item
        WHERE e.codigo_anonimizado = %s
        GROUP BY i.componente
        ORDER BY i.componente
        """,
        (codigo_anonimizado,),
    )
    columnas = ["componente", "total_items", "correctas", "porcentaje_acierto"]
    return [dict(zip(columnas, fila)) for fila in cur.fetchall()]


def obtener_items_fallados(cur, codigo_anonimizado: str) -> list[dict]:
    cur.execute(
        """
        SELECT
            i.numero_item,
            i.componente,
            ri.opcion_seleccionada,
            i.opcion_correcta,
            CASE WHEN ri.opcion_seleccionada IS NULL THEN 'Omision' ELSE 'Incorrecta' END AS tipo_error
        FROM respuestas_itemizadas ri
        JOIN items_saber i ON ri.id_item = i.id_item
        JOIN evaluaciones ev ON ri.id_evaluacion = ev.id_evaluacion
        JOIN estudiantes_anonimizado e ON ev.id_estudiante = e.id_estudiante
        WHERE e.codigo_anonimizado = %s AND ri.es_correcta = FALSE
        ORDER BY i.numero_item
        """,
        (codigo_anonimizado,),
    )
    columnas = ["numero_item", "componente", "opcion_seleccionada", "opcion_correcta", "tipo_error"]
    return [dict(zip(columnas, fila)) for fila in cur.fetchall()]


def obtener_contexto_estudiante(cur, codigo_anonimizado: str) -> dict:
    """Resumen pensado para que un agente arme el contexto inicial de un
    estudiante: desempenio general, por componente, e items fallados."""
    return {
        "desempenio_general": obtener_desempenio_general(cur, codigo_anonimizado),
        "desempenio_por_componente": obtener_desempenio_por_componente(cur, codigo_anonimizado),
        "items_fallados": obtener_items_fallados(cur, codigo_anonimizado),
    }
