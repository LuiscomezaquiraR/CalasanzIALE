"""Tipo de producción: ensayo de opinión propio o comentario de un texto leído.

Hasta el 17-oct-2026 la cadena v7 suponía siempre un comentario («el
estudiante escribe SOBRE un texto de otro autor»): así eran los casos
inventados de evaluación. Los tres primeros planes reales eran ensayos de
opinión sin texto fuente, y el modelo buscó un «autor» y un «texto
original» que no existían, y usó de relleno evidencias de lectura que en un
ensayo no se pueden observar (E1, E2, E4): los tres quedaron en nivel
crítico con áreas de mejora del nivel literal.

El tipo lo decide el código por señales del texto, sin modelo: las
consignas cambian de una actividad a otra y el docente no tiene que
indicarlo. Qué evidencias se ofrecen al modelo según el tipo lo dice
base_teorica/evidencias_por_tipo.md, que valida un docente del colegio.
"""

import re
from functools import lru_cache
from pathlib import Path

ENSAYO = "ensayo"
COMENTARIO = "comentario"
NOMBRES = {ENSAYO: "ensayo de opinión propio", COMENTARIO: "comentario de un texto leído"}
ARCHIVO_EVIDENCIAS = Path(__file__).resolve().parents[3] / "base_teorica" / "evidencias_por_tipo.md"
# Cada aparicion cuenta: un comentario nombra el texto o al autor varias
# veces, y un ensayo propio casi nunca. Con una sola puede ser casual.
SENALES_MINIMAS = 2

_OBRA = r"(texto|columna|art[ií]culo|lectura|cuento|cr[oó]nica|noticia|libro|poema|reportaje|fragmento)"
_SENALES = {
    "habla de un autor": re.compile(
        r"\b(el|la|los|las|del|al|su)\s+(autor|autora|autores|columnista|escritor|escritora|periodista)\b", re.I),
    # "el texto trata sobre", "en su columna", "la lectura dice"; no "en este
    # texto quiero hablar de...", que es el propio ensayo.
    "habla del texto que leyó": re.compile(
        r"\b(el|la|este|esta|del|al|en\s+el|en\s+la|en\s+su|su)\s+" + _OBRA + r"\b(?!\s+(que\s+)?(escrib|quiero|voy|busco|pretendo|presento))",
        re.I,
    ),
    "cita lo que dice otro": re.compile(r"\bseg[uú]n\s+(el|la)\s+(autor|autora|columnista|" + _OBRA[1:-1] + r")\b", re.I),
    # "Laura Gómez sostiene que", "el autor plantea que" (tercera persona)
    "resume la postura de otro": re.compile(r"\b(sostiene|plantea|argumenta|defiende|propone)\s+que\b", re.I),
    "nombra una obra entre comillas": re.compile(r"[«\"“][^»\"”\n]{4,80}[»\"”]\s*(de|,)\s+\[?\w"),
}


def detectar(texto: str) -> dict:
    """{"tipo": "ensayo" | "comentario", "senales": [...], "apariciones": n}."""
    apariciones = {nombre: len(patron.findall(texto or "")) for nombre, patron in _SENALES.items()}
    total = sum(apariciones.values())
    return {
        "tipo": COMENTARIO if total >= SENALES_MINIMAS else ENSAYO,
        "senales": [nombre for nombre, n in apariciones.items() if n],
        "apariciones": total,
    }


@lru_cache(maxsize=1)
def _tabla(_marca_de_tiempo: float) -> dict[str, dict[str, bool]]:
    filas = {}
    for linea in ARCHIVO_EVIDENCIAS.read_text(encoding="utf-8").splitlines():
        celdas = [c.strip() for c in linea.strip().strip("|").split("|")]
        if len(celdas) == 5 and re.fullmatch(r"E\d+", celdas[0]):
            filas[celdas[0]] = {ENSAYO: celdas[3].lower().startswith("s"), COMENTARIO: celdas[4].lower().startswith("s")}
    return filas


def evidencias_observables(tipo: str) -> set[str] | None:
    """Los codigos que se pueden usar para ese tipo. None si el archivo no
    existe: entonces se usan todas, como antes. Se vuelve a leer si el
    docente lo edita (la cache depende de la fecha de modificacion)."""
    if not ARCHIVO_EVIDENCIAS.exists():
        return None
    return {codigo for codigo, tipos in _tabla(ARCHIVO_EVIDENCIAS.stat().st_mtime).items() if tipos.get(tipo)}


# Lo que el modelo necesita saber de la tarea, en la seleccion y en cada punto.
CONTEXTO_SELECCION = {
    COMENTARIO: (
        "El estudiante escribe SOBRE un texto de otro autor. Cuando el estudiante señala una falla del autor (que no da "
        "datos, que exagera, que omite algo), eso es una FORTALEZA del estudiante: está leyendo críticamente. Una ÁREA DE "
        "MEJORA es algo que el estudiante no hace en SU PROPIO texto. Para encontrarlas, pregúntate:\n"
        "- ¿Toma una posición clara?\n"
        "- ¿Sustenta su posición con razones o datos propios, o solo la afirma?\n"
        "- ¿Desarrolla sus críticas, explicando por qué debilitan lo que dice el autor, o solo las enuncia?\n"
        "- ¿Considera otros puntos de vista o posibles objeciones a su propia postura?\n"
        "- ¿Relaciona el texto con otros textos, datos o con su contexto?\n"
        "- ¿Organiza sus ideas en párrafos con un hilo claro y cierra con una conclusión?"
    ),
    ENSAYO: (
        "El estudiante escribe SU PROPIA opinión sobre un tema: es un ensayo, no el comentario de un texto de otro autor. "
        "No hables de «el autor», de «el texto original» ni de lo que el estudiante leyó: no hay un texto fuente. Las "
        "fortalezas y las áreas de mejora son sobre cómo argumenta y escribe en su propio texto. Para encontrarlas, "
        "pregúntate:\n"
        "- ¿Toma una posición clara sobre el tema?\n"
        "- ¿Sustenta su posición con razones, ejemplos o datos, o solo la afirma?\n"
        "- ¿Considera otros puntos de vista o posibles objeciones a su postura?\n"
        "- ¿Relaciona el tema con otros textos, datos o con su contexto?\n"
        "- ¿Reconoce los juicios de valor y las estrategias con que intenta convencer?\n"
        "- ¿Organiza sus ideas en párrafos con un hilo claro y cierra con una conclusión?"
    ),
}
CONTEXTO_PARRAFO = {
    COMENTARIO: (
        "El estudiante escribe sobre un texto de otro autor: cuando critica al autor, eso es algo que el estudiante HACE, "
        "no algo que le falta."
    ),
    ENSAYO: (
        "El estudiante escribe su propia opinión sobre un tema; no comenta un texto de otro autor. No hables de «el "
        "autor» ni de «el texto original»."
    ),
}
