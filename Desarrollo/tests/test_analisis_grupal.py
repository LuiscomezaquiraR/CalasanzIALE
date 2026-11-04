"""G3 (agents/analisis_grupal.py): seleccion, conteos exactos, sintesis sin
cifras inventadas, plan de aula con la etapa de semanas de v7 e informe por
la cola. Lo que toca la base usa el esquema temporal de test_cola."""

import json
from datetime import date, datetime, timezone

import pytest

from lectura_critica import cola, trabajador
from lectura_critica.agents import analisis_grupal as g3
from tests.test_cadena_v7 import FICHAS, _cadena, llm_simulado
from tests.test_cola import clave_de_prueba, conn, sin_aprendizaje  # noqa: F401 (fixtures)

HOY = date(2026, 10, 17)


def _d(ident, grupo, nivel, fortalezas, areas, aprobado=False, ajustado=False):
    return {"identificador": ident, "grupo": grupo, "fecha": datetime(2026, 10, 16, tzinfo=timezone.utc), "afirmacion": nivel,
            "fortalezas": fortalezas, "areas": areas, "aprobado": aprobado, "ajustado": ajustado}


DIAGNOSTICOS = [
    _d("10A-01", "10A", 1, ["E1"], ["E8", "E11", "E6"], aprobado=True),
    _d("10A-02", "10A", 2, ["E1", "E3"], ["E8", "E11"]),
    _d("10A-03", "10A", 2, ["E3"], ["E8", "E9"], ajustado=True),
    _d("10A-04", "10A", 3, ["E8"], ["E1", "E11"]),  # critico con un area literal
    _d("10B-01", "10B", 2, ["E1"], ["E6", "E9"]),
]


@pytest.mark.parametrize(
    "texto, esperado",
    [
        ("informe 10A", {"grupos": ["10A"], "grado": None, "semanas": 4}),
        ("informe 10A y 10B", {"grupos": ["10A", "10B"], "grado": None}),
        ("informe de 10A, 10B y 9-2", {"grupos": ["10A", "10B", "9-2"]}),
        ("informe grado 10", {"grupos": [], "grado": 10}),
        ("análisis del grupo 11B de 6 semanas", {"grupos": ["11B"], "semanas": 6}),
        ("informe", {"grupos": [], "grado": None}),
    ],
)
def test_interpretar_seleccion(texto, esperado):
    sel = g3.interpretar_seleccion(texto, HOY)
    assert {k: sel[k] for k in esperado} == esperado


def test_fechas_de_la_seleccion():
    sel = g3.interpretar_seleccion("informe 10A desde el 1 de octubre hasta el 15/10/2026", HOY)
    assert sel["grupos"] == ["10A"] and sel["desde"] == date(2026, 10, 1) and sel["hasta"] == date(2026, 10, 15)
    assert g3.nombre_de_la_seleccion(sel) == "10A desde el 01/10/2026 hasta el 15/10/2026"


def test_los_conteos_son_exactos():
    ag = g3.agregar(DIAGNOSTICOS)
    assert ag["total"] == 5 and ag["aprobados"] == 1 and ag["ajustados"] == 1
    assert ag["niveles"] == {1: {"n": 1, "porcentaje": 20}, 2: {"n": 3, "porcentaje": 60}, 3: {"n": 1, "porcentaje": 20}}
    principal = ag["debilidades"][0]
    assert principal["codigo"] == "E8" and principal["n"] == 3 and principal["identificadores"] == ["10A-01", "10A-02", "10A-03"]
    assert [f["codigo"] for f in ag["debilidades"][:3]] == ["E8", "E11", "E6"]  # empate 3/3/2: por codigo
    assert ag["incoherentes"] == ["10A-04"]
    grupos = {g["grupo"]: g for g in ag["por_grupo"]}
    assert grupos["10A"]["n"] == 4 and grupos["10B"]["debilidad_principal"]["codigo"] == "E6"


def _cadena_con(respuestas_sintesis):
    base, _ = llm_simulado()
    respuestas = list(respuestas_sintesis)

    def llm(prompt, esquema, max_tokens):
        if "<datos_del_grupo>" in prompt:
            return json.dumps({"sintesis": respuestas.pop(0)})
        return base(prompt, esquema, max_tokens)

    return _cadena(llm)


def test_la_sintesis_no_puede_inventar_cifras():
    ag = g3.agregar(DIAGNOSTICOS)
    relleno = " ".join(["el grupo muestra un desempeño heterogéneo en lectura crítica"] * 14)
    inventada = f"El 73 % del grupo está en nivel inferencial. {relleno} (ICFES, 2025)."
    buena = f"El 60 % del grupo, 3 de 5 estudiantes, está en nivel inferencial. {relleno} (ICFES, 2025)."
    cadena = _cadena_con([inventada, buena])
    assert g3.redactar_sintesis(cadena, ag, "10A y 10B") == buena


def test_el_plan_de_aula_reutiliza_la_etapa_de_semanas():
    ag = g3.agregar(DIAGNOSTICOS)
    cadena = _cadena_con([])
    semanas = g3.disenar_plan_de_aula(cadena, ag, 4)
    assert [s["numero"] for s in semanas] == [1, 2, 3, 4]
    assert semanas[-1]["titulo"].startswith("Reescritura")  # la ultima siempre es la reescritura
    areas = g3.areas_del_grupo(ag, lambda _consulta, _n: FICHAS)
    assert "3 de 5 estudiantes (60 %)" in areas[0]["parrafo"] and len(areas) == 3


def test_el_informe_tiene_sus_secciones_y_solo_identificadores():
    ag = g3.agregar(DIAGNOSTICOS)
    texto = g3.ensamblar(ag, "10A y 10B", "Síntesis.", [])
    for parte in ("Distribución por nivel", "Lo que más le cuesta", "Fortalezas comunes", "Comparación entre grupos",
                  "Subgrupos sugeridos", "10A-01, 10A-02, 10A-03", "Revisa estos diagnósticos:** 10A-04"):
        assert parte in texto
    # ninguna frase de estudiante: las unicas comillas son el ejemplo de la alerta («el nivel es…»)
    assert texto.count("«") == 1 and "«el nivel es…»" in texto


# ------------------------------------------------------------- con base


def _plan_entregado(cur, grupo, ident_n, nivel, areas, fortalezas=("E1",)):
    t = cola.encolar(cur, thread_id="t1", docente="d", grupo=grupo, nombre_archivo="x.docx", ruta_archivo=None,
                     extension=".docx", codigo_estudiante="P", modelo="m", parametros={"grafo": {}})
    trabajo = cola.tomar_siguiente(cur)
    cola.terminar(cur, trabajo, {"plan": "P"}, {"proveedor": "ollama", "modelo": "m", "afirmacion": nivel,
                                                 "evidencias_fortalezas": list(fortalezas), "evidencias_areas": areas,
                                                 "semanas": 7, "palabras_texto": 100})
    cola.reclamar_entrega(cur, t["id"])
    return t


def test_cargar_por_grupo_grado_y_solo_lo_entregado(conn):
    cur = conn.cursor()
    _plan_entregado(cur, "10A", 1, 2, ["E8"])
    _plan_entregado(cur, "10B", 1, 3, ["E11"])
    _plan_entregado(cur, "11A", 1, 1, ["E1"])
    cola.encolar(cur, thread_id="t1", docente="d", grupo="10A", nombre_archivo="y.docx", ruta_archivo=None,
                 extension=".docx", codigo_estudiante="P", modelo="m", parametros={})  # pendiente: no cuenta
    base = {"grado": None, "desde": None, "hasta": None, "semanas": 4}
    assert [d["identificador"] for d in g3.cargar_diagnosticos(cur, {**base, "grupos": ["10A"]})] == ["10A-01"]
    assert len(g3.cargar_diagnosticos(cur, {**base, "grupos": ["10A", "10B"]})) == 2
    assert {d["grupo"] for d in g3.cargar_diagnosticos(cur, {**base, "grupos": [], "grado": 10})} == {"10A", "10B"}
    assert g3.cargar_diagnosticos(cur, {**base, "grupos": ["10A"], "desde": date(2099, 1, 1)}) == []


def test_un_informe_va_por_la_cola_y_no_se_confunde_con_los_planes(conn, monkeypatch, sin_aprendizaje):
    cur = conn.cursor()
    plan = _plan_entregado(cur, "10A", 1, 2, ["E8"])
    inf = cola.encolar_informe(cur, thread_id="t1", docente="d", nombre="10A", modelo="m",
                               parametros={"seleccion": {"grupos": ["10A"], "grado": None, "desde": "2026-10-01",
                                                         "hasta": None, "semanas": 4},
                                           "proveedor": "ollama", "modelo": "m"})
    assert inf["identificador"] == "INF-01" and cola.buscar_identificador("ver INF-01") == "INF-01"
    conn.commit()
    vistas = []

    def informe_falso(cadena, cursor, seleccion):
        vistas.append(seleccion)
        return {"informe": "## 📊 Informe: 10A", "pendientes": [], "semanas": [],
                "agregado": {"total": 1, "debilidades": [{"codigo": "E8"}]}}

    monkeypatch.setattr(g3, "generar_informe", informe_falso)
    assert trabajador.atender_uno(conn, grafo=None)
    assert vistas[0]["desde"] == date(2026, 10, 1)  # la fecha vuelve a ser fecha
    entregado = cola.por_entregar(cur, "t1")[0]
    assert entregado["identificador"] == "INF-01" and entregado["resultado"]["informe"].startswith("## 📊")
    cola.reclamar_entrega(cur, entregado["id"])
    # los ajustes, la aprobacion y el grupo de la conversacion siguen siendo de los planes
    assert cola.resultado_entregado(cur, "t1")["identificador"] == plan["identificador"]
    assert cola.ultimo_grupo(cur, "t1") == "10A"
    assert cola.duracion_estimada(cur, "m", "informe") == cola.DURACION_INFORME_POR_DEFECTO_SEGUNDOS
