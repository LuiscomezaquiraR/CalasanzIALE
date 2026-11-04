"""Mide cuantos pedidos de docente interpreta bien G2 (agents/conversacion.py)
frente al enrutador por patrones que habia antes, con los 40 pedidos de
evaluacion/pedidos_docente.jsonl.

Un pedido cuenta como acertado si las operaciones coinciden (sin importar
el orden) y, en cada una, los datos que la definen: las semanas, el tipo y
numero del punto, el nivel o el numero de semanas. El enrutador anterior
solo elegia una etapa y no extraia datos, asi que para el se mide solo la
operacion; "rehacer el plan completo" (lo que hacia cuando no reconocia el
pedido) cuenta como error salvo que se pidiera eso.

Uso, desde Desarrollo/ con el entorno agentesIA activo y Ollama corriendo:

    python scripts/evaluar_interprete.py
    python scripts/evaluar_interprete.py --modelo llama3.1:8b
"""

import argparse
import csv
import json
import time
from datetime import datetime
from pathlib import Path

from lectura_critica.agents import conversacion as g2
from lectura_critica.agents.nodes.generar_plan_v7 import crear_cadena
from lectura_critica.config import OLLAMA

RAIZ = Path(__file__).resolve().parent.parent / "evaluacion"
_CLAVES = {"rehacer_semanas": ("semanas",), "reescribir_punto": ("tipo", "numero"), "reclasificar_punto": ("tipo", "numero"),
           "cambiar_nivel": ("nivel",), "cambiar_numero_semanas": ("n_semanas",)}

# Un plan v7 tipico (3 fortalezas, 3 areas, 7 semanas): el interprete solo ve
# titulos y numeros (conversacion.resumen_del_plan).
PLAN = {
    "afirmacion": 1,
    "puntos": [
        {"tipo": "fortaleza", "titulo": "Identifica el tema del texto"},
        {"tipo": "fortaleza", "titulo": "Reconoce el uso de cifras"},
        {"tipo": "fortaleza", "titulo": "Expresa una postura propia"},
        {"tipo": "area", "titulo": "Sustentar la postura con razones"},
        {"tipo": "area", "titulo": "Evaluar la validez de las fuentes"},
        {"tipo": "area", "titulo": "Reconocer estrategias discursivas"},
    ],
    "semanas": [{"numero": i, "titulo": t} for i, t in enumerate(
        ["Modelado: tesis y razones", "Práctica guiada con una columna", "Práctica guiada: fuentes",
         "Práctica independiente: fuentes", "Estrategias discursivas", "Transferencia: reseña crítica",
         "Reescritura y autoevaluación"], start=1)],
    "lecturas": [{"titulo": "Relato de un náufrago"}, {"titulo": "Elogio de la dificultad"}],
}


def _forma(ops: list[dict]) -> list[tuple]:
    resultado = []
    for op in ops:
        claves = _CLAVES.get(op["operacion"], ())
        resultado.append((op["operacion"],) + tuple(sorted(op.get(k) or []) if k == "semanas" else op.get(k) for k in claves))
    return sorted(resultado, key=str)


def _esperar_cola_libre() -> None:
    """Los documentos de los docentes van primero. El 17-oct-2026 esta
    evaluacion corrio a la vez que una cola real: el equipo se saturo y dos
    planes fallaron. Si hay trabajos pendientes o en curso, se espera."""
    from lectura_critica.db.connection import conectar

    avisado = False
    while True:
        conn = conectar()
        try:
            cur = conn.cursor()
            cur.execute("SELECT count(*) FROM trabajos WHERE estado IN ('pendiente', 'en_curso')")
            activos = cur.fetchone()[0]
        finally:
            conn.close()
        if not activos:
            return
        if not avisado:
            print(f"  (hay {activos} documento(s) en la cola de los docentes; la evaluación espera)", flush=True)
            avisado = True
        time.sleep(60)


def acierta(obtenido: list[dict], caso: dict) -> bool:
    return any(_forma(obtenido) == _forma(esperado) for esperado in [caso["esperado"], *caso.get("alternativas", [])])


def acierta_por_patrones(pedido: str, caso: dict) -> bool:
    op = g2.operacion_por_patrones(pedido) or "rehacer_todo"
    nombres = [{e["operacion"] for e in esperado} for esperado in [caso["esperado"], *caso.get("alternativas", [])]]
    return any(n == {op} for n in nombres)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--modelo", default=OLLAMA.model)
    ap.add_argument("--proveedor", default="ollama")
    ap.add_argument("--banco", default="pedidos_docente.jsonl",
                    help="pedidos_docente_validacion.jsonl: 15 pedidos nuevos que no se usaron para ajustar el prompt")
    args = ap.parse_args()

    casos = [json.loads(l) for l in (RAIZ / args.banco).read_text(encoding="utf-8").splitlines() if l.strip()]
    banco = Path(args.banco).stem
    salida = RAIZ / "resultados" / f"interprete_{banco}_{datetime.now():%Y%m%d_%H%M}_{args.modelo.replace(':', '_')}.csv"
    filas, aciertos_g2, aciertos_patrones, segundos = [], 0, 0, []
    for i, caso in enumerate(casos, start=1):
        if args.proveedor == "ollama":
            _esperar_cola_libre()
        cadena = crear_cadena(args.proveedor, args.modelo)
        inicio = time.monotonic()
        try:
            obtenido, error = g2.interpretar(cadena, PLAN, caso["pedido"]), ""
        except Exception as e:
            obtenido, error = [], f"{type(e).__name__}: {e}"[:200]
        segundos.append(time.monotonic() - inicio)
        ok_g2, ok_pat = acierta(obtenido, caso), acierta_por_patrones(caso["pedido"], caso)
        aciertos_g2 += ok_g2
        aciertos_patrones += ok_pat
        filas.append({
            "pedido": caso["pedido"], "esperado": json.dumps(_forma(caso["esperado"]), ensure_ascii=False),
            "obtenido_g2": json.dumps(_forma(obtenido), ensure_ascii=False), "acierta_g2": ok_g2,
            "patrones": g2.operacion_por_patrones(caso["pedido"]) or "rehacer_todo", "acierta_patrones": ok_pat,
            "segundos": round(segundos[-1], 1), "error": error,
        })
        detalle = "" if ok_g2 else f"  -> {filas[-1]['obtenido_g2']} {error}"
        print(f"[{i}/{len(casos)}] {'OK ' if ok_g2 else 'MAL'} {segundos[-1]:5.1f}s  {caso['pedido']}{detalle}", flush=True)

    salida.parent.mkdir(parents=True, exist_ok=True)
    with salida.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(filas[0]))
        w.writeheader()
        w.writerows(filas)
    n = len(casos)
    print(f"\nG2 ({args.modelo}): {aciertos_g2}/{n} = {100 * aciertos_g2 / n:.0f} %")
    print(f"Patrones anteriores: {aciertos_patrones}/{n} = {100 * aciertos_patrones / n:.0f} %")
    print(f"Tiempo por pedido: mediana {sorted(segundos)[n // 2]:.1f} s, máximo {max(segundos):.1f} s")
    print(f"Detalle: {salida}")


if __name__ == "__main__":
    main()
