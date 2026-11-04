"""Banco de actividades aprobadas (coleccion de Qdrant `actividades_validadas`).

Fase 4 (17-oct-2026): el agente aprende de lo que el docente aprueba, y
solo de eso. Cuando un docente aprueba un plan (o el plan de aula de un
informe grupal), sus semanas entran a este banco, compartido por todos los
docentes del colegio. Al disenar una semana nueva para la misma evidencia
del marco, la cadena v7 recibe las mas parecidas como referencia ("lo que
ya funciono aqui"), con la regla de no copiarlas.

Solo actividades: el diagnostico no, porque cada estudiante y cada texto son
unicos y porque cita frases del estudiante. Tampoco la semana de
reescritura (es una plantilla fija) ni la de transferencia (integra varias
areas y no tiene una evidencia propia).

Si el docente ajusta un plan aprobado, pierde la aprobacion y sus
actividades salen del banco hasta que lo vuelva a aprobar. Indexa el
trabajador de la cola (lectura_critica/trabajador.py), que ya tiene cargado
el modelo de embeddings; la app no lo carga.
"""

import logging
import re
import uuid
from datetime import datetime, timezone

from qdrant_client.models import Distance, FieldCondition, Filter, FilterSelector, MatchValue, PointStruct, VectorParams

from lectura_critica.agents.cadena_v7 import distribuir_semanas, evidencias_del_marco
from lectura_critica.rag.embeddings import DIMENSION_EMBEDDINGS, generar
from lectura_critica.rag.qdrant_client import obtener_cliente

COLECCION = "actividades_validadas"
ORIGEN_PLAN = "plan"
ORIGEN_PLAN_DE_AULA = "plan_de_aula"
_MARCA_ANONIMIZACION = re.compile(r"\[(PERSONA|LUGAR|ORGANIZACION|OTRO)\]")
_PALABRA = re.compile(r"[a-záéíóúñü]+")
# Una actividad que repite 6 palabras seguidas del texto del estudiante
# podria llevarse una frase suya a los planes de otros estudiantes.
_TEJA = 6

_logger = logging.getLogger("lectura_critica.rag.actividades")


def _tejas(texto: str, n: int = _TEJA) -> set[tuple]:
    palabras = _PALABRA.findall((texto or "").lower())
    return {tuple(palabras[i : i + n]) for i in range(len(palabras) - n + 1)}


def _texto_de(actividad: dict) -> str:
    pasos = " ".join(actividad.get("pasos") or [])
    return " ".join(str(actividad.get(k) or "") for k in ("titulo", "proposito", "material", "producto", "criterio_logro", "ayuda")) + " " + pasos


def limpia(actividad: dict, oraciones: list[str]) -> bool:
    """Sin marcas de anonimizacion y sin frases del texto del estudiante."""
    texto = _texto_de(actividad)
    if _MARCA_ANONIMIZACION.search(texto):
        return False
    del_estudiante = set().union(*(_tejas(o) for o in oraciones)) if oraciones else set()
    return not (_tejas(texto) & del_estudiante)


def actividades_de(resultado: dict, tipo_trabajo: str) -> list[dict]:
    """Las semanas de un plan (o del plan de aula de un informe) que pueden
    entrar al banco, con la evidencia del marco que trabaja cada una."""
    marco = {e["codigo"]: e for e in evidencias_del_marco()}
    if tipo_trabajo == "informe":
        semanas, evidencias = resultado.get("semanas") or [], resultado.get("evidencias_plan") or []
        tipo_produccion, oraciones, origen = None, [], ORIGEN_PLAN_DE_AULA
    else:
        a = resultado.get("plan_v7") or {}
        semanas = a.get("semanas") or []
        evidencias = [p["evidencia"] for p in a.get("puntos") or [] if p.get("tipo") == "area"]
        tipo_produccion = (a.get("tipo_produccion") or {}).get("tipo")
        oraciones, origen = a.get("oraciones") or [], ORIGEN_PLAN
    if not semanas or not evidencias:
        return []
    actividades = []
    for semana, guia in zip(semanas, distribuir_semanas(len(semanas), len(evidencias))):
        if guia["tipo"] != "area" or guia["area"] >= len(evidencias):
            continue
        codigo = evidencias[guia["area"]]
        actividad = {
            **{k: semana.get(k) for k in ("titulo", "fase", "afirmacion", "referente_men", "proposito", "pasos", "material",
                                          "producto", "criterio_logro", "ayuda")},
            "evidencia": codigo,
            "evidencia_texto": marco[codigo]["texto"] if codigo in marco else codigo,
            "tipo_produccion": tipo_produccion,
            "origen": origen,
        }
        if limpia(actividad, oraciones):
            actividades.append(actividad)
        else:
            _logger.info("Actividad descartada del banco (marca de anonimizacion o frase del estudiante): %s", actividad["titulo"])
    return actividades


def _texto_a_indexar(actividad: dict) -> str:
    return f"{actividad['evidencia_texto']} {actividad['titulo']}. {actividad.get('proposito') or ''}"


def _asegurar_coleccion(cliente) -> None:
    if not cliente.collection_exists(COLECCION):
        cliente.create_collection(
            collection_name=COLECCION, vectors_config=VectorParams(size=DIMENSION_EMBEDDINGS, distance=Distance.COSINE)
        )


def indexar(id_trabajo: int, identificador: str, actividades: list[dict]) -> int:
    """Agrega (o reemplaza) las actividades de un trabajo aprobado."""
    cliente = obtener_cliente()
    _asegurar_coleccion(cliente)
    quitar(id_trabajo, cliente)
    if not actividades:
        return 0
    vectores = generar([_texto_a_indexar(a) for a in actividades])
    aprobada = datetime.now(timezone.utc).isoformat()
    cliente.upsert(
        collection_name=COLECCION,
        points=[
            PointStruct(
                id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"actividad:{id_trabajo}:{i}")),
                vector=v,
                payload={**a, "id_trabajo": id_trabajo, "identificador": identificador, "aprobada_en": aprobada},
            )
            for i, (a, v) in enumerate(zip(actividades, vectores))
        ],
    )
    return len(actividades)


def quitar(id_trabajo: int, cliente=None) -> None:
    cliente = cliente or obtener_cliente()
    if cliente.collection_exists(COLECCION):
        cliente.delete(
            collection_name=COLECCION,
            points_selector=FilterSelector(filter=Filter(must=[FieldCondition(key="id_trabajo", match=MatchValue(value=id_trabajo))])),
        )


def buscar(evidencia: str, consulta: str, limite: int = 2) -> list[dict]:
    """Las actividades aprobadas mas parecidas para esa evidencia del marco."""
    cliente = obtener_cliente()
    if not evidencia or not cliente.collection_exists(COLECCION):
        return []
    respuesta = cliente.query_points(
        collection_name=COLECCION,
        query=generar([consulta])[0],
        query_filter=Filter(must=[FieldCondition(key="evidencia", match=MatchValue(value=evidencia))]),
        limit=limite,
    )
    return [{**p.payload, "relevancia": p.score} for p in respuesta.points]


def buscar_seguro(evidencia: str, consulta: str, limite: int = 2) -> list[dict]:
    """Para la cadena: si Qdrant falla, el plan se genera igual, sin ejemplos."""
    try:
        return buscar(evidencia, consulta, limite)
    except Exception:
        _logger.warning("No se pudo consultar el banco de actividades aprobadas", exc_info=True)
        return []


def contar() -> int:
    cliente = obtener_cliente()
    return cliente.count(collection_name=COLECCION).count if cliente.collection_exists(COLECCION) else 0
