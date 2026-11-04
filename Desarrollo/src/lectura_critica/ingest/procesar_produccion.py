from datetime import datetime

from lectura_critica.db.producciones import guardar_produccion_textual
from lectura_critica.ingest.document_pipeline import anonimizar, extraer_texto, segmentar
from lectura_critica.rag.embeddings import generar
from lectura_critica.rag.qdrant_client import indexar_lote

ESTADO_VALIDACION_DEFAULT = "pendiente"


def procesar_produccion_textual(
    cur,
    ruta_archivo: str,
    id_evaluacion: int,
    id_estudiante_anonimizado: str,
    componente: str,
    calificacion_componente: float,
    periodo_academico: int = 1,
) -> tuple[int, int]:
    """Procesa UNA produccion textual completa: extrae, cifra y guarda el
    texto original en Postgres, anonimiza, segmenta, genera embeddings e
    indexa en Qdrant.

    Devuelve (id_produccion, cantidad_oraciones_indexadas).
    """
    fecha = datetime.now()
    texto_original = extraer_texto(ruta_archivo)

    id_produccion = guardar_produccion_textual(
        cur,
        id_evaluacion=id_evaluacion,
        componente_evaluado=componente,
        texto_original=texto_original,
        calificacion_componente=calificacion_componente,
        fecha_ocr_procesado=fecha,
    )

    texto_anonimizado, _meta = anonimizar(texto_original)
    oraciones = segmentar(texto_anonimizado)
    if not oraciones:
        return id_produccion, 0

    vectores = generar(oraciones)
    payloads = [
        {
            "id_produccion": id_produccion,
            "id_estudiante_anonimizado": id_estudiante_anonimizado,
            "componente_evaluado": componente,
            "numero_oracion": idx,
            "fecha_ocr_procesado": fecha.isoformat(),
            "periodo_academico": periodo_academico,
            "calificacion_componente": calificacion_componente,
            "estado_validacion": ESTADO_VALIDACION_DEFAULT,
            "texto": oracion,
            "largo_palabras": len(oracion.split()),
        }
        for idx, oracion in enumerate(oraciones)
    ]
    indexar_lote(vectores, payloads)

    return id_produccion, len(oraciones)
