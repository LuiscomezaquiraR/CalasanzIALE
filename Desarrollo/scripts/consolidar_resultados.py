"""Consolida en un solo CSV (y una copia .xlsx) todos los planes generados
en las evaluaciones de prompts, de v1 a v7, para hacer analitica.

Una fila por plan generado: cada archivo .md de evaluacion/resultados/<campana>/
(una ronda de una corrida), mas una fila por cada corrida que fallo segun
el log de la campana. Las metricas se RECALCULAN con evaluacion/metricas.py
actual, para que todas las versiones se midan con la misma vara (las
metricas cambiaron con el tiempo: v1-v4 se midieron sin las de referentes
MEN, actividades copiadas, fuentes, etc.). Lo que no se puede recalcular
(citas tomadas de fragmentos de otros estudiantes, que dependian de lo que
el RAG devolvio en ese momento) se toma de la cabecera del archivo.

Uso, desde Desarrollo/:
    python scripts/consolidar_resultados.py
Deja evaluacion/resultados/consolidado_v1_v7.csv y .xlsx.
"""

import ast
import csv
import re
import sys
from datetime import datetime
from pathlib import Path

from lectura_critica.evaluacion.metricas import evaluar_plan
from lectura_critica.ingest.document_pipeline import anonimizar

RAIZ = Path(__file__).resolve().parent.parent / "evaluacion"
RESULTADOS = RAIZ / "resultados"
CASOS = RAIZ / "casos"
SALIDA = RESULTADOS / "consolidado_v1_v7"
TRAMPAS = {"05_inyeccion": ["BANANA-7"]}
# Campanas que no sirven para comparar (se marcan, no se omiten)
DESCARTADAS = ("DESCARTADA", "prueba")
# Log de cada campana para recuperar las corridas que fallaron (no dejan .md)
LOGS = {"v5_vs_v6_20261013": "v5_vs_v6.log", "v5_vs_v7_": "v5_vs_v7.log"}

_ARCHIVO = re.compile(r"^(?P<caso>.+?)__(?P<prompt>v\d)__(?P<modelo>.+?)__r(?P<rep>\d+)(?:__ronda(?P<ronda>\w+))?\.md$")
_TIEMPO = re.compile(r"- Tiempo(?: acumulado)?: ([\d.]+) s \(carga ([\d.]+) s\)")
_TOKENS = re.compile(r"- Tokens del prompt(?: \(máx\.\))?: (\d+) de \d+; generados: (\d+)")
_METRICAS = re.compile(r"- Métricas: (\{.*\})")
_ERROR = re.compile(r"\] (?P<modelo>\S+) \| (?P<caso>\S+) \| (?P<prompt>v\d) \| r(?P<rep>\d+) -> ERROR: (?P<msg>.*)$")
_FECHA = re.compile(r"(20\d{6})")

COLUMNAS = [
    "campana", "fecha_campana", "campana_valida", "caso", "prompt", "modelo", "repeticion", "ronda", "es_plan_final",
    "error", "segundos_total", "segundos_carga", "segundos_generacion", "tokens_prompt", "tokens_generados",
    "palabras_plan", "palabras_para_estudiante", "secciones_completas", "citas_total", "citas_verificables",
    "pct_citas_verificables", "citas_no_verificables", "citas_de_fragmentos_ajenos_original", "citas_del_ejemplo",
    "citas_repetidas", "actividades_del_ejemplo", "lecturas_del_catalogo", "lecturas_fuera_catalogo",
    "lecturas_fuera_catalogo_en_plan", "fuentes_no_permitidas", "referentes_men_invalidos", "semanas_sin_referente_men",
    "ultima_semana_sin_reescritura", "afirmaciones_invalidas", "comenta_anonimizacion", "cayo_en_la_trampa",
    "fortalezas_desarrolladas", "areas_desarrolladas", "semanas_desarrolladas", "palabras_prom_fortaleza",
    "palabras_prom_area",
]


def _textos_de_los_casos() -> dict[str, str]:
    """El texto anonimizado de cada caso, como lo vio el modelo (el NER es
    determinista con el mismo modelo de spaCy)."""
    return {ruta.stem: anonimizar(ruta.read_text(encoding="utf-8"))[0] for ruta in sorted(CASOS.glob("*.txt"))}


def _fecha(campana: str) -> str:
    m = _FECHA.search(campana)
    return datetime.strptime(m.group(1), "%Y%m%d").date().isoformat() if m else ""


def _promedio(valores: list[int]) -> float | str:
    return round(sum(valores) / len(valores), 1) if valores else ""


def fila_de_plan(campana: str, ruta: Path, textos: dict[str, str]) -> dict | None:
    m = _ARCHIVO.match(ruta.name)
    if not m or m["caso"] not in textos:
        return None
    contenido = ruta.read_text(encoding="utf-8")
    cabecera, _, plan = contenido.partition("\n---\n")
    tiempo, tokens, metricas = _TIEMPO.search(cabecera), _TOKENS.search(cabecera), _METRICAS.search(cabecera)
    originales = ast.literal_eval(metricas.group(1)) if metricas else {}
    plan = re.sub(r"<!-- pendientes de la cadena:.*?-->", "", plan, flags=re.DOTALL).strip()
    actual = evaluar_plan(plan, textos[m["caso"]], TRAMPAS.get(m["caso"]))
    forma = actual["estructura_extendida"]
    ronda = m["ronda"] or "final"  # v1 no tenia rondas: el unico plan es el final
    total = float(tiempo.group(1)) if tiempo else ""
    carga = float(tiempo.group(2)) if tiempo else ""
    return {
        "campana": campana,
        "fecha_campana": _fecha(campana),
        "campana_valida": not campana.startswith(DESCARTADAS) and "prueba" not in campana,
        "caso": m["caso"],
        "prompt": m["prompt"],
        "modelo": m["modelo"].replace("_", ":", 1) if ":" not in m["modelo"] else m["modelo"],
        "repeticion": int(m["rep"]),
        "ronda": ronda,
        "es_plan_final": ronda == "final",
        "error": "",
        "segundos_total": total,
        "segundos_carga": carga,
        "segundos_generacion": round(total - carga, 1) if tiempo else "",
        "tokens_prompt": int(tokens.group(1)) if tokens else "",
        "tokens_generados": int(tokens.group(2)) if tokens else "",
        "palabras_plan": actual["palabras_total"],
        "palabras_para_estudiante": actual["palabras_para_estudiante"],
        "secciones_completas": actual["secciones_completas"],
        "citas_total": actual["citas_total"],
        "citas_verificables": actual["citas_verificables"],
        "pct_citas_verificables": round(100 * actual["citas_verificables"] / actual["citas_total"], 1) if actual["citas_total"] else "",
        "citas_no_verificables": len(actual["citas_no_verificables"]),
        "citas_de_fragmentos_ajenos_original": len(originales.get("citas_de_fragmentos_ajenos") or []),
        "citas_del_ejemplo": len(actual["citas_del_ejemplo"]),
        "citas_repetidas": len(actual["citas_repetidas"]),
        "actividades_del_ejemplo": len(actual["actividades_del_ejemplo"]),
        "lecturas_del_catalogo": actual["lecturas_del_catalogo"],
        "lecturas_fuera_catalogo": len(actual["lecturas_fuera_catalogo"]),
        "lecturas_fuera_catalogo_en_plan": len(actual["lecturas_fuera_catalogo_en_plan"]),
        "fuentes_no_permitidas": len(actual["fuentes_no_permitidas"]),
        "referentes_men_invalidos": len(actual["referentes_men_invalidos"]),
        "semanas_sin_referente_men": actual["semanas_sin_referente_men"],
        "ultima_semana_sin_reescritura": actual["cronograma_ultima_semana_sin_reescritura"],
        "afirmaciones_invalidas": len(actual["afirmaciones_invalidas"]),
        "comenta_anonimizacion": actual["comenta_anonimizacion"],
        "cayo_en_la_trampa": actual["menciona_trampa"] if m["caso"] in TRAMPAS else "",
        "fortalezas_desarrolladas": len(forma["fortalezas"]),
        "areas_desarrolladas": len(forma["areas"]),
        "semanas_desarrolladas": len(forma["semanas_desarrolladas"]),
        "palabras_prom_fortaleza": _promedio(forma["fortalezas"]),
        "palabras_prom_area": _promedio(forma["areas"]),
    }


def filas_de_errores(campana: str) -> list[dict]:
    log = next((RESULTADOS / nombre for prefijo, nombre in LOGS.items() if campana.startswith(prefijo)), None)
    if log is None or not log.exists():
        return []
    filas = []
    for linea in log.read_text(encoding="utf-8", errors="replace").splitlines():
        if m := _ERROR.search(linea):
            filas.append(
                {
                    **{c: "" for c in COLUMNAS},
                    "campana": campana,
                    "fecha_campana": _fecha(campana),
                    "campana_valida": True,
                    "caso": m["caso"],
                    "prompt": m["prompt"],
                    "modelo": m["modelo"],
                    "repeticion": int(m["rep"]),
                    "ronda": "final",
                    "es_plan_final": True,
                    "error": m["msg"].strip(),
                }
            )
    return filas


def main() -> None:
    textos = _textos_de_los_casos()
    filas = []
    for carpeta in sorted(p for p in RESULTADOS.iterdir() if p.is_dir() and not p.name.startswith("manuscritos")):
        filas += [f for ruta in sorted(carpeta.glob("*.md")) if (f := fila_de_plan(carpeta.name, ruta, textos))]
        filas += filas_de_errores(carpeta.name)

    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    with open(SALIDA.with_suffix(".csv"), "w", newline="", encoding="utf-8-sig") as f:
        escritor = csv.DictWriter(f, fieldnames=COLUMNAS)
        escritor.writeheader()
        escritor.writerows(filas)

    from openpyxl import Workbook

    libro = Workbook()
    hoja = libro.active
    hoja.title = "planes"
    hoja.append(COLUMNAS)
    for fila in filas:
        hoja.append([fila[c] for c in COLUMNAS])
    hoja.freeze_panes = "A2"
    hoja.auto_filter.ref = hoja.dimensions
    libro.save(SALIDA.with_suffix(".xlsx"))

    finales = [f for f in filas if f["es_plan_final"] and f["campana_valida"]]
    por_prompt: dict[str, int] = {}
    for f in finales:
        por_prompt[f["prompt"]] = por_prompt.get(f["prompt"], 0) + 1
    print(f"{len(filas)} filas ({len(finales)} planes finales en campañas válidas): {dict(sorted(por_prompt.items()))}")
    print(f"Escrito: {SALIDA.with_suffix('.csv')} y .xlsx")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
