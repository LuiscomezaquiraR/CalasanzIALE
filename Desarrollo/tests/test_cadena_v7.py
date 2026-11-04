"""Cadena del plan extendido (v7) con un modelo simulado: forma del plan,
citas literales por construccion, validaciones con reintento y ajustes."""

import itertools
import json

from lectura_critica.agents import cadena_v7 as c7
from lectura_critica.evaluacion.metricas import estructura_extendida, evaluar_plan

ORACIONES = [
    "La autora sostiene que prohibir el celular mejora la concentración.",
    "Sin embargo, el estudio que cita no explica cómo se hizo.",
    "Por eso considero que la prueba es débil.",
    "Además, omite que muchos docentes usan el celular para consultar fuentes.",
    "Su tono es alarmista y busca asustar al lector.",
    "Creo que la solución no es prohibirlo sino enseñar a usarlo.",
    "Una regla clara respondería al problema sin perder sus ventajas.",
]
TEXTO = " ".join(ORACIONES)
CATALOGO = (
    "Obras seleccionadas.\n"
    "- «Elogio de la dificultad», Estanislao Zuleta (ensayo). Sirve para identificar la tesis.\n"
    "- «Relato de un náufrago», Gabriel García Márquez (crónica). Sirve para evaluar la validez.\n"
)
FICHAS = [{"id": "T09", "titulo": "Qué es dar un argumento", "cita": "(Weston, 2006)", "concepto": "Razones en apoyo de una conclusión."}]
_contador = itertools.count()


def _palabras_unicas(n: int) -> str:
    k = next(_contador)
    return " ".join(f"termino{k}x{i}" for i in range(n))


def _partes() -> dict:
    # la oracion de la evidencia del marco la agrega el codigo
    return {
        "que_hace": _palabras_unicas(25) + ".",
        "teoria": _palabras_unicas(20) + ", según Weston (2006).",
        "valor": _palabras_unicas(25) + ".",
        "avance": _palabras_unicas(20) + " con el DBA 6 (MEN, 2016).",
    }


def llm_simulado(seleccion_mala_primero: bool = False):
    llamadas = {"seleccion": 0}

    def llm(prompt: str, _esquema: dict, _max_tokens: int) -> str:
        if "<evidencias_del_marco>" in prompt:
            llamadas["seleccion"] += 1
            repetida = seleccion_mala_primero and llamadas["seleccion"] == 1
            return json.dumps(
                {
                    "fortalezas": [
                        {"oracion": 2, "evidencia": "E8", "razon": "Cuestiona el estudio."},
                        {"oracion": 5, "evidencia": "E11", "razon": "Reconoce el tono."},
                        {"oracion": 4, "evidencia": "E9", "razon": "Señala una omisión."},
                    ],
                    "areas": [
                        {"oracion": 2 if repetida else 6, "evidencia": "E8", "razon": "Postura sin datos."},
                        {"oracion": 3, "evidencia": "E4", "razon": "No explica por qué."},
                        {"oracion": None, "evidencia": "E9", "razon": "No contrasta fuentes."},
                    ],
                }
            )
        if "<frase_del_estudiante>" in prompt:
            return json.dumps({"titulo": f"Análisis {next(_contador)}", **_partes()})
        if "<analisis_ya_hecho>" in prompt:
            return json.dumps({"afirmacion": 3, "sintesis": _palabras_unicas(130) + " (ICFES, 2025)."})
        if "<datos_medidos_del_texto>" in prompt:
            return json.dumps({"valoracion": "Usa sin embargo y por eso. " + _palabras_unicas(105), "oracion_ejemplo": 2})
        if "<area_de_mejora_que_trabaja>" in prompt:
            return json.dumps(
                {
                    "titulo": f"Actividad {next(_contador)}",
                    "afirmacion": 3,
                    "referente_men": "DBA 6",
                    "proposito": "Argumentar con razones (Weston, 2006), según el DBA 6 (MEN, 2016).",
                    "pasos": ["Leer una columna.", "Subrayar razones.", "Escribir un párrafo."],
                    "material": "Una columna de opinión breve.",
                    "producto": "Un párrafo argumentativo.",
                    "criterio_logro": "Da dos razones para su postura.",
                    "ayuda": "Trabajar con un organizador gráfico.",
                }
            )
        if "<areas_de_mejora>" in prompt:
            return json.dumps({"lecturas": [{"obra": 1, "razon": _palabras_unicas(55) + " ¿Cuál es la tesis?"}, {"obra": 2, "razon": _palabras_unicas(55) + " ¿De dónde sale el dato?"}]})
        if "<su_fortaleza_principal>" in prompt:
            return json.dumps({"mensaje": _palabras_unicas(80)})
        raise AssertionError("prompt no reconocido")

    return llm, llamadas


def _cadena(llm):
    return c7.CadenaV7(llm, buscar_referentes=lambda _consulta, _n: FICHAS)


def test_el_plan_extendido_tiene_la_forma_pedida_y_citas_literales():
    llm, _ = llm_simulado()
    r = _cadena(llm).ejecutar(TEXTO, ORACIONES, CATALOGO, 7)
    m = evaluar_plan(r["plan"], TEXTO)
    assert m["secciones_completas"]
    # las citas las pega el codigo por numero de oracion: siempre literales
    assert m["citas_total"] >= 5 and m["citas_no_verificables"] == []
    forma = estructura_extendida(r["plan"])
    assert len(forma["fortalezas"]) == 3 and len(forma["areas"]) == 3
    assert forma["semanas_desarrolladas"] == list(range(1, 8))
    assert m["lecturas_fuera_catalogo"] == [] and m["fuentes_no_permitidas"] == []
    assert not m["cronograma_ultima_semana_sin_reescritura"]
    assert "**Referencias**" in r["plan"] and "Weston, A. (2006)" in r["plan"]
    assert r["pendientes"] == []


def test_una_seleccion_con_oraciones_repetidas_se_pide_de_nuevo():
    llm, llamadas = llm_simulado(seleccion_mala_primero=True)
    r = _cadena(llm).ejecutar(TEXTO, ORACIONES, CATALOGO, 7)
    assert llamadas["seleccion"] == 2 and r["pendientes"] == []


def test_no_puede_decir_que_carece_de_conectores_si_los_hay():
    cadena = _cadena(lambda *_: json.dumps({"valoracion": "El texto carece de conectores. " + _palabras_unicas(100), "oracion_ejemplo": 1}))
    datos = cadena.analizar(TEXTO, ORACIONES)
    assert "sin embargo" in datos["conectores"] and "por eso" in datos["conectores"]
    cadena.valorar_escritura(ORACIONES, datos)
    assert any("sí usa conectores" in p for p in cadena.pendientes)


def test_la_evidencia_del_marco_la_escribe_el_codigo_con_su_texto_exacto():
    llm, _ = llm_simulado()
    r = _cadena(llm).ejecutar(TEXTO, ORACIONES, CATALOGO, 7)
    primera = r["artefactos"]["puntos"][0]  # fortaleza con evidencia E8
    assert "Esta operación corresponde a la evidencia del nivel crítico *establece la validez" in primera["parrafo"]
    area = next(p for p in r["artefactos"]["puntos"] if p["tipo"] == "area")
    assert "lo que falta desarrollar es la evidencia del nivel" in area["parrafo"]


def test_una_critica_al_autor_no_puede_ser_area_de_mejora():
    # Oracion 4: "Ademas, omite que muchos docentes usan el celular..." -- critica al autor
    def llm(prompt, _esquema, _max):
        return json.dumps(
            {
                "fortalezas": [{"oracion": 2, "evidencia": "E8", "razon": "x"}],
                "areas": [
                    {"oracion": 4, "evidencia": "E8", "razon": "x"},
                    {"oracion": 6, "evidencia": "E4", "razon": "x"},
                    {"oracion": None, "evidencia": "E9", "razon": "x"},
                ],
            }
        )

    oraciones = [
        "Este es mi texto sobre la columna.",
        "Sin embargo, el estudio no explica cómo se hizo.",
        "Tercera oración del texto de prueba.",
        "Además, la autora omite que muchos docentes usan el celular.",
        "Quinta oración del texto de prueba.",
        "Creo que hay que enseñar a usarlo en clase.",
    ]
    cadena = _cadena(llm)
    seleccion = cadena.seleccionar(oraciones, "SUFICIENTE")
    # el modelo insistio en los 3 intentos: el codigo la reemplaza por un area sin cita
    assert seleccion["areas"][0]["oracion"] is None
    assert seleccion["areas"][0]["razon"] == c7.RAZON_AREA_SUSTITUTA
    assert not any("critica al autor" in p for p in cadena.pendientes)



def test_una_oracion_usada_como_fortaleza_no_se_repite_como_area():
    # Verificacion del 16-oct: la misma frase salio como fortaleza 2 y area 2.
    def llm(prompt, _esquema, _max):
        return json.dumps(
            {
                "fortalezas": [{"oracion": 3, "evidencia": "E8", "razon": "x"}],
                "areas": [
                    {"oracion": 3, "evidencia": "E4", "razon": "x"},
                    {"oracion": 6, "evidencia": "E9", "razon": "x"},
                    {"oracion": 6, "evidencia": "E1", "razon": "x"},
                ],
            }
        )

    oraciones = [
        "Este es mi texto sobre la columna.",
        "Segunda oración del texto de prueba.",
        "Tercera oración del texto de prueba.",
        "Cuarta oración del texto de prueba.",
        "Quinta oración del texto de prueba.",
        "Creo que hay que enseñar a usarlo en clase.",
    ]
    cadena = _cadena(llm)
    seleccion = cadena.seleccionar(oraciones, "SUFICIENTE")
    assert [a["oracion"] for a in seleccion["areas"]] == [None, 6, None]
    assert not any("Repetiste" in p for p in cadena.pendientes)


def test_no_proponer_soluciones_es_critica_al_autor():
    assert c7._CRITICA_AL_AUTOR.search("[OTRO] tiene razón en criticar esta situación, aunque no propone soluciones concretas.")


def test_un_rotulo_dentro_de_la_cita_no_es_una_cita_valida():
    cadena = _cadena(lambda *_: "{}")
    assert cadena._errores_de_fuentes("se discute el tono (referente teórico: Weston, 2006)")

def test_texto_corto_pide_menos_puntos_y_no_cita_marcas():
    pedidos = []

    def llm(prompt, esquema, _max):
        if "<evidencias_del_marco>" in prompt:
            pedidos.append((esquema["properties"]["fortalezas"]["maxItems"], esquema["properties"]["areas"]["maxItems"]))
            assert "(no se puede elegir" in prompt  # la oracion que es solo una marca
            return json.dumps(
                {
                    "fortalezas": [{"oracion": 1, "evidencia": "E3", "razon": "Reacciona al texto."}],
                    "areas": [{"oracion": None, "evidencia": "E8", "razon": "x"}, {"oracion": None, "evidencia": "E9", "razon": "y"}],
                }
            )
        return llm_simulado()[0](prompt, esquema, _max)

    oraciones = ["El texto me parecio interesante.", "[OTRO]."]
    r = _cadena(llm).ejecutar(" ".join(oraciones), oraciones, CATALOGO, 4)
    assert pedidos == [(1, 2)]  # 1 fortaleza y 2 areas, no 3 y 3
    assert "None" not in r["plan"] and "«[OTRO].»" not in r["plan"]
    assert c7.CadenaV7.elegibles(oraciones) == {1}


def test_anio_equivocado_de_un_referente_y_referente_dentro_de_la_cita():
    cadena = _cadena(lambda *_: "{}")
    errores = cadena._errores_de_fuentes("según el DBA 6 (MEN, 2006), y (DBA 1, MEN, 2016)")
    assert any("Los DBA se citan (MEN, 2016)" in e for e in errores)
    assert any("No metas el referente dentro de la cita" in e for e in errores)
    assert cadena._errores_de_fuentes("según el DBA 6 (MEN, 2016) y (Solé, 1992; Cassany, 2006)") == []


def test_secuencia_de_siete_semanas():
    guias = c7.distribuir_semanas(7, 3)
    assert [(g["tipo"], g["area"]) for g in guias] == [
        ("area", 0), ("area", 0), ("area", 1), ("area", 1), ("area", 2), ("transferencia", None), ("reescritura", None)
    ]
    assert len(c7.distribuir_semanas(12, 3)) == 12 and c7.distribuir_semanas(2, 3)[-1]["tipo"] == "reescritura"
