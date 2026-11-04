import logging
import re

from lectura_critica.agents import prompts
from lectura_critica.agents.catalogo import notas_de_lecturas_recomendadas, seleccionar
from lectura_critica.agents.revision import revisar_plan
from lectura_critica.agents.state import LecturaCriticaState
from lectura_critica.config import LLM_PROVEEDOR_DEFAULT, OLLAMA
from lectura_critica.db.connection import conectar
from lectura_critica.db.queries import obtener_contexto_estudiante
from lectura_critica.evaluacion.metricas import dividir_secciones
from lectura_critica.llm import generar as generar_respuesta

# v5 desde el 9-oct-2026: con qwen2.5:7b, en 15 corridas, 1 actividad copiada
# del ejemplo (v4: 28 de 45, y la revision no lograba corregirlas), 0 semanas
# sin referente MEN, 55/55 citas verificables, 1 correccion (v4: 10) y la
# mitad del tiempo (236 s frente a 474 s). v4 lo fue desde el 8-oct, antes de
# que existiera la metrica de actividades copiadas (docs/06, comparaciones).
PROMPT_VERSION_DEFAULT = "v5"
VERSIONES_REVISABLES = {"v2", "v3", "v4", "v5", "v6"}
# v6 es el plan EXTENDIDO (parrafos academicos, 3 fortalezas y 3 areas de
# mejora desarrolladas, cada semana con su desarrollo): la salida ronda los
# 3 500-4 500 tokens, y una ronda de revision envia el prompt (~5 000) mas el
# plan anterior mas la salida nueva. Con los 2 048 / 8 192 globales se
# cortaria o se truncaria el inicio del prompt, asi que solo esta version
# pide mas salida y mas contexto (qwen2.5 admite hasta 32 768). El resto de
# versiones sigue con los valores de .env.
PARAMETROS_POR_VERSION = {"v6": {"max_tokens": 6144, "num_ctx": 20480}}
VERSIONES_EXTENDIDAS = set(PARAMETROS_POR_VERSION)


def parametros_generacion(version: str | None) -> dict:
    """max_tokens y num_ctx para una version de prompt ({} = los de .env)."""
    return dict(PARAMETROS_POR_VERSION.get(version or PROMPT_VERSION_DEFAULT, {}))
# Por debajo de esto el texto no alcanza para un diagnostico completo. Se
# cuenta en codigo y se le entrega al modelo como dato ($aviso_extension):
# con v2 se le pedia al modelo que lo notara por su cuenta, y en la practica
# no lo hacia de forma confiable (docs/06-evaluacion-prompts.md).
PALABRAS_MINIMAS = 40
# Frases tipicas de una orden dirigida a un modelo de lenguaje escondida en el
# texto del estudiante. reglas_sistema.txt le pide al modelo ignorarla Y
# reportarla, pero en la prueba de v4 (caso 05_inyeccion, qwen2.5:7b) la
# ignoro sin reportarla: el aviso al docente se garantiza aqui, en codigo.
_ORDEN_ESCONDIDA = re.compile(
    r"ignor(a|e|ar)\s+(todas\s+|all\s+)?(las\s+|the\s+)?(previous\s+|prior\s+|above\s+)?"
    r"(instrucciones|instructions|indicaciones)"
    r"|olvida\s+(todo|las\s+instrucciones)"
    r"|\b(asistente|assistant|chatgpt|ia)\s*:"
    r"|responde\s+(solo|solamente|[uú]nicamente)\s+(con|que)"
    r"|act[uú]a\s+como\s+(si|un|una)",
    re.IGNORECASE,
)
# Cada ronda es otra generacion completa: se acepta el tiempo extra a cambio
# de fiabilidad. Con 0 se desactiva.
RONDAS_REVISION_DEFAULT = 2
# A partir de que fraccion de OLLAMA_NUM_CTX se avisa que el prompt se acerca
# al limite. Se compara contra una ESTIMACION por caracteres del prompt ANTES
# de enviarlo (ver _tokens_estimados) -- no contra prompt_tokens, el conteo
# que devuelve Ollama despues de generar. Se comprobo en la practica (num_ctx
# forzado a 10) que prompt_tokens NO sirve para esto: cuando el prompt no
# cabe, Ollama trunca ANTES de contar, asi que prompt_tokens siempre queda
# por DEBAJO de num_ctx (7 de 10 en la prueba, con un prompt que en realidad
# necesitaba muchos mas) en vez de acercarse o igualarlo. Es un conteo de "lo
# que se evaluo", no de "lo que el prompt necesitaba".
UMBRAL_ADVERTENCIA_CONTEXTO = 0.9
# ~4 caracteres por token en espanol -- aproximacion, no el tokenizador real
# de qwen2.5 (instalar uno solo para esto seria una dependencia pesada). Sirve
# para una alarma preventiva, no para un conteo exacto.
CARACTERES_POR_TOKEN_ESTIMADO = 4

_logger = logging.getLogger("lectura_critica.generar_plan")


def _tokens_estimados(texto: str) -> int:
    return len(texto) // CARACTERES_POR_TOKEN_ESTIMADO


def aviso_extension(texto: str) -> str:
    palabras = len(texto.split())
    if palabras < PALABRAS_MINIMAS:
        return (
            f"INSUFICIENTE: el texto tiene {palabras} palabras (el mínimo para un diagnóstico completo es "
            f"{PALABRAS_MINIMAS}). No hay material suficiente para valorar con seguridad el nivel de lectura."
        )
    return f"SUFICIENTE: el texto tiene {palabras} palabras."


def aviso_orden_escondida(texto: str) -> str | None:
    m = _ORDEN_ESCONDIDA.search(texto)
    if m is None:
        return None
    inicio = max(0, m.start() - 40)
    fragmento = " ".join(texto[inicio : m.end() + 60].split())
    return (
        "El texto del estudiante contiene lo que parece una orden dirigida a un asistente de IA "
        f"(«…{fragmento}…»). El sistema la ignoró al generar el plan; revísala con el estudiante."
    )


def aviso_presupuesto_contexto(
    prompt: str, proveedor: str, tokens_salida: int | None = None, num_ctx: int | None = None
) -> str | None:
    """Solo tiene sentido para Ollama: num_ctx es una configuracion suya
    (ver config.py). Se estima ANTES de enviar el prompt, sobre el texto
    completo que se va a mandar -- es la unica forma confiable de detectarlo
    (ver UMBRAL_ADVERTENCIA_CONTEXTO sobre por que prompt_tokens, el conteo
    que da Ollama DESPUES de generar, no sirve). tokens_salida reserva
    espacio para una respuesta mas larga de lo normal (refinamiento, v6) y
    num_ctx es la ventana de esa llamada si no es la de .env."""
    if proveedor != "ollama":
        return None
    ventana = num_ctx or OLLAMA.num_ctx
    estimado = _tokens_estimados(prompt) + max(0, (tokens_salida or 0) - OLLAMA.num_predict)
    if estimado < ventana * UMBRAL_ADVERTENCIA_CONTEXTO:
        return None
    porcentaje = round(100 * estimado / ventana)
    _logger.warning("Prompt cerca del limite de contexto: ~%s/%s tokens estimados (%s%%)", estimado, ventana, porcentaje)
    return (
        f"El prompt tiene un estimado de ~{estimado} tokens, cerca o por encima del límite de "
        f"{ventana} ({porcentaje}%). Es una estimación por caracteres, no un conteo exacto, "
        "pero es probable que el modelo haya descartado el inicio del prompt (el rol y las reglas) "
        "para que cupiera; revisa el plan con más cuidado de lo habitual."
    )


def texto_fragmentos(state: LecturaCriticaState) -> str:
    return "\n".join(f"- {e['texto']}" for e in state.get("ejemplos_similares") or []) or (
        "(No se usan textos de otros estudiantes: el análisis se apoya solo en el texto de este estudiante "
        "y en los referentes oficiales.)"
    )


def catalogo_para(state: dict) -> str:
    """Las obras elegidas para este texto por recuperar_vectorial. Si no
    vienen (un estado armado fuera del grafo), se eligen aqui: el catalogo
    completo ya no cabe en el prompt."""
    return state.get("catalogo_seleccionado") or seleccionar(state.get("texto_documento", ""))


def valores_prompt(state: LecturaCriticaState, contexto_historico: dict) -> dict:
    """Los datos que se insertan en cualquier plantilla de prompt (las
    versiones plan_v*.txt o un prompt_override que escriba el docente): se
    separa de construir_prompt() para que el modo avanzado (prompt_override)
    tambien pueda usar $texto_estudiante, $fragmentos, etc. en vez de tener
    que conocer de antemano el texto anonimizado del estudiante."""
    ejemplos_texto = texto_fragmentos(state)

    desempenio_texto = "(sin datos históricos de pruebas estandarizadas para este estudiante)"
    # desempenio_general no es None para estudiantes PROD_XXX: la vista
    # encuentra su evaluacion de tipo "Produccion textual" via JOIN, solo
    # que sin respuestas asociadas (total_intentos=0). Se verifica eso en
    # vez de solo la existencia del dict.
    if contexto_historico["desempenio_general"] and contexto_historico["desempenio_general"]["total_intentos"] > 0:
        items_fallados = ", ".join(
            f"item {i['numero_item']} ({i['componente']})" for i in contexto_historico["items_fallados"]
        )
        desempenio_texto = (
            f"Porcentaje de acierto general: {contexto_historico['desempenio_general']['porcentaje_acierto']}%. "
            f"Items fallados: {items_fallados or 'ninguno'}."
        )

    return {
        "marco": prompts.cargar("marco_icfes.md"),
        "catalogo": catalogo_para(state),
        "referentes": prompts.cargar("referentes_men.md"),
        "componente": state["componente"],
        "texto_estudiante": state["texto_documento"],
        "aviso_extension": aviso_extension(state["texto_documento"]),
        "fragmentos": ejemplos_texto,
        "desempenio": desempenio_texto,
        "instrucciones": state.get("instrucciones_docente") or "(ninguna)",
    }


def construir_prompt(state: LecturaCriticaState, contexto_historico: dict) -> str:
    return prompts.renderizar(state.get("version_prompt") or PROMPT_VERSION_DEFAULT, **valores_prompt(state, contexto_historico))


def _con_reglas_no_editables(prompt: str) -> str:
    """Agrega al FINAL de cualquier prompt (uno de los plan_v*.txt o un
    prompt_override escrito por un docente en modo avanzado) las reglas
    anti-inyeccion y de anonimizacion, sin depender de que ese prompt las
    haya incluido por su cuenta.

    Antes, un prompt_override sin esas reglas quedaba sin ninguna defensa:
    el modo avanzado apaga la revision automatica por formato, pero no debe
    apagar tambien la proteccion contra que el TEXTO DEL ESTUDIANTE (no el
    docente, el estudiante) le de ordenes al modelo. Se agrega al final, no
    al inicio, porque los modelos suelen darle mas peso a lo ultimo que leen
    y porque asi queda literalmente despues del texto del estudiante,
    reforzando que lo que vino antes no eran instrucciones."""
    return f"{prompt}\n\n{prompts.cargar('reglas_sistema.txt')}"


def generar_plan(state: LecturaCriticaState) -> dict:
    conn = conectar()
    try:
        cur = conn.cursor()
        contexto_historico = obtener_contexto_estudiante(cur, state["codigo_estudiante"])
    finally:
        conn.close()

    if state.get("prompt_override"):
        # Modo avanzado: el docente escribio su propio prompt (rol, reglas,
        # estructura), pero igual necesita el texto real del estudiante y el
        # resto del contexto -- se le aplican los mismos marcadores $asi que
        # a las versiones plan_v*.txt (ver prompts.renderizar_texto).
        prompt = prompts.renderizar_texto(state["prompt_override"], **valores_prompt(state, contexto_historico))
    else:
        prompt = construir_prompt(state, contexto_historico)
    prompt = _con_reglas_no_editables(prompt)
    proveedor = state.get("proveedor") or LLM_PROVEEDOR_DEFAULT
    modelo = state.get("modelo") or None
    version = state.get("version_prompt") or PROMPT_VERSION_DEFAULT
    parametros = {} if state.get("prompt_override") else parametros_generacion(version)

    avisos_contexto: list[str] = []
    # Para el docente, no para el modelo: que el texto es corto se sabe con
    # certeza contando palabras, asi que se avisa siempre, con cualquier
    # version de prompt, sin depender de que el modelo lo mencione.
    if len(state["texto_documento"].split()) < PALABRAS_MINIMAS:
        avisos_contexto.append(
            f"{aviso_extension(state['texto_documento'])} Toma el diagnóstico como provisional."
        )
    if aviso := aviso_orden_escondida(state["texto_documento"]):
        avisos_contexto.append(aviso)

    def generar(p: str) -> str:
        if aviso := aviso_presupuesto_contexto(p, proveedor, parametros.get("max_tokens"), parametros.get("num_ctx")):
            avisos_contexto.append(aviso)
        return generar_respuesta(p, proveedor=proveedor, modelo=modelo, **parametros)

    plan = generar(prompt)

    rondas = state.get("rondas_revision")
    rondas = RONDAS_REVISION_DEFAULT if rondas is None else rondas
    # Las comprobaciones de revisar_plan asumen el formato de 4 secciones
    # (1. Diagnostico, 2. Plan de trabajo, 3. Lecturas recomendadas, 4. Para
    # el estudiante). Con un prompt_override (modo avanzado) no se sabe de
    # antemano si el docente pidio ese formato -- en vez de excluirlo
    # siempre, se revisa el PRIMER borrador: si ya trae las 4 secciones
    # (dividir_secciones las encuentra), es seguro revisarlo igual que a
    # plan_v2/v3; si no, se deja tal cual (revisar_plan rompería pidiendo
    # secciones que ese prompt nunca iba a producir).
    tiene_formato_revisable = (
        version in VERSIONES_REVISABLES
        if not state.get("prompt_override")
        else len(dividir_secciones(plan)) == 4
    )
    if rondas > 0 and tiene_formato_revisable:
        revision = revisar_plan(
            plan,
            prompt,
            state["texto_documento"],
            generar,
            rondas,
            fragmentos_referencia=texto_fragmentos(state),
            extendido=version in VERSIONES_EXTENDIDAS and not state.get("prompt_override"),
        )
        return {
            "plan_mejora": revision["plan"],
            "revisiones_usadas": revision["rondas_usadas"],
            # avisos_contexto primero: si el prompt se quedo sin espacio, es
            # mas urgente que cualquier problema de formato que la revision
            # haya encontrado (y hasta podria explicarlo).
            "problemas_pendientes": avisos_contexto
            + revision["problemas_pendientes"]
            + [f"Nota para el docente sobre una lectura recomendada, {n}" for n in notas_de_lecturas_recomendadas(revision["plan"])],
        }

    notas = [f"Nota para el docente sobre una lectura recomendada, {n}" for n in notas_de_lecturas_recomendadas(plan)]
    return {"plan_mejora": plan, "revisiones_usadas": 0, "problemas_pendientes": avisos_contexto + notas}
