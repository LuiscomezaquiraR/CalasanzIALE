"""RAG de referentes teoricos (coleccion de Qdrant `referentes_teoricos`).

Desde v7 el agente no se apoya en fragmentos de textos de otros estudiantes
(podian terminar citados como si fueran del estudiante evaluado), sino en
conceptos de autores reales de lectura critica y argumentacion, verificados
y escritos como fichas en base_teorica/referentes_teoricos.md. Cada ficha es
un punto: el vector representa el concepto y "cuando sirve", que es lo que
se compara con lo que el estudiante hizo o le falta.
"""

import uuid

from qdrant_client.models import Distance, PointStruct, VectorParams

from lectura_critica.agents.referentes_teoricos import fichas
from lectura_critica.rag.embeddings import DIMENSION_EMBEDDINGS, generar
from lectura_critica.rag.qdrant_client import obtener_cliente

COLECCION = "referentes_teoricos"


def _texto_a_indexar(ficha: dict) -> str:
    return f"{ficha['titulo']}. {ficha['concepto']} Sirve cuando: {ficha['sirve_cuando']}"


def indexar() -> int:
    """Rehace la coleccion con las fichas actuales del archivo (es pequena:
    reconstruirla entera evita que queden fichas borradas o desactualizadas).
    Devuelve cuantas fichas se indexaron."""
    todas = fichas()
    cliente = obtener_cliente()
    if cliente.collection_exists(COLECCION):
        cliente.delete_collection(COLECCION)
    cliente.create_collection(
        collection_name=COLECCION,
        vectors_config=VectorParams(size=DIMENSION_EMBEDDINGS, distance=Distance.COSINE),
    )
    vectores = generar([_texto_a_indexar(f) for f in todas])
    cliente.upsert(
        collection_name=COLECCION,
        points=[
            # id estable por ficha: reindexar no crea duplicados
            PointStruct(id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"referente:{f['id']}")), vector=v, payload=f)
            for f, v in zip(todas, vectores)
        ],
    )
    return len(todas)


def buscar(consulta: str, limite: int = 3) -> list[dict]:
    """Fichas mas pertinentes para una consulta (la frase del estudiante y lo
    que muestra). Sin umbral de similitud: con pocas fichas siempre hay que
    devolver las mejores, y el redactor decide si usarlas."""
    cliente = obtener_cliente()
    if not cliente.collection_exists(COLECCION):
        raise RuntimeError(
            f"No existe la colección '{COLECCION}' en Qdrant. Ejecute: python scripts/indexar_referentes.py"
        )
    respuesta = cliente.query_points(collection_name=COLECCION, query=generar([consulta])[0], limit=limite)
    return [{**punto.payload, "relevancia": punto.score} for punto in respuesta.points]
