"""Lectura del repositorio de referentes teoricos (base_teorica/referentes_teoricos.md).

Modulo liviano (sin modelos ni Qdrant): lo usan el indexador del RAG
(rag/referentes.py), la cadena de v7 y las metricas, que necesitan saber que
citas autor-anio estan permitidas. La fuente de verdad es el archivo .md,
que el docente o el autor del proyecto amplian con fichas nuevas.
"""

import functools
import re
from pathlib import Path

ARCHIVO = Path(__file__).resolve().parents[3] / "base_teorica" / "referentes_teoricos.md"

_FICHA = re.compile(r"^### (T\d+) · (.+)$", re.MULTILINE)
_CAMPO = re.compile(r"^- \*\*(.+?):\*\* (.+)$", re.MULTILINE)
_CAMPOS = {
    "Cita en el plan": "cita",
    "Concepto": "concepto",
    "Sirve cuando": "sirve_cuando",
    "Relación con el marco ICFES": "relacion_icfes",
    "Verificación": "verificacion",
}
_OBLIGATORIOS = ("cita", "concepto", "sirve_cuando", "verificacion")
_CITA = re.compile(r"^\((.+?),\s*(\d{4})\)$")
_REFERENCIA = re.compile(r"^- (.+?)\. \((\d{4})\)")


@functools.lru_cache(maxsize=1)
def fichas() -> tuple[dict, ...]:
    """Fichas del archivo, en orden. Falla con un mensaje claro si a una le
    falta un campo obligatorio: una ficha sin verificacion no entra al RAG."""
    texto = ARCHIVO.read_text(encoding="utf-8")
    marcas = list(_FICHA.finditer(texto))
    resultado = []
    for i, marca in enumerate(marcas):
        fin = marcas[i + 1].start() if i + 1 < len(marcas) else len(texto)
        bloque = texto[marca.end() : fin].split("\n---", 1)[0]
        ficha = {"id": marca.group(1), "titulo": marca.group(2).strip()}
        for campo in _CAMPO.finditer(bloque):
            if campo.group(1) in _CAMPOS:
                ficha[_CAMPOS[campo.group(1)]] = campo.group(2).strip()
        faltan = [c for c in _OBLIGATORIOS if not ficha.get(c)]
        if faltan:
            raise ValueError(f"La ficha {ficha['id']} de {ARCHIVO.name} no tiene: {', '.join(faltan)}")
        if not _CITA.match(ficha["cita"]):
            raise ValueError(f"La ficha {ficha['id']}: la cita debe tener la forma (Autor, año): {ficha['cita']}")
        resultado.append(ficha)
    return tuple(resultado)


def _normalizar_autor(autor: str) -> str:
    return " ".join(autor.lower().replace(".", " ").split())


@functools.lru_cache(maxsize=1)
def citas_permitidas() -> frozenset[tuple[str, str]]:
    """(autor normalizado, anio) de cada "Cita en el plan" del repositorio."""
    pares = set()
    for ficha in fichas():
        m = _CITA.match(ficha["cita"])
        pares.add((_normalizar_autor(m.group(1)), m.group(2)))
    return frozenset(pares)


@functools.lru_cache(maxsize=1)
def referencias_completas() -> dict[str, str]:
    """Cita corta "(Autor, anio)" -> referencia APA completa, a partir de la
    seccion "Referencias (APA 7)" del archivo. El MEN aparece como
    "Ministerio de Educacion Nacional" en la referencia y como MEN en la cita."""
    texto = ARCHIVO.read_text(encoding="utf-8")
    seccion = texto.split("## Referencias", 1)[-1].split("\n## ", 1)[0]
    por_clave: dict[tuple[str, str], str] = {}
    for linea in seccion.splitlines():
        m = _REFERENCIA.match(linea.strip())
        if not m:
            continue
        primer_autor = m.group(1).split(",")[0].strip()
        if primer_autor.startswith("Ministerio de Educación"):
            primer_autor = "MEN"
        por_clave[(_normalizar_autor(primer_autor), m.group(2))] = linea.strip()[2:]
    resultado = {}
    for ficha in fichas():
        autor, anio = _CITA.match(ficha["cita"]).groups()
        primero = _normalizar_autor(re.split(r" y |,", autor)[0])
        if (primero, anio) in por_clave:
            resultado[ficha["cita"]] = por_clave[(primero, anio)]
    return resultado
