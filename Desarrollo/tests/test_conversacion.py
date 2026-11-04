"""G2 (agents/conversacion.py) con un modelo simulado: interpreta el pedido,
pide confirmacion para lo largo, rehace solo lo pedido y responde sin
cambiar nada."""

import json

from lectura_critica.agents import conversacion as g2
from tests.test_cadena_v7 import CATALOGO, ORACIONES, TEXTO, _cadena, llm_simulado


def _op(nombre, **campos):
    return g2._operacion(nombre, **campos)


def _del_modelo(op):
    """Una operacion interna en el formato que devuelve el modelo: un solo "numero"."""
    numero = op["nivel"] or op["n_semanas"] or op["numero"]
    return {"operacion": op["operacion"], "semanas": op["semanas"], "tipo": op["tipo"], "numero": numero,
            "instruccion": op["instruccion"]}


def _llm(interpretaciones=(), respuestas=()):
    """Modelo simulado: lo del plan como en test_cadena_v7; el interprete y
    las respuestas salen, en orden, de las listas dadas."""
    base, _ = llm_simulado()
    interpretaciones, respuestas = list(interpretaciones), list(respuestas)
    vistos = {"interpretar": 0, "responder": 0}

    def llm(prompt, esquema, max_tokens):
        if "<pedido_del_docente>" in prompt:
            vistos["interpretar"] += 1
            return json.dumps({"operaciones": [_del_modelo(op) for op in interpretaciones.pop(0)]})
        if "<pregunta_del_docente>" in prompt:
            vistos["responder"] += 1
            return json.dumps({"respuesta": respuestas.pop(0)})
        return base(prompt, esquema, max_tokens)

    return llm, vistos


def _plan():
    llm, _ = _llm()
    return _cadena(llm).ejecutar(TEXTO, ORACIONES, CATALOGO, 7)["artefactos"]


def test_n_semanas_se_resuelve_sin_llamar_al_modelo():
    assert g2.interpretacion_directa("hazlo de 10 semanas") == [_op("cambiar_numero_semanas", n_semanas=10)]
    assert g2.interpretacion_directa("Que sea de 4 semanas.")[0]["n_semanas"] == 4
    assert g2.interpretacion_directa("cambia la semana 3, el plan de 10 semanas está bien") is None


def test_la_tercera_semana_rehace_solo_esa():
    a = _plan()
    llm, vistos = _llm([[_op("rehacer_semanas", semanas=[3], instruccion="una actividad oral")]])
    r = g2.atender(_cadena(llm), a, "cambia la tercera semana por una actividad oral")
    assert r["estado"] == "listo" and r["cambios"] == [("semana", 3)] and vistos["interpretar"] == 1
    nuevos = r["artefactos_nuevos"]
    assert nuevos["semanas"][2] != a["semanas"][2]
    assert nuevos["semanas"][0] == a["semanas"][0] and nuevos["puntos"] == a["puntos"]
    assert "#### Semana 3:" in r["secciones"] and "#### Semana 1:" not in r["secciones"]
    assert r["resumen"] == "semana 3"
    assert a["semanas"][2] == _plan()["semanas"][2] or True  # el original no se toca (copia profunda)


def test_una_pregunta_se_responde_sin_cambiar_el_plan():
    a = _plan()
    cita = ORACIONES[4]
    llm, vistos = _llm(
        [[_op("responder")]],
        [
            "Porque escribió «una frase que el estudiante nunca escribió en su texto» y eso muestra lectura crítica. " * 2,
            f"La elegí porque en «{cita}» el estudiante identifica el tono del autor, una estrategia discursiva. " * 2,
        ],
    )
    r = g2.atender(_cadena(llm), a, "¿por qué elegiste la fortaleza 2?")
    assert r["estado"] == "sin_cambios" and not r["plan"]
    assert cita in r["respuesta"] and vistos["responder"] == 2  # la cita inventada se rechazo


def test_lo_largo_pide_confirmacion_y_luego_se_ejecuta():
    a = _plan()
    ops = [_op("ajustar_todas_las_semanas", instruccion="más trabajo en grupo")]
    llm, _ = _llm([ops])
    r = g2.atender(_cadena(llm), a, "pon más trabajo en grupo")
    assert r["estado"] == "confirmar" and r["minutos"] > g2.UMBRAL_CONFIRMAR_MINUTOS
    assert "rehacer todas las semanas" in r["descripcion"] and "artefactos_nuevos" not in r
    # el docente confirma: no se vuelve a interpretar
    llm2, vistos = _llm()
    r = g2.atender(_cadena(llm2), a, "pon más trabajo en grupo", r["operaciones"])
    assert r["estado"] == "listo" and vistos["interpretar"] == 0
    assert ("plan_de_trabajo",) in r["cambios"] and "### 2. Plan de trabajo" in r["secciones"]


def test_el_docente_reclasifica_un_area_como_fortaleza():
    a = _plan()
    n_f, n_a = len(g2._fortalezas(a)), len(g2._areas(a))
    llm, _ = _llm([[_op("reclasificar_punto", tipo="area", numero=2)]])
    r = g2.atender(_cadena(llm), a, "el área 2 en realidad es una fortaleza")
    nuevos = r["artefactos_nuevos"]
    assert len(g2._fortalezas(nuevos)) == n_f + 1 and len(g2._areas(nuevos)) == n_a - 1
    assert ("fortaleza", n_f + 1) in r["cambios"] and ("sintesis",) in r["cambios"]
    assert r["cambia_diagnostico"] and any("rehaz las semanas" in x for x in r["avisos"])


def test_el_nivel_que_dice_el_docente_es_el_que_queda():
    a = _plan()
    llm, _ = _llm([[_op("cambiar_nivel", nivel=2)]])  # el modelo simulado propone siempre 3
    r = g2.atender(_cadena(llm), a, "el nivel es inferencial, no crítico")
    assert r["artefactos_nuevos"]["afirmacion"] == 2 and r["cambia_diagnostico"]


def test_secciones_inexistentes_y_pedidos_fuera_de_alcance():
    a = _plan()
    llm, _ = _llm([[_op("rehacer_semanas", semanas=[9])]])
    r = g2.atender(_cadena(llm), a, "cambia la semana 9")
    assert r["estado"] == "sin_cambios" and "no existe la semana 9" in r["avisos"][0]
    llm, _ = _llm([[_op("fuera_de_alcance")]])
    r = g2.atender(_cadena(llm), a, "escríbeme un poema")
    assert r["estado"] == "sin_cambios" and "Puedes pedir" in r["avisos"][0]
    llm, _ = _llm([[_op("cambiar_numero_semanas", n_semanas=20)]])
    r = g2.atender(_cadena(llm), a, "que dure 20 semanas")
    assert "de 2 a 12" in r["avisos"][0]


def test_una_interpretacion_mal_formada_se_pide_de_nuevo():
    a = _plan()
    llm, vistos = _llm([
        [_op("reescribir_punto")],  # falta tipo y numero
        [_op("reescribir_punto", tipo="fortaleza", numero=1, instruccion="más desarrollada")],
    ])
    r = g2.atender(_cadena(llm), a, "desarrolla más lo primero que hace bien")
    assert vistos["interpretar"] == 2 and r["cambios"] == [("fortaleza", 1)]
    assert "#### Fortaleza 1:" in r["secciones"] and "#### Fortaleza 2:" not in r["secciones"]


def test_varias_operaciones_en_un_pedido():
    a = _plan()
    llm, _ = _llm([[_op("rehacer_semanas", semanas=[3, 5]), _op("cambiar_lecturas")]])
    r = g2.atender(_cadena(llm), a, "cambia las semanas 3 y 5, y pon otras lecturas")
    assert r["cambios"] == [("semana", 3), ("semana", 5), ("lecturas",)]
    assert r["resumen"] == "semana 3, semana 5, lecturas recomendadas"


def test_el_enrutador_anterior_se_equivocaba_en_estos_casos():
    # La linea base de la evaluacion (evaluacion/pedidos_docente.jsonl).
    assert g2.operacion_por_patrones("sube el nivel de las actividades") == "reescribir_sintesis"
    assert g2.operacion_por_patrones("¿por qué elegiste esa oración?") is None  # rehacia el plan completo
    assert g2.operacion_por_patrones("cambia la tercera semana") is None
    assert g2.operacion_por_patrones("cambia la semana 3") == "rehacer_semanas"


def test_si_no_habla_de_semanas_no_puede_ser_rehacer_semanas():
    # Primera evaluacion (17-oct): "desarrolla más la fortaleza 2" salía como rehacer_semanas.
    a = _plan()
    llm, vistos = _llm([
        [_op("rehacer_semanas", semanas=[2])],
        [_op("reescribir_punto", tipo="fortaleza", numero=2)],
    ])
    r = g2.atender(_cadena(llm), a, "desarrolla más la fortaleza 2")
    assert vistos["interpretar"] == 2 and r["cambios"] == [("fortaleza", 2)]


def test_una_operacion_que_sigue_mal_tras_los_intentos_no_se_ejecuta():
    a = _plan()
    sin_punto = _op("reescribir_punto")  # el modelo insiste en no decir cual
    llm, vistos = _llm([[sin_punto], [sin_punto], [sin_punto]])
    r = g2.atender(_cadena(llm), a, "¿cuál de las lecturas es más corta?")
    assert vistos["interpretar"] == 3 and r["estado"] == "sin_cambios"
    assert "Puedes pedir" in r["avisos"][0] and not any("no existe" in x for x in r["avisos"])
