from types import SimpleNamespace

import pytest
from google.genai import types

from lectura_critica.config import GeminiConfig
from lectura_critica.llm import gemini


def _cliente_falso(texto, motivo=types.FinishReason.STOP):
    llamadas = []

    class ClienteFalso:
        def __init__(self, api_key):
            self.models = self

        def generate_content(self, **kwargs):
            llamadas.append(kwargs)
            return SimpleNamespace(text=texto, candidates=[SimpleNamespace(finish_reason=motivo)])

    return ClienteFalso, llamadas


@pytest.fixture
def configurado(monkeypatch):
    monkeypatch.setattr(gemini, "GEMINI", GeminiConfig(api_key="k", model="modelo-default"))


def test_devuelve_el_texto_y_pasa_temperatura_y_tope(configurado, monkeypatch):
    cliente, llamadas = _cliente_falso("plan")
    monkeypatch.setattr(gemini.genai, "Client", cliente)
    assert gemini.generar("PROMPT") == "plan"
    assert llamadas[0]["model"] == "modelo-default" and llamadas[0]["contents"] == "PROMPT"
    assert llamadas[0]["config"].temperature == gemini.NUBE.temperatura
    assert llamadas[0]["config"].max_output_tokens == gemini.NUBE.max_tokens


def test_respuesta_bloqueada_falla_explicando_el_motivo(configurado, monkeypatch):
    cliente, _ = _cliente_falso(None, types.FinishReason.SAFETY)
    monkeypatch.setattr(gemini.genai, "Client", cliente)
    with pytest.raises(RuntimeError, match="SAFETY"):
        gemini.generar("x")


def test_sin_modelo_configurado_falla_con_mensaje_claro(monkeypatch):
    monkeypatch.setattr(gemini, "GEMINI", GeminiConfig(api_key="k", model=""))
    with pytest.raises(RuntimeError, match="GEMINI_MODEL"):
        gemini.generar("x")


def test_sin_api_key_falla_con_mensaje_claro(monkeypatch):
    monkeypatch.setattr(gemini, "GEMINI", GeminiConfig(api_key="", model="m"))
    with pytest.raises(RuntimeError, match="GOOGLE_API_KEY"):
        gemini.generar("x")


def test_con_formato_pide_json_con_el_esquema(configurado, monkeypatch):
    cliente, llamadas = _cliente_falso('{"a": "b"}')
    monkeypatch.setattr(gemini.genai, "Client", cliente)
    esquema = {"type": "object", "properties": {"a": {"type": "string"}}, "required": ["a"]}
    assert gemini.generar("x", formato=esquema) == '{"a": "b"}'
    config = llamadas[0]["config"]
    assert config.response_mime_type == "application/json"
    assert config.response_json_schema["properties"] == esquema["properties"]


def test_sin_formato_no_pide_json(configurado, monkeypatch):
    cliente, llamadas = _cliente_falso("plan")
    monkeypatch.setattr(gemini.genai, "Client", cliente)
    gemini.generar("x")
    assert llamadas[0]["config"].response_mime_type is None
