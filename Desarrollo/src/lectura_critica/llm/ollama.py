import json
import time

import requests

from lectura_critica.config import OLLAMA

# No hay tope a la duracion TOTAL de una generacion (un modelo grande o de
# razonamiento puede tardar decenas de minutos, y es un uso aceptado). Lo que
# se vigila es la INACTIVIDAD: segundos maximos sin recibir ni un byte de
# Ollama. La espera mas larga sin bytes es la del primer token (cargar el
# modelo y procesar el prompt, sobre todo con un modelo de 14B casi todo en
# CPU), por eso es generoso.
TIMEOUT_CONEXION_SEGUNDOS = 10
TIMEOUT_SIN_RESPUESTA_SEGUNDOS = 900


def generar_detallado(
    prompt: str,
    modelo: str | None = None,
    max_segundos: float | None = None,
    max_tokens: int | None = None,
    num_ctx: int | None = None,
    formato: dict | None = None,
) -> dict:
    """Genera con Ollama en streaming y devuelve el texto mas las metricas.

    prompt_tokens es lo que Ollama evaluo DESPUES de truncar, asi que no
    sirve para detectar que el prompt no cupo en num_ctx (ver
    agents/nodes/generar_plan.py, UMBRAL_ADVERTENCIA_CONTEXTO).

    max_segundos (opcional) corta la generacion si su duracion TOTAL lo
    supera, con TimeoutError. Lo usa scripts/comparar_modelos.py como red de
    seguridad ante una generacion que no termina. El frontend no lo pasa,
    porque alli una generacion larga es aceptable.

    Ojo: el reloj incluye el tiempo que el equipo pase SUSPENDIDO. Los
    40 147 s (~11 h) de un caso de gemma2:9b el 28-sep no fueron lentitud
    del modelo sino una noche de suspension (registro de eventos de
    Windows); por eso comparar_modelos.py ahora impide la suspension.
    """
    modelo = modelo or OLLAMA.model
    partes: list[str] = []
    final: dict = {}
    inicio = time.monotonic()

    with requests.post(
        f"http://{OLLAMA.host}:{OLLAMA.port}/api/generate",
        json={
            "model": modelo,
            "prompt": prompt,
            "stream": True,
            "options": {
                # Mas contexto solo cuando una version de prompt lo pide
                # (plan_v6, ver generar_plan.parametros_generacion).
                "num_ctx": num_ctx or OLLAMA.num_ctx,
                "temperature": OLLAMA.temperature,
                "num_predict": max_tokens or OLLAMA.num_predict,
            },
            # Salida estructurada (esquema JSON): Ollama restringe la
            # generacion para que la respuesta cumpla el esquema. La usa la
            # cadena del plan extendido (agents/cadena_v7.py).
            **({"format": formato} if formato else {}),
        },
        stream=True,
        timeout=(TIMEOUT_CONEXION_SEGUNDOS, TIMEOUT_SIN_RESPUESTA_SEGUNDOS),
    ) as respuesta:
        respuesta.raise_for_status()
        for linea in respuesta.iter_lines():
            if not linea:
                continue
            dato = json.loads(linea)
            if "error" in dato:
                raise RuntimeError(f"Ollama: {dato['error']}")
            partes.append(dato.get("response", ""))
            if dato.get("done"):
                final = dato
            elif max_segundos is not None and time.monotonic() - inicio > max_segundos:
                # Al salir del with se cierra la conexion y Ollama deja de generar.
                raise TimeoutError(f"Generacion de {modelo} cortada a los {max_segundos:.0f} s")

    return {
        "texto": "".join(partes),
        "prompt_tokens": final.get("prompt_eval_count"),
        "generados_tokens": final.get("eval_count"),
        "segundos_total": final.get("total_duration", 0) / 1e9,
        "segundos_carga": final.get("load_duration", 0) / 1e9,
    }


def generar(
    prompt: str,
    modelo: str | None = None,
    max_tokens: int | None = None,
    num_ctx: int | None = None,
    formato: dict | None = None,
) -> str:
    return generar_detallado(prompt, modelo, max_tokens=max_tokens, num_ctx=num_ctx, formato=formato)["texto"]


def listar_modelos() -> list[str]:
    """Modelos ya instalados en este Ollama (ollama pull), no todos los que
    existen -- para poblar un selector no tiene sentido ofrecer uno que
    habria que descargar primero."""
    r = requests.get(f"http://{OLLAMA.host}:{OLLAMA.port}/api/tags", timeout=10)
    r.raise_for_status()
    return sorted(m["name"] for m in r.json()["models"])
