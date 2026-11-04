"""Tipo de produccion (agents/tipo_produccion.py) y su efecto en la cadena v7:
en un ensayo propio no se ofrecen evidencias que exigen un texto leido."""

import json

from lectura_critica.agents import cadena_v7 as c7
from lectura_critica.agents import conversacion as g2
from lectura_critica.agents import tipo_produccion as tp
from tests.test_cadena_v7 import CATALOGO, ORACIONES, TEXTO, _cadena, llm_simulado

ENSAYO = (
    "Es muy triste ver como los carros botan humo todos los dias. Nosotros tambien botamos basura en cualquier lado. "
    "Si no cuidamos el medio ambiente, en unos años el aire va a ser irrespirable. Yo creo que hay que tomar conciencia."
)


def test_detecta_ensayo_y_comentario():
    assert tp.detectar(ENSAYO)["tipo"] == tp.ENSAYO
    assert tp.detectar(TEXTO)["tipo"] == tp.COMENTARIO  # «La autora sostiene que...»
    assert tp.detectar("En este texto quiero hablar de la contaminación.")["tipo"] == tp.ENSAYO
    resumen = "El texto trata sobre un pescador. Luego el texto cuenta que hubo una tormenta."
    assert tp.detectar(resumen)["tipo"] == tp.COMENTARIO


def test_la_lista_de_evidencias_sale_del_archivo_editable():
    ensayo = tp.evidencias_observables(tp.ENSAYO)
    assert {"E1", "E2", "E4"}.isdisjoint(ensayo) and {"E8", "E9", "E11"} <= ensayo
    assert len(tp.evidencias_observables(tp.COMENTARIO)) == 12


def test_el_encabezado_no_se_puede_citar():
    oraciones = ["Nombre: [PERSONA]\n\nGrado: 10°\n\nMateria: Lenguaje\n\n## El aire que nos toca", ENSAYO]
    assert c7.CadenaV7.elegibles(oraciones) == {2}


def test_en_un_ensayo_no_se_aceptan_evidencias_de_lectura():
    vistos = []
    base, _ = llm_simulado()
    oraciones = [o + "." for o in ENSAYO.split(". ") if o]

    def llm(prompt, esquema, max_tokens):
        if "<evidencias_del_marco>" in prompt:
            vistos.append(prompt)
            areas = [{"oracion": 2, "evidencia": "E2" if len(vistos) == 1 else "E3", "razon": "x"},
                     {"oracion": None, "evidencia": "E9", "razon": "y"}, {"oracion": None, "evidencia": "E12", "razon": "z"}]
            return json.dumps({"fortalezas": [{"oracion": 1, "evidencia": "E10", "razon": "a"},
                                              {"oracion": 3, "evidencia": "E11", "razon": "b"},
                                              {"oracion": 4, "evidencia": "E8", "razon": "c"}], "areas": areas})
        return base(prompt, esquema, max_tokens)

    cadena = _cadena(llm)
    cadena.tipo_produccion = tp.ENSAYO
    seleccion = cadena.seleccionar(oraciones, "SUFICIENTE")
    assert len(vistos) == 2 and seleccion["areas"][0]["evidencia"] == "E3"
    assert "\nE2 (afirmación" not in vistos[0] and "\nE8 (afirmación" in vistos[0]
    assert "escribe SOBRE un texto de otro autor" not in vistos[0] and "SU PROPIA opinión" in vistos[0]
    assert "no se puede usar en un ensayo de opinión propio" in vistos[1]


def test_el_plan_dice_el_tipo_y_el_nivel_propuesto():
    llm, _ = llm_simulado()
    r = _cadena(llm).ejecutar(TEXTO, ORACIONES, CATALOGO, 7)
    assert r["artefactos"]["tipo_produccion"]["tipo"] == tp.COMENTARIO
    assert "Tipo de producción detectado: comentario de un texto leído" in r["plan"]
    assert "Nivel propuesto: crítico (afirmación 3)" in r["plan"]


def test_los_ajustes_conservan_el_tipo_del_plan():
    llm, _ = llm_simulado()
    a = _cadena(llm).ejecutar(TEXTO, ORACIONES, CATALOGO, 7)["artefactos"]
    a["tipo_produccion"] = {"tipo": tp.ENSAYO, "senales": [], "apariciones": 0}
    cadena = _cadena(llm)
    g2.ejecutar(cadena, a, [g2._operacion("cambiar_lecturas")])
    assert cadena.tipo_produccion == tp.ENSAYO
