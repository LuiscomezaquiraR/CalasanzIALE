"""G2: grafo de conversacion sobre un plan v7 ya entregado.

El docente escribe lo que quiere y este grafo:

    interpretar_pedido -> [responder | confirmar | ejecutar_operaciones] -> ensamblar

1. interpretar_pedido: un LLM con salida JSON traduce el pedido a 1-3
   operaciones de una lista cerrada (OPERACIONES). Solo clasifica: no
   escribe el plan. Los casos obvios ("hazlo de 10 semanas") los resuelve el
   codigo sin llamar al modelo.
2. Si lo pedido tarda mas de UMBRAL_CONFIRMAR_MINUTOS, el grafo termina sin
   ejecutar y devuelve el estimado: la app pregunta con botones y, si el
   docente confirma, vuelve a llamar con esas operaciones.
3. ejecutar_operaciones: cada operacion llama una etapa de la cadena v7
   (agents/cadena_v7.py), que valida y reintenta como en un plan nuevo.
4. ensamblar: arma el plan, verifica citas y referentes, y separa las
   secciones que cambiaron, para mostrar solo esas.

Antes (hasta el 17-oct-2026) un enrutador por patrones de texto decidia la
etapa; todo lo que no reconocia ("la tercera semana", "¿por que elegiste
esa oracion?") rehacia el plan completo. El docente tiene la ultima palabra
en el diagnostico: reclasificar_punto y cambiar_nivel aceptan su criterio.
"""

import copy
import re
from typing import TypedDict

from langgraph.graph import END, StateGraph

from lectura_critica.agents import prompts
from lectura_critica.agents.cadena_v7 import (
    NIVELES,
    SEMANAS_MAX,
    SEMANAS_MIN,
    CadenaV7,
    _N_SEMANAS,
    _objeto,
    _texto,
    distribuir_semanas,
    obras_del_catalogo,
    palabras,
)
from lectura_critica.evaluacion import metricas

OPERACIONES = (
    "responder",
    "rehacer_semanas",
    "reescribir_punto",
    "reclasificar_punto",
    "cambiar_nivel",
    "reescribir_sintesis",
    "cambiar_lecturas",
    "reescribir_mensaje",
    "cambiar_numero_semanas",
    "ajustar_todas_las_semanas",
    "rehacer_todo",
    "fuera_de_alcance",
)
# Lo que cambia el diagnostico: hay que actualizar la tabla diagnosticos.
CAMBIAN_DIAGNOSTICO = {"reclasificar_punto", "cambiar_nivel", "rehacer_todo"}

# Medido con qwen2.5:7b: un plan v7 (~18 llamadas) tardo de 17 a 47 min.
MINUTOS_POR_LLAMADA = 1.5
LLAMADAS_PLAN_COMPLETO = 18
UMBRAL_CONFIRMAR_MINUTOS = 10
TOKENS_INTERPRETAR = 500
TOKENS_RESPONDER = 600

_SOLO_N_SEMANAS = re.compile(r"^\s*(?:haz(?:lo)?|d[eé]jalo|ponlo|que sea|quiero(?: que sea)?)?\s*(?:de|en|a)?\s*(\d{1,2})\s*semanas\s*[.!]*\s*$", re.IGNORECASE)


def _fortalezas(a: dict) -> list[dict]:
    return [p for p in a["puntos"] if p["tipo"] == "fortaleza"]


def _areas(a: dict) -> list[dict]:
    return [p for p in a["puntos"] if p["tipo"] == "area"]


# ------------------------------------------------------------ interpretar


def resumen_del_plan(a: dict) -> str:
    """Lo que el interprete necesita para resolver "la fortaleza 2" o "la
    tercera semana": numeros y titulos, sin el texto completo. Cada linea
    lleva su rotulo completo ("Area de mejora 2: ..."): con listas numeradas
    sin rotulo, en la primera evaluacion (17-oct) el modelo confundia los
    puntos del diagnostico con las semanas."""
    lineas = [f"Nivel actual: {a.get('afirmacion')} ({NIVELES.get(a.get('afirmacion'), '?')})"]
    lineas += [f"Fortaleza {i}: {p['titulo']}" for i, p in enumerate(_fortalezas(a), start=1)] or ["Fortalezas: ninguna"]
    lineas += [f"Área de mejora {i}: {p['titulo']}" for i, p in enumerate(_areas(a), start=1)]
    lineas += [f"Semana {s['numero']} (de {len(a['semanas'])}): {s['titulo']}" for s in a["semanas"]]
    lineas.append("Lecturas: " + ("; ".join(f"«{l['titulo']}»" for l in a.get("lecturas") or []) or "ninguna"))
    return "\n".join(lineas)


def _operacion(nombre: str, **campos) -> dict:
    return {"operacion": nombre, "semanas": [], "tipo": "ninguno", "numero": 0, "nivel": 0, "n_semanas": 0,
            "instruccion": "", **campos}


def interpretacion_directa(pedido: str) -> list[dict] | None:
    """Sin modelo, solo para lo inequivoco: el pedido entero es "hazlo de N
    semanas". Ahorra la llamada (medio minuto con Ollama)."""
    if m := _SOLO_N_SEMANAS.match(pedido):
        return [_operacion("cambiar_numero_semanas", n_semanas=int(m.group(1)))]
    return None


def esquema_interpretacion() -> dict:
    """Un solo campo "numero" (el punto, el nivel o el total de semanas, segun
    la operacion): con tres campos separados la respuesta era mas larga, y
    en este equipo cada token de salida cuesta."""
    operacion = _objeto(
        {
            "operacion": {"type": "string", "enum": list(OPERACIONES)},
            "semanas": {"type": "array", "items": {"type": "integer"}},
            "tipo": {"type": "string", "enum": ["fortaleza", "area", "ninguno"]},
            "numero": {"type": "integer"},
            **_texto("instruccion"),
        }
    )
    return _objeto({"operaciones": {"type": "array", "items": operacion, "minItems": 1, "maxItems": 3}})


_HABLA_DE_SEMANAS = re.compile(r"semana", re.IGNORECASE)
_NIVEL_EN_PALABRAS = {1: re.compile(r"\bliteral", re.I), 2: re.compile(r"\binferencial", re.I),
                      3: re.compile(r"\bcr[ií]tic[oa]", re.I)}


def _nivel_nombrado(pedido: str) -> int | None:
    """Si el pedido nombra UN solo nivel con palabras, ese es. En la segunda
    evaluacion (17-oct), "nivel literal" salio como 2: el modelo copio el
    numero de un ejemplo del prompt. "inferencial, no critico" nombra dos:
    ahi decide el modelo."""
    nombrados = [n for n, patron in _NIVEL_EN_PALABRAS.items() if patron.search(pedido)]
    return nombrados[0] if len(nombrados) == 1 else None


def _desde_modelo(op: dict) -> dict:
    """Del JSON del modelo (un solo "numero") a la operacion interna."""
    nombre, numero = op.get("operacion"), op.get("numero") or 0
    campos = {"semanas": op.get("semanas") or [], "tipo": op.get("tipo") or "ninguno", "instruccion": op.get("instruccion") or ""}
    if nombre == "cambiar_nivel":
        campos["nivel"] = numero
    elif nombre == "cambiar_numero_semanas":
        campos["n_semanas"] = numero
    elif nombre in ("reescribir_punto", "reclasificar_punto"):
        campos["numero"] = numero
    return _operacion(nombre, **campos)


def _errores_de(op: dict, pedido: str) -> list[str]:
    """Lo que le falta a una operacion tal como la devuelve el modelo."""
    nombre, numero, errores = op.get("operacion"), op.get("numero"), []
    if nombre not in OPERACIONES:
        errores.append(f"«{nombre}» no es una operación posible.")
    if nombre == "rehacer_semanas" and not op.get("semanas"):
        errores.append("rehacer_semanas necesita los números de las semanas en «semanas».")
    # En la primera evaluacion (17-oct), 6 de 6 pedidos sobre una
    # fortaleza o un area salieron como rehacer_semanas.
    if nombre == "rehacer_semanas" and not _HABLA_DE_SEMANAS.search(pedido):
        errores.append(
            "El pedido no menciona ninguna semana: si habla de una fortaleza o un área de mejora, es "
            "reescribir_punto o reclasificar_punto; si es un cambio a todas las actividades, ajustar_todas_las_semanas."
        )
    if nombre in ("reescribir_punto", "reclasificar_punto") and (op.get("tipo") not in ("fortaleza", "area") or not numero):
        errores.append(f"{nombre} necesita «tipo» (fortaleza o area) y «numero».")
    if nombre == "cambiar_nivel" and numero not in (1, 2, 3):
        errores.append("cambiar_nivel necesita «numero» 1, 2 o 3.")
    if nombre == "cambiar_numero_semanas" and not numero:
        errores.append("cambiar_numero_semanas necesita en «numero» el total de semanas.")
    return errores


def interpretar(cadena: CadenaV7, a: dict, pedido: str) -> list[dict]:
    if directa := interpretacion_directa(pedido):
        return directa
    cadena.notificar("Entendiendo tu pedido")

    def validar(obj: dict) -> list[str]:
        ops = obj.get("operaciones") or []
        errores = [] if 1 <= len(ops) <= 3 else ["Deben ser de 1 a 3 operaciones."]
        return errores + [e for op in ops for e in _errores_de(op, pedido)]

    prompt = prompts.renderizar_archivo("v7/interpretar.txt", plan=resumen_del_plan(a), pedido=pedido)
    obj = cadena._pedir("Interpretación del pedido", prompt, esquema_interpretacion(), TOKENS_INTERPRETAR, validar)
    # Lo que el interprete no logro estructurar en sus intentos no se ejecuta
    # ni se muestra como advertencia del plan: se descarta. En la evaluacion
    # del 17-oct, "¿cual de las lecturas es mas corta?" salio como
    # reescribir_punto sin punto, y terminaba en "no existe el area 0"; sin
    # operaciones validas, el docente recibe la ayuda de fuera_de_alcance.
    cadena.pendientes = [p for p in cadena.pendientes if not p.startswith("Interpretación del pedido")]
    ops = [_desde_modelo(op) for op in obj.get("operaciones") or [] if not _errores_de(op, pedido)]
    for op in ops:
        if op["operacion"] == "cambiar_nivel" and (nivel := _nivel_nombrado(pedido)):
            op["nivel"] = nivel
    return ops[:3] or [_operacion("fuera_de_alcance")]


def minutos_estimados(ops: list[dict], a: dict) -> float:
    """Solo cuenta lo que de verdad se va a ejecutar: pedir confirmacion para
    "20 semanas" (fuera de rango) y luego decir "no se puede" seria peor."""
    llamadas = 0
    for op in ops:
        nombre = op["operacion"]
        if nombre == "rehacer_semanas":
            llamadas += len({k for k in op["semanas"] if 1 <= k <= len(a["semanas"])})
        elif nombre == "cambiar_numero_semanas":
            if SEMANAS_MIN <= op["n_semanas"] <= SEMANAS_MAX:
                llamadas += op["n_semanas"] + 1  # semanas + mensaje
        elif nombre == "ajustar_todas_las_semanas":
            llamadas += len(a["semanas"])
        elif nombre == "reclasificar_punto":
            llamadas += 2  # el punto y la sintesis
        elif nombre == "rehacer_todo":
            llamadas += LLAMADAS_PLAN_COMPLETO
        elif nombre != "fuera_de_alcance":
            llamadas += 1
    return llamadas * MINUTOS_POR_LLAMADA


def necesita_confirmar(ops: list[dict], a: dict) -> bool:
    return minutos_estimados(ops, a) > UMBRAL_CONFIRMAR_MINUTOS


def describir(ops: list[dict]) -> str:
    """Para el boton de confirmacion: que se va a hacer, en palabras del docente."""
    partes = []
    for op in ops:
        n = op["operacion"]
        partes.append(
            {
                "rehacer_semanas": f"rehacer {'la semana' if len(op['semanas']) == 1 else 'las semanas'} "
                + ", ".join(str(s) for s in sorted(set(op["semanas"]))),
                "cambiar_numero_semanas": f"rediseñar el plan de trabajo con {op['n_semanas']} semanas",
                "ajustar_todas_las_semanas": "rehacer todas las semanas",
                "rehacer_todo": "rehacer el plan completo",
                "reclasificar_punto": f"cambiar {'la fortaleza' if op['tipo'] == 'fortaleza' else 'el área de mejora'} {op['numero']} de categoría",
                "reescribir_punto": f"reescribir {'la fortaleza' if op['tipo'] == 'fortaleza' else 'el área de mejora'} {op['numero']}",
                "cambiar_nivel": f"cambiar el nivel a {NIVELES.get(op['nivel'], '?')}",
                "reescribir_sintesis": "reescribir la síntesis",
                "cambiar_lecturas": "elegir otras lecturas",
                "reescribir_mensaje": "reescribir el mensaje al estudiante",
                "responder": "responder tu pregunta",
            }.get(n, n)
        )
    return "; ".join(partes)


# --------------------------------------------------------------- responder


def contexto_para_responder(a: dict) -> str:
    lineas = [f"Nivel: {a.get('afirmacion')} ({NIVELES.get(a.get('afirmacion'), '?')}). Síntesis: {a['sintesis']}"]
    for tipo, puntos in (("Fortaleza", _fortalezas(a)), ("Área de mejora", _areas(a))):
        for i, p in enumerate(puntos, start=1):
            cita = f" Frase del estudiante: «{p['cita']}»." if p.get("cita") else " (Sin frase: es algo que falta en el texto.)"
            lineas.append(f"{tipo} {i}: {p['titulo']}.{cita} Evidencia del marco: {p['evidencia']}. Razón de la elección: {p['razon']}")
    for s in a["semanas"]:
        lineas.append(f"Semana {s['numero']}: {s['titulo']}. {s['proposito']}")
    for l in a.get("lecturas") or []:
        lineas.append(f"Lectura: «{l['titulo']}», {l['autor']}: {l['razon']}")
    return "\n".join(lineas)


def responder(cadena: CadenaV7, a: dict, pregunta: str) -> str:
    cadena.notificar("Preparando la respuesta")
    texto_plan = CadenaV7.ensamblar(a)
    citables = " ".join(a.get("oraciones") or []) + " " + texto_plan

    def validar(obj: dict) -> list[str]:
        r = obj.get("respuesta", "")
        errores = [f"Citaste {f}, que no está en el plan." for f in metricas.fuentes_no_permitidas(r)]
        errores += [f"La frase «{c}» no está en el texto del estudiante ni en el plan; cópiala exacta o no la cites."
                    for c in re.findall(r"«([^»]{8,})»", r) if c not in citables]
        if not 20 <= palabras(r) <= 200:
            errores.append("La respuesta debe tener entre 40 y 150 palabras.")
        return errores

    prompt = prompts.renderizar_archivo("v7/responder.txt", plan=contexto_para_responder(a), pregunta=pregunta)
    obj = cadena._pedir("Respuesta al docente", prompt, _objeto(_texto("respuesta")), TOKENS_RESPONDER, validar)
    return obj.get("respuesta", "").strip()


# ---------------------------------------------------------------- ejecutar


def ejecutar(cadena: CadenaV7, artefactos: dict, ops: list[dict], pedido: str = "") -> dict:
    """Aplica las operaciones sobre una copia de los artefactos. Devuelve los
    artefactos nuevos, lo que cambio (para mostrar solo eso), avisos para el
    docente (p. ej. "no existe la semana 9") y la respuesta, si se pregunto."""
    a = copy.deepcopy(artefactos)
    # Los planes de antes del 17-oct-2026 no guardaban el tipo: eran comentarios.
    cadena.tipo_produccion = (a.get("tipo_produccion") or {}).get("tipo", cadena.tipo_produccion)
    obras = obras_del_catalogo(a["catalogo"])
    cambios: list[tuple] = []
    avisos: list[str] = []
    respuesta = ""

    for op in ops:
        nombre, instruccion = op["operacion"], op["instruccion"]
        if nombre == "responder":
            respuesta = responder(cadena, a, pedido or op["instruccion"] or "Explica el plan.")

        elif nombre == "rehacer_semanas":
            total = len(a["semanas"])
            for k in sorted(set(op["semanas"])):
                if not 1 <= k <= total:
                    avisos.append(f"El plan tiene {total} semanas; no existe la semana {k}.")
                    continue
                cadena.notificar(f"Rehaciendo la semana {k}")
                guia = distribuir_semanas(total, len(_areas(a)))[k - 1]
                otras = [s for s in a["semanas"] if s["numero"] != k]
                nueva = cadena.desarrollar_semana(guia, total, _areas(a), obras, otras, instruccion)
                a["semanas"] = [nueva if s["numero"] == k else s for s in a["semanas"]]
                cambios.append(("semana", k))

        elif nombre in ("reescribir_punto", "reclasificar_punto"):
            del_tipo = _fortalezas(a) if op["tipo"] == "fortaleza" else _areas(a)
            k = op["numero"]
            if not 1 <= k <= len(del_tipo):
                avisos.append(f"No existe {'la fortaleza' if op['tipo'] == 'fortaleza' else 'el área de mejora'} {k}.")
                continue
            viejo = del_tipo[k - 1]
            tipo_nuevo = viejo["tipo"]
            pedido = instruccion
            if nombre == "reclasificar_punto":
                # El docente tiene la ultima palabra: el punto cambia de categoria.
                tipo_nuevo = "area" if viejo["tipo"] == "fortaleza" else "fortaleza"
                pedido = (
                    f"El docente revisó el diagnóstico y determinó que esto es {'una fortaleza' if tipo_nuevo == 'fortaleza' else 'un área de mejora'}"
                    f" del estudiante. {instruccion}"
                ).strip()
            otros = [p for p in a["puntos"] if p is not viejo]
            eleccion = {"oracion": viejo["oracion"], "evidencia": viejo["evidencia"], "razon": viejo["razon"]}
            nuevo = cadena.redactar_punto(tipo_nuevo, eleccion, a["oraciones"], otros, pedido)
            if nombre == "reescribir_punto":
                a["puntos"] = [nuevo if p is viejo else p for p in a["puntos"]]
                cambios.append((tipo_nuevo, k))
            else:
                # va al final de su nueva categoria
                a["puntos"] = [p for p in a["puntos"] if p is not viejo] + [nuevo]
                cambios.append((tipo_nuevo, len(_fortalezas(a)) if tipo_nuevo == "fortaleza" else len(_areas(a))))
                s = cadena.sintetizar(a["puntos"], a["aviso_extension"], "Una fortaleza o un área cambió de categoría por decisión del docente.")
                a["sintesis"], a["afirmacion"] = s.get("sintesis", "").strip(), s.get("afirmacion")
                cambios.append(("sintesis",))
                if viejo["tipo"] == "area" or tipo_nuevo == "area":
                    avisos.append(
                        "Las semanas se diseñaron con las áreas de mejora anteriores. Si quieres que reflejen el cambio, "
                        "escribe «rehaz las semanas»."
                    )

        elif nombre == "cambiar_nivel":
            nivel = op["nivel"]
            pedido = (
                f"El docente determinó que el nivel del estudiante es {nivel} ({NIVELES[nivel]}). La síntesis debe sostener "
                f"ese nivel con la evidencia del análisis. {instruccion}"
            ).strip()
            s = cadena.sintetizar(a["puntos"], a["aviso_extension"], pedido)
            a["sintesis"], a["afirmacion"] = s.get("sintesis", "").strip(), nivel
            if NIVELES[nivel] not in a["sintesis"].lower():
                avisos.append(f"Revisa que la síntesis hable del nivel {NIVELES[nivel]}, como indicaste.")
            cambios.append(("sintesis",))

        elif nombre == "reescribir_sintesis":
            s = cadena.sintetizar(a["puntos"], a["aviso_extension"], instruccion)
            a["sintesis"], a["afirmacion"] = s.get("sintesis", "").strip(), s.get("afirmacion")
            cambios.append(("sintesis",))

        elif nombre == "cambiar_lecturas":
            a["lecturas"] = cadena.curar_lecturas(_areas(a), obras, instruccion)
            cambios.append(("lecturas",))

        elif nombre == "reescribir_mensaje":
            a["mensaje"] = cadena.escribir_mensaje(_fortalezas(a), _areas(a), a["semanas"], instruccion)
            cambios.append(("mensaje",))

        elif nombre in ("cambiar_numero_semanas", "ajustar_todas_las_semanas"):
            n = op["n_semanas"] if nombre == "cambiar_numero_semanas" else len(a["semanas"])
            if not SEMANAS_MIN <= n <= SEMANAS_MAX:
                avisos.append(f"El plan admite de {SEMANAS_MIN} a {SEMANAS_MAX} semanas; no se cambió.")
                continue
            a["semanas"] = cadena.disenar_semanas(n, _areas(a), obras, instruccion)
            a["n_semanas"] = len(a["semanas"])
            a["mensaje"] = cadena.escribir_mensaje(_fortalezas(a), _areas(a), a["semanas"])
            cambios += [("plan_de_trabajo",), ("mensaje",)]

        elif nombre == "rehacer_todo":
            a = cadena.ejecutar(a["texto"], a["oraciones"], a["catalogo"], len(a["semanas"]))["artefactos"]
            cambios.append(("todo",))

        elif nombre == "fuera_de_alcance":
            avisos.append(
                "No entendí qué parte del plan quieres cambiar. Puedes pedir, por ejemplo: «cambia la semana 3 por una "
                "actividad oral», «desarrolla más el área 1», «el nivel es inferencial», «otras lecturas», «hazlo de 5 "
                "semanas», o preguntarme «¿por qué elegiste la fortaleza 2?»."
            )

    return {"artefactos": a, "cambios": cambios, "avisos": avisos, "respuesta": respuesta}


# ------------------------------------------------------ mostrar lo cambiado

_FIN_DE_BLOQUE = re.compile(r"^(#{3,4} |\*\*(Fortalezas|Áreas de mejora|Valoración de la escritura|Referencias)\*\*)", re.MULTILINE)


def _bloque(plan: str, inicio: str, fin: re.Pattern = _FIN_DE_BLOQUE) -> str:
    i = plan.find(inicio)
    if i < 0:
        return ""
    m = fin.search(plan, i + len(inicio))
    return plan[i : m.start() if m else len(plan)].strip()


def secciones_cambiadas(plan: str, cambios: list[tuple]) -> str:
    """Del plan ensamblado, solo los bloques que cambiaron, en el orden del plan."""
    if ("todo",) in cambios:
        return plan
    vistos, bloques = set(), []
    orden = {"sintesis": 0, "fortaleza": 1, "area": 2, "plan_de_trabajo": 3, "semana": 4, "lecturas": 5, "mensaje": 6}
    for c in sorted(set(cambios), key=lambda c: (orden[c[0]], c[1] if len(c) > 1 else 0)):
        if c in vistos:
            continue
        vistos.add(c)
        tipo = c[0]
        if tipo == "sintesis":
            bloques.append(_bloque(plan, "**Síntesis del nivel**"))
        elif tipo == "fortaleza":
            bloques.append(_bloque(plan, f"#### Fortaleza {c[1]}:"))
        elif tipo == "area":
            bloques.append(_bloque(plan, f"#### Área de mejora {c[1]}:"))
        elif tipo == "plan_de_trabajo":
            bloques.append(_bloque(plan, "### 2. Plan de trabajo", re.compile(r"^### 3\.", re.MULTILINE)))
        elif tipo == "semana" and ("plan_de_trabajo",) not in vistos:
            bloques.append(_bloque(plan, f"#### Semana {c[1]}:"))
        elif tipo == "lecturas":
            bloques.append(_bloque(plan, "### 3. Lecturas recomendadas", re.compile(r"^(\*\*Referencias\*\*|### 4\.)", re.MULTILINE)))
        elif tipo == "mensaje":
            bloques.append(_bloque(plan, "### 4. Para el estudiante", re.compile(r"\Z")))
    return "\n\n".join(b for b in bloques if b)


_NOMBRES = {
    "sintesis": "síntesis del nivel",
    "plan_de_trabajo": "plan de trabajo completo",
    "lecturas": "lecturas recomendadas",
    "mensaje": "mensaje al estudiante",
    "todo": "el plan completo",
}


def resumen_de_cambios(cambios: list[tuple]) -> str:
    nombres = []
    for c in dict.fromkeys(cambios):
        if c[0] == "semana":
            nombres.append(f"semana {c[1]}")
        elif c[0] in ("fortaleza", "area"):
            nombres.append(f"{'fortaleza' if c[0] == 'fortaleza' else 'área de mejora'} {c[1]}")
        else:
            nombres.append(_NOMBRES[c[0]])
    return ", ".join(nombres)


# ------------------------------------------------------------------- grafo


class EstadoConversacion(TypedDict, total=False):
    artefactos: dict
    pedido: str
    operaciones: list[dict]
    confirmado: bool
    # salida
    estado: str  # "confirmar" | "listo" | "sin_cambios"
    minutos: float
    descripcion: str
    artefactos_nuevos: dict
    plan: str
    secciones: str
    cambios: list
    resumen: str
    avisos: list[str]
    respuesta: str
    pendientes: list[str]
    cambia_diagnostico: bool


def construir_grafo_conversacion(cadena: CadenaV7):
    """Un grafo por pedido: los nodos usan la cadena (proveedor y modelo del
    plan) por cierre. Se compila en milisegundos."""

    def interpretar_pedido(estado: EstadoConversacion) -> dict:
        if estado.get("operaciones"):  # el docente ya confirmo estas
            ops = estado["operaciones"]
        else:
            ops = interpretar(cadena, estado["artefactos"], estado["pedido"])
        return {"operaciones": ops, "minutos": minutos_estimados(ops, estado["artefactos"]), "descripcion": describir(ops)}

    def decidir(estado: EstadoConversacion) -> str:
        if not estado.get("confirmado") and necesita_confirmar(estado["operaciones"], estado["artefactos"]):
            return "confirmar"
        return "ejecutar_operaciones"

    def confirmar(estado: EstadoConversacion) -> dict:
        return {"estado": "confirmar"}

    def ejecutar_operaciones(estado: EstadoConversacion) -> dict:
        r = ejecutar(cadena, estado["artefactos"], estado["operaciones"], estado.get("pedido", ""))
        return {"artefactos_nuevos": r["artefactos"], "cambios": r["cambios"], "avisos": r["avisos"], "respuesta": r["respuesta"]}

    def ensamblar(estado: EstadoConversacion) -> dict:
        from lectura_critica.agents.nodes.generar_plan_v7 import avisos_para_el_docente

        if not estado["cambios"]:
            return {"estado": "sin_cambios", "plan": "", "secciones": "", "resumen": "", "pendientes": []}
        a = estado["artefactos_nuevos"]
        plan = CadenaV7.ensamblar(a)
        return {
            "estado": "listo",
            "plan": plan,
            "secciones": secciones_cambiadas(plan, estado["cambios"]),
            "resumen": resumen_de_cambios(estado["cambios"]),
            "pendientes": avisos_para_el_docente(a["texto"], plan, cadena.pendientes),
            "cambia_diagnostico": any(op["operacion"] in CAMBIAN_DIAGNOSTICO for op in estado["operaciones"]),
        }

    g = StateGraph(EstadoConversacion)
    g.add_node("interpretar_pedido", interpretar_pedido)
    g.add_node("confirmar", confirmar)
    g.add_node("ejecutar_operaciones", ejecutar_operaciones)
    g.add_node("ensamblar", ensamblar)
    g.set_entry_point("interpretar_pedido")
    g.add_conditional_edges("interpretar_pedido", decidir, {"confirmar": "confirmar", "ejecutar_operaciones": "ejecutar_operaciones"})
    g.add_edge("confirmar", END)
    g.add_edge("ejecutar_operaciones", "ensamblar")
    g.add_edge("ensamblar", END)
    return g.compile()


def atender(cadena: CadenaV7, artefactos: dict, pedido: str, operaciones: list[dict] | None = None) -> dict:
    """Punto de entrada para la app. Con operaciones (ya confirmadas por el
    docente) no se vuelve a interpretar ni a pedir confirmacion."""
    entrada: EstadoConversacion = {"artefactos": artefactos, "pedido": pedido}
    if operaciones:
        entrada |= {"operaciones": operaciones, "confirmado": True}
    return construir_grafo_conversacion(cadena).invoke(entrada)


# Para la evaluacion del interprete frente al enrutador anterior.
def operacion_por_patrones(pedido: str) -> str | None:
    """La decision del enrutador por patrones que habia hasta el 17-oct
    (cadena_v7.ajustar), sin ejecutar nada. None: rehacia el plan completo."""
    from lectura_critica.agents.cadena_v7 import _LECTURAS, _MENSAJE, _PUNTO, _SEMANA, _SINTESIS

    if _N_SEMANAS.search(pedido):
        return "cambiar_numero_semanas"
    if _SEMANA.search(pedido):
        return "rehacer_semanas"
    if _PUNTO.search(pedido):
        return "reescribir_punto"
    if _LECTURAS.search(pedido):
        return "cambiar_lecturas"
    if _MENSAJE.search(pedido):
        return "reescribir_mensaje"
    if _SINTESIS.search(pedido):
        return "reescribir_sintesis"
    return None
