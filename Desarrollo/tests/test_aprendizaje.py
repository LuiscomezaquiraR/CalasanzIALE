from types import SimpleNamespace

import pytest

from lectura_critica.agents.nodes import recuperar_vectorial as rv
from lectura_critica.ingest import aprendizaje

TEXTO = " ".join(["palabra"] * 60)
ORACIONES = ["Primera oracion del ensayo.", "Segunda oracion del ensayo.", "Tercera oracion."]


class QdrantFalso:
    def __init__(self, ya_indexadas=0):
        self.ya_indexadas = ya_indexadas
        self.payload_actualizado = None

    def count(self, collection_name, count_filter, exact):
        return SimpleNamespace(count=self.ya_indexadas)



@pytest.fixture
def entorno(monkeypatch):
    registro = {"indexado": None}
    qdrant = QdrantFalso()
    monkeypatch.setattr(aprendizaje, "obtener_cliente", lambda: qdrant)
    monkeypatch.setattr(aprendizaje, "registrar_estudiante_y_evaluacion", lambda cur, codigo, curso: 7)
    monkeypatch.setattr(aprendizaje, "guardar_produccion_textual", lambda cur, **kw: registro.setdefault("guardado", kw) and 99)
    monkeypatch.setattr(aprendizaje.embeddings, "generar", lambda oraciones: [[0.0]] * len(oraciones))
    monkeypatch.setattr(aprendizaje, "indexar_lote", lambda vectores, payloads: registro.update(indexado=payloads))
    return qdrant, registro


def test_incorpora_solo_el_texto_anonimizado_sin_curso(entorno):
    _, registro = entorno
    res = aprendizaje.incorporar_produccion(None, TEXTO, ORACIONES, "Critico")
    assert res["incorporada"] and res["id_produccion"] == 99 and res["oraciones"] == 3
    assert registro["guardado"]["texto_original"] == TEXTO
    payload = registro["indexado"][0]
    assert payload["estado_validacion"] == "pendiente" and payload["origen"] == "frontend"
    assert payload["id_estudiante_anonimizado"].startswith("PROD_")


def test_texto_corto_no_se_incorpora(entorno):
    res = aprendizaje.incorporar_produccion(None, "Muy corto.", ORACIONES, "Critico")
    assert not res["incorporada"] and "corto" in res["motivo"]


def test_documento_repetido_no_se_incorpora_dos_veces(entorno):
    qdrant, registro = entorno
    qdrant.ya_indexadas = 2  # 2 de 3 oraciones ya estan en el corpus
    res = aprendizaje.incorporar_produccion(None, TEXTO, ORACIONES, "Critico")
    assert not res["incorporada"] and registro["indexado"] is None


def test_la_recuperacion_no_devuelve_oraciones_del_propio_documento(monkeypatch):
    resultados = [
        {"texto": "Primera oracion del ensayo.", "relevancia": 1.0},
        {"texto": "Oracion de otro estudiante.", "relevancia": 0.8},
    ]
    monkeypatch.setattr(rv, "buscar_ejemplos", lambda oracion, componente: resultados)
    monkeypatch.setattr(rv, "USAR_EJEMPLOS_DE_ESTUDIANTES", True)
    salida = rv.recuperar_vectorial({"oraciones_documento": ORACIONES, "componente": "Critico"})
    assert [e["texto"] for e in salida["ejemplos_similares"]] == ["Oracion de otro estudiante."]


def test_por_defecto_no_se_usan_textos_de_otros_estudiantes(monkeypatch):
    # Decision del 15-oct-2026: el analisis no se apoya en textos de otros
    # estudiantes (el modelo llego a citarlos como si fueran del evaluado).
    llamado = []
    monkeypatch.setattr(rv, "buscar_ejemplos", lambda oracion, componente: llamado.append(oracion) or [])
    salida = rv.recuperar_vectorial({"oraciones_documento": ORACIONES, "componente": "Critico"})
    assert salida["ejemplos_similares"] == [] and llamado == []
