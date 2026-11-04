import asyncio
import json

import pytest
from chainlit.data.sql_alchemy import SQLAlchemyDataLayer

from lectura_critica.db import historial_cifrado as hc

PLAN = "### 1. Diagnóstico\n- «el autor no da datos» — cuestiona la evidencia."


def test_ida_y_vuelta_y_compatibilidad_con_texto_plano():
    cifrado = hc.cifrar_texto(PLAN)
    assert cifrado.startswith(hc.PREFIJO) and "autor" not in cifrado
    assert hc.descifrar_texto(cifrado) == PLAN
    assert hc.descifrar_texto("fila vieja sin cifrar") == "fila vieja sin cifrar"
    assert hc.cifrar_texto(cifrado) == cifrado  # no se cifra dos veces
    assert hc.cifrar_texto(None) is None and hc.cifrar_texto("") == ""


@pytest.fixture
def capa(monkeypatch):
    escrito = {}

    async def create_step(self, step_dict):
        escrito["step"] = step_dict

    async def update_thread(self, thread_id, name=None, user_id=None, metadata=None, tags=None):
        escrito["hilo"] = {"name": name, "metadata": metadata}

    async def get_all_user_threads(self, user_id=None, thread_id=None):
        return [
            {
                "name": hc.cifrar_texto("Plan de Juan"),
                "metadata": json.dumps({"name": hc.cifrar_texto("Plan de Juan")}),
                "steps": [{"input": "", "output": hc.cifrar_texto(PLAN)}],
            }
        ]

    monkeypatch.setattr(SQLAlchemyDataLayer, "create_step", create_step)
    monkeypatch.setattr(SQLAlchemyDataLayer, "update_thread", update_thread)
    monkeypatch.setattr(SQLAlchemyDataLayer, "get_all_user_threads", get_all_user_threads)
    monkeypatch.setattr(SQLAlchemyDataLayer, "__init__", lambda self, **kw: None)
    return hc.SQLAlchemyDataLayerCifrado(conninfo="x"), escrito


def test_lo_que_llega_a_la_base_va_cifrado(capa):
    data_layer, escrito = capa
    original = {"id": "1", "threadId": "t", "output": PLAN, "input": "instrucciones"}
    asyncio.run(data_layer.create_step(original))
    assert escrito["step"]["output"].startswith(hc.PREFIJO) and escrito["step"]["input"].startswith(hc.PREFIJO)
    assert original["output"] == PLAN  # no altera el dict que usa Chainlit en memoria
    asyncio.run(data_layer.update_thread("t", name="Plan de Juan", metadata={"name": "Plan de Juan"}))
    assert escrito["hilo"]["name"].startswith(hc.PREFIJO)
    assert escrito["hilo"]["metadata"]["name"].startswith(hc.PREFIJO)


def test_el_docente_ve_su_historial_descifrado(capa):
    data_layer, _ = capa
    hilo = asyncio.run(data_layer.get_all_user_threads(user_id="u"))[0]
    assert hilo["name"] == "Plan de Juan"
    assert json.loads(hilo["metadata"])["name"] == "Plan de Juan"
    assert hilo["steps"][0]["output"] == PLAN
