"""Proveedor ChatGPT (OpenAI), via el SDK oficial `openai` y la Responses
API (responses.create), verificada contra openai 3.24.

Con `formato` (cadena v7) se usa la salida estructurada nativa
(text.format de tipo json_schema), en modo estricto cuando el esquema lo
permite (todas las propiedades requeridas, como en la cadena v7)."""

import logging

import openai

from lectura_critica.config import CHATGPT, NUBE
from lectura_critica.llm.esquema import para_nube, todo_requerido
from lectura_critica.llm.uso import RespuestaRechazada, Uso

_logger = logging.getLogger("lectura_critica.llm.chatgpt")


def _crear(cliente: openai.OpenAI, parametros: dict):
    try:
        return cliente.responses.create(**parametros, temperature=NUBE.temperatura)
    except openai.BadRequestError as e:
        # Los modelos de razonamiento de OpenAI rechazan temperature. En vez
        # de mantener una lista de cuales lo aceptan (cambia con cada modelo
        # nuevo), se reintenta una vez sin el.
        if "temperature" not in str(e):
            raise
        _logger.info("El modelo %s no acepta temperature; se reintenta sin ella.", parametros["model"])
        return cliente.responses.create(**parametros)


def generar(prompt: str, modelo: str | None = None, max_tokens: int | None = None, formato: dict | None = None) -> str:
    return generar_con_uso(prompt, modelo, max_tokens, formato)[0]


def generar_con_uso(
    prompt: str, modelo: str | None = None, max_tokens: int | None = None, formato: dict | None = None
) -> tuple[str, Uso]:
    if not CHATGPT.api_key:
        raise RuntimeError("Falta OPENAI_API_KEY en .env para usar el proveedor 'chatgpt'.")
    modelo = modelo or CHATGPT.model
    if not modelo:
        raise RuntimeError("Falta OPENAI_MODEL en .env (copiarlo de la pagina de modelos de OpenAI).")
    parametros = {"model": modelo, "input": prompt, "max_output_tokens": max_tokens or NUBE.max_tokens}
    if formato:
        esquema = para_nube(formato)
        parametros["text"] = {
            "format": {"type": "json_schema", "name": "respuesta", "schema": esquema, "strict": todo_requerido(esquema)}
        }
    respuesta = _crear(openai.OpenAI(api_key=CHATGPT.api_key), parametros)
    motivo = respuesta.incomplete_details.reason if respuesta.incomplete_details else None
    if motivo == "content_filter" or not respuesta.output_text:
        raise RespuestaRechazada(
            f"ChatGPT no devolvio un plan (status={respuesta.status}, motivo={motivo}).", _uso(respuesta)
        )
    if motivo == "max_output_tokens":
        _logger.warning("Respuesta de ChatGPT cortada en max_output_tokens=%s", parametros["max_output_tokens"])
    return respuesta.output_text, _uso(respuesta)


def _uso(respuesta) -> Uso:
    u = getattr(respuesta, "usage", None)
    # output_tokens ya incluye el razonamiento de los modelos que lo usan.
    return Uso(u.input_tokens or 0, u.output_tokens or 0) if u else Uso()
