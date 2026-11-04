"""Fase 4: banco de actividades aprobadas (rag/actividades.py). Lo que toca
Qdrant usa una coleccion temporal y embeddings simulados; sin Qdrant, se salta."""

import hashlib
import json
import uuid

import pytest

from lectura_critica import cola, trabajador
from lectura_critica.agents import cadena_v7 as c7
from lectura_critica.rag import actividades
from lectura_critica.rag.embeddings import DIMENSION_EMBEDDINGS
from tests.test_cadena_v7 import CATALOGO, ORACIONES, TEXTO, _cadena, llm_simulado
from tests.test_cola import clave_de_prueba, conn  # noqa: F401 (fixtures)


def _vector(texto: str) -> list[float]:
    semilla = hashlib.sha256(texto.encode("utf-8")).digest()
    return [(semilla[i % 32] + i) % 97 / 97 + 0.01 for i in range(DIMENSION_EMBEDDINGS)]


@pytest.fixture
def banco(monkeypatch):
    from lectura_critica.rag.qdrant_client import obtener_cliente

    try:
        cliente = obtener_cliente()
        cliente.get_collections()
    except Exception:
        pytest.skip("Qdrant no disponible")
    nombre = f"prueba_actividades_{uuid.uuid4().hex[:8]}"
    monkeypatch.setattr(actividades, "COLECCION", nombre)
    monkeypatch.setattr(actividades, "generar", lambda textos: [_vector(t) for t in textos])
    yield cliente
    if cliente.collection_exists(nombre):
        cliente.delete_collection(nombre)


def _plan():
    llm, _ = llm_simulado()
    return _cadena(llm).ejecutar(TEXTO, ORACIONES, CATALOGO, 7)


def test_que_semanas_entran_al_banco():
    r = _plan()
    a = r["artefactos"]
    acts = actividades.actividades_de({"plan_v7": a}, "documento")
    guias = c7.distribuir_semanas(7, 3)
    de_area = [g for g in guias if g["tipo"] == "area"]
    # ni la transferencia ni la reescritura (plantilla fija)
    assert len(acts) == len(de_area) == 5
    areas = [p["evidencia"] for p in a["puntos"] if p["tipo"] == "area"]
    assert [x["evidencia"] for x in acts] == [areas[g["area"]] for g in de_area]
    assert all(x["origen"] == "plan" and x["tipo_produccion"] == "comentario" for x in acts)


def test_no_entra_nada_con_texto_del_estudiante():
    actividad = {"titulo": "Debate", "proposito": "Discutir.", "pasos": ["Leer."], "material": "Columna."}
    assert actividades.limpia(actividad, ORACIONES)
    assert not actividades.limpia({**actividad, "proposito": "Hablar con [PERSONA]."}, ORACIONES)
    frase = "prohibir el celular mejora la concentración"  # 6 palabras de ORACIONES[0]
    assert not actividades.limpia({**actividad, "pasos": [f"Discutir si {frase} en clase."]}, ORACIONES)


def test_indexar_buscar_y_quitar(banco):
    acts = actividades.actividades_de({"plan_v7": _plan()["artefactos"]}, "documento")
    assert actividades.indexar(7, "10A-07", acts) == 5
    assert actividades.indexar(7, "10A-07", acts) == 5 and actividades.contar() == 5  # reindexar no duplica
    evidencia = acts[0]["evidencia"]
    halladas = actividades.buscar(evidencia, "sustentar la postura", 2)
    assert halladas and all(h["evidencia"] == evidencia and h["identificador"] == "10A-07" for h in halladas)
    actividades.quitar(7)
    assert actividades.contar() == 0 and actividades.buscar(evidencia, "x") == []


def test_aprobar_indexa_y_ajustar_saca_del_banco(conn, banco):  # noqa: F811
    cur = conn.cursor()
    t = cola.encolar(cur, thread_id="t1", docente="d", grupo="10A", nombre_archivo="x.docx", ruta_archivo=None,
                     extension=".docx", codigo_estudiante="P", modelo="m", parametros={})
    cola.terminar(cur, cola.tomar_siguiente(cur), {"plan": "P", "plan_v7": _plan()["artefactos"]}, None)
    cola.reclamar_entrega(cur, t["id"])
    conn.commit()
    trabajador.sincronizar_actividades(conn)
    assert actividades.contar() == 0  # sin aprobacion no entra nada
    cola.aprobar(cur, "t1", "10A-01")
    conn.commit()
    trabajador.sincronizar_actividades(conn)
    assert actividades.contar() == 5 and cola.por_indexar(cur) == []
    cola.actualizar_resultado(cur, t["id"], {"plan": "AJUSTADO"})  # el docente lo ajusta: pierde la aprobacion
    conn.commit()
    trabajador.sincronizar_actividades(conn)
    assert actividades.contar() == 0


def test_la_semana_usa_lo_aprobado_como_referencia_y_no_lo_copia():
    aprobada = {"titulo": "Debate sobre el uso del celular", "fase": "Modelado", "proposito": "Argumentar.",
                "pasos": ["Formar dos equipos con posturas opuestas sobre el tema", "Preparar tres razones"],
                "material": "Columna de opinión.", "identificador": "10B-03"}
    base, _ = llm_simulado()
    prompts, intento = [], {"n": 0}

    def llm(prompt, esquema, max_tokens):
        if "<area_de_mejora_que_trabaja>" in prompt:
            prompts.append(prompt)
            intento["n"] += 1
            obj = json.loads(base(prompt, esquema, max_tokens))
            if intento["n"] == 1:
                obj["titulo"] = aprobada["titulo"]  # la primera vez la copia
            return json.dumps(obj)
        return base(prompt, esquema, max_tokens)

    llamadas = []
    cadena = c7.CadenaV7(llm, buscar_referentes=lambda _c, _n: [],
                         buscar_actividades=lambda ev, consulta, n: llamadas.append(ev) or [aprobada])
    areas = [{"titulo": "Sustentar la postura", "parrafo": "Le falta dar razones.", "razon": "x", "fichas": [], "evidencia": "E8"}]
    guia = c7.distribuir_semanas(4, 1)[0]
    semana = cadena.desarrollar_semana(guia, 4, areas, [], [])
    assert llamadas == ["E8"] and "Debate sobre el uso del celular" in prompts[0]
    assert len(prompts) == 2 and "Copiaste una actividad aprobada" in prompts[1]
    assert semana["titulo"] != aprobada["titulo"] and semana["inspirada_en"] == ["10B-03"]
