import lectura_critica.llm as llm
from lectura_critica.agents import cadena_v7
from lectura_critica.llm.esquema import para_nube, todo_requerido
from lectura_critica.llm.uso import Uso


def test_quita_restricciones_y_cierra_cada_objeto():
    esquema = cadena_v7._objeto(
        {
            "pasos": {"type": "array", "items": {"type": "string"}, "minItems": 3, "maxItems": 5},
            "punto": cadena_v7._objeto({"oracion": {"type": ["integer", "null"]}}),
        }
    )
    reducido = para_nube(esquema)
    assert reducido["additionalProperties"] is False
    assert reducido["properties"]["punto"]["additionalProperties"] is False
    assert reducido["properties"]["pasos"] == {"type": "array", "items": {"type": "string"}}
    assert reducido["properties"]["punto"]["properties"]["oracion"] == {"anyOf": [{"type": "integer"}, {"type": "null"}]}
    # El original no cambia: la cadena lo reutiliza en el siguiente intento.
    assert esquema["properties"]["pasos"]["minItems"] == 3 and "additionalProperties" not in esquema


def test_enum_se_conserva():
    reducido = para_nube({"type": "integer", "enum": [1, 2, 3]})
    assert reducido == {"type": "integer", "enum": [1, 2, 3]}


def test_todo_requerido():
    assert todo_requerido(cadena_v7._objeto({"a": cadena_v7._objeto({"b": {"type": "string"}})}))
    assert not todo_requerido({"type": "object", "properties": {"a": {"type": "string"}}, "required": []})


def test_la_nube_recibe_el_formato_y_un_tope_que_no_corta_el_razonamiento(monkeypatch):
    llamadas = []
    monkeypatch.setitem(llm._NUBE, "claude", lambda *args: llamadas.append(args) or ("{}", Uso()))
    llm.generar("P", proveedor="claude", max_tokens=600, num_ctx=8192, formato={"type": "object"})
    assert llamadas == [("P", None, llm.NUBE.max_tokens, {"type": "object"})]


def test_tope_mayor_que_el_de_config_se_respeta(monkeypatch):
    llamadas = []
    monkeypatch.setitem(llm._NUBE, "gemini", lambda *args: llamadas.append(args) or ("{}", Uso()))
    llm.generar("P", proveedor="gemini", max_tokens=llm.NUBE.max_tokens + 1000)
    assert llamadas[0][2] == llm.NUBE.max_tokens + 1000
