"""Cruza una o mas planillas de rubrica ya llenas con la clave ciega y
calcula el promedio por modelo y prompt en cada criterio.

Uso, desde Desarrollo/:

    python scripts/resultados_rubrica.py <carpeta ciego> planilla_A.xlsx [planilla_B.xlsx]

Con dos planillas (dos evaluadores) informa ademas la concordancia: en
que porcentaje de las puntuaciones coinciden exactamente y en cuantas
difieren en a lo sumo un punto. Si difieren mucho, conviene que los
evaluadores discutan los criterios antes de sacar conclusiones.
"""

import csv
import sys
from pathlib import Path
from statistics import mean

from openpyxl import load_workbook

sys.path.insert(0, str(Path(__file__).resolve().parent))
from preparar_rubrica import CRITERIOS  # noqa: E402


def leer_planilla(ruta: Path) -> dict[str, dict[str, int]]:
    hoja = load_workbook(ruta, data_only=True)["Puntajes"]
    filas = list(hoja.iter_rows(values_only=True))
    columnas = {nombre: i for i, nombre in enumerate(filas[0])}
    puntajes = {}
    for fila in filas[1:]:
        if not fila[0]:
            continue
        valores = {c: fila[columnas[c]] for c in CRITERIOS if isinstance(fila[columnas[c]], (int, float))}
        if valores:
            puntajes[str(fila[0])] = valores
    return puntajes


def main() -> None:
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    carpeta = Path(sys.argv[1])
    with open(carpeta / "clave.csv", encoding="utf-8") as f:
        clave = {fila["id"]: fila for fila in csv.DictReader(f)}
    planillas = [leer_planilla(Path(r)) for r in sys.argv[2:]]

    grupos: dict[tuple, dict[str, list[float]]] = {}
    for planilla in planillas:
        for id_, valores in planilla.items():
            if id_ not in clave:
                continue
            c = clave[id_]
            ronda = "final" if c["ronda"] == "final" else "borrador"
            g = grupos.setdefault((c["modelo"], c["prompt"], ronda), {k: [] for k in CRITERIOS})
            for criterio, valor in valores.items():
                g[criterio].append(valor)

    print("| modelo | prompt | plan | " + " | ".join(CRITERIOS) + " | promedio |")
    print("|---|---|---|" + "---|" * (len(CRITERIOS) + 1))
    for (modelo, prompt, ronda), g in sorted(grupos.items()):
        promedios = [mean(v) if v else None for v in g.values()]
        validos = [p for p in promedios if p is not None]
        celdas = " | ".join(f"{p:.2f}" if p is not None else "–" for p in promedios)
        print(f"| {modelo} | {prompt} | {ronda} | {celdas} | {mean(validos):.2f} |" if validos else "")

    if len(planillas) == 2:
        a, b = planillas
        pares = [(a[i][c], b[i][c]) for i in a.keys() & b.keys() for c in CRITERIOS if c in a[i] and c in b[i]]
        if pares:
            exactas = sum(x == y for x, y in pares) / len(pares)
            cercanas = sum(abs(x - y) <= 1 for x, y in pares) / len(pares)
            print(f"\nConcordancia entre evaluadores ({len(pares)} puntuaciones): "
                  f"{exactas:.0%} idénticas, {cercanas:.0%} a un punto o menos.")


if __name__ == "__main__":
    main()
