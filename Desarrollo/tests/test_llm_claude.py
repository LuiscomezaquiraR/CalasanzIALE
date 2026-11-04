from types import SimpleNamespace

import pytest

from lectura_critica.config import ClaudeConfig
from lectura_critica.llm import claude


class AnthropicFalso:
    """Registra la llamada y devuelve una respuesta con la forma del SDK."""

    llamadas = []

    def __init__(self, api_key):
        self.api_key = api_key
        self.messages = self

    def create(self, **kwargs):
        AnthropicFalso.llamadas.append(kwargs)
        return SimpleNamespace(
            stop_reason="end_turn",
            content=[
                SimpleNamespace(type="thinking", text="no debe salir"),
                SimpleNamespace(type="text", text="### 1. Diagnóstico"),
                SimpleNamespace(type="text", text="\nsigue"),
            ],
        )


@pytest.fixture
def sdk_falso(monkeypatch):
    AnthropicFalso.llamadas = []
    monkeypatch.setattr(claude.anthropic, "Anthropic", AnthropicFalso)
    monkeypatch.setattr(claude, "CLAUDE", ClaudeConfig(api_key="k", model="modelo-default"))
    return AnthropicFalso


def test_une_solo_los_bloques_de_texto(sdk_falso):
    assert claude.generar("hola") == "### 1. Diagnóstico\nsigue"


def test_envia_el_prompt_como_mensaje_de_usuario_sin_temperature(sdk_falso):
    claude.generar("PROMPT")
    llamada = sdk_falso.llamadas[0]
    assert llamada["messages"] == [{"role": "user", "content": "PROMPT"}]
    assert llamada["model"] == "modelo-default"
    assert "temperature" not in llamada


def test_modelo_explicito_tiene_prioridad(sdk_falso):
    claude.generar("x", modelo="otro")
    assert sdk_falso.llamadas[0]["model"] == "otro"


def test_sin_api_key_falla_con_mensaje_claro(monkeypatch):
    monkeypatch.setattr(claude, "CLAUDE", ClaudeConfig(api_key="", model="m"))
    with pytest.raises(RuntimeError, match="ANTHROPIC_API_KEY"):
        claude.generar("x")


ESQUEMA = {
    "type": "object",
    "properties": {"areas": {"type": "array", "items": {"type": "object", "properties": {"n": {"type": ["integer", "null"]}}}, "minItems": 3, "maxItems": 3}},
    "required": ["areas"],
}


def test_con_formato_usa_la_salida_estructurada_nativa(sdk_falso):
    claude.generar("x", formato=ESQUEMA)
    formato = sdk_falso.llamadas[0]["output_config"]["format"]
    assert formato["type"] == "json_schema"
    areas = formato["schema"]["properties"]["areas"]
    assert formato["schema"]["additionalProperties"] is False and areas["items"]["additionalProperties"] is False
    assert "minItems" not in areas and "maxItems" not in areas
    assert "tools" not in sdk_falso.llamadas[0] and "tool_choice" not in sdk_falso.llamadas[0]


def test_sin_formato_no_pide_json(sdk_falso):
    claude.generar("x")
    assert "output_config" not in sdk_falso.llamadas[0]


def test_negativa_del_modelo_falla_explicando_la_categoria(monkeypatch):
    class Negativa(AnthropicFalso):
        def create(self, **kwargs):
            return SimpleNamespace(stop_reason="refusal", stop_details=SimpleNamespace(category="cyber"), content=[])

    monkeypatch.setattr(claude.anthropic, "Anthropic", Negativa)
    monkeypatch.setattr(claude, "CLAUDE", ClaudeConfig(api_key="k", model="m"))
    with pytest.raises(RuntimeError, match="cyber"):
        claude.generar("x", formato=ESQUEMA)
