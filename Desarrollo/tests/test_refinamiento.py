import pytest

from lectura_critica.agents import refinamiento
from tests.test_metricas import PLAN_BUENO, TEXTO

ESTADO = {"texto_documento": TEXTO, "componente": "Critico", "ejemplos_similares": []}
# El docente pidio un mensaje al estudiante largo: mas de 150 palabras.
PLAN_LARGO = PLAN_BUENO.replace(
    "Tú ya tomas postura frente a lo que lees; el siguiente paso es sustentarla.",
    "Tú ya tomas postura frente a lo que lees. " * 40,
)
PLAN_CON_CITA_INVENTADA = PLAN_BUENO.replace(
    "### 2.", '- Además escribe "una frase que el estudiante nunca escribió" en su texto.\n### 2.', 1
)


@pytest.fixture
def llm(monkeypatch):
    llamadas = []

    def configurar(*respuestas):
        pendientes = list(respuestas)

        def falso(prompt, proveedor, modelo, max_tokens, num_ctx=None):
            llamadas.append({"prompt": prompt, "max_tokens": max_tokens, "num_ctx": num_ctx})
            return pendientes.pop(0)

        monkeypatch.setattr(refinamiento, "generar_respuesta", falso)
        return llamadas

    return configurar


def test_el_prompt_lleva_pedido_plan_texto_y_reglas_de_sistema(llm):
    llamadas = llm(PLAN_BUENO)
    refinamiento.refinar_plan(ESTADO, "PLAN ANTERIOR", "Amplía el diagnóstico", "ollama")
    prompt = llamadas[0]["prompt"]
    assert "Amplía el diagnóstico" in prompt and "PLAN ANTERIOR" in prompt and TEXTO in prompt
    assert "REGLAS DEL SISTEMA" in prompt
    assert llamadas[0]["max_tokens"] == refinamiento.TOKENS_SALIDA_REFINAMIENTO


def test_un_plan_extendido_se_refina_con_la_salida_y_el_contexto_de_v6(llm):
    # Con los 3 072 tokens del refinamiento normal, un plan v6 se cortaria.
    llamadas = llm(PLAN_BUENO)
    refinamiento.refinar_plan({**ESTADO, "version_prompt": "v6"}, "PLAN ANTERIOR", "Amplía el diagnóstico", "ollama")
    v6 = refinamiento.parametros_generacion("v6")
    assert llamadas[0]["max_tokens"] == v6["max_tokens"] and llamadas[0]["num_ctx"] == v6["num_ctx"]


def test_lo_que_pidio_el_docente_no_se_revierte(llm):
    # Un mensaje al estudiante de mas de 150 palabras es un problema en el
    # plan original, pero no si el docente lo pidio: no hay ronda de correccion.
    llamadas = llm(PLAN_LARGO)
    res = refinamiento.refinar_plan(ESTADO, PLAN_BUENO, "Haz el mensaje al estudiante mucho más largo", "ollama")
    assert res["plan"] == PLAN_LARGO and res["rondas"] == 0 and res["problemas_pendientes"] == []
    assert len(llamadas) == 1


def test_una_cita_inventada_si_se_corrige(llm):
    llamadas = llm(PLAN_CON_CITA_INVENTADA, PLAN_BUENO)
    res = refinamiento.refinar_plan(ESTADO, PLAN_BUENO, "Amplía el diagnóstico", "ollama")
    assert res["plan"] == PLAN_BUENO and res["rondas"] == 1
    assert "una frase que el estudiante nunca escribió" in llamadas[1]["prompt"]


def test_sin_las_cuatro_secciones_avisa_que_no_se_pudo_verificar(llm):
    llm("Un solo párrafo con otra organización, como pidió el docente.")
    res = refinamiento.refinar_plan(ESTADO, PLAN_BUENO, "Escríbelo como una carta", "ollama")
    assert res["problemas_pendientes"] == [refinamiento.AVISO_SIN_FORMATO]
