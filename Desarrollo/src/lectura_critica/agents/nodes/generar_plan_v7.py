"""Plan con la cadena de agentes v7 (agents/cadena_v7.py). El nodo
generar_plan del grafo la ejecuta siempre, salvo en el modo avanzado
(prompt_override). Funciona con Ollama y con los proveedores en la nube: cada
uno recibe el esquema JSON de la etapa por su salida estructurada nativa.
"""

from lectura_critica.agents.cadena_v7 import SEMANAS_DEFAULT, CadenaV7
from lectura_critica.agents.catalogo import notas_de_lecturas_recomendadas
from lectura_critica.agents.nodes.generar_plan import (
    PALABRAS_MINIMAS,
    aviso_extension,
    aviso_orden_escondida,
    catalogo_para,
)
from lectura_critica.agents.state import LecturaCriticaState
from lectura_critica.config import LLM_PROVEEDOR_DEFAULT
from lectura_critica.evaluacion.metricas import evaluar_plan
from lectura_critica.llm import PROVEEDORES_NUBE, Presupuesto
from lectura_critica.llm import generar as generar_respuesta


def _notificador():
    """Envia el avance de cada agente al frontend (stream_mode="custom" de
    LangGraph). Fuera de una ejecucion del grafo (pruebas, scripts) no hace nada."""
    try:
        from langgraph.config import get_stream_writer

        escribir = get_stream_writer()
    except Exception:
        return lambda _mensaje: None
    return lambda mensaje: escribir({"progreso": mensaje})


def crear_cadena(proveedor: str | None, modelo: str | None, instrucciones: str = "", notificar=None) -> CadenaV7:
    proveedor = proveedor or LLM_PROVEEDOR_DEFAULT
    # Cada cadena (un plan, o un ajuste desde el chat) tiene su propio limite
    # de tokens en la nube: LLM_NUBE_LIMITE_TOKENS_PLAN (llm/uso.py).
    presupuesto = Presupuesto() if proveedor in PROVEEDORES_NUBE else None

    def llm(prompt: str, esquema: dict, max_tokens: int) -> str:
        return generar_respuesta(
            prompt, proveedor=proveedor, modelo=modelo, max_tokens=max_tokens, formato=esquema, presupuesto=presupuesto
        )

    from lectura_critica.rag.actividades import buscar_seguro

    return CadenaV7(
        llm, notificar=notificar or (lambda _m: None), instrucciones=instrucciones, buscar_actividades=buscar_seguro
    )


def avisos_para_el_docente(texto: str, plan: str, pendientes: list[str]) -> list[str]:
    avisos = []
    if len(texto.split()) < PALABRAS_MINIMAS:
        avisos.append(f"{aviso_extension(texto)} Toma el diagnóstico como provisional.")
    if aviso := aviso_orden_escondida(texto):
        avisos.append(aviso)
    m = evaluar_plan(plan, texto)
    avisos += [f"Cita no verificable: «{c}»" for c in m["citas_no_verificables"]]
    avisos += [f"Fuente no permitida: {f}" for f in m["fuentes_no_permitidas"]]
    avisos += pendientes
    avisos += [f"Nota para el docente sobre una lectura recomendada, {n}" for n in notas_de_lecturas_recomendadas(plan)]
    return avisos


def generar_plan_v7(state: LecturaCriticaState) -> dict:
    cadena = crear_cadena(
        state.get("proveedor"), state.get("modelo") or None, state.get("instrucciones_docente") or "", _notificador()
    )
    resultado = cadena.ejecutar(
        state["texto_documento"],
        state["oraciones_documento"],
        catalogo_para(state),
        state.get("semanas") or SEMANAS_DEFAULT,
    )
    return {
        "plan_mejora": resultado["plan"],
        "revisiones_usadas": 0,
        "problemas_pendientes": avisos_para_el_docente(state["texto_documento"], resultado["plan"], resultado["pendientes"]),
        "plan_v7": resultado["artefactos"],
    }
