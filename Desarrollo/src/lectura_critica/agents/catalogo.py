"""Seleccion, para cada estudiante, de las obras del catalogo de lecturas que
se le muestran al modelo.

El catalogo (catalogo_lecturas.md) crecio de 11 a 36 obras: las originales,
obras de la Coleccion Semilla del MEN (entregada a los colegios oficiales,
asi que es probable que esten en la biblioteca escolar) y obras cercanas a
los intereses de los jovenes (novela grafica, distopia juvenil, testimonio,
humor grafico). Completo no cabe en el prompt junto con el resto del
contexto (OLLAMA_NUM_CTX=8192), asi que se eligen las mas pertinentes por
similitud semantica entre el texto del estudiante y la descripcion de cada
obra (los mismos embeddings BGE-M3 del RAG), garantizando un minimo de obras
"cercanas a los jovenes" para que la recomendacion no sea solo canonica.

La verificacion (metricas.lecturas_fuera_catalogo) sigue usando el catalogo
COMPLETO: recomendar una obra real del catalogo que no estaba en la
seleccion no es un error de fidelidad.
"""

import functools
import re

import numpy as np

from lectura_critica.agents import prompts
from lectura_critica.evaluacion.metricas import dividir_secciones, normalizar
from lectura_critica.rag import embeddings

MAX_OBRAS = 10
MIN_CERCANAS = 4
MARCA_CERCANA = "Cercana a los jóvenes"
ENCABEZADO = (
    "Obras seleccionadas del catálogo para este estudiante. Si recomiendas una obra que trae "
    "«Nota para el docente», copia esa nota junto a la recomendación."
)


def obras() -> list[str]:
    return [linea for linea in prompts.cargar("catalogo_lecturas.md").splitlines() if linea.startswith("- «")]


@functools.lru_cache(maxsize=1)
def _vectores_obras() -> np.ndarray:
    vectores = np.array(embeddings.generar(obras()), dtype=float)
    return vectores / np.linalg.norm(vectores, axis=1, keepdims=True)


def notas_de_lecturas_recomendadas(plan: str) -> list[str]:
    """Notas para el docente de las obras que el plan recomienda. Se le piden
    al modelo, pero en la primera prueba real (qwen2.5:7b, v5) recomendo «El
    senor de las moscas» sin copiar su nota sobre violencia: como el titulo
    recomendado se puede leer del plan, la nota se agrega en codigo."""
    seccion = dividir_secciones(plan).get("lecturas", "")
    recomendados = {normalizar(t) for t in re.findall(r"«([^»]+)»", seccion)}
    notas = []
    for obra in obras():
        titulo = re.search(r"«([^»]+)»", obra).group(1)
        if normalizar(titulo) in recomendados and "Nota para el docente:" in obra:
            notas.append(f"«{titulo}»: {obra.split('Nota para el docente:', 1)[1].strip()}")
    return notas


def seleccionar(texto_estudiante: str, max_obras: int = MAX_OBRAS, min_cercanas: int = MIN_CERCANAS) -> str:
    lista = obras()
    if texto_estudiante.strip():
        consulta = np.array(embeddings.generar([texto_estudiante])[0], dtype=float)
        similitud = _vectores_obras() @ (consulta / np.linalg.norm(consulta))
    else:
        similitud = np.zeros(len(lista))
    orden = list(np.argsort(-similitud))
    cercanas = [i for i in orden if MARCA_CERCANA in lista[i]][:min_cercanas]
    elegidas = cercanas + [i for i in orden if i not in cercanas][: max_obras - len(cercanas)]
    elegidas.sort(key=lambda i: -similitud[i])
    return "\n".join([ENCABEZADO] + [lista[i] for i in elegidas])
