from lectura_critica.agents.revision import detectar_problemas, revisar_plan
from tests.test_metricas import PLAN_BUENO, PLAN_MALO, TEXTO


class ModeloSimulado:
    """Devuelve las respuestas en orden y guarda los prompts que recibe."""

    def __init__(self, *respuestas):
        self.respuestas = list(respuestas)
        self.prompts = []

    def __call__(self, prompt):
        self.prompts.append(prompt)
        return self.respuestas.pop(0)


def test_plan_bueno_no_tiene_problemas_ni_llama_al_modelo():
    modelo = ModeloSimulado()
    r = revisar_plan(PLAN_BUENO, "PROMPT", TEXTO, modelo, rondas=2)
    assert detectar_problemas(PLAN_BUENO, TEXTO) == []
    assert r["rondas_usadas"] == 0 and modelo.prompts == []


def test_plan_malo_se_corrige_y_el_modelo_recibe_que_fallo():
    modelo = ModeloSimulado(PLAN_BUENO)
    r = revisar_plan(PLAN_MALO, "PROMPT-ORIGINAL", TEXTO, modelo, rondas=2)
    assert r["rondas_usadas"] == 1
    assert r["problemas_pendientes"] == []
    assert r["plan"] == PLAN_BUENO
    enviado = modelo.prompts[0]
    assert "PROMPT-ORIGINAL" in enviado and "Haz cosas." in enviado
    assert "El texto es excelente y muy bien escrito siempre" in enviado  # la cita inventada
    assert "El libro Inventado de Nadie" in enviado  # la lectura inventada
    assert "4. Para el estudiante" in enviado  # la seccion faltante


def test_si_la_correccion_empeora_se_conserva_el_mejor_plan():
    peor = "Solo un parrafo sin ninguna seccion."
    modelo = ModeloSimulado(peor, peor)
    r = revisar_plan(PLAN_MALO, "P", TEXTO, modelo, rondas=2)
    assert r["plan"] == PLAN_MALO
    assert r["rondas_usadas"] == 2
    assert len(r["historial"]) == 3
    # la segunda ronda parte del mejor plan (PLAN_MALO), no del que empeoro
    assert "Haz cosas." in modelo.prompts[1]


def test_cero_rondas_desactiva_la_revision():
    modelo = ModeloSimulado()
    r = revisar_plan(PLAN_MALO, "P", TEXTO, modelo, rondas=0)
    assert r["rondas_usadas"] == 0 and r["plan"] == PLAN_MALO and modelo.prompts == []
