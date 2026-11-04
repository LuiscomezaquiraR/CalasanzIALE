import functools
import gc

import torch
from sentence_transformers import SentenceTransformer

MODELO_EMBEDDINGS = "BAAI/bge-m3"
DIMENSION_EMBEDDINGS = 1024


@functools.lru_cache(maxsize=1)
def _modelo():
    modelo = SentenceTransformer(MODELO_EMBEDDINGS)
    if torch.cuda.is_available():
        modelo = modelo.to("cuda")
    return modelo


def generar(textos: list[str]) -> list[list[float]]:
    embeddings = _modelo().encode(textos, batch_size=32, show_progress_bar=True, convert_to_tensor=False)
    return embeddings.tolist()


def liberar() -> None:
    """Saca BGE-M3 de la GPU. Con 4 GB de VRAM, el modelo de embeddings
    residente (~1,6 GB) le quita espacio al LLM de Ollama, que pasa mas capas
    a CPU y genera mas lento. scripts/comparar_modelos.py lo llama despues de
    preparar los casos, que es lo unico para lo que necesita embeddings; si
    se vuelve a llamar a generar(), el modelo se carga otra vez."""
    _modelo.cache_clear()
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
