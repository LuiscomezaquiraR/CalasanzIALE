"""Plan extendido (plan_v6.txt): render, ejemplo y verificaciones nuevas."""

import re

from lectura_critica.agents import prompts
from lectura_critica.agents.nodes import generar_plan as gp
from lectura_critica.agents.revision import analizar
from lectura_critica.evaluacion.metricas import (
    estructura_extendida,
    evaluar_plan,
    fuentes_no_permitidas,
    lecturas_fuera_catalogo_en_plan,
)

CTX = {"desempenio_general": None, "desempenio_por_componente": [], "items_fallados": []}


def _ejemplo() -> tuple[str, str]:
    crudo = prompts.cargar("plan_v6.txt")
    texto = re.search(r"Texto del estudiante del ejemplo: «(.+?)»\n", crudo).group(1)
    plan = crudo.split("Respuesta del ejemplo:\n", 1)[1].split("</ejemplo_de_respuesta>")[0]
    return texto, plan


def test_v6_se_renderiza_completo_y_es_revisable_y_extendido():
    estado = {"componente": "Critico", "texto_documento": "Texto corto.", "ejemplos_similares": [], "version_prompt": "v6"}
    prompt = gp.construir_prompt(estado, CTX)
    assert not re.findall(r"\$[a-z_]+", prompt)
    assert "v6" in gp.VERSIONES_REVISABLES and "v6" in gp.VERSIONES_EXTENDIDAS


def test_solo_v6_pide_mas_salida_y_mas_contexto():
    v6 = gp.parametros_generacion("v6")
    assert v6["max_tokens"] > 2048 and v6["num_ctx"] > 8192
    assert gp.parametros_generacion("v5") == {} and gp.parametros_generacion(None) == {}


def test_el_ejemplo_de_v6_pasa_el_verificador():
    # Un ejemplo few-shot con errores le ensenaria esos errores al modelo. Las
    # unicas citas no verificables admitidas son los marcadores «[...]» que el
    # modelo debe reemplazar.
    texto, plan = _ejemplo()
    m = evaluar_plan(plan, texto)
    assert m["secciones_completas"]
    assert all(c.startswith("[") for c in m["citas_no_verificables"])
    assert m["citas_verificables"] == 2
    assert m["fuentes_no_permitidas"] == [] and m["referentes_men_invalidos"] == []
    assert m["afirmaciones_invalidas"] == [] and m["lecturas_fuera_catalogo"] == []
    assert not m["cronograma_ultima_semana_sin_reescritura"]


def test_el_ejemplo_muestra_la_extension_que_pide_el_prompt():
    _texto, plan = _ejemplo()
    forma = estructura_extendida(plan)
    assert len(forma["fortalezas"]) == 3 and len(forma["areas"]) == 3
    assert forma["semanas_desarrolladas"] == [1, 2, 3, 4]
    # la primera fortaleza y la primera area estan desarrolladas: 100-140 palabras
    assert 100 <= forma["fortalezas"][0] <= 140 and 100 <= forma["areas"][0] <= 140


def test_fuentes_no_permitidas():
    plan = "Según el marco (ICFES, 2025) y el DBA 6 (MEN, 2016), y como plantea (Vygotsky, 1978), ..."
    assert fuentes_no_permitidas(plan) == ["(Vygotsky, 1978)"]
    assert fuentes_no_permitidas("Estándares (MEN, 2006).") == []
    # las del repositorio de referentes teoricos si estan permitidas, con su anio exacto
    assert fuentes_no_permitidas("(Cassany, 2006) y (Weston, 2006)") == []
    assert fuentes_no_permitidas("(Cassany, 2008)") == ["(Cassany, 2008)"]


def test_libro_inventado_como_material_del_plan():
    texto = "Yo creo que el autor exagera cuando dice que nadie lee."
    plan = (
        "### 1. Diagnóstico\nx\n### 2. Plan de trabajo\n#### Semana 1: Leer\n"
        "- **Material:** «Elogio de la dificultad» y «El arte de argumentar bien»\n"
        "- **Desarrollo:** reescribir «el autor exagera cuando dice que nadie lee»\n"
        "### 3. Lecturas recomendadas\n### 4. Para el estudiante\nhola"
    )
    assert lecturas_fuera_catalogo_en_plan(plan, texto) == ["El arte de argumentar bien"]


def test_detecta_la_misma_cita_en_dos_puntos():
    plan = (
        "### 1. Diagnóstico\n#### Fortaleza 1: A\n«muestra una coincidencia, no una causa»\nTexto.\n"
        "#### Área de mejora 1: B\n«muestra una coincidencia, no una causa»\nTexto.\n"
        "**Valoración de la escritura**\nComo en «muestra una coincidencia, no una causa», usa conectores.\n"
        "### 2. Plan de trabajo\n### 3. Lecturas recomendadas\n### 4. Para el estudiante\nhola"
    )
    from lectura_critica.evaluacion.metricas import citas_repetidas

    assert citas_repetidas(plan) == ["muestra una coincidencia, no una causa"]
    # en el ejemplo solo se repiten los marcadores «[...]» que el modelo reemplaza
    _texto, ejemplo = _ejemplo()
    assert all(c.startswith("[") for c in citas_repetidas(ejemplo))


def test_la_semana_de_reescritura_no_cuenta_como_actividad_copiada():
    # Falso positivo de la primera prueba: "Reescritura" no contenia "reescrib",
    # y gasto dos rondas de correccion (~50 min) en un problema que no existia.
    plan = (
        "### 2. Plan de trabajo\n| Semana | Actividad | Para qué | Cómo |\n|---|---|---|---|\n"
        "| 1 | Comparar dos columnas sobre el uso de redes sociales en el colegio | Afirmación 3. DBA 6. | x |\n"
        "| 4 | Reescritura del texto original y autoevaluación | Afirmaciones 2 y 3. DBA 8. | x |\n"
    )
    assert evaluar_plan(plan, "texto")["actividades_del_ejemplo"] == []


def test_la_revision_extendida_pide_las_semanas_que_faltan():
    texto, plan = _ejemplo()
    sin_semana_3 = re.sub(r"#### Semana 3:.*?(?=#### Semana 4)", "", plan, flags=re.DOTALL)
    problemas = [msg for _peso, msg in analizar(sin_semana_3, texto, extendido=True)]
    assert any("Faltan las semanas: 3" in p for p in problemas)
    # sin extendido (v5) no se exige ese desarrollo
    assert not any("Faltan las semanas" in msg for _peso, msg in analizar(sin_semana_3, texto))
