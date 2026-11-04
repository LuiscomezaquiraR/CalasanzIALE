"""Plantillas de prompt de generar_plan y los datos que se insertan en ellas.

Cada version del prompt es un archivo plan_<version>.txt con marcadores
$asi; no estan escritas dentro del codigo para poder compararlas (v1 vs v2)
sin tocar Python. Se usa string.Template porque el texto del estudiante
puede traer llaves, que romperian str.format.

Procedencia de marco_icfes.md: afirmaciones y evidencias de la prueba de
Lectura Critica del ICFES, texto literal. Verificado el 9-oct-2026, linea
por linea, contra la Guia de orientacion del examen Saber 11.o 2026-1 del
ICFES (icfes.gov.co, publicada en diciembre de 2025, p. 40): las 15 lineas
coinciden.

Procedencia de referentes_men.md: texto literal de dos documentos oficiales
del Ministerio de Educacion Nacional, descargados de sus sitios oficiales y
verificados linea por linea (24 frases): Estandares Basicos de Competencias
en Lenguaje, Matematicas, Ciencias y Ciudadanas (MEN, 2006, p. 40, grados
10.o-11.o) y Derechos Basicos de Aprendizaje: Lenguaje, V.2 (MEN y
Universidad de Antioquia, 2016, grado 10, pp. 44-47). Es una seleccion: los
dos estandares y los DBA de grado 10 que corresponden a lectura critica y
escritura argumentativa (se dejan fuera literatura, medios audiovisuales y
artes, que el agente no evalua).
Ese marco describe competencias de LECTURA; aqui se usa como guia para
valorar la postura critica que evidencia la escritura del estudiante, que
es una adaptacion propia, no algo que el ICFES evalue asi.

catalogo_lecturas.md es un BORRADOR: obras conocidas de literatura
colombiana y latinoamericana elegidas por su utilidad para lectura critica.
Debe validarlo el docente (idoneidad para grado decimo, disponibilidad en la
biblioteca del colegio) antes de usarse con estudiantes. Es la unica fuente
permitida para recomendar libros, para que el modelo no invente titulos.
"""

from pathlib import Path
from string import Template

_DIR = Path(__file__).parent


def cargar(nombre: str) -> str:
    return (_DIR / nombre).read_text(encoding="utf-8")


def versiones_disponibles() -> list[str]:
    return sorted(p.stem.removeprefix("plan_") for p in _DIR.glob("plan_*.txt"))


def renderizar_archivo(nombre: str, **valores: str) -> str:
    return Template(cargar(nombre)).safe_substitute(valores)


def renderizar(version: str, **valores: str) -> str:
    if version not in versiones_disponibles():
        raise ValueError(f"Version de prompt desconocida: '{version}'. Opciones: {versiones_disponibles()}")
    return renderizar_archivo(f"plan_{version}.txt", **valores)


def renderizar_texto(texto: str, **valores: str) -> str:
    """Como renderizar_archivo, pero para un prompt que no vive en un archivo
    plan_<version>.txt sino que lo escribe el propio docente (modo avanzado
    del frontend, ver frontend/app.py). Acepta los mismos marcadores $asi
    (marco, catalogo, componente, texto_estudiante, fragmentos, desempenio,
    instrucciones) para que el docente pueda escribir su propio rol y reglas
    sin perder el texto real del estudiante ni el resto del contexto."""
    return Template(texto).safe_substitute(valores)
