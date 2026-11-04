from types import SimpleNamespace

import httpx
import openai
import pytest

from lectura_critica.config import ChatGPTConfig
from lectura_critica.llm import chatgpt


def _respuesta(texto="plan", status="completed", motivo=None):
    detalles = SimpleNamespace(reason=motivo) if motivo else None
    return SimpleNamespace(output_text=texto, status=status, incomplete_details=detalles)


def _error_400(mensaje):
    peticion = httpx.Request("POST", "https://api.openai.com/v1/responses")
    return openai.BadRequestError(mensaje, response=httpx.Response(400, request=peticion), body=None)


def _cliente_falso(*resultados):
    llamadas = []
    pendientes = list(resultados)

    class ClienteFalso:
        def __init__(self, api_key):
            self.responses = self

        def create(self, **kwargs):
            llamadas.append(kwargs)
            r = pendientes.pop(0)
            if isinstance(r, Exception):
                raise r
            return r

    return ClienteFalso, llamadas


@pytest.fixture
def configurado(monkeypatch):
    monkeypatch.setattr(chatgpt, "CHATGPT", ChatGPTConfig(api_key="k", model="modelo-default"))


def test_devuelve_el_texto_con_temperatura(configurado, monkeypatch):
    cliente, llamadas = _cliente_falso(_respuesta("plan"))
    monkeypatch.setattr(chatgpt.openai, "OpenAI", cliente)
    assert chatgpt.generar("PROMPT") == "plan"
    assert llamadas[0]["input"] == "PROMPT" and llamadas[0]["model"] == "modelo-default"
    assert llamadas[0]["temperature"] == chatgpt.NUBE.temperatura


def test_modelo_sin_temperature_se_reintenta_sin_ella(configurado, monkeypatch):
    cliente, llamadas = _cliente_falso(_error_400("Unsupported parameter: 'temperature'"), _respuesta("plan"))
    monkeypatch.setattr(chatgpt.openai, "OpenAI", cliente)
    assert chatgpt.generar("x") == "plan"
    assert "temperature" in llamadas[0] and "temperature" not in llamadas[1]


def test_otro_error_400_no_se_reintenta(configurado, monkeypatch):
    cliente, llamadas = _cliente_falso(_error_400("Invalid model"))
    monkeypatch.setattr(chatgpt.openai, "OpenAI", cliente)
    with pytest.raises(openai.BadRequestError):
        chatgpt.generar("x")
    assert len(llamadas) == 1


def test_filtro_de_contenido_falla_explicando_el_motivo(configurado, monkeypatch):
    cliente, _ = _cliente_falso(_respuesta("", status="incomplete", motivo="content_filter"))
    monkeypatch.setattr(chatgpt.openai, "OpenAI", cliente)
    with pytest.raises(RuntimeError, match="content_filter"):
        chatgpt.generar("x")


def test_sin_api_key_o_modelo_falla_con_mensaje_claro(monkeypatch):
    monkeypatch.setattr(chatgpt, "CHATGPT", ChatGPTConfig(api_key="", model="m"))
    with pytest.raises(RuntimeError, match="OPENAI_API_KEY"):
        chatgpt.generar("x")
    monkeypatch.setattr(chatgpt, "CHATGPT", ChatGPTConfig(api_key="k", model=""))
    with pytest.raises(RuntimeError, match="OPENAI_MODEL"):
        chatgpt.generar("x")


def test_con_formato_usa_json_schema_estricto(configurado, monkeypatch):
    cliente, llamadas = _cliente_falso(_respuesta('{"a": "b"}'))
    monkeypatch.setattr(chatgpt.openai, "OpenAI", cliente)
    esquema = {"type": "object", "properties": {"a": {"type": "string"}}, "required": ["a"]}
    chatgpt.generar("x", formato=esquema)
    formato = llamadas[0]["text"]["format"]
    assert formato["type"] == "json_schema" and formato["strict"] is True
    assert formato["schema"]["additionalProperties"] is False


def test_esquema_con_propiedad_opcional_no_usa_modo_estricto(configurado, monkeypatch):
    cliente, llamadas = _cliente_falso(_respuesta("{}"))
    monkeypatch.setattr(chatgpt.openai, "OpenAI", cliente)
    chatgpt.generar("x", formato={"type": "object", "properties": {"a": {"type": "string"}}, "required": []})
    assert llamadas[0]["text"]["format"]["strict"] is False


def test_el_reintento_sin_temperature_conserva_el_formato(configurado, monkeypatch):
    cliente, llamadas = _cliente_falso(_error_400("Unsupported parameter: 'temperature'"), _respuesta("{}"))
    monkeypatch.setattr(chatgpt.openai, "OpenAI", cliente)
    chatgpt.generar("x", formato={"type": "object", "properties": {}, "required": []})
    assert "text" in llamadas[1]
