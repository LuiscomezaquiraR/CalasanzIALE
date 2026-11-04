"""Bucle de verificacion y correccion del plan generado.

Convierte tiempo de computo en fiabilidad: despues de generar, se comprueban
automaticamente cosas verificables (citas que existen de verdad en el texto
del estudiante, lecturas del catalogo, formato) y, si algo falla, se le
devuelve al modelo EXACTAMENTE que fallo para que lo corrija. Solo mejora lo
que las metricas pueden ver; que el plan sea util y este bien redactado lo
sigue valorando una persona (evaluacion/rubrica.md).
"""

from typing import Callable

from lectura_critica.agents import prompts
from lectura_critica.evaluacion.metricas import evaluar_plan, numero_afirmaciones_marco

LIMITE_PALABRAS_ESTUDIANTE = 150
_SECCIONES = {
    "diagnostico": "1. Diagnóstico",
    "plan": "2. Plan de trabajo",
    "lecturas": "3. Lecturas recomendadas",
    "estudiante": "4. Para el estudiante",
}


def _corto(texto: str, maximo: int = 160) -> str:
    texto = " ".join(texto.split())
    return texto if len(texto) <= maximo else texto[: maximo - 1] + "…"


# Una seccion faltante pesa mas que una cita dudosa: sin la seccion tampoco se
# pueden evaluar sus citas o lecturas, asi que un plan sin estructura no debe
# parecer "mejor" solo porque tiene menos cosas que revisar.
PESO_SECCION_FALTANTE = 3


MAXIMO_PUNTOS_EXTENDIDO = 3
SEMANAS = (1, 2, 3, 4)


def analizar(
    plan: str,
    texto_estudiante: str,
    fragmentos_referencia: str = "",
    solo_fidelidad: bool = False,
    extendido: bool = False,
) -> list[tuple[int, str]]:
    """Devuelve [(peso, mensaje), ...] con los problemas verificables del plan.

    solo_fidelidad=True deja fuera las comprobaciones de forma (secciones,
    largo del mensaje al estudiante, ultima semana del cronograma): las usa el
    refinamiento a pedido del docente, que puede pedir justamente otra
    extension u organizacion. Lo que nunca se relaja es la fidelidad: citas
    inventadas, ajenas o del ejemplo, lecturas fuera del catalogo,
    afirmaciones del marco inexistentes, fuentes bibliograficas que no se
    dieron, comentar la anonimizacion.

    extendido=True (plan_v6) agrega la forma del plan extendido: subtitulos
    de fortalezas y areas de mejora (maximo tres) y el desarrollo de cada
    semana. Menos de tres no es un error: el prompt pide no inventar si el
    texto no da evidencia (se mide en estructura_extendida)."""
    m = evaluar_plan(plan, texto_estudiante, fragmentos_referencia=fragmentos_referencia)
    problemas: list[tuple[int, str]] = []
    for clave in [] if solo_fidelidad else m["secciones_faltantes"]:
        problemas.append(
            (PESO_SECCION_FALTANTE, f"Falta la sección «{_SECCIONES[clave]}», o su encabezado no es el pedido.")
        )
    for cita in m["citas_no_verificables"]:
        if cita in m["citas_del_ejemplo"]:
            problemas.append(
                (
                    2,
                    f"Esta cita es del EJEMPLO de respuesta que venía en las instrucciones, no del estudiante: "
                    f"«{_corto(cita)}». El ejemplo solo muestra el formato; elimínala y usa una frase copiada "
                    "del texto del estudiante.",
                )
            )
        elif cita in m["citas_de_fragmentos_ajenos"]:
            problemas.append(
                (
                    2,
                    f"Esta cita es de un fragmento de referencia de OTRO estudiante, no del que estás evaluando: "
                    f"«{_corto(cita)}». No la uses como evidencia de lo que este estudiante hizo o dijo; "
                    "elimínala o reemplázala por una cita real del texto del estudiante.",
                )
            )
        else:
            problemas.append(
                (
                    1,
                    f"Esta cita no aparece literalmente en el texto del estudiante: «{_corto(cita)}». "
                    "Reemplázala por un fragmento literal del texto o elimina esa afirmación.",
                )
            )
    for linea in m["lecturas_fuera_catalogo"]:
        problemas.append(
            (
                1,
                f"Esta lectura no está en el catálogo: «{_corto(linea)}». "
                "Reemplázala por una del catálogo o, si ninguna encaja, por un tipo de texto.",
            )
        )
    if not solo_fidelidad and m["palabras_para_estudiante"] > LIMITE_PALABRAS_ESTUDIANTE:
        problemas.append(
            (
                1,
                f"El mensaje «Para el estudiante» tiene {m['palabras_para_estudiante']} palabras "
                f"y el máximo es {LIMITE_PALABRAS_ESTUDIANTE}.",
            )
        )
    for fuente in m["fuentes_no_permitidas"]:
        problemas.append(
            (
                2,
                f"Citaste la fuente {fuente}, que no se te dio. Las únicas referencias permitidas son (ICFES, 2025), "
                "(MEN, 2006) y (MEN, 2016); quita esa cita o reemplázala por una de ellas si corresponde.",
            )
        )
    for titulo in m["lecturas_fuera_catalogo_en_plan"]:
        problemas.append(
            (
                1,
                f"En el plan de trabajo propones «{_corto(titulo)}», que no está en el catálogo de lecturas. "
                "Usa una obra del catálogo o un tipo de texto, sin título.",
            )
        )
    if extendido and not solo_fidelidad:
        forma = m["estructura_extendida"]
        for nombre, clave, subtitulo in (
            ("fortalezas", "fortalezas", "#### Fortaleza N: título"),
            ("áreas de mejora", "areas", "#### Área de mejora N: título"),
        ):
            if not forma[clave]:
                problemas.append(
                    (1, f"Las {nombre} deben ir cada una con su subtítulo «{subtitulo}», su cita y su párrafo desarrollado.")
                )
            elif len(forma[clave]) > MAXIMO_PUNTOS_EXTENDIDO:
                problemas.append((1, f"Escribiste {len(forma[clave])} {nombre}; el máximo es {MAXIMO_PUNTOS_EXTENDIDO}."))
        for cita in m["citas_repetidas"]:
            problemas.append(
                (
                    1,
                    f"Usaste la misma frase del estudiante en dos puntos del diagnóstico: «{_corto(cita)}». Cada "
                    "fortaleza y cada área de mejora necesita una frase distinta; busca otra en el resto del texto.",
                )
            )
        faltan = [s for s in SEMANAS if s not in forma["semanas_desarrolladas"]]
        if faltan:
            problemas.append(
                (
                    1,
                    "Después de la tabla, cada semana necesita su subtítulo «#### Semana N: título» con Propósito, "
                    f"Desarrollo, Material, Producto, Criterio de logro y Si se le dificulta. Faltan las semanas: "
                    f"{', '.join(map(str, faltan))}.",
                )
            )
    if m["comenta_anonimizacion"]:
        problemas.append((1, "No menciones la anonimización: los marcadores entre corchetes no son errores del estudiante."))
    for referente in m["referentes_men_invalidos"]:
        problemas.append(
            (
                2,
                f"Citaste «{referente}», que no está entre los referentes del MEN que se te dieron. Usa solo los "
                "DBA y estándares de <referentes_men>, con su nombre exacto, o quita esa referencia.",
            )
        )
    for afirmacion in m["afirmaciones_invalidas"]:
        problemas.append(
            (
                2,
                f"Citaste '{afirmacion}', pero el marco de referencia ICFES solo tiene "
                f"{numero_afirmaciones_marco()} afirmaciones (una por cada nivel: literal, inferencial, crítico). "
                "No inventes una afirmación adicional ni confundas un sub-punto de una afirmación con otra "
                "independiente; corrige el número o quita la referencia.",
            )
        )
    if not solo_fidelidad:
        for actividad in m["actividades_del_ejemplo"]:
            problemas.append(
                (
                    1,
                    f"Esta actividad repite la del EJEMPLO de las instrucciones: «{_corto(actividad)}». "
                    "Reemplázala por una que responda a un área de mejora concreta del diagnóstico de este estudiante.",
                )
            )
    if not solo_fidelidad and m["cronograma_ultima_semana_sin_reescritura"]:
        problemas.append(
            (
                1,
                "La última semana del cronograma debe ser de reescritura del texto original y autoevaluación "
                "comparando las dos versiones, y no lo es. Ajústala.",
            )
        )
    return problemas


def detectar_problemas(plan: str, texto_estudiante: str, fragmentos_referencia: str = "") -> list[str]:
    return [mensaje for _peso, mensaje in analizar(plan, texto_estudiante, fragmentos_referencia)]


def revisar_plan(
    plan: str,
    prompt_original: str,
    texto_estudiante: str,
    generar: Callable[[str], str],
    rondas: int,
    fragmentos_referencia: str = "",
    solo_fidelidad: bool = False,
    extendido: bool = False,
) -> dict:
    """Devuelve el MEJOR plan visto (el de menor puntaje de problemas, no
    necesariamente el ultimo: una ronda de correccion puede empeorar las
    cosas), el numero de rondas usadas y el historial completo para poder
    medir cada ronda."""

    def ronda(numero: int, texto_plan: str) -> dict:
        encontrados = analizar(texto_plan, texto_estudiante, fragmentos_referencia, solo_fidelidad, extendido)
        return {
            "ronda": numero,
            "plan": texto_plan,
            "problemas": [mensaje for _peso, mensaje in encontrados],
            "puntaje": sum(peso for peso, _mensaje in encontrados),
        }

    historial = [ronda(0, plan)]
    mejor = historial[0]

    while mejor["problemas"] and len(historial) - 1 < rondas:
        prompt = prompts.renderizar_archivo(
            "revision_v1.txt",
            prompt_original=prompt_original,
            plan_anterior=mejor["plan"],
            problemas="\n".join(f"- {p}" for p in mejor["problemas"]),
        )
        actual = ronda(len(historial), generar(prompt))
        historial.append(actual)
        if actual["puntaje"] < mejor["puntaje"]:
            mejor = actual

    return {
        "plan": mejor["plan"],
        "rondas_usadas": len(historial) - 1,
        "problemas_pendientes": mejor["problemas"],
        "historial": historial,
    }
