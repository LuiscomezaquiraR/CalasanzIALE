"""G3: informe del grupo a partir de los diagnosticos de sus planes.

    cargar_diagnosticos -> agregar -> redactar_sintesis -> disenar_plan_de_aula -> ensamblar
         (SQL)           (codigo)      (LLM validado)      (etapa de semanas v7)     (codigo)

Los numeros los calcula el codigo, no el modelo: cuantos estudiantes por
nivel, que debilidades y fortalezas se repiten y quienes las comparten. El
modelo solo redacta la sintesis a partir de esos conteos, y se rechaza si
escribe una cifra que no esta en ellos. El plan de aula reutiliza la etapa
de semanas de la cadena v7 con las debilidades del grupo en lugar de las
de un estudiante, asi que hereda sus validaciones.

Se pide por grupo ("informe 10A"), por varios ("informe 10A y 10B", con
comparacion) o por grado ("informe grado 10"), con un rango de fechas
opcional. Cuentan todos los planes entregados; el informe dice cuantos
aprobo o ajusto el docente. Solo usa identificadores (10A-07) y codigos del
marco ICFES: ningun nombre ni frase de un estudiante.
"""

import re
from collections import Counter
from datetime import date, datetime
from typing import TypedDict

from langgraph.graph import END, StateGraph

from lectura_critica.agents import prompts
from lectura_critica.agents.cadena_v7 import (
    NIVELES,
    SEMANAS_MAX,
    SEMANAS_MIN,
    CadenaV7,
    _objeto,
    _texto,
    distribuir_semanas,
    evidencias_del_marco,
    palabras,
)

SEMANAS_PLAN_DE_AULA = 4
MINIMO_PLANES = 3  # con menos, los porcentajes no dicen nada
DEBILIDADES_PARA_EL_PLAN = 3
TOKENS_SINTESIS_GRUPAL = 900
LITERALES = {"E1", "E2"}  # evidencias de la afirmacion 1 (nivel literal)

_MESES = {m: i for i, m in enumerate(
    ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"],
    start=1)}


# ----------------------------------------------------------------- seleccion

_GRUPO = re.compile(r"\b(\d{1,2})\s*[°º]?\s*-?\s*([A-Za-z]|\d{1,2})\b")
_GRADO = re.compile(r"\bgrado\s*(\d{1,2})\b", re.IGNORECASE)
_SEMANAS = re.compile(r"\bde\s+(\d{1,2})\s+semanas\b", re.IGNORECASE)
_FECHA = r"(\d{1,2})\s*(?:de\s+)?([a-záéíóú]+|/\d{1,2})(?:\s*(?:de|/)\s*(\d{4}))?"
_DESDE = re.compile(r"\bdesde\s+(?:el\s+)?" + _FECHA, re.IGNORECASE)
_HASTA = re.compile(r"\bhasta\s+(?:el\s+)?" + _FECHA, re.IGNORECASE)


def _fecha(m: re.Match | None, hoy: date) -> date | None:
    if not m:
        return None
    dia, mes, anio = m.group(1), m.group(2).lower().lstrip("/"), m.group(3)
    numero_mes = int(mes) if mes.isdigit() else _MESES.get(mes)
    if not numero_mes:
        return None
    try:
        return date(int(anio) if anio else hoy.year, numero_mes, int(dia))
    except ValueError:
        return None


def interpretar_seleccion(texto: str, hoy: date | None = None) -> dict:
    """De "informe 10A y 10B desde el 1 de octubre de 6 semanas" a
    {"grupos": ["10A", "10B"], "grado": None, "desde": date, "hasta": None,
    "semanas": 6}. Sin modelo: es un formato fijo y corto."""
    hoy = hoy or date.today()
    resto = _DESDE.sub(" ", _HASTA.sub(" ", texto))
    resto = _SEMANAS.sub(" ", resto)
    grado = _GRADO.search(resto)
    grupos = [] if grado else list(dict.fromkeys(
        f"{int(g)}{s.upper()}" if s.isalpha() else f"{int(g)}-{int(s)}"
        for g, s in _GRUPO.findall(resto) if 0 <= int(g) <= 11
    ))
    semanas = _SEMANAS.search(texto)
    return {
        "grupos": grupos,
        "grado": int(grado.group(1)) if grado else None,
        "desde": _fecha(_DESDE.search(texto), hoy),
        "hasta": _fecha(_HASTA.search(texto), hoy),
        "semanas": max(SEMANAS_MIN, min(SEMANAS_MAX, int(semanas.group(1)))) if semanas else SEMANAS_PLAN_DE_AULA,
    }


def nombre_de_la_seleccion(sel: dict) -> str:
    base = f"grado {sel['grado']}" if sel["grado"] is not None else " y ".join(sel["grupos"])
    if sel.get("desde"):
        base += f" desde el {sel['desde']:%d/%m/%Y}"
    if sel.get("hasta"):
        base += f" hasta el {sel['hasta']:%d/%m/%Y}"
    return base


# -------------------------------------------------------------------- cargar


def cargar_diagnosticos(cur, sel: dict) -> list[dict]:
    """Los diagnosticos de planes entregados del grupo o grupos elegidos."""
    filtros, valores = ["t.estado = 'listo'", "t.entregado_en IS NOT NULL"], []
    if sel["grado"] is not None:
        filtros.append("d.grupo ~ %s")
        valores.append(f"^{sel['grado']}([A-Z]|-[0-9]+)$")
    else:
        filtros.append("d.grupo = ANY(%s)")
        valores.append(sel["grupos"])
    if sel.get("desde"):
        filtros.append("d.fecha::date >= %s")
        valores.append(sel["desde"])
    if sel.get("hasta"):
        filtros.append("d.fecha::date <= %s")
        valores.append(sel["hasta"])
    cur.execute(
        f"""SELECT d.identificador, d.grupo, d.fecha, d.afirmacion, d.evidencias_fortalezas, d.evidencias_areas,
                   d.ajustado_por_docente, d.aprobado
            FROM diagnosticos d JOIN trabajos t ON t.id = d.id_trabajo
            WHERE {' AND '.join(filtros)} ORDER BY d.grupo, d.identificador""",
        valores,
    )
    campos = ("identificador", "grupo", "fecha", "afirmacion", "fortalezas", "areas", "ajustado", "aprobado")
    return [dict(zip(campos, fila)) for fila in cur.fetchall()]


# ------------------------------------------------------------------- agregar


def _porcentaje(n: int, total: int) -> int:
    return round(100 * n / total) if total else 0


def _frecuencias(diagnosticos: list[dict], campo: str, marco: dict) -> list[dict]:
    """Cada evidencia con cuantos estudiantes la tienen y quienes."""
    quienes: dict[str, list[str]] = {}
    for d in diagnosticos:
        for codigo in dict.fromkeys(d[campo] or []):
            quienes.setdefault(codigo, []).append(d["identificador"])
    total = len(diagnosticos)
    filas = [
        {
            "codigo": codigo,
            "texto": marco[codigo]["texto"] if codigo in marco else codigo,
            "afirmacion": marco[codigo]["afirmacion"] if codigo in marco else None,
            "n": len(ids),
            "porcentaje": _porcentaje(len(ids), total),
            "identificadores": ids,
        }
        for codigo, ids in quienes.items()
    ]
    return sorted(filas, key=lambda f: (-f["n"], int(f["codigo"][1:]) if f["codigo"][1:].isdigit() else 99))


def agregar(diagnosticos: list[dict]) -> dict:
    marco = {e["codigo"]: e for e in evidencias_del_marco()}
    total = len(diagnosticos)
    niveles = Counter(d["afirmacion"] for d in diagnosticos)
    por_grupo = []
    for grupo in sorted({d["grupo"] for d in diagnosticos}):
        del_grupo = [d for d in diagnosticos if d["grupo"] == grupo]
        debilidades = _frecuencias(del_grupo, "areas", marco)
        por_grupo.append({
            "grupo": grupo,
            "n": len(del_grupo),
            "niveles": {k: Counter(d["afirmacion"] for d in del_grupo).get(k, 0) for k in (1, 2, 3)},
            "debilidad_principal": debilidades[0] if debilidades else None,
        })
    # Alerta: nivel critico (3) con un area de mejora del nivel literal. En
    # los tres primeros planes reales (17-oct-2026) los tres eran asi.
    incoherentes = [d["identificador"] for d in diagnosticos if d["afirmacion"] == 3 and LITERALES & set(d["areas"] or [])]
    fechas = [d["fecha"] for d in diagnosticos if d["fecha"]]
    return {
        "total": total,
        "niveles": {k: {"n": niveles.get(k, 0), "porcentaje": _porcentaje(niveles.get(k, 0), total)} for k in (1, 2, 3)},
        "debilidades": _frecuencias(diagnosticos, "areas", marco),
        "fortalezas": _frecuencias(diagnosticos, "fortalezas", marco),
        "por_grupo": por_grupo,
        "aprobados": sum(1 for d in diagnosticos if d["aprobado"]),
        "ajustados": sum(1 for d in diagnosticos if d["ajustado"]),
        "incoherentes": incoherentes,
        "desde": min(fechas) if fechas else None,
        "hasta": max(fechas) if fechas else None,
    }


# --------------------------------------------------------------- redactar


def cifras_permitidas(ag: dict) -> set[int]:
    """Todo numero que la sintesis puede escribir: los conteos y porcentajes
    del informe, el total, y los numeros del marco (afirmaciones 1-3, E1-E12)."""
    cifras = {ag["total"], ag["aprobados"], ag["ajustados"], 1, 2, 3, 2025, 2016, 2006, 1998}
    for nivel in ag["niveles"].values():
        cifras |= {nivel["n"], nivel["porcentaje"]}
    for f in ag["debilidades"] + ag["fortalezas"]:
        cifras |= {f["n"], f["porcentaje"], int(f["codigo"][1:]) if f["codigo"][1:].isdigit() else 0}
    for g in ag["por_grupo"]:
        cifras |= {g["n"], *g["niveles"].values()}
        cifras |= {int(x) for x in re.findall(r"\d+", g["grupo"])}
    return cifras


def resumen_para_el_modelo(ag: dict, nombre: str) -> str:
    lineas = [f"Selección: {nombre}. Planes analizados: {ag['total']}."]
    lineas += [f"Nivel {k} ({NIVELES[k]}): {v['n']} estudiantes ({v['porcentaje']} %)" for k, v in ag["niveles"].items()]
    lineas.append("Áreas de mejora más frecuentes:")
    lineas += [f"- {f['codigo']} (afirmación {f['afirmacion']}): {f['texto']} — {f['n']} estudiantes ({f['porcentaje']} %)" for f in ag["debilidades"][:5]]
    lineas.append("Fortalezas más frecuentes:")
    lineas += [f"- {f['codigo']} (afirmación {f['afirmacion']}): {f['texto']} — {f['n']} estudiantes ({f['porcentaje']} %)" for f in ag["fortalezas"][:5]]
    if len(ag["por_grupo"]) > 1:
        lineas.append("Por grupo:")
        for g in ag["por_grupo"]:
            principal = g["debilidad_principal"]
            lineas.append(f"- {g['grupo']}: {g['n']} planes; niveles 1/2/3 = {g['niveles'][1]}/{g['niveles'][2]}/{g['niveles'][3]}"
                          + (f"; debilidad principal {principal['codigo']} ({principal['n']} estudiantes)" if principal else ""))
    return "\n".join(lineas)


def redactar_sintesis(cadena: CadenaV7, ag: dict, nombre: str) -> str:
    cadena.notificar("Escribiendo la síntesis del grupo")
    permitidas = cifras_permitidas(ag)

    def validar(obj: dict) -> list[str]:
        s = obj.get("sintesis", "")
        errores = cadena._errores_de_fuentes(s)
        inventadas = sorted({int(n) for n in re.findall(r"(?<![\w.])(\d{1,4})(?![\w.])", s)} - permitidas)
        if inventadas:
            errores.append(f"Escribiste cifras que no están en los datos: {inventadas}. Usa solo los conteos y porcentajes dados.")
        if not 80 <= palabras(s) <= 260:
            errores.append(f"La síntesis tiene {palabras(s)} palabras; deben ser entre 120 y 200.")
        if "«" in s:
            errores.append("Sin comillas « »: el informe no cita frases de estudiantes.")
        return errores

    prompt = prompts.renderizar_archivo("v7/sintesis_grupal.txt", datos=resumen_para_el_modelo(ag, nombre))
    return cadena._pedir("Síntesis del grupo", prompt, _objeto(_texto("sintesis")), TOKENS_SINTESIS_GRUPAL, validar).get("sintesis", "").strip()


# ------------------------------------------------------------- plan de aula


def areas_del_grupo(ag: dict, buscar_referentes) -> list[dict]:
    """Las debilidades mas frecuentes, con la forma de un area de mejora de la
    cadena v7, para reutilizar su etapa de semanas."""
    areas = []
    for f in ag["debilidades"][:DEBILIDADES_PARA_EL_PLAN]:
        texto = f["texto"][0].lower() + f["texto"][1:].rstrip(".")
        areas.append({
            "titulo": f["texto"].rstrip("."),
            "parrafo": (
                f"{f['n']} de {ag['total']} estudiantes ({f['porcentaje']} %) tienen como área de mejora la evidencia "
                f"{f['codigo']} del marco del ICFES (afirmación {f['afirmacion']}): {texto}."
            ),
            "razon": f"Área de mejora de {f['n']} de {ag['total']} estudiantes.",
            "evidencia": f["codigo"],
            "fichas": buscar_referentes(f["texto"], 2),
        })
    return areas


def disenar_plan_de_aula(cadena: CadenaV7, ag: dict, semanas: int) -> list[dict]:
    areas = areas_del_grupo(ag, cadena.buscar_referentes)
    if not areas:
        return []
    return cadena.disenar_semanas(semanas, areas, [])


# ----------------------------------------------------------------- ensamblar


def _barra(n: int, total: int, ancho: int = 20) -> str:
    return "█" * round(ancho * n / total) if total else ""


def _tabla(filas: list[dict], total: int, limite: int = 6) -> list[str]:
    lineas = ["| Evidencia del marco ICFES | Afirmación | Estudiantes | % |", "|---|---|---|---|"]
    for f in filas[:limite]:
        lineas.append(f"| {f['codigo']}: {f['texto']} | {f['afirmacion']} | {f['n']} de {total} | {f['porcentaje']} % |")
    return lineas


def ensamblar(ag: dict, nombre: str, sintesis: str, semanas: list[dict]) -> str:
    total = ag["total"]
    partes = [
        f"## 📊 Informe: {nombre}",
        "",
        f"**{total} planes analizados**"
        + (f", del {ag['desde']:%d/%m/%Y} al {ag['hasta']:%d/%m/%Y}" if ag["desde"] else "")
        + f". Aprobados por el docente: {ag['aprobados']}. Con diagnóstico ajustado por el docente: {ag['ajustados']}.",
        "",
        "### 1. Distribución por nivel",
        "",
        "```",
    ]
    for k, v in ag["niveles"].items():
        partes.append(f"{NIVELES[k].capitalize():<12} ({k})  {_barra(v['n'], total):<20}  {v['n']:>3}  ({v['porcentaje']} %)")
    partes += ["```", "", "### 2. Lo que más le cuesta al grupo (áreas de mejora)", ""] + _tabla(ag["debilidades"], total)
    partes += ["", "### 3. Fortalezas comunes", ""] + _tabla(ag["fortalezas"], total)

    if len(ag["por_grupo"]) > 1:
        partes += ["", "### Comparación entre grupos", "", "| Grupo | Planes | Literal | Inferencial | Crítico | Debilidad principal |", "|---|---|---|---|---|---|"]
        for g in ag["por_grupo"]:
            p = g["debilidad_principal"]
            partes.append(
                f"| {g['grupo']} | {g['n']} | {g['niveles'][1]} | {g['niveles'][2]} | {g['niveles'][3]} | "
                + (f"{p['codigo']} ({p['n']} de {g['n']})" if p else "—") + " |"
            )

    partes += ["", "### 4. Subgrupos sugeridos para trabajo diferenciado", ""]
    for f in ag["debilidades"][:DEBILIDADES_PARA_EL_PLAN]:
        partes.append(f"- **{f['codigo']}, {f['texto'].rstrip('.').lower()}:** {', '.join(f['identificadores'])}")

    if ag["incoherentes"]:
        partes += [
            "",
            f"⚠️ **Revisa estos diagnósticos:** {', '.join(ag['incoherentes'])} quedaron en nivel crítico, pero tienen como "
            "área de mejora una evidencia del nivel literal (E1 o E2). Puede que el nivel o el área estén mal asignados: "
            "si es así, corrígelos en su conversación («el nivel es…») y vuelve a pedir el informe.",
        ]

    partes += ["", "### 5. Síntesis del grupo", "", sintesis or "(No se pudo redactar la síntesis.)"]

    if semanas:
        partes += ["", f"### 6. Plan de aula para todo el curso ({len(semanas)} semanas)", "",
                   "| Semana | Actividad | Para qué (ICFES y MEN) | Cómo se sabe que funcionó |", "|---|---|---|---|"]
        celda = lambda t: str(t or "").replace("|", "/").replace("\n", " ")
        for s in semanas:
            partes.append(f"| {s['numero']} | {celda(s['titulo'])} | Afirmación {s['afirmacion']}. {celda(s['referente_men'])} | {celda(s['criterio_logro'])} |")
        for s in semanas:
            pasos = " ".join(f"{i}. {p}" for i, p in enumerate(s.get("pasos") or [], start=1))
            partes += [
                "",
                f"#### Semana {s['numero']}: {s['titulo']}",
                f"- **Fase:** {s['fase']}",
                f"- **Propósito:** {s['proposito']}",
                f"- **Desarrollo:** {pasos}",
                f"- **Material:** {s['material']}",
                f"- **Producto:** {s['producto']}",
                f"- **Criterio de logro:** {s['criterio_logro']}",
                f"- **Si se le dificulta:** {s['ayuda']}",
            ]
    return "\n".join(partes).strip() + "\n"


# --------------------------------------------------------------------- grafo


class EstadoInforme(TypedDict, total=False):
    seleccion: dict
    nombre: str
    diagnosticos: list[dict]
    agregado: dict
    sintesis: str
    semanas: list[dict]
    informe: str
    pendientes: list[str]


def construir_grafo_informe(cadena: CadenaV7, cur):
    """cur: cursor de PostgreSQL para cargar los diagnosticos."""

    def cargar(estado: EstadoInforme) -> dict:
        cadena.notificar("Reuniendo los diagnósticos del grupo")
        return {"diagnosticos": cargar_diagnosticos(cur, estado["seleccion"])}

    def contar(estado: EstadoInforme) -> dict:
        return {"agregado": agregar(estado["diagnosticos"])}

    def sintesis(estado: EstadoInforme) -> dict:
        return {"sintesis": redactar_sintesis(cadena, estado["agregado"], estado["nombre"])}

    def plan_de_aula(estado: EstadoInforme) -> dict:
        cadena.instrucciones = (
            f"Este plan es para TODO el curso ({estado['agregado']['total']} estudiantes), no para un estudiante: "
            "actividades de aula, en parejas o en pequeños grupos, que el docente pueda llevar con el grupo completo."
        )
        return {"semanas": disenar_plan_de_aula(cadena, estado["agregado"], estado["seleccion"]["semanas"])}

    def armar(estado: EstadoInforme) -> dict:
        return {
            "informe": ensamblar(estado["agregado"], estado["nombre"], estado["sintesis"], estado["semanas"]),
            "pendientes": list(cadena.pendientes),
        }

    g = StateGraph(EstadoInforme)
    for nombre, nodo in (("cargar_diagnosticos", cargar), ("agregar", contar), ("redactar_sintesis", sintesis),
                         ("disenar_plan_de_aula", plan_de_aula), ("ensamblar", armar)):
        g.add_node(nombre, nodo)
    g.set_entry_point("cargar_diagnosticos")
    g.add_edge("cargar_diagnosticos", "agregar")
    g.add_edge("agregar", "redactar_sintesis")
    g.add_edge("redactar_sintesis", "disenar_plan_de_aula")
    g.add_edge("disenar_plan_de_aula", "ensamblar")
    g.add_edge("ensamblar", END)
    return g.compile()


def generar_informe(cadena: CadenaV7, cur, seleccion: dict) -> dict:
    return construir_grafo_informe(cadena, cur).invoke({"seleccion": seleccion, "nombre": nombre_de_la_seleccion(seleccion)})
