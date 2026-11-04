"""Prepara la evaluacion a ciegas con evaluacion/rubrica.md a partir de la
carpeta ciego/ de una corrida de comparar_modelos.py.

Genera, dentro de esa carpeta:
- cuadernillo.md: todos los planes en orden aleatorio, cada uno con su
  identificador y el texto del caso al que responde (para juzgar la
  fidelidad hay que leer lo que escribio el "estudiante"). No dice que
  modelo ni que prompt produjo cada plan.
- planilla_rubrica.xlsx: una fila por plan y una columna por criterio,
  con validacion 1 a 5, mas una hoja con la rubrica.

Uso, desde Desarrollo/:

    python scripts/preparar_rubrica.py evaluacion/resultados/<corrida>/ciego

Para dos evaluadores, entregar a cada uno una copia de la planilla. La
clave (clave.csv) NO se entrega: la usa resultados_rubrica.py despues.
"""

import random
import sys
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from openpyxl.worksheet.datavalidation import DataValidation

RAIZ = Path(__file__).resolve().parent.parent / "evaluacion"
CRITERIOS = [
    "Fidelidad al texto",
    "Diagnóstico del nivel",
    "Utilidad de las actividades",
    "Lecturas recomendadas",
    "Mensaje al estudiante",
    "Español y registro",
]


def leer_planes(carpeta: Path) -> list[dict]:
    planes = []
    for ruta in sorted(carpeta.glob("*.md")):
        if ruta.name == "cuadernillo.md":
            continue
        cabecera, _, plan = ruta.read_text(encoding="utf-8").partition("\n---\n")
        caso = cabecera.replace("Caso:", "").strip()
        planes.append({"id": ruta.stem, "caso": caso, "plan": plan.strip()})
    return planes


def escribir_cuadernillo(planes: list[dict], destino: Path) -> None:
    partes = [
        "# Planes de mejora para evaluar a ciegas\n",
        "Puntúa cada plan en `planilla_rubrica.xlsx` con la rúbrica (hoja «Rúbrica»). "
        "Los textos de los estudiantes son inventados. No sabes qué sistema escribió cada plan, a propósito.\n",
    ]
    for p in planes:
        texto = (RAIZ / "casos" / f"{p['caso']}.txt").read_text(encoding="utf-8").strip()
        partes.append(
            f"\n---\n\n## Plan {p['id']}\n\n**Texto del estudiante:**\n\n> "
            + texto.replace("\n", "\n> ")
            + f"\n\n**Plan generado:**\n\n{p['plan']}\n"
        )
    destino.write_text("\n".join(partes), encoding="utf-8")


def escribir_planilla(planes: list[dict], destino: Path) -> None:
    libro = Workbook()
    hoja = libro.active
    hoja.title = "Puntajes"
    encabezado = ["Plan", *CRITERIOS, "Comentarios"]
    hoja.append(encabezado)
    for celda in hoja[1]:
        celda.font = Font(bold=True)
        celda.alignment = Alignment(wrap_text=True, vertical="top")
    for p in planes:
        hoja.append([p["id"]] + [None] * (len(CRITERIOS) + 1))
    validacion = DataValidation(type="whole", operator="between", formula1="1", formula2="5", allow_blank=True)
    validacion.error = "Puntaje entre 1 y 5"
    hoja.add_data_validation(validacion)
    validacion.add(f"B2:{chr(ord('A') + len(CRITERIOS))}{len(planes) + 1}")
    hoja.column_dimensions["A"].width = 10
    for i in range(len(CRITERIOS)):
        hoja.column_dimensions[chr(ord("B") + i)].width = 16
    hoja.column_dimensions[chr(ord("B") + len(CRITERIOS))].width = 50
    hoja.freeze_panes = "B2"

    rubrica = libro.create_sheet("Rúbrica")
    for linea in (RAIZ / "rubrica.md").read_text(encoding="utf-8").splitlines():
        if linea.startswith("|") and not linea.startswith("|---"):
            rubrica.append([c.strip().strip("*") for c in linea.strip("|").split("|")])
    for col in "ABCD":
        rubrica.column_dimensions[col].width = 40
    for fila in rubrica.iter_rows():
        for celda in fila:
            celda.alignment = Alignment(wrap_text=True, vertical="top")
    libro.save(destino)


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    carpeta = Path(sys.argv[1])
    planes = leer_planes(carpeta)
    # Orden aleatorio pero reproducible, para que no queden agrupados por
    # caso ni en el orden en que se generaron (que delataria el modelo).
    random.Random(20261008).shuffle(planes)
    escribir_cuadernillo(planes, carpeta / "cuadernillo.md")
    escribir_planilla(planes, carpeta / "planilla_rubrica.xlsx")
    print(f"{len(planes)} planes -> {carpeta / 'cuadernillo.md'} y {carpeta / 'planilla_rubrica.xlsx'}")


if __name__ == "__main__":
    main()
