import dataclasses
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import lectura_critica.llm as llm
from lectura_critica.config import ClaudeConfig
from lectura_critica.llm import chatgpt, claude, gemini, uso
from lectura_critica.llm.uso import LimiteTokensExcedido, Presupuesto, RespuestaRechazada, Uso


def _limites(monkeypatch, plan=300_000, mes=2_000_000):
    monkeypatch.setattr(uso, "NUBE", dataclasses.replace(uso.NUBE, limite_tokens_plan=plan, limite_tokens_mes=mes))


def _conector(monkeypatch, proveedor="claude", consumo=Uso(1000, 500)):
    llamadas = []

    def falso(*args):
        llamadas.append(args)
        return "{}", consumo

    monkeypatch.setitem(llm._NUBE, proveedor, falso)
    return llamadas


def test_cada_llamada_suma_al_mes_del_proveedor(monkeypatch):
    _conector(monkeypatch)
    llm.generar("P", proveedor="claude")
    llm.generar("P", proveedor="claude")
    registro = json.loads(Path(uso.NUBE.registro_uso).read_text(encoding="utf-8"))
    assert registro[uso._mes()]["claude"] == {"entrada": 2000, "salida": 1000, "llamadas": 2}
    assert uso.usados_en_el_mes("claude") == 3000 and uso.usados_en_el_mes("gemini") == 0


def test_limite_mensual_detiene_la_siguiente_llamada(monkeypatch):
    _limites(monkeypatch, mes=2000)
    llamadas = _conector(monkeypatch)
    llm.generar("P", proveedor="claude")  # 1500: aun no llega
    llm.generar("P", proveedor="claude")  # 3000: esta cruza el limite, pero ya se hizo
    with pytest.raises(LimiteTokensExcedido, match="mensual"):
        llm.generar("P", proveedor="claude")
    assert len(llamadas) == 2
    # el limite es por proveedor: otro sigue disponible
    _conector(monkeypatch, "gemini")
    llm.generar("P", proveedor="gemini")


def test_limite_por_plan(monkeypatch):
    llamadas = _conector(monkeypatch)
    presupuesto = Presupuesto(limite=2000)
    llm.generar("P", proveedor="claude", presupuesto=presupuesto)
    llm.generar("P", proveedor="claude", presupuesto=presupuesto)
    with pytest.raises(LimiteTokensExcedido, match="plan"):
        llm.generar("P", proveedor="claude", presupuesto=presupuesto)
    assert presupuesto.usados == 3000 and len(llamadas) == 2
    # un plan nuevo empieza de cero
    llm.generar("P", proveedor="claude", presupuesto=Presupuesto(limite=2000))


def test_cero_desactiva_los_limites(monkeypatch):
    _limites(monkeypatch, plan=0, mes=0)
    _conector(monkeypatch, consumo=Uso(10**7, 0))
    presupuesto = Presupuesto()
    for _ in range(3):
        llm.generar("P", proveedor="claude", presupuesto=presupuesto)


def test_una_respuesta_rechazada_tambien_cuenta(monkeypatch):
    def rechazada(*_):
        raise RespuestaRechazada("bloqueada", Uso(800, 20))

    monkeypatch.setitem(llm._NUBE, "gemini", rechazada)
    with pytest.raises(RespuestaRechazada):
        llm.generar("P", proveedor="gemini")
    assert uso.usados_en_el_mes("gemini") == 820


def test_ollama_no_cuenta(monkeypatch):
    monkeypatch.setattr(llm._ollama, "generar", lambda *_: "plan")
    assert llm.generar_con_uso("P") == ("plan", Uso())
    assert uso.resumen_del_mes() == {}


def test_la_cadena_v7_en_la_nube_comparte_un_presupuesto(monkeypatch):
    from lectura_critica.agents.nodes import generar_plan_v7

    vistos = []
    monkeypatch.setattr(generar_plan_v7, "generar_respuesta", lambda *_a, presupuesto=None, **_k: vistos.append(presupuesto) or "{}")
    cadena = generar_plan_v7.crear_cadena("claude", None)
    cadena.llm("a", {}, 100)
    cadena.llm("b", {}, 100)
    assert vistos[0] is not None and vistos[0] is vistos[1]
    local = generar_plan_v7.crear_cadena("ollama", None)
    local.llm("a", {}, 100)
    assert vistos[2] is None


# -- lo que reporta cada conector --------------------------------------------


def test_claude_cuenta_entrada_con_cache_y_salida(monkeypatch):
    class Falso:
        def __init__(self, api_key):
            self.messages = self

        def create(self, **_):
            u = SimpleNamespace(input_tokens=100, cache_creation_input_tokens=20, cache_read_input_tokens=5, output_tokens=40)
            return SimpleNamespace(stop_reason="end_turn", usage=u, content=[SimpleNamespace(type="text", text="{}")])

    monkeypatch.setattr(claude.anthropic, "Anthropic", Falso)
    monkeypatch.setattr(claude, "CLAUDE", ClaudeConfig(api_key="k", model="m"))
    assert claude.generar_con_uso("x") == ("{}", Uso(125, 40))


def test_gemini_cuenta_el_razonamiento_como_salida(monkeypatch):
    from google.genai import types

    from lectura_critica.config import GeminiConfig

    class Falso:
        def __init__(self, api_key):
            self.models = self

        def generate_content(self, **_):
            m = SimpleNamespace(prompt_token_count=300, candidates_token_count=50, thoughts_token_count=200)
            return SimpleNamespace(text="{}", usage_metadata=m, candidates=[SimpleNamespace(finish_reason=types.FinishReason.STOP)])

    monkeypatch.setattr(gemini.genai, "Client", Falso)
    monkeypatch.setattr(gemini, "GEMINI", GeminiConfig(api_key="k", model="m"))
    assert gemini.generar_con_uso("x") == ("{}", Uso(300, 250))


def test_chatgpt_cuenta_entrada_y_salida(monkeypatch):
    from lectura_critica.config import ChatGPTConfig

    class Falso:
        def __init__(self, api_key):
            self.responses = self

        def create(self, **_):
            return SimpleNamespace(
                output_text="{}", status="completed", incomplete_details=None,
                usage=SimpleNamespace(input_tokens=700, output_tokens=90),
            )

    monkeypatch.setattr(chatgpt.openai, "OpenAI", Falso)
    monkeypatch.setattr(chatgpt, "CHATGPT", ChatGPTConfig(api_key="k", model="m"))
    assert chatgpt.generar_con_uso("x") == ("{}", Uso(700, 90))
