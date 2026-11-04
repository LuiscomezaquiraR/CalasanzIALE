"""Forma del grafo: tres nodos y un solo camino (desde el 15-oct-2026)."""

from lectura_critica.agents import graph


def test_el_grafo_tiene_tres_nodos_en_secuencia():
    g = graph.construir_grafo().get_graph()
    nodos = {n for n in g.nodes if not n.startswith("__")}
    assert nodos == {"leer_documento", "recuperar_vectorial", "generar_plan"}
    aristas = {(a.source, a.target) for a in g.edges}
    assert ("leer_documento", "recuperar_vectorial") in aristas
    assert ("recuperar_vectorial", "generar_plan") in aristas


def test_generar_plan_usa_la_cadena_salvo_en_modo_avanzado(monkeypatch):
    monkeypatch.setattr(graph, "generar_plan_v7", lambda state: {"via": "cadena"})
    monkeypatch.setattr(graph, "generar_plan_con_prompt", lambda state: {"via": "prompt"})
    assert graph.generar_plan({"texto_documento": "x"}) == {"via": "cadena"}
    assert graph.generar_plan({"texto_documento": "x", "prompt_override": "Mi prompt $texto_estudiante"}) == {"via": "prompt"}
