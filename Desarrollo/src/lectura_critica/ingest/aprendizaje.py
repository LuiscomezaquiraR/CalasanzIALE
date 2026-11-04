"""Aprendizaje continuo: cada produccion que un docente analiza en el
frontend se incorpora a la base de ejemplos, para que los siguientes
analisis tengan mas referencias.

"Aprender" aqui NO es reentrenar el modelo (no es viable con 4 GB de VRAM):
es que crezca el corpus que consulta recuperar_vectorial. Se guarda solo lo
minimo, por ser textos de menores de edad:

- El texto ANONIMIZADO, nunca el original: a diferencia de la ingesta desde
  Drive, aqui no hace falta conservar el texto legal completo, y lo que no
  se guarda no se puede filtrar. En PostgreSQL va cifrado (pgp_sym_encrypt).
- Un codigo PROD_xxxxxxxx nuevo, sin ningun vinculo con el estudiante, y
  curso "SIN_DATO": el frontend no lo conoce, y el curso no debe influir en
  el diagnostico (docs/01-base-conocimiento.md).

Entra de forma automatica, sin aprobacion del docente (decision del
proyecto), con estado_validacion="pendiente", igual que el corpus de Drive.
"""

import logging
from datetime import datetime

from qdrant_client.models import FieldCondition, Filter, MatchAny

from lectura_critica.agents.nodes.generar_plan import PALABRAS_MINIMAS
from lectura_critica.config import QDRANT
from lectura_critica.db.producciones import guardar_produccion_textual, registrar_estudiante_y_evaluacion
from lectura_critica.ingest.ingesta_drive import generar_codigo
from lectura_critica.rag import embeddings
from lectura_critica.rag.qdrant_client import indexar_lote, obtener_cliente

CURSO_DESCONOCIDO = "SIN_DATO"
ESTADO_PENDIENTE = "pendiente"
ORIGEN_FRONTEND = "frontend"
# Si al menos esta fraccion de las oraciones ya esta en el corpus, se trata
# como el mismo documento subido otra vez y no se vuelve a incorporar.
UMBRAL_DUPLICADO = 0.5

_logger = logging.getLogger("lectura_critica.aprendizaje")


def fraccion_ya_indexada(oraciones: list[str]) -> float:
    unicas = list(dict.fromkeys(oraciones))
    if not unicas:
        return 0.0
    encontradas = obtener_cliente().count(
        collection_name=QDRANT.collection,
        count_filter=Filter(must=[FieldCondition(key="texto", match=MatchAny(any=unicas))]),
        exact=True,
    ).count
    return min(1.0, encontradas / len(unicas))


def incorporar_produccion(cur, texto_anonimizado: str, oraciones: list[str], componente: str) -> dict:
    """Registra e indexa una produccion. No hace COMMIT: lo hace quien llama,
    despues de que el indexado en Qdrant haya funcionado."""
    if len(texto_anonimizado.split()) < PALABRAS_MINIMAS:
        return {"incorporada": False, "motivo": "texto demasiado corto para servir de referencia"}
    if fraccion_ya_indexada(oraciones) >= UMBRAL_DUPLICADO:
        return {"incorporada": False, "motivo": "ya estaba en la base de ejemplos"}

    codigo = generar_codigo()
    fecha = datetime.now()
    id_evaluacion = registrar_estudiante_y_evaluacion(cur, codigo, CURSO_DESCONOCIDO)
    id_produccion = guardar_produccion_textual(
        cur,
        id_evaluacion=id_evaluacion,
        componente_evaluado=componente,
        texto_original=texto_anonimizado,
        calificacion_componente=None,
        fecha_ocr_procesado=fecha,
    )
    payloads = [
        {
            "id_produccion": id_produccion,
            "id_estudiante_anonimizado": codigo,
            "componente_evaluado": componente,
            "numero_oracion": idx,
            "fecha_ocr_procesado": fecha.isoformat(),
            "periodo_academico": 1,
            "calificacion_componente": None,
            "estado_validacion": ESTADO_PENDIENTE,
            "origen": ORIGEN_FRONTEND,
            "texto": oracion,
            "largo_palabras": len(oracion.split()),
        }
        for idx, oracion in enumerate(oraciones)
    ]
    indexar_lote(embeddings.generar(oraciones), payloads)
    _logger.info("Produccion %s incorporada a la base de ejemplos (%s oraciones)", codigo, len(oraciones))
    return {"incorporada": True, "codigo": codigo, "id_produccion": id_produccion, "oraciones": len(oraciones)}

