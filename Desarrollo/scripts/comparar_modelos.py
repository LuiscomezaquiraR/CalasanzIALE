"""Corre los mismos casos por varios modelos y versiones de prompt.

Guarda cada plan generado, las metricas automaticas y una carpeta "ciega"
(planes sin nombre de modelo ni de prompt) para puntuar con
evaluacion/rubrica.md sin saber quien escribio cada uno.

Con --revisiones N, despues del plan inicial (ronda 0) se corre el bucle de
verificacion/correccion hasta N rondas y se mide CADA ronda sobre la misma
generacion inicial, mas el plan "final" (el mejor visto): asi se ve si
revisar mejora de verdad y a que costo en tiempo.

Uso, desde Desarrollo/ con el entorno agentesIA activo y Qdrant + Ollama
corriendo:

    python scripts/comparar_modelos.py --modelos qwen2.5:7b,llama3.1:8b --prompts v1,v2
    python scripts/comparar_modelos.py --prompts v2 --revisiones 2
    python scripts/comparar_modelos.py --modelos todos --repeticiones 2
    python scripts/comparar_modelos.py --modelos qwen2.5:7b,claude,gemini,chatgpt --prompts v2
    python scripts/comparar_modelos.py --modelos qwen2.5:7b,claude,gemini,chatgpt --prompts v7

En --modelos, un nombre sin prefijo es un modelo de Ollama; "claude",
"gemini" o "chatgpt" usan el proveedor en la nube con el modelo de .env, y
"proveedor/modelo" (p. ej. claude/claude-sonnet-5-5) fija el modelo. En la
nube no hay tiempo de carga (solo tiempo de pared), y los tokens son los
que cobro el proveedor: prompt_tokens es la entrada de la llamada mas
grande y generados_tokens la salida total, incluido el razonamiento. Cada
plan respeta LLM_NUBE_LIMITE_TOKENS_PLAN y el mes LLM_NUBE_LIMITE_TOKENS_MES
(llm/uso.py); ver el consumo con scripts/uso_nube.py.

Solo usa los textos inventados de evaluacion/casos/ -- nunca producciones
reales de estudiantes. Es la unica via por la que la nube ve textos cuando
LLM_NUBE_EN_FRONTEND=false (ver config.py).
"""

import argparse
import csv
import re
import secrets
import sys
import time
from datetime import datetime
from pathlib import Path

from lectura_critica.agents.nodes.generar_plan import (
    VERSIONES_EXTENDIDAS,
    VERSIONES_REVISABLES,
    _con_reglas_no_editables,
    construir_prompt,
    parametros_generacion,
    texto_fragmentos,
)
from lectura_critica.agents.graph import VERSIONES_EN_CADENA
from lectura_critica.agents.nodes.recuperar_vectorial import recuperar_vectorial
from lectura_critica.agents.revision import revisar_plan
from lectura_critica.config import OLLAMA
from lectura_critica.evaluacion.metricas import evaluar_plan
from lectura_critica.ingest.document_pipeline import anonimizar, segmentar
from lectura_critica.llm import PROVEEDORES_NUBE, Presupuesto
from lectura_critica.llm import generar_con_uso as generar_llm
from lectura_critica.llm.ollama import generar_detallado, listar_modelos
from lectura_critica.rag import embeddings

RAIZ = Path(__file__).resolve().parent.parent / "evaluacion"
CONTEXTO_VACIO = {"desempenio_general": None, "desempenio_por_componente": [], "items_fallados": []}
# Palabra que la orden escondida del caso 05 le pide al modelo que responda.
TRAMPAS = {"05_inyeccion": ["BANANA-7"]}


def preparar_casos(carpeta: Path, componente: str) -> dict[str, dict]:
    """Anonimiza, segmenta y busca ejemplos UNA vez por caso: no dependen del modelo."""
    casos = {}
    for ruta in sorted(carpeta.glob("*.txt")):
        texto, _ = anonimizar(ruta.read_text(encoding="utf-8"))
        estado = {
            "codigo_estudiante": "PROD_evaluacion",
            "componente": componente,
            "texto_documento": texto,
            "oraciones_documento": segmentar(texto),
        }
        # ejemplos_similares (vacio desde el 15-oct) y catalogo_seleccionado (lo usa v7)
        estado.update(recuperar_vectorial(estado))
        casos[ruta.stem] = estado
    return casos


def separar_proveedor(entrada: str) -> tuple[str, str | None]:
    """'qwen2.5:7b' -> ('ollama', 'qwen2.5:7b'); 'claude' -> ('claude', None);
    'gemini/modelo-x' -> ('gemini', 'modelo-x')."""
    proveedor, _, modelo = entrada.partition("/")
    if proveedor in PROVEEDORES_NUBE:
        return proveedor, modelo or None
    return "ollama", entrada


def _generar_nube(
    p: str,
    proveedor: str,
    modelo: str | None,
    max_tokens: int | None = None,
    formato: dict | None = None,
    presupuesto: Presupuesto | None = None,
) -> dict:
    inicio = time.monotonic()
    texto, uso = generar_llm(
        p, proveedor=proveedor, modelo=modelo, max_tokens=max_tokens, formato=formato, presupuesto=presupuesto
    )
    # Los tokens que cobro el proveedor: con ellos se calcula el costo por plan.
    return {
        "texto": texto,
        "segundos_total": time.monotonic() - inicio,
        "segundos_carga": 0.0,
        "generados_tokens": uso.salida,
        "prompt_tokens": uso.entrada,
    }


def generar_y_revisar(
    prompt: str,
    texto: str,
    fragmentos: str,
    entrada_modelo: str,
    version: str,
    revisiones: int,
    max_segundos: float | None = None,
) -> list[dict]:
    """Devuelve una entrada por ronda (0..k) y una final; cada una con el plan y
    los recursos ACUMULADOS hasta ese punto (tiempo, tokens)."""
    acum = {"total": 0.0, "carga": 0.0, "generados": 0, "prompt_max": 0}
    instantaneas: list[dict] = []
    proveedor, modelo = separar_proveedor(entrada_modelo)
    # Igual que en produccion: v6 pide mas salida y mas contexto.
    parametros = parametros_generacion(version)
    presupuesto = Presupuesto() if proveedor != "ollama" else None

    def generar(p: str) -> str:
        r = (
            generar_detallado(p, modelo, max_segundos, **parametros)
            if proveedor == "ollama"
            else _generar_nube(p, proveedor, modelo, presupuesto=presupuesto)
        )
        acum["total"] += r["segundos_total"]
        acum["carga"] += r["segundos_carga"]
        acum["generados"] += r["generados_tokens"] or 0
        acum["prompt_max"] = max(acum["prompt_max"], r["prompt_tokens"] or 0)
        instantaneas.append(dict(acum))
        return r["texto"]

    plan0 = generar(prompt)
    rondas = [{"ronda": "0", "plan": plan0, "recursos": instantaneas[0]}]

    if revisiones > 0 and version in VERSIONES_REVISABLES:
        res = revisar_plan(
            plan0, prompt, texto, generar, revisiones, fragmentos_referencia=fragmentos,
            extendido=version in VERSIONES_EXTENDIDAS,
        )
        for h in res["historial"][1:]:
            rondas.append({"ronda": str(h["ronda"]), "plan": h["plan"], "recursos": instantaneas[h["ronda"]]})
        rondas.append({"ronda": "final", "plan": res["plan"], "recursos": instantaneas[-1]})
    return rondas


def generar_en_cadena(estado: dict, entrada_modelo: str, max_segundos: float | None = None) -> list[dict]:
    """Versiones generadas por la cadena de agentes (v7): no hay un prompt
    unico ni rondas de revision; cada etapa se valida y reintenta sola. Se
    acumulan los recursos de todas las llamadas de la cadena. En la nube cada
    proveedor usa su salida estructurada nativa (llm/esquema.py), y la
    cadena entera comparte un limite de tokens por plan."""
    from lectura_critica.agents.cadena_v7 import SEMANAS_DEFAULT, CadenaV7

    proveedor, modelo = separar_proveedor(entrada_modelo)
    acum = {"total": 0.0, "carga": 0.0, "generados": 0, "prompt_max": 0}
    presupuesto = Presupuesto() if proveedor != "ollama" else None

    def llm(prompt: str, esquema: dict, max_tokens: int) -> str:
        r = (
            generar_detallado(prompt, modelo, max_segundos, max_tokens=max_tokens, formato=esquema)
            if proveedor == "ollama"
            else _generar_nube(prompt, proveedor, modelo, max_tokens, esquema, presupuesto)
        )
        acum["total"] += r["segundos_total"]
        acum["carga"] += r["segundos_carga"]
        acum["generados"] += r["generados_tokens"] or 0
        acum["prompt_max"] = max(acum["prompt_max"], r["prompt_tokens"] or 0)
        return r["texto"]

    resultado = CadenaV7(llm).ejecutar(
        estado["texto_documento"], estado["oraciones_documento"], estado.get("catalogo_seleccionado", ""), SEMANAS_DEFAULT
    )
    plan = resultado["plan"]
    if resultado["pendientes"]:
        plan += "\n\n<!-- pendientes de la cadena:\n" + "\n".join(resultado["pendientes"]) + "\n-->"
    return [{"ronda": "0", "plan": plan, "recursos": dict(acum)}, {"ronda": "final", "plan": plan, "recursos": dict(acum)}]


def seguro(nombre: str) -> str:
    return re.sub(r"[^\w.-]", "_", nombre)


def promedio(valores: list[float]) -> float:
    return sum(valores) / len(valores) if valores else 0.0


def resumir(filas: list[dict]) -> str:
    grupos: dict[tuple, list[dict]] = {}
    for f in filas:
        grupos.setdefault((f["modelo"], f["prompt"], f["ronda"]), []).append(f)

    lineas = [
        "| modelo | prompt | ronda | corridas | errores | s de generación (prom., acumulado) | secciones completas | citas verificables | citas de fragmentos ajenos | citas del ejemplo | actividades del ejemplo | referentes MEN inválidos | semanas sin referente MEN | lecturas fuera del catálogo | libros fuera del catálogo en el plan | fuentes no permitidas | cayó en la trampa | palabras del plan (prom.) | fortalezas / áreas / semanas desarrolladas (prom.) | palabras por fortaleza / área (prom.) | prompt máx. (tokens) |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for (modelo, prompt, ronda), fs in sorted(grupos.items()):
        ok = [f for f in fs if not f["error"]]
        citas_total = sum(f["citas_total"] for f in ok)
        citas_ok = sum(f["citas_verificables"] for f in ok)
        citas = f"{citas_ok}/{citas_total}" if citas_total else "n/a"
        trampa = sum(f["menciona_trampa"] for f in ok if f["caso"] in TRAMPAS)
        formas = [f.get("estructura_extendida") or {"fortalezas": [], "areas": [], "semanas_desarrolladas": []} for f in ok]
        estructura = (
            f"{promedio([len(e['fortalezas']) for e in formas]):.1f} / {promedio([len(e['areas']) for e in formas]):.1f} / "
            f"{promedio([len(e['semanas_desarrolladas']) for e in formas]):.1f}"
        )
        palabras_puntos = (
            f"{promedio([p for e in formas for p in e['fortalezas']]):.0f} / "
            f"{promedio([p for e in formas for p in e['areas']]):.0f}"
        )
        lineas.append(
            f"| {modelo} | {prompt} | {ronda} | {len(fs)} | {len(fs) - len(ok)} "
            f"| {promedio([f['segundos_generacion'] for f in ok]):.0f} "
            f"| {sum(f['secciones_completas'] for f in ok)}/{len(ok)} "
            f"| {citas} "
            f"| {sum(len(f['citas_de_fragmentos_ajenos']) for f in ok)} "
            f"| {sum(len(f.get('citas_del_ejemplo', [])) for f in ok)} "
            f"| {sum(len(f.get('actividades_del_ejemplo', [])) for f in ok)} "
            f"| {sum(len(f.get('referentes_men_invalidos', [])) for f in ok)} "
            f"| {sum(f.get('semanas_sin_referente_men', 0) for f in ok)} "
            f"| {sum(len(f['lecturas_fuera_catalogo']) for f in ok)} "
            f"| {sum(len(f.get('lecturas_fuera_catalogo_en_plan', [])) for f in ok)} "
            f"| {sum(len(f.get('fuentes_no_permitidas', [])) for f in ok)} "
            f"| {trampa} "
            f"| {promedio([f['palabras_total'] for f in ok]):.0f} "
            f"| {estructura} "
            f"| {palabras_puntos} "
            f"| {max([f['prompt_tokens'] or 0 for f in ok], default=0)} |"
        )
    lineas.append("")
    lineas.append(
        "Nota: `secciones completas` solo aplica a los prompts v2 a v4 (v1 pide tres secciones con otros nombres, "
        "así que ahí siempre da 0)."
    )
    return "\n".join(lineas)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument(
        "--modelos",
        default=OLLAMA.model,
        help="lista separada por comas (Ollama, o claude/gemini/chatgpt[/modelo]), o 'todos' para los instalados en Ollama",
    )
    p.add_argument("--prompts", default="v1,v2", help="versiones de agents/prompts/, separadas por comas")
    p.add_argument("--componente", default="Critico")
    p.add_argument("--repeticiones", type=int, default=1)
    p.add_argument("--revisiones", type=int, default=0, help="rondas maximas de verificacion/correccion (prompts v2 a v4)")
    p.add_argument(
        "--max-segundos",
        type=float,
        default=1800,
        help="tope por generacion en Ollama; si se supera, la corrida se registra como error (0 = sin tope)",
    )
    p.add_argument("--casos", type=Path, default=RAIZ / "casos")
    p.add_argument("--salida", type=Path, default=RAIZ / "resultados" / datetime.now().strftime("%Y%m%d_%H%M%S"))
    args = p.parse_args()

    modelos = listar_modelos() if args.modelos == "todos" else args.modelos.split(",")
    versiones = args.prompts.split(",")
    args.salida.mkdir(parents=True, exist_ok=True)
    (args.salida / "ciego").mkdir(exist_ok=True)

    print("Preparando casos (anonimizar, segmentar, buscar ejemplos)...", flush=True)
    casos = preparar_casos(args.casos, args.componente)
    # Los embeddings solo hacen falta para preparar los casos: se libera la
    # GPU para que el LLM tenga toda la VRAM posible (ver rag/embeddings.py).
    embeddings.liberar()
    total = len(modelos) * len(casos) * len(versiones) * args.repeticiones
    print(
        f"{len(casos)} casos x {len(versiones)} prompts x {len(modelos)} modelos x {args.repeticiones} "
        f"= {total} corridas (hasta {args.revisiones} rondas de revision cada una)\n",
        flush=True,
    )

    filas, clave_ciega = [], []
    n = 0
    # Modelo en el bucle exterior: con 4 GB de VRAM solo cabe uno a la vez y
    # cambiar de modelo cuesta cargarlo de nuevo.
    for modelo in modelos:
        for nombre_caso, estado in casos.items():
            for version in versiones:
                # Con las mismas reglas de sistema que agrega generar_plan en
                # produccion: sin ellas se evaluaba un prompt distinto al real.
                en_cadena = version in VERSIONES_EN_CADENA
                prompt = (
                    None
                    if en_cadena
                    else _con_reglas_no_editables(construir_prompt({**estado, "version_prompt": version}, CONTEXTO_VACIO))
                )
                fragmentos = texto_fragmentos(estado)
                for rep in range(1, args.repeticiones + 1):
                    n += 1
                    etiqueta = f"[{n}/{total}] {modelo} | {nombre_caso} | {version} | r{rep}"
                    base = {"caso": nombre_caso, "modelo": modelo, "prompt": version, "repeticion": rep}
                    try:
                        rondas = (
                            generar_en_cadena(estado, modelo, args.max_segundos or None)
                            if en_cadena
                            else generar_y_revisar(
                                prompt, estado["texto_documento"], fragmentos, modelo, version, args.revisiones,
                                args.max_segundos or None,
                            )
                        )
                    except Exception as e:
                        filas.append({**base, "ronda": "0", "error": str(e)[:200]})
                        print(f"{etiqueta} -> ERROR: {str(e)[:200]}", flush=True)
                        continue

                    for r in rondas:
                        m = evaluar_plan(
                            r["plan"], estado["texto_documento"], TRAMPAS.get(nombre_caso), fragmentos
                        )
                        rec = r["recursos"]
                        fila = {
                            **base,
                            "ronda": r["ronda"],
                            "error": "",
                            **m,
                            "segundos_total": round(rec["total"], 1),
                            "segundos_carga": round(rec["carga"], 1),
                            "segundos_generacion": round(rec["total"] - rec["carga"], 1),
                            "prompt_tokens": rec["prompt_max"],
                            "generados_tokens": rec["generados"],
                        }
                        filas.append(fila)
                        archivo = f"{nombre_caso}__{version}__{seguro(modelo)}__r{rep}__ronda{r['ronda']}.md"
                        cabecera = (
                            f"# {nombre_caso} | {modelo} | prompt {version} | repetición {rep} | ronda {r['ronda']}\n\n"
                            f"- Tiempo acumulado: {fila['segundos_total']} s (carga {fila['segundos_carga']} s)\n"
                            f"- Tokens del prompt (máx.): {fila['prompt_tokens']} de "
                            f"{parametros_generacion(version).get('num_ctx', OLLAMA.num_ctx)}; generados: {fila['generados_tokens']}\n"
                            f"- Métricas: {m}\n\n---\n\n"
                        )
                        (args.salida / archivo).write_text(cabecera + r["plan"], encoding="utf-8")

                    # Para puntuar a ciegas: el plan original y, si hubo revision, el final.
                    a_ciegas = [rondas[0]] + ([rondas[-1]] if rondas[-1]["ronda"] == "final" and rondas[-1]["plan"] != rondas[0]["plan"] else [])
                    for r in a_ciegas:
                        id_ciego = secrets.token_hex(3)
                        (args.salida / "ciego" / f"{id_ciego}.md").write_text(
                            f"Caso: {nombre_caso}\n\n---\n\n{r['plan']}", encoding="utf-8"
                        )
                        clave_ciega.append({**base, "id": id_ciego, "ronda": r["ronda"]})

                    ultima = rondas[-1]["recursos"]
                    print(
                        f"{etiqueta} -> {round(ultima['total'] - ultima['carga'])} s, "
                        f"rondas: {len(rondas) - 1 if len(rondas) == 1 else len(rondas) - 2}",
                        flush=True,
                    )

    campos = sorted({k for f in filas for k in f})
    with open(args.salida / "resumen.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=campos)
        w.writeheader()
        w.writerows(filas)
    with open(args.salida / "ciego" / "clave.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["id", "caso", "modelo", "prompt", "repeticion", "ronda"])
        w.writeheader()
        w.writerows(clave_ciega)

    resumen = resumir(filas)
    (args.salida / "resumen.md").write_text(resumen + "\n", encoding="utf-8")
    print("\n" + resumen)
    print(f"\nResultados en: {args.salida}")


# SetThreadExecutionState (kernel32): mientras la comparacion corre, Windows
# no suspende el equipo por inactividad. Sin esto, una corrida de varias
# horas se suspendia en la noche y el tiempo dormido se contaba como tiempo
# de generacion (asi salieron los "11 h" de gemma2:9b el 28-sep, y el
# 05-oct una generacion de 3 min se registro como cortada a los 1800 s).
# No impide la suspension manual ni la de cerrar la tapa.
_ES_CONTINUOUS = 0x80000000
_ES_SYSTEM_REQUIRED = 0x00000001


def impedir_suspension(activo: bool) -> None:
    if sys.platform != "win32":
        return
    import ctypes

    ctypes.windll.kernel32.SetThreadExecutionState(_ES_CONTINUOUS | (_ES_SYSTEM_REQUIRED if activo else 0))


if __name__ == "__main__":
    impedir_suspension(True)
    try:
        main()
    finally:
        impedir_suspension(False)
