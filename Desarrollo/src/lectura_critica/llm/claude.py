"""Proveedor Claude (Anthropic), via el SDK oficial `anthropic`.

Verificado contra anthropic 1.11: messages.create NO expone temperature,
asi que aqui no se pasa (a diferencia de Ollama, Gemini y ChatGPT).

Con `formato` (cadena v7) se usa la salida estructurada nativa
(output_config.format): la respuesta llega como un bloque de texto con JSON
que cumple el esquema. No se usa tool use con tool_choice forzado porque
claude-sonnet-5-5 lo rechaza con un 400.
"""

import logging

import anthropic

from lectura_critica.config import CLAUDE, NUBE
from lectura_critica.llm.esquema import para_nube
from lectura_critica.llm.uso import RespuestaRechazada, Uso

_logger = logging.getLogger("lectura_critica.llm.claude")


def generar(prompt: str, modelo: str | None = None, max_tokens: int | None = None, formato: dict | None = None) -> str:
    return generar_con_uso(prompt, modelo, max_tokens, formato)[0]


def generar_con_uso(
    prompt: str, modelo: str | None = None, max_tokens: int | None = None, formato: dict | None = None
) -> tuple[str, Uso]:
    if not CLAUDE.api_key:
        raise RuntimeError("Falta ANTHROPIC_API_KEY en .env para usar el proveedor 'claude'.")
    parametros = {
        "model": modelo or CLAUDE.model,
        "max_tokens": max_tokens or NUBE.max_tokens,
        "messages": [{"role": "user", "content": prompt}],
    }
    if formato:
        parametros["output_config"] = {"format": {"type": "json_schema", "schema": para_nube(formato)}}
    respuesta = anthropic.Anthropic(api_key=CLAUDE.api_key).messages.create(**parametros)
    if respuesta.stop_reason == "refusal":
        # Sin esto llegaria un texto vacio o incompleto y la cadena lo
        # tomaria por un JSON mal formado, sin decir por que.
        categoria = respuesta.stop_details.category if respuesta.stop_details else None
        raise RespuestaRechazada(f"Claude declino la solicitud (categoria={categoria}).", _uso(respuesta))
    if respuesta.stop_reason == "max_tokens":
        # Mismo criterio que Ollama con num_predict: se devuelve lo generado
        # y la verificacion de secciones (agents/revision.py) o el validador
        # de la etapa (cadena v7) detecta si quedo incompleto.
        _logger.warning("Respuesta de Claude cortada en max_tokens=%s", parametros["max_tokens"])
    texto = "".join(bloque.text for bloque in respuesta.content if bloque.type == "text")
    return texto, _uso(respuesta)


def _uso(respuesta) -> Uso:
    u = getattr(respuesta, "usage", None)
    if u is None:
        return Uso()
    # Lo leido de cache tambien se cobra (mas barato); la salida incluye el razonamiento.
    entrada = (u.input_tokens or 0) + (u.cache_creation_input_tokens or 0) + (u.cache_read_input_tokens or 0)
    return Uso(entrada, u.output_tokens or 0)
