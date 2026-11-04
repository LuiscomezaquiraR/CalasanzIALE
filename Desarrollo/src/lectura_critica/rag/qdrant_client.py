import functools
import uuid

from qdrant_client import QdrantClient
from qdrant_client.models import Distance, PointStruct, VectorParams

from lectura_critica.config import QDRANT
from lectura_critica.rag.embeddings import DIMENSION_EMBEDDINGS


@functools.lru_cache(maxsize=1)
def obtener_cliente() -> QdrantClient:
    # https=False explicito: qdrant-client activa HTTPS por su cuenta en cuanto
    # recibe una api_key (qdrant_remote.py: https = api_key is not None), y el
    # Qdrant local sirve HTTP solo en 127.0.0.1 -- sin esto, configurar la
    # clave rompia la conexion con un error SSL.
    # 60 s y no los 5 por defecto: con el equipo ocupado generando planes
    # (Ollama al 96 % de CPU), una busqueda local supero los 5 s y tumbo dos
    # planes de la cola el 17-oct-2026.
    return QdrantClient(host=QDRANT.host, port=QDRANT.port, api_key=QDRANT.api_key or None, https=False, timeout=60)


def crear_coleccion() -> None:
    cliente = obtener_cliente()
    colecciones = [c.name for c in cliente.get_collections().collections]
    if QDRANT.collection not in colecciones:
        cliente.create_collection(
            collection_name=QDRANT.collection,
            vectors_config=VectorParams(size=DIMENSION_EMBEDDINGS, distance=Distance.COSINE),
        )


def indexar_lote(vectores: list[list[float]], payloads: list[dict]) -> None:
    # IDs por uuid4: el script original reiniciaba "id=i" en cada lote, lo
    # que sobrescribia los puntos del lote anterior en vez de acumularlos.
    puntos = [
        PointStruct(id=str(uuid.uuid4()), vector=vector, payload=payload)
        for vector, payload in zip(vectores, payloads)
    ]
    obtener_cliente().upsert(collection_name=QDRANT.collection, points=puntos)
