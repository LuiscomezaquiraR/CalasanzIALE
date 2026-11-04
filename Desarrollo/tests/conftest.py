import dataclasses
import hashlib

import pytest

from lectura_critica.agents import catalogo
from lectura_critica.llm import uso


def _vector_falso(texto: str) -> list[float]:
    # Determinista y sin cargar BGE-M3 (2 GB): las pruebas unitarias no deben
    # depender del modelo de embeddings real.
    digest = hashlib.sha256(texto.encode("utf-8")).digest()
    return [b / 255 + 0.01 for b in digest[:16]]


@pytest.fixture(autouse=True)
def registro_de_uso_temporal(monkeypatch, tmp_path):
    # Ninguna prueba debe sumar tokens al conteo real de Desarrollo/uso_nube.json.
    monkeypatch.setattr(uso, "NUBE", dataclasses.replace(uso.NUBE, registro_uso=str(tmp_path / "uso.json")))


@pytest.fixture(autouse=True)
def embeddings_falsos_para_el_catalogo(monkeypatch):
    monkeypatch.setattr(catalogo.embeddings, "generar", lambda textos: [_vector_falso(t) for t in textos])
    catalogo._vectores_obras.cache_clear()
    yield
    catalogo._vectores_obras.cache_clear()
