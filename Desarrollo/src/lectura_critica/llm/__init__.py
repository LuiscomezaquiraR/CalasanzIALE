from lectura_critica.config import NUBE
from lectura_critica.llm import chatgpt as _chatgpt
from lectura_critica.llm import claude as _claude
from lectura_critica.llm import gemini as _gemini
from lectura_critica.llm import ollama as _ollama
from lectura_critica.llm import uso as _uso
from lectura_critica.llm.uso import LimiteTokensExcedido, Presupuesto, Uso

# Cada conector de la nube devuelve (texto, Uso): los tokens que cobro el
# proveedor, para los limites de llm/uso.py.
_NUBE = {
    "claude": _claude.generar_con_uso,
    "gemini": _gemini.generar_con_uso,
    "chatgpt": _chatgpt.generar_con_uso,
}
_PROVEEDORES = {"ollama": _ollama.generar, **_NUBE}
# Proveedores que envian el prompt (con el texto del estudiante, ya
# anonimizado) fuera de este equipo. Ver NUBE.permitir_en_frontend en config.py.
PROVEEDORES_NUBE = tuple(_NUBE)

__all__ = ["PROVEEDORES_NUBE", "LimiteTokensExcedido", "Presupuesto", "Uso", "generar", "generar_con_uso"]


def generar(
    prompt: str,
    proveedor: str = "ollama",
    modelo: str | None = None,
    max_tokens: int | None = None,
    num_ctx: int | None = None,
    formato: dict | None = None,
    presupuesto: Presupuesto | None = None,
) -> str:
    """max_tokens: tope de salida para esta llamada; None usa el de config.py
    (OLLAMA_NUM_PREDICT o LLM_NUBE_MAX_TOKENS). num_ctx: ventana de contexto
    para esta llamada, solo para Ollama (en la nube la fija cada proveedor);
    None usa OLLAMA_NUM_CTX. formato: esquema JSON de la respuesta; cada
    proveedor usa su salida estructurada nativa (ver llm/esquema.py).
    presupuesto: limite de tokens del plan en curso (llm/uso.py); el limite
    mensual se aplica siempre.

    En la nube el tope nunca baja de LLM_NUBE_MAX_TOKENS: los topes por etapa
    de la cadena v7 (400-900) estan pensados para Ollama, y los modelos con
    razonamiento (Claude, Gemini, los "o"/GPT-5 de OpenAI) gastan parte del
    tope pensando, con lo que un tope de 600 cortaria el JSON a la mitad. El
    largo real lo acotan el esquema y el prompt."""
    return generar_con_uso(prompt, proveedor, modelo, max_tokens, num_ctx, formato, presupuesto)[0]


def generar_con_uso(
    prompt: str,
    proveedor: str = "ollama",
    modelo: str | None = None,
    max_tokens: int | None = None,
    num_ctx: int | None = None,
    formato: dict | None = None,
    presupuesto: Presupuesto | None = None,
) -> tuple[str, Uso]:
    """Como generar, pero devuelve tambien los tokens cobrados. Con Ollama el
    uso va en cero: es local y no tiene limite (sus tokens los mide
    ollama.generar_detallado)."""
    if proveedor not in _PROVEEDORES:
        raise ValueError(f"Proveedor desconocido: '{proveedor}'. Opciones: {list(_PROVEEDORES)}")
    if proveedor == "ollama":
        return _ollama.generar(prompt, modelo, max_tokens, num_ctx, formato), Uso()
    _uso.verificar(proveedor, presupuesto)
    tope = max(max_tokens or 0, NUBE.max_tokens)
    try:
        texto, consumo = _NUBE[proveedor](prompt, modelo, tope, formato)
    except _uso.RespuestaRechazada as e:
        _uso.registrar(proveedor, e.uso, presupuesto)
        raise
    _uso.registrar(proveedor, consumo, presupuesto)
    return texto, consumo
