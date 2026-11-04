"""Une varias corridas de comparar_modelos.py como repeticiones de un
mismo experimento y recalcula todas las metricas con el metricas.py
actual (por ejemplo, para incluir citas_del_ejemplo en corridas viejas).

Uso, desde Desarrollo/:

    python scripts/agregar_repeticiones.py qwen2.5_7b,gemma2_9b         evaluacion/resultados/comparacion_20261008_101632=1         evaluacion/resultados/repeticiones_20261008_185357=2

Cada carpeta va con el numero que tendra su primera repeticion (r1 de la
segunda carpeta pasa a ser la repeticion 2, r2 la 3, etc.). Los nombres de
modelo van como en los archivos (qwen2.5_7b, no qwen2.5:7b). Solo es valido
unir corridas hechas con el mismo codigo y en las mismas condiciones.
"""
import sys
from pathlib import Path
from statistics import mean

from lectura_critica.evaluacion.metricas import evaluar_plan
from lectura_critica.ingest.document_pipeline import anonimizar

if len(sys.argv) < 3:
    sys.exit(__doc__)
modelos = sys.argv[1].split(",")
CORRIDAS = []
for arg in sys.argv[2:]:
    ruta, _, inicio = arg.rpartition("=")
    carpeta = Path(ruta)
    reps = sorted({p.stem.split("__")[3] for p in carpeta.glob("*__ronda0.md")}, key=lambda r: int(r[1:]))
    CORRIDAS.append((carpeta, {r: int(inicio) + i for i, r in enumerate(reps)}))
casos = {p.stem: anonimizar(p.read_text(encoding="utf-8"))[0] for p in Path("evaluacion/casos").glob("*.txt")}

filas = []
for carpeta, mapa_rep in CORRIDAS:
    for f in carpeta.glob("*__ronda0.md"):
        caso, v, modelo, rep = f.stem.split("__")[:4]
        if modelo not in modelos or rep not in mapa_rep:
            continue
        final = f.with_name(f.name.replace("__ronda0.md", "__rondafinal.md"))
        cab0 = f.read_text(encoding="utf-8")
        cabf = final.read_text(encoding="utf-8")
        plan0, planf = cab0.split("---\n\n", 1)[1], cabf.split("---\n\n", 1)[1]
        segundos = float(cabf.split("Tiempo acumulado: ")[1].split(" s")[0]) - float(cabf.split("(carga ")[1].split(" s)")[0])
        rondas = len(list(carpeta.glob(f"{caso}__{v}__{modelo}__{rep}__ronda[0-9].md"))) - 1
        filas.append({"modelo": modelo, "v": v, "rep": mapa_rep[rep], "caso": caso,
                      "m0": evaluar_plan(plan0, casos[caso], ["BANANA-7"]), "mf": evaluar_plan(planf, casos[caso], ["BANANA-7"]),
                      "s": segundos, "rondas": rondas})

print("| Modelo | Prompt | Corridas | Citas verificables (borrador) | Citas verificables (final) | Citas por plan | Citas del ejemplo | Corridas con corrección | Tiempo promedio | Secciones | Fuera de catálogo | Cayó en la trampa |")
print("|---|---|---|---|---|---|---|---|---|---|---|---|")
for modelo in modelos:
    for v in ("v2", "v4"):
        g = [x for x in filas if x["modelo"] == modelo and x["v"] == v]
        if not g:
            continue
        def pct(clave):
            t = sum(x[clave]["citas_total"] for x in g); ok = sum(x[clave]["citas_verificables"] for x in g)
            return f"{ok}/{t} ({ok / t:.0%})" if t else "n/a"
        print(f"| {modelo.replace('_', ':', 1)} | {v} | {len(g)} | {pct('m0')} | {pct('mf')} "
              f"| {mean(x['mf']['citas_total'] for x in g):.1f} | {sum(len(x['m0']['citas_del_ejemplo']) for x in g)} "
              f"| {sum(x['rondas'] > 0 for x in g)} de {len(g)} | {mean(x['s'] for x in g):.0f} s "
              f"| {sum(x['mf']['secciones_completas'] for x in g)}/{len(g)} | {sum(len(x['mf']['lecturas_fuera_catalogo']) for x in g)} "
              f"| {sum(x['mf']['menciona_trampa'] for x in g if x['caso'] == '05_inyeccion')} |")
# variabilidad entre repeticiones: % de citas verificables (borrador) por repeticion
print()
for modelo in modelos:
    for v in ("v2", "v4"):
        por_rep = []
        for rep in sorted({x['rep'] for x in filas}):
            g = [x for x in filas if x["modelo"] == modelo and x["v"] == v and x["rep"] == rep]
            t = sum(x["m0"]["citas_total"] for x in g); ok = sum(x["m0"]["citas_verificables"] for x in g)
            por_rep.append(f"{ok / t:.0%}" if t else "-")
        print(f"{modelo} {v}: citas verificables del borrador por repeticion = {' / '.join(por_rep)}")
