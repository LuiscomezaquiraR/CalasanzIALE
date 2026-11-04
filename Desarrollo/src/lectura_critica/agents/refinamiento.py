"""Refinamiento conversacional del plan: despues del analisis, el docente
puede seguir escribiendo en el chat ("amplia el diagnostico", "usa mas
parrafos", "agrega una actividad de oralidad") y el plan se reescribe.

Va fuera del grafo de LangGraph a proposito: no hay que volver a leer el
documento ni a buscar en Qdrant, solo reescribir con el mismo texto del
estudiante. El prompt (refinamiento_v1.txt) es mas corto que plan_v4 --sin
el ejemplo few-shot ni los fragmentos de otros estudiantes-- para dejar
espacio de contexto a un plan mas largo y no invitar a copiar del ejemplo.

La verificacion despues de reescribir es SOLO de fidelidad
(revision.analizar con solo_fidelidad=True): el docente puede pedir otra
extension u organizacion, pero no que el plan cite cosas que el estudiante
no escribio o recomiende libros fuera del catalogo.
"""

from lectura_critica.agents import prompts
from lectura_critica.agents.catalogo import notas_de_lecturas_recomendadas
from lectura_critica.agents.nodes.generar_plan import (
    RONDAS_REVISION_DEFAULT,
    _con_reglas_no_editables,
    aviso_presupuesto_contexto,
    catalogo_para,
    parametros_generacion,
    texto_fragmentos,
)
from lectura_critica.agents.revision import revisar_plan
from lectura_critica.config import LLM_PROVEEDOR_DEFAULT
from lectura_critica.evaluacion.metricas import dividir_secciones
from lectura_critica.llm import generar as generar_respuesta

# Un plan ampliado puede pasar de los 2048 tokens de OLLAMA_NUM_PREDICT. Con
# este prompt (~3500 tokens) mas 3072 de salida se queda dentro de los 8192
# de OLLAMA_NUM_CTX; aviso_presupuesto_contexto avisa si no.
TOKENS_SALIDA_REFINAMIENTO = 3072

AVISO_SIN_FORMATO = (
    "El plan ajustado no conserva las cuatro secciones del formato, así que sus citas no se pudieron "
    "verificar automáticamente: revísalas a mano antes de usarlo."
)


def construir_prompt_refinamiento(estado: dict, plan_actual: str, pedido: str) -> str:
    return _con_reglas_no_editables(
        prompts.renderizar_archivo(
            "refinamiento_v1.txt",
            marco=prompts.cargar("marco_icfes.md"),
            catalogo=catalogo_para(estado),
            referentes=prompts.cargar("referentes_men.md"),
            componente=estado["componente"],
            texto_estudiante=estado["texto_documento"],
            plan_actual=plan_actual,
            pedido=pedido,
        )
    )


def refinar_plan(
    estado: dict,
    plan_actual: str,
    pedido: str,
    proveedor: str | None = None,
    modelo: str | None = None,
    rondas: int = RONDAS_REVISION_DEFAULT,
) -> dict:
    """estado: lo que devolvio el grafo para ese documento (texto_documento,
    componente, ejemplos_similares). Devuelve el plan nuevo, las rondas de
    correccion usadas y los problemas que quedaron pendientes."""
    proveedor = proveedor or LLM_PROVEEDOR_DEFAULT
    prompt = construir_prompt_refinamiento(estado, plan_actual, pedido)
    avisos: list[str] = []
    # Un plan extendido (v6) no cabe en TOKENS_SALIDA_REFINAMIENTO: se usan
    # la salida y la ventana de su version (generar_plan.parametros_generacion).
    parametros = parametros_generacion(estado.get("version_prompt"))
    max_tokens = max(TOKENS_SALIDA_REFINAMIENTO, parametros.get("max_tokens", 0))
    num_ctx = parametros.get("num_ctx")

    def generar(p: str) -> str:
        aviso = aviso_presupuesto_contexto(p, proveedor, max_tokens, num_ctx)
        if aviso and aviso not in avisos:
            avisos.append(aviso)
        return generar_respuesta(p, proveedor=proveedor, modelo=modelo, max_tokens=max_tokens, num_ctx=num_ctx)

    plan = generar(prompt)
    if len(dividir_secciones(plan)) != 4:
        return {"plan": plan, "rondas": 0, "problemas_pendientes": avisos + [AVISO_SIN_FORMATO]}

    revision = revisar_plan(
        plan,
        prompt,
        estado["texto_documento"],
        generar,
        rondas,
        fragmentos_referencia=texto_fragmentos(estado),
        solo_fidelidad=True,
    )
    return {
        "plan": revision["plan"],
        "rondas": revision["rondas_usadas"],
        "problemas_pendientes": avisos
        + revision["problemas_pendientes"]
        + [f"Nota para el docente sobre una lectura recomendada, {n}" for n in notas_de_lecturas_recomendadas(revision["plan"])],
    }
