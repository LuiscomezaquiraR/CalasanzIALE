"""Adapta los esquemas JSON de la cadena v7 a la salida estructurada de los
proveedores en la nube.

Ollama acepta el esquema tal cual. Claude (output_config.format) y OpenAI en
modo estricto exigen additionalProperties: false en cada objeto y no aceptan
restricciones de cantidad o longitud (minItems, maxItems, minimum, ...).
Quitarlas no pierde nada: cada etapa de agents/cadena_v7.py vuelve a contar
en su validador (cuantas fortalezas, de 3 a 5 pasos, de 2 a 3 lecturas) y
reintenta si no se cumple. El mismo esquema reducido se usa en Gemini para
que los tres proveedores reciban exactamente la misma restriccion.
"""

import copy

_RESTRICCIONES = ("minItems", "maxItems", "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum",
                  "multipleOf", "minLength", "maxLength", "pattern")


def para_nube(esquema: dict) -> dict:
    return _reducir(copy.deepcopy(esquema))


def _reducir(nodo):
    if isinstance(nodo, list):
        return [_reducir(n) for n in nodo]
    if not isinstance(nodo, dict):
        return nodo
    for clave in _RESTRICCIONES:
        nodo.pop(clave, None)
    # {"type": ["integer", "null"]} -> anyOf: la forma que aceptan todos.
    if isinstance(nodo.get("type"), list):
        tipos = nodo.pop("type")
        nodo["anyOf"] = [{"type": t} for t in tipos]
    if nodo.get("type") == "object":
        nodo["additionalProperties"] = False
    return {clave: _reducir(valor) for clave, valor in nodo.items()}


def todo_requerido(esquema: dict) -> bool:
    """El modo estricto de OpenAI exige que cada propiedad este en required."""
    if isinstance(esquema, list):
        return all(todo_requerido(n) for n in esquema)
    if not isinstance(esquema, dict):
        return True
    if esquema.get("type") == "object" and set(esquema.get("properties", {})) - set(esquema.get("required", [])):
        return False
    return all(todo_requerido(v) for v in esquema.values())
