import importlib.util
from pathlib import Path

from lectura_critica.llm.uso import Uso

_RUTA = Path(__file__).resolve().parent.parent / "scripts" / "comparar_modelos.py"
_spec = importlib.util.spec_from_file_location("comparar_modelos", _RUTA)
comparar = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(comparar)


def test_separar_proveedor():
    assert comparar.separar_proveedor("qwen2.5:7b") == ("ollama", "qwen2.5:7b")
    assert comparar.separar_proveedor("claude") == ("claude", None)
    assert comparar.separar_proveedor("gemini/modelo-x") == ("gemini", "modelo-x")
    assert comparar.separar_proveedor("chatgpt/") == ("chatgpt", None)


def test_nube_pasa_por_la_abstraccion_llm_y_mide_tiempo(monkeypatch):
    llamadas = []

    def falso(prompt, proveedor, modelo, **_):
        llamadas.append((proveedor, modelo))
        return "plan", Uso(1200, 300)

    monkeypatch.setattr(comparar, "generar_llm", falso)
    rondas = comparar.generar_y_revisar("P", "texto", "", "claude/m1", "v1", revisiones=0)
    assert llamadas == [("claude", "m1")]
    assert rondas[0]["plan"] == "plan" and rondas[0]["recursos"]["total"] >= 0
    # los tokens que cobro el proveedor quedan en el CSV
    assert rondas[0]["recursos"]["prompt_max"] == 1200 and rondas[0]["recursos"]["generados"] == 300


def test_cadena_v7_con_la_nube_pasa_el_esquema_de_cada_etapa(monkeypatch):
    from lectura_critica.agents import cadena_v7

    llamadas = []

    def falso(prompt, proveedor, modelo, max_tokens=None, formato=None, presupuesto=None):
        llamadas.append((proveedor, modelo, max_tokens, formato, presupuesto is not None))
        return "{}", Uso()

    class CadenaFalsa:
        def __init__(self, llm):
            self.llm = llm

        def ejecutar(self, *_):
            self.llm("P", {"type": "object"}, 600)
            return {"plan": "plan", "pendientes": []}

    monkeypatch.setattr(comparar, "generar_llm", falso)
    monkeypatch.setattr(cadena_v7, "CadenaV7", CadenaFalsa)
    estado = {"texto_documento": "t", "oraciones_documento": ["t"]}
    rondas = comparar.generar_en_cadena(estado, "gemini/m2")
    assert llamadas == [("gemini", "m2", 600, {"type": "object"}, True)]
    assert rondas[-1]["plan"] == "plan" and rondas[-1]["recursos"]["total"] >= 0
