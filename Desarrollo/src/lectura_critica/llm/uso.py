"""Limite de tokens para los proveedores en la nube (claude, gemini, chatgpt).

Cada respuesta trae cuantos tokens se cobraron (entrada y salida, incluido
el razonamiento). Aqui se suman en dos niveles:

- Por plan (LLM_NUBE_LIMITE_TOKENS_PLAN): una cadena v7 son unas 18
  llamadas y cada etapa puede reintentar hasta 3 veces; el limite corta una
  cadena que se descontrole antes de que gaste lo de varios planes.
- Por mes y por proveedor (LLM_NUBE_LIMITE_TOKENS_MES): el gasto total. El
  conteo se guarda en LLM_NUBE_REGISTRO_USO (JSON local, fuera de git) para
  que sobreviva a reinicios de la app y lo compartan la app y los scripts.

El limite se revisa ANTES de cada llamada: la llamada que cruza el limite
termina (ya se pago), y la siguiente no se hace. 0 desactiva cada limite.
Es un control de este sistema; el limite de gasto de la consola de cada
proveedor sigue siendo la proteccion definitiva.
"""

import json
import os
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from lectura_critica.config import NUBE

_candado = threading.Lock()


@dataclass(frozen=True)
class Uso:
    entrada: int = 0
    salida: int = 0

    @property
    def total(self) -> int:
        return self.entrada + self.salida


class LimiteTokensExcedido(RuntimeError):
    pass


class RespuestaRechazada(RuntimeError):
    """El proveedor bloqueo o declino la respuesta. Esos tokens tambien se
    cobran, asi que el error lleva el consumo para que se cuente igual."""

    def __init__(self, mensaje: str, uso: Uso):
        super().__init__(mensaje)
        self.uso = uso


class Presupuesto:
    """Tokens de un solo plan (o de un solo ajuste desde el chat)."""

    def __init__(self, limite: int | None = None):
        self.limite = NUBE.limite_tokens_plan if limite is None else limite
        self.usados = 0


def _mes() -> str:
    return datetime.now().strftime("%Y-%m")


def _leer() -> dict:
    try:
        return json.loads(Path(NUBE.registro_uso).read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _escribir(datos: dict) -> None:
    ruta = Path(NUBE.registro_uso)
    temporal = ruta.with_suffix(".tmp")
    temporal.write_text(json.dumps(datos, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(temporal, ruta)  # atomico: un corte a mitad no deja el JSON roto


def usados_en_el_mes(proveedor: str) -> int:
    p = _leer().get(_mes(), {}).get(proveedor, {})
    return p.get("entrada", 0) + p.get("salida", 0)


def verificar(proveedor: str, presupuesto: Presupuesto | None = None) -> None:
    if NUBE.limite_tokens_mes and (usados := usados_en_el_mes(proveedor)) >= NUBE.limite_tokens_mes:
        raise LimiteTokensExcedido(
            f"Se alcanzó el límite mensual de tokens de {proveedor}: {usados:,} de {NUBE.limite_tokens_mes:,} "
            f"en {_mes()}. Se puede subir LLM_NUBE_LIMITE_TOKENS_MES en .env o usar Ollama (local)."
        )
    if presupuesto and presupuesto.limite and presupuesto.usados >= presupuesto.limite:
        raise LimiteTokensExcedido(
            f"Este plan alcanzó su límite de tokens con {proveedor}: {presupuesto.usados:,} de "
            f"{presupuesto.limite:,}. Se puede subir LLM_NUBE_LIMITE_TOKENS_PLAN en .env."
        )


def registrar(proveedor: str, uso: Uso, presupuesto: Presupuesto | None = None) -> None:
    with _candado:
        datos = _leer()
        p = datos.setdefault(_mes(), {}).setdefault(proveedor, {"entrada": 0, "salida": 0, "llamadas": 0})
        p["entrada"] += uso.entrada
        p["salida"] += uso.salida
        p["llamadas"] += 1
        _escribir(datos)
    if presupuesto:
        presupuesto.usados += uso.total


def resumen_del_mes() -> dict:
    return _leer().get(_mes(), {})
