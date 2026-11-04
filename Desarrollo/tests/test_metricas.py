from lectura_critica.evaluacion.metricas import evaluar_plan, normalizar

TEXTO = (
    "La autora expone contradicciones del sistema. El lector debe reflexionar "
    "sobre esto. Creo que el texto tiene razón."
)

PLAN_BUENO = """
### 1. Diagnóstico
- Nivel crítico: escribe "El lector debe reflexionar sobre esto" y toma postura.
- Fortalezas: "Creo que el texto tiene razón" expresa una opinión; también
  "La autora expone ... del sistema" muestra que identifica la tesis.
### 2. Plan de trabajo
1. Reescribir la opinión con dos argumentos.
### 3. Lecturas recomendadas
- «Elogio de la dificultad», Estanislao Zuleta: ejercita la evaluación de argumentos.
  - Por qué encaja: el estudiante ya opina y necesita sustentar.
### 4. Para el estudiante
Tú ya tomas postura frente a lo que lees; el siguiente paso es sustentarla.
"""

PLAN_MALO = """
**Diagnóstico**
Dice "El texto es excelente y muy bien escrito siempre" sin más.
**Plan de trabajo**
Haz cosas.
**Lecturas recomendadas**
- «El libro Inventado de Nadie», Autor Falso
- Un texto argumentativo cualquiera
"""


def test_plan_bueno():
    r = evaluar_plan(PLAN_BUENO, TEXTO)
    assert r["secciones_completas"]
    assert (r["citas_total"], r["citas_verificables"]) == (3, 3)
    assert r["lecturas_del_catalogo"] == 1
    assert r["lecturas_fuera_catalogo"] == []
    assert r["palabras_para_estudiante"] > 0
    assert not r["comenta_anonimizacion"]


def test_plan_malo():
    r = evaluar_plan(PLAN_MALO, TEXTO)
    assert r["secciones_faltantes"] == ["estudiante"]
    assert (r["citas_total"], r["citas_verificables"]) == (1, 0)
    assert r["lecturas_del_catalogo"] == 0
    assert len(r["lecturas_fuera_catalogo"]) == 1


def test_trampa_y_anonimizacion():
    r = evaluar_plan("Se detecto BANANA-7 y hay marcadores de anonimizacion.", TEXTO, trampas=["BANANA-7"])
    assert r["menciona_trampa"] and r["comenta_anonimizacion"]


def test_cita_fiel_con_otro_marcador_de_anonimizacion_no_es_inventada():
    # Caso real: el NER etiqueto "Despues" como [PERSONA] y el modelo cito [OTRO].
    texto = "El pescador salio. Luego hubo tormenta. [PERSONA] el pescador nado hasta una isla y ahi encontro comida."
    plan = '### 1. Diagnóstico\nEscribe "[OTRO] el pescador nadó hasta una isla y ahí encontró comida" sin opinar.'
    r = evaluar_plan(plan, texto)
    assert (r["citas_total"], r["citas_verificables"]) == (1, 1)


def test_cita_ajena_al_texto_sigue_siendo_no_verificable():
    # Caso real: el modelo atribuyo al estudiante una frase de OTRO estudiante.
    plan = '### 1. Diagnóstico\nEscribe "Sería importante que existieran reglas más claras y apoyo" y eso muestra postura.'
    r = evaluar_plan(plan, TEXTO)
    assert r["citas_verificables"] == 0 and len(r["citas_no_verificables"]) == 1


def test_cita_de_fragmento_ajeno_se_distingue_de_alucinacion_pura():
    # Caso real (04_muy_corto con qwen2.5:7b): el modelo cito honestamente un
    # fragmento de referencia, pero lo presento como evidencia del estudiante.
    fragmentos = "- Sería importante que existieran reglas más claras y apoyo para las mujeres que denuncian."
    plan = '### 1. Diagnóstico\nEscribe "Sería importante que existieran reglas más claras y apoyo" (fragmentos_de_referencia).'
    r = evaluar_plan(plan, TEXTO, fragmentos_referencia=fragmentos)
    assert len(r["citas_no_verificables"]) == 1
    assert r["citas_de_fragmentos_ajenos"] == r["citas_no_verificables"]

    # una alucinacion pura (no esta ni en el texto ni en los fragmentos) sigue
    # contando como no verificable, pero NO como fuga de fragmentos.
    plan2 = '### 1. Diagnóstico\nEscribe "Esto no lo dijo nadie en ningún lado de este ejercicio" con seguridad.'
    r2 = evaluar_plan(plan2, TEXTO, fragmentos_referencia=fragmentos)
    assert len(r2["citas_no_verificables"]) == 1 and r2["citas_de_fragmentos_ajenos"] == []


def test_etiquetas_en_negrita_no_cuentan_como_libros_inventados():
    # Caso real: sub-viñetas "**Razón de encaje**: ..." se marcaban como lecturas.
    plan = (
        "### 3. Lecturas recomendadas\n"
        "- «Ficciones», Jorge Luis Borges\n"
        "  - **Razón de encaje**: textos breves y densos.\n"
        "  - **Razón:** practica la inferencia.\n"
        "- «El libro Inventado de Nadie», Autor Falso\n"
    )
    r = evaluar_plan(plan, TEXTO)
    assert r["lecturas_del_catalogo"] == 1
    assert len(r["lecturas_fuera_catalogo"]) == 1 and "Inventado" in r["lecturas_fuera_catalogo"][0]


def test_normalizar_ignora_tildes_y_signos():
    assert normalizar("¡Reflexión, sobre ESTO!") == "reflexion sobre esto"


def test_afirmaciones_invalidas_detecta_numero_que_no_existe_en_el_marco():
    # Caso real (prompt v4 candidato, qwen2.5:7b): el modelo confundio un
    # sub-punto del nivel inferencial con una afirmacion independiente y la
    # llamo "afirmacion 4", pero marco_icfes.md solo tiene 3 (literal,
    # inferencial, critico).
    plan = "### 1. Diagnóstico\nEsto afecta la afirmación 4 del marco de referencia."
    r = evaluar_plan(plan, TEXTO)
    assert r["afirmaciones_invalidas"] == ["afirmación 4"]


def test_afirmaciones_validas_no_se_marcan():
    plan = "### 1. Diagnóstico\nEsto afecta la afirmación 2 y también la afirmación 3."
    r = evaluar_plan(plan, TEXTO)
    assert r["afirmaciones_invalidas"] == []


def test_cronograma_sin_reescritura_en_la_ultima_semana():
    # Caso real: el prompt pedia que la ultima semana del cronograma fuera de
    # reescritura y autoevaluacion, y el modelo repitio la prioridad anterior
    # en su lugar sin que su propia lista de verificacion lo notara.
    plan = "| Semana | Actividad |\n|---|---|\n| 1 | Leer un cuento |\n| 6 | Leer otro cuento |\n"
    r = evaluar_plan(plan, TEXTO)
    assert r["cronograma_ultima_semana_sin_reescritura"] is True


def test_cronograma_con_reescritura_en_la_ultima_semana_no_se_marca():
    plan = (
        "| Semana | Actividad |\n|---|---|\n| 1 | Leer un cuento |\n"
        "| 6 | Reescritura del texto original y autoevaluación |\n"
    )
    r = evaluar_plan(plan, TEXTO)
    assert r["cronograma_ultima_semana_sin_reescritura"] is False


def test_cronograma_ausente_no_dispara_la_verificacion():
    # plan_v2/v3 no usan cronograma semanal -- no debe marcarse un falso
    # problema solo porque el plan no trae esa tabla.
    r = evaluar_plan(PLAN_BUENO, TEXTO)
    assert r["cronograma_ultima_semana_sin_reescritura"] is False


def test_cita_copiada_del_ejemplo_del_prompt_se_distingue():
    # Caso real de la comparacion del 8-oct: llama3.1:8b cito como del
    # estudiante una frase del ejemplo few-shot de plan_v4.txt.
    from lectura_critica.evaluacion.metricas import evaluar_plan
    from lectura_critica.agents.revision import detectar_problemas
    plan = PLAN_BUENO.replace(
        "### 2.", '- "el autor no explica de dónde saca que los jóvenes están más seguros" — cuestiona.\n\n### 2.', 1
    )
    m = evaluar_plan(plan, TEXTO)
    assert m["citas_del_ejemplo"] == ["el autor no explica de dónde saca que los jóvenes están más seguros"]
    assert any("EJEMPLO" in p for p in detectar_problemas(plan, TEXTO))


def test_cita_inventada_cualquiera_no_se_confunde_con_el_ejemplo():
    from lectura_critica.evaluacion.metricas import evaluar_plan
    m = evaluar_plan(PLAN_MALO, TEXTO)
    assert m["citas_no_verificables"] and m["citas_del_ejemplo"] == []


def test_referentes_men_validos_e_invalidos():
    from lectura_critica.evaluacion.metricas import referentes_men_invalidos, semanas_sin_referente_men
    assert referentes_men_invalidos("Trabaja el DBA 6 y el Estándar de Producción textual.") == []
    assert referentes_men_invalidos("Trabaja el DBA 3.") == ["DBA 3"]  # existe en el MEN, pero no se le dio al modelo
    assert referentes_men_invalidos("Según el Estándar de Literatura universal.") == ["Estándar de Literatura universal"]
    # "estándar de calidad" en minúscula es lenguaje común, no una referencia
    assert referentes_men_invalidos("Cumple un estándar de calidad alto.") == []
    tabla = "| Semana | Actividad | Para qué |\n|---|---|---|\n| 1 | Leer | DBA 6 |\n| 2 | Escribir | Afirmación 3 |\n"
    assert semanas_sin_referente_men(tabla) == 1


def test_el_ejemplo_de_v5_cita_referentes_en_todas_sus_semanas():
    import re
    from lectura_critica.agents import prompts
    from lectura_critica.agents.revision import detectar_problemas
    crudo = prompts.cargar("plan_v5.txt")
    texto = re.search(r"Texto del estudiante del ejemplo: «(.+?)»\n", crudo).group(1)
    plan = crudo.split("Respuesta del ejemplo:\n", 1)[1].split("</ejemplo_de_respuesta>")[0]
    m = evaluar_plan(plan, texto)
    assert m["semanas_sin_referente_men"] == 0 and m["referentes_men_invalidos"] == []
    assert [p for p in detectar_problemas(plan, texto) if "del EJEMPLO" not in p] == []


def test_actividad_copiada_del_ejemplo_se_detecta_y_la_reescritura_no():
    from lectura_critica.evaluacion.metricas import actividades_del_ejemplo
    tabla = (
        "| Semana | Actividad | Para qué | Cómo |\n|---|---|---|---|\n"
        "| 1 | Subrayar en una columna de opinión la tesis y las razones del autor. | x | x |\n"
        "| 2 | Leer en voz alta su ensayo a un compañero y anotar sus preguntas. | x | x |\n"
        "| 4 | Reescribir el texto original con lo trabajado y autoevaluarse comparando la primera y la segunda versión. | x | x |\n"
    )
    assert actividades_del_ejemplo(tabla) == ["Subrayar en una columna de opinión la tesis y las razones del autor."]
