"""Proveedor Gemini (Google), via el SDK oficial `google-genai` (el
reemplazo de google-generativeai, que esta obsoleto).

Usar una API key del nivel PAGADO: en el gratuito, Google puede usar los
datos enviados para mejorar sus productos, y aqui viaja texto (anonimizado)
de estudiantes menores de edad.

Con `formato` (cadena v7) se usa la salida estructurada nativa:
response_mime_type="application/json" + response_json_schema (verificado
contra google-genai 2.28).
"""

import logging

from google import genai
from google.genai import types

from lectura_critica.config import GEMINI, NUBE
from lectura_critica.llm.esquema import para_nube
from lectura_critica.llm.uso import RespuestaRechazada, Uso

_logger = logging.getLogger("lectura_critica.llm.gemini")


def generar(prompt: str, modelo: str | None = None, max_tokens: int | None = None, formato: dict | None = None) -> str:
    return generar_con_uso(prompt, modelo, max_tokens, formato)[0]


def generar_con_uso(
    prompt: str, modelo: str | None = None, max_tokens: int | None = None, formato: dict | None = None
) -> tuple[str, Uso]:
    if not GEMINI.api_key:
        raise RuntimeError("Falta GOOGLE_API_KEY en .env para usar el proveedor 'gemini'.")
    modelo = modelo or GEMINI.model
    if not modelo:
        raise RuntimeError("Falta GEMINI_MODEL en .env (copiarlo de la pagina de modelos de Google).")
    tope = max_tokens or NUBE.max_tokens
    config = {"temperature": NUBE.temperatura, "max_output_tokens": tope}
    if formato:
        config |= {"response_mime_type": "application/json", "response_json_schema": para_nube(formato)}
    respuesta = genai.Client(api_key=GEMINI.api_key).models.generate_content(
        model=modelo,
        contents=prompt,
        config=types.GenerateContentConfig(**config),
    )
    motivo = respuesta.candidates[0].finish_reason if respuesta.candidates else None
    if not respuesta.text:
        # Gemini puede bloquear la respuesta (SAFETY, SPII, ...) y devolver
        # text vacio en vez de una excepcion: sin esto, el plan llegaria
        # vacio al docente sin ninguna explicacion.
        raise RespuestaRechazada(f"Gemini no devolvio texto (finish_reason={motivo}).", _uso(respuesta))
    if motivo == types.FinishReason.MAX_TOKENS:
        _logger.warning("Respuesta de Gemini cortada en max_output_tokens=%s", tope)
    return respuesta.text, _uso(respuesta)


def _uso(respuesta) -> Uso:
    m = getattr(respuesta, "usage_metadata", None)
    if m is None:
        return Uso()
    # Los tokens de razonamiento (thoughts) se cobran como salida.
    return Uso(m.prompt_token_count or 0, (m.candidates_token_count or 0) + (m.thoughts_token_count or 0))
