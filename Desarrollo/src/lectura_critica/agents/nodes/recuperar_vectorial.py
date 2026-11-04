from lectura_critica.agents.catalogo import seleccionar
from lectura_critica.agents.state import LecturaCriticaState
from lectura_critica.rag.retriever import buscar_ejemplos

LIMITE_FINAL = 5
# Desde el 15-oct-2026 (decision del proyecto) el agente NO usa fragmentos de
# textos de otros estudiantes como referencia: en la practica el modelo llego
# a citarlos como si fueran del estudiante evaluado (docs/06), un error en el
# analisis que ninguna regla del prompt elimino del todo. El soporte del
# analisis es teorico y oficial (referentes teoricos en el RAG, marco ICFES,
# MEN). Las producciones se siguen indexando (aprendizaje continuo) por si
# mas adelante se usan para analisis agregados; con True se vuelve al
# comportamiento anterior.
USAR_EJEMPLOS_DE_ESTUDIANTES = False


def recuperar_vectorial(state: LecturaCriticaState) -> dict:
    # La seleccion del catalogo se hace aqui porque este nodo ya tiene
    # cargado el modelo de embeddings (agents/catalogo.py).
    catalogo = seleccionar(state.get("texto_documento", ""))
    if not USAR_EJEMPLOS_DE_ESTUDIANTES:
        return {"ejemplos_similares": [], "catalogo_seleccionado": catalogo}

    mejores_por_texto: dict[str, dict] = {}
    # Con el aprendizaje continuo (ingest/aprendizaje.py) el documento que se
    # analiza puede estar ya en el corpus (p. ej. el docente lo sube otra
    # vez). Sus propias oraciones no son "ejemplos de otro estudiante": si se
    # colaran, el modelo las recibiria como referencias ajenas.
    propias = set(state["oraciones_documento"])

    for oracion in state["oraciones_documento"]:
        for ejemplo in buscar_ejemplos(oracion, state["componente"]):
            texto = ejemplo["texto"]
            if texto in propias:
                continue
            actual = mejores_por_texto.get(texto)
            if actual is None or ejemplo["relevancia"] > actual["relevancia"]:
                mejores_por_texto[texto] = ejemplo

    ejemplos_ordenados = sorted(mejores_por_texto.values(), key=lambda e: e["relevancia"], reverse=True)
    return {"ejemplos_similares": ejemplos_ordenados[:LIMITE_FINAL], "catalogo_seleccionado": catalogo}
