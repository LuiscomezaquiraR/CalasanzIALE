from lectura_critica.agents.state import LecturaCriticaState
from lectura_critica.ingest.document_pipeline import anonimizar, extraer_texto, segmentar


def leer_documento(state: LecturaCriticaState) -> dict:
    texto = extraer_texto(state["ruta_documento"])
    texto_anonimizado, _metadatos = anonimizar(texto)
    oraciones = segmentar(texto_anonimizado)

    return {
        "texto_documento": texto_anonimizado,
        "oraciones_documento": oraciones,
    }
