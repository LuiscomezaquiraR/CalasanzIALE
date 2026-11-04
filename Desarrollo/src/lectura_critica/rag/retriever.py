from qdrant_client.models import FieldCondition, Filter, MatchValue, Range

from lectura_critica.config import QDRANT
from lectura_critica.rag.embeddings import generar
from lectura_critica.rag.qdrant_client import obtener_cliente


def buscar_ejemplos(
    consulta: str,
    componente: str,
    calificacion_minima: float | None = None,
    estado_validacion: str | None = None,
    limite: int = 5,
    score_minimo: float = 0.5,
) -> list[dict]:
    # calificacion_minima y estado_validacion son None por defecto porque
    # todavia no existe un flujo de revision docente: los 82 documentos
    # reales ya indexados quedaron con estado_validacion="pendiente" y sin
    # calificacion. Filtrar por defecto por "revisado_por_docente" o una
    # calificacion minima dejaria la busqueda siempre vacia contra el
    # corpus actual. Cuando exista ese flujo, se pueden pasar explicitos.
    condiciones = [FieldCondition(key="componente_evaluado", match=MatchValue(value=componente))]
    if calificacion_minima is not None:
        condiciones.append(FieldCondition(key="calificacion_componente", range=Range(gte=calificacion_minima)))
    if estado_validacion is not None:
        condiciones.append(FieldCondition(key="estado_validacion", match=MatchValue(value=estado_validacion)))

    vector_consulta = generar([consulta])[0]

    respuesta = obtener_cliente().query_points(
        collection_name=QDRANT.collection,
        query=vector_consulta,
        query_filter=Filter(must=condiciones),
        limit=limite,
        score_threshold=score_minimo,
    )

    return [
        {
            "texto": punto.payload.get("texto"),
            "estudiante": punto.payload.get("id_estudiante_anonimizado"),
            "calificacion": punto.payload.get("calificacion_componente"),
            "relevancia": punto.score,
        }
        for punto in respuesta.points
    ]
