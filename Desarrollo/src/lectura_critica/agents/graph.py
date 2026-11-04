from langgraph.graph import END, StateGraph

from lectura_critica.agents.nodes.generar_plan import generar_plan as generar_plan_con_prompt
from lectura_critica.agents.nodes.generar_plan_v7 import generar_plan_v7
from lectura_critica.agents.nodes.leer_documento import leer_documento
from lectura_critica.agents.nodes.recuperar_vectorial import recuperar_vectorial
from lectura_critica.agents.state import LecturaCriticaState

# Versiones de prompt que se generan con la cadena de agentes (v7). Las de un
# solo prompt (v1-v6) ya no estan en el flujo de la aplicacion: se conservan
# para reproducir la evaluacion (scripts/comparar_modelos.py, docs/06).
VERSIONES_EN_CADENA = {"v7"}


def generar_plan(state: LecturaCriticaState) -> dict:
    """Unico nodo de generacion (desde el 15-oct-2026): la cadena de agentes
    del plan extendido v7 (agents/cadena_v7.py). Antes hubo dos nodos casi
    iguales (plan breve v5 y plan extendido); se unificaron por decision del
    proyecto. El modo avanzado del frontend (un prompt escrito por el
    docente) no encaja en una cadena de prompts y sigue usando la generacion
    de un solo prompt, solo en ese caso."""
    if state.get("prompt_override"):
        return generar_plan_con_prompt(state)
    return generar_plan_v7(state)


def construir_grafo():
    workflow = StateGraph(LecturaCriticaState)

    workflow.add_node("leer_documento", leer_documento)
    workflow.add_node("recuperar_vectorial", recuperar_vectorial)
    workflow.add_node("generar_plan", generar_plan)

    workflow.set_entry_point("leer_documento")
    workflow.add_edge("leer_documento", "recuperar_vectorial")
    workflow.add_edge("recuperar_vectorial", "generar_plan")
    workflow.add_edge("generar_plan", END)

    return workflow.compile()
