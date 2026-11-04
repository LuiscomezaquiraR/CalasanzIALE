"""Cola de documentos (lectura_critica/cola.py) y trabajador
(lectura_critica/trabajador.py) contra PostgreSQL de verdad: lo delicado es
el SQL (orden, consecutivos, entrega unica, cancelacion). Cada prueba usa un
esquema temporal que se borra al final; sin PostgreSQL, se saltan."""

import dataclasses
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from lectura_critica import cifrado, cola, trabajador
from lectura_critica.db.connection import conectar


@pytest.fixture(autouse=True)
def clave_de_prueba(monkeypatch):
    clave = cifrado.generar_clave()
    monkeypatch.setattr(cifrado, "ARCHIVOS", dataclasses.replace(cifrado.ARCHIVOS, clave=clave))


@pytest.fixture
def conn():
    try:
        conexion = conectar()
    except Exception:
        pytest.skip("PostgreSQL no disponible")
    esquema = f"prueba_cola_{uuid.uuid4().hex[:8]}"
    cur = conexion.cursor()
    cur.execute(f"CREATE SCHEMA {esquema}")
    cur.execute(f"SET search_path TO {esquema}")
    cola.asegurar_tablas(cur)
    conexion.commit()
    yield conexion
    conexion.rollback()
    cur = conexion.cursor()
    cur.execute(f"DROP SCHEMA {esquema} CASCADE")
    conexion.commit()
    conexion.close()


def _encolar(cur, grupo="10A", thread="t1", nombre="ensayo.docx", modelo="qwen2.5:7b", ruta=None):
    return cola.encolar(
        cur, thread_id=thread, docente="docente1", grupo=grupo, nombre_archivo=nombre, ruta_archivo=ruta,
        extension=".docx", codigo_estudiante="PROD_x", modelo=modelo,
        parametros={"grafo": {"proveedor": "ollama", "modelo": modelo, "componente": "Critico", "version_prompt": "v7"}},
    )


def _terminar(cur, trabajo, minutos=30, resultado=None):
    cola.terminar(cur, trabajo, resultado or {"plan": "PLAN"}, None)
    cur.execute(
        "UPDATE trabajos SET iniciado_en = now() - make_interval(mins => %s), terminado_en = now() WHERE id = %s",
        (minutos, trabajo["id"]),
    )


# ------------------------------------------------------------- sin base


@pytest.mark.parametrize(
    "texto, grupo, resto",
    [
        ("GRUPO 10A sé exigente", "10A", "sé exigente"),
        ("grupo 10 a", "10A", ""),
        ("Curso: 9-2", "9-2", ""),
        ("grupo 11°B hazlo de 4 semanas", "11B", "hazlo de 4 semanas"),
        ("sin grupo aquí", None, "sin grupo aquí"),
        ("grupo 15A", None, "grupo 15A"),
    ],
)
def test_interpretar_grupo(texto, grupo, resto):
    assert cola.interpretar_grupo(texto) == (grupo, resto)


def test_identificador():
    assert cola.identificador("10A", 7) == "10A-07"
    assert cola.buscar_identificador("10a-02: cambia la semana 3") == "10A-02"
    assert cola.buscar_identificador("cancelar 9-2-11") == "9-2-11"
    assert cola.buscar_identificador("hazlo de 10 semanas") is None


def test_diagnostico_de_un_plan_v7():
    artefactos = {
        "puntos": [{"tipo": "fortaleza", "evidencia": "E3"}, {"tipo": "area", "evidencia": "E8"}, {"tipo": "area", "evidencia": "E9"}],
        "afirmacion": 2,
        "n_semanas": 7,
        "texto": "uno dos tres",
    }
    d = cola.diagnostico_de(artefactos, "ollama", "qwen2.5:7b")
    assert d["evidencias_fortalezas"] == ["E3"] and d["evidencias_areas"] == ["E8", "E9"]
    assert d["afirmacion"] == 2 and d["semanas"] == 7 and d["palabras_texto"] == 3
    assert cola.diagnostico_de(None, "ollama", "m") is None  # modo avanzado


# ------------------------------------------------------------- con base


def test_consecutivo_por_grupo_y_nombre_cifrado(conn):
    cur = conn.cursor()
    assert _encolar(cur, "10A", nombre="maria_perez.docx")["identificador"] == "10A-01"
    assert _encolar(cur, "10A")["identificador"] == "10A-02"
    assert _encolar(cur, "10B")["identificador"] == "10B-01"
    cur.execute("SELECT nombre_archivo_cifrado FROM trabajos ORDER BY id LIMIT 1")
    assert b"maria" not in bytes(cur.fetchone()[0])


def test_se_procesan_en_orden_y_se_entregan_en_orden(conn):
    cur = conn.cursor()
    a, b = _encolar(cur, nombre="a.docx"), _encolar(cur, nombre="b.docx")
    primero = cola.tomar_siguiente(cur)
    assert primero["identificador"] == a["identificador"] and primero["nombre_archivo"] == "a.docx"
    assert cola.por_entregar(cur, "t1") == []  # a sigue en curso
    _terminar(cur, primero)
    listos = cola.por_entregar(cur, "t1")
    assert [t["identificador"] for t in listos] == ["10A-01"] and listos[0]["resultado"] == {"plan": "PLAN"}
    assert listos[0]["minutos"] == 30
    # entrega unica aunque dos pestanas lo intenten
    assert cola.reclamar_entrega(cur, a["id"]) and not cola.reclamar_entrega(cur, a["id"])
    assert cola.por_entregar(cur, "t1") == []
    segundo = cola.tomar_siguiente(cur)
    assert segundo["id"] == b["id"] and cola.tomar_siguiente(cur) is None


def test_un_error_tambien_se_entrega_y_no_frena_la_cola(conn):
    cur = conn.cursor()
    a, b = _encolar(cur), _encolar(cur)
    cola.fallar(cur, cola.tomar_siguiente(cur)["id"], "error interno: ValueError.")
    assert cola.tomar_siguiente(cur)["id"] == b["id"]
    listos = cola.por_entregar(cur, "t1")
    assert listos[0]["estado"] == "error" and listos[0]["error"] == "error interno: ValueError."


def test_cancelar_solo_lo_pendiente(conn):
    cur = conn.cursor()
    a, b, c = _encolar(cur), _encolar(cur, ruta="x.enc"), _encolar(cur)
    cola.tomar_siguiente(cur)  # a empieza
    assert cola.cancelar(cur, "t1", "10A-01") == []  # ya empezo
    assert cola.cancelar(cur, "t1", "10A-02") == [{"identificador": "10A-02", "ruta_archivo": "x.enc"}]
    assert [x["identificador"] for x in cola.cancelar(cur, "t1")] == ["10A-03"]
    assert cola.cancelar(cur, "otro-chat") == []
    # lo cancelado no bloquea la entrega en orden
    assert cola.tomar_siguiente(cur) is None


def test_un_plan_interrumpido_vuelve_a_la_cola(conn):
    cur = conn.cursor()
    a = _encolar(cur)
    cola.tomar_siguiente(cur)
    assert cola.recuperar_interrumpidos(cur) == 1
    assert cola.tomar_siguiente(cur)["id"] == a["id"]


def test_tiempo_estimado(conn):
    cur = conn.cursor()
    # sin historia: 40 minutos por plan
    assert cola.duracion_estimada(cur, "qwen2.5:7b") == 40 * 60
    for minutos in (20, 30):
        _encolar(cur)
        _terminar(cur, cola.tomar_siguiente(cur), minutos)
    # con menos de 3 planes no se confia en la historia
    assert cola.duracion_estimada(cur, "qwen2.5:7b") == 40 * 60
    _encolar(cur)
    _terminar(cur, cola.tomar_siguiente(cur), 50)
    assert cola.duracion_estimada(cur, "qwen2.5:7b") == 30 * 60  # mediana de 20, 30 y 50
    assert cola.duracion_estimada(cur, "otro-modelo") == 40 * 60

    _encolar(cur, thread="otro-docente")
    _encolar(cur, thread="t1", nombre="mio.docx")
    en_curso = cola.tomar_siguiente(cur)
    cur.execute("UPDATE trabajos SET iniciado_en = %s WHERE id = %s", (datetime.now(timezone.utc) - timedelta(minutes=10), en_curso["id"]))
    ahora = datetime.now(timezone.utc)
    mios = cola.estado_de_la_cola(cur, "t1", ahora)
    # el del otro docente va adelante (le faltan ~20 min) y el mio dura ~30
    assert [m["nombre_archivo"] for m in mios] == ["mio.docx"]
    espera = (mios[0]["empieza"] - ahora).total_seconds() / 60
    assert 19 <= espera <= 21
    assert round((mios[0]["termina"] - mios[0]["empieza"]).total_seconds() / 60) == 30


def test_el_ajuste_del_chat_se_guarda(conn):
    cur = conn.cursor()
    a = _encolar(cur)
    _terminar(cur, {**cola.tomar_siguiente(cur)}, resultado={"plan": "PLAN", "plan_v7": {"x": 1}, "otro": "se conserva"})
    assert cola.resultado_entregado(cur, "t1") is None  # aun no se entrega
    cola.reclamar_entrega(cur, a["id"])
    cola.actualizar_resultado(cur, a["id"], {"plan": "PLAN AJUSTADO", "plan_v7": {"x": 2}})
    r = cola.resultado_entregado(cur, "t1", "10A-01")
    assert r["identificador"] == "10A-01" and r["resultado"] == {"plan": "PLAN AJUSTADO", "plan_v7": {"x": 2}, "otro": "se conserva"}
    assert cola.ultimo_grupo(cur, "t1") == "10A" and cola.ultimo_grupo(cur, "nadie") is None


def test_latido_del_trabajador(conn):
    cur = conn.cursor()
    assert not cola.trabajador_activo(cur)
    cola.latir(cur)
    assert cola.trabajador_activo(cur)


# ----------------------------------------------------------- trabajador


class GrafoFalso:
    def __init__(self, falla=False):
        self.falla, self.entradas = falla, []

    def stream(self, entrada, stream_mode):
        self.entradas.append(entrada)
        assert Path(entrada["ruta_documento"]).read_bytes() == b"contenido del docx"
        yield "updates", {"leer_documento": {"texto_documento": "texto anonimizado", "oraciones_documento": ["texto"]}}
        yield "custom", {"progreso": "Semana 2 de 7"}
        if self.falla:
            raise ValueError("ruta interna /secreta")
        artefactos = {"puntos": [{"tipo": "area", "evidencia": "E8"}], "afirmacion": 1, "n_semanas": 7, "texto": "texto anonimizado"}
        yield "updates", {"generar_plan": {"plan_mejora": "PLAN", "problemas_pendientes": ["revisar"], "plan_v7": artefactos}}


@pytest.fixture
def sin_aprendizaje(monkeypatch):
    monkeypatch.setattr(trabajador, "APRENDIZAJE", dataclasses.replace(trabajador.APRENDIZAJE, activo=False))


def _documento_cifrado(tmp_path) -> str:
    ruta = tmp_path / "doc.enc"
    ruta.write_bytes(cifrado.cifrar_bytes(b"contenido del docx"))
    return str(ruta)


def test_el_trabajador_procesa_guarda_y_borra_el_documento(conn, tmp_path, sin_aprendizaje):
    cur = conn.cursor()
    ruta = _documento_cifrado(tmp_path)
    t = _encolar(cur, ruta=ruta)
    conn.commit()
    grafo = GrafoFalso()
    assert trabajador.atender_uno(conn, grafo) is True
    assert not Path(ruta).exists()
    assert grafo.entradas[0]["codigo_estudiante"] == "PROD_x"
    listo = cola.por_entregar(cur, "t1")[0]
    assert listo["estado"] == "listo" and listo["resultado"]["plan"] == "PLAN"
    assert listo["resultado"]["estado_refinamiento"]["texto_documento"] == "texto anonimizado"
    cur.execute("SELECT identificador, afirmacion, evidencias_areas FROM diagnosticos WHERE id_trabajo = %s", (t["id"],))
    assert cur.fetchone() == ("10A-01", 1, ["E8"])
    assert trabajador.atender_uno(conn, grafo) is False  # no queda nada


def test_si_el_grafo_falla_el_docente_no_ve_detalles_internos(conn, tmp_path, sin_aprendizaje):
    cur = conn.cursor()
    ruta = _documento_cifrado(tmp_path)
    _encolar(cur, ruta=ruta)
    conn.commit()
    trabajador.atender_uno(conn, GrafoFalso(falla=True))
    fallido = cola.por_entregar(cur, "t1")[0]
    assert fallido["estado"] == "error" and "secreta" not in fallido["error"] and "ValueError" in fallido["error"]
    assert not Path(ruta).exists()


def test_aprobar_y_ajustar_despues_quita_la_aprobacion(conn):
    cur = conn.cursor()
    a = _encolar(cur)
    t = cola.tomar_siguiente(cur)
    cola.terminar(cur, t, {"plan": "PLAN"}, {"proveedor": "ollama", "modelo": "m", "afirmacion": 3,
                                             "evidencias_fortalezas": ["E1"], "evidencias_areas": ["E8"],
                                             "semanas": 7, "palabras_texto": 100})
    assert cola.aprobar(cur, "t1") is None  # aun no se entrega
    cola.reclamar_entrega(cur, a["id"])
    assert cola.aprobar(cur, "t1", "10A-01") == "10A-01"
    cur.execute("SELECT t.aprobado_en IS NOT NULL, d.aprobado FROM trabajos t JOIN diagnosticos d ON d.id_trabajo = t.id")
    assert cur.fetchone() == (True, True)
    # el docente cambia el nivel: su diagnostico es el que cuenta, y debe volver a aprobar
    cola.actualizar_diagnostico(cur, a["id"], {"afirmacion": 2, "evidencias_fortalezas": ["E1", "E8"],
                                               "evidencias_areas": [], "semanas": 7})
    cola.actualizar_resultado(cur, a["id"], {"plan": "PLAN AJUSTADO"})
    cur.execute("""SELECT t.aprobado_en IS NOT NULL, d.aprobado, d.ajustado_por_docente, d.afirmacion, d.evidencias_areas
                   FROM trabajos t JOIN diagnosticos d ON d.id_trabajo = t.id""")
    assert cur.fetchone() == (False, False, True, 2, [])

class ReadTimeout(Exception):
    """Mismo nombre que httpx.ReadTimeout: el trabajador reconoce por nombre."""


class GrafoQueSeCuelga(GrafoFalso):
    def stream(self, entrada, stream_mode):
        self.entradas.append(entrada)
        yield "updates", {"leer_documento": {"texto_documento": "t", "oraciones_documento": ["t"]}}
        raise ReadTimeout("timed out")


def test_un_error_pasajero_reintenta_conservando_el_documento(conn, tmp_path, sin_aprendizaje, monkeypatch):
    monkeypatch.setattr(trabajador, "ESPERA_ANTES_DE_REINTENTAR_SEGUNDOS", 0)
    cur = conn.cursor()
    ruta = _documento_cifrado(tmp_path)
    _encolar(cur, ruta=ruta)
    conn.commit()
    grafo = GrafoQueSeCuelga()
    for intento in (1, 2):
        trabajador.atender_uno(conn, grafo)
        cur.execute("SELECT estado, intentos FROM trabajos")
        assert cur.fetchone() == ("pendiente", intento) and Path(ruta).exists()
        assert cola.por_entregar(cur, "t1") == []  # el docente no ve el error pasajero
    trabajador.atender_uno(conn, grafo)  # tercer intento: ahora si falla
    fallido = cola.por_entregar(cur, "t1")[0]
    assert fallido["estado"] == "error" and "ReadTimeout" in fallido["error"] and not Path(ruta).exists()
    assert len(grafo.entradas) == 3


def test_que_errores_son_pasajeros():
    from lectura_critica.llm.uso import LimiteTokensExcedido

    assert trabajador.es_pasajero(ReadTimeout("x"))
    assert trabajador.es_pasajero(RuntimeError("Ollama: use of closed network connection"))
    assert not trabajador.es_pasajero(ValueError("documento sin texto"))
    assert not trabajador.es_pasajero(LimiteTokensExcedido("limite"))
