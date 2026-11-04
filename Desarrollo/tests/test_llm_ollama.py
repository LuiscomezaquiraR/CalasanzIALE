import json

import pytest

from lectura_critica.llm import ollama


class RespuestaFalsa:
    def __init__(self, lineas):
        self.lineas = lineas

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def raise_for_status(self):
        pass

    def iter_lines(self):
        return iter(self.lineas)


def _lineas(n):
    return [json.dumps({"response": "x"}).encode()] * n + [
        json.dumps({"response": "", "done": True, "eval_count": n, "total_duration": 1e9}).encode()
    ]


def test_sin_tope_genera_completo(monkeypatch):
    monkeypatch.setattr(ollama.requests, "post", lambda *a, **k: RespuestaFalsa(_lineas(5)))
    assert ollama.generar_detallado("p", "m")["texto"] == "xxxxx"


def test_tope_de_segundos_corta_la_generacion(monkeypatch):
    reloj = iter(range(0, 1000, 10))  # cada consulta al reloj avanza 10 s
    monkeypatch.setattr(ollama.time, "monotonic", lambda: next(reloj))
    monkeypatch.setattr(ollama.requests, "post", lambda *a, **k: RespuestaFalsa(_lineas(50)))
    with pytest.raises(TimeoutError, match="30 s"):
        ollama.generar_detallado("p", "m", max_segundos=30)
