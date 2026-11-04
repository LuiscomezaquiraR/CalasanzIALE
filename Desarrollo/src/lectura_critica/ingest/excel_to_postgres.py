import io
import re
from datetime import datetime

import openpyxl

from lectura_critica.cifrado import leer_archivo
from lectura_critica.db.connection import conectar

HOJA_RESPUESTAS = "Resp_respuestas"
HOJA_CLAVE = "matriz respuestas 10 a"  # la clave es identica entre 10a y 10b
PERIODO_ACADEMICO = 1
TIPO_EVALUACION = "Prueba de Lectura Critica"

# Resp_respuestas mezcla estudiantes de 10A y 10B en una sola lista, sin
# columna de curso. El corte fue confirmado manualmente (no se puede derivar
# del Excel): los primeros 37 estudiantes (filas 2-38, EST_001-EST_037) son
# de 10A, el resto (EST_038-EST_073) de 10B.
CORTE_10A = 37


def generar_codigo_anonimizado(numero: int) -> str:
    return f"EST_{numero:03d}"


def curso_de_estudiante(numero: int) -> str:
    return "10A" if numero <= CORTE_10A else "10B"


def cargar_excel(ruta_archivo: str):
    # Acepta el Excel cifrado (.xlsx.enc): se descifra en memoria, sin
    # escribir nunca la version en claro a disco (ver lectura_critica/cifrado.py).
    return openpyxl.load_workbook(io.BytesIO(leer_archivo(ruta_archivo)), data_only=True)


_OPCIONES = {"A", "B", "C", "D"}


def _tiene_respuestas(ws_respuestas, col: int) -> bool:
    return any(
        isinstance(v, str) and v.strip().upper() in _OPCIONES
        for (v,) in ws_respuestas.iter_rows(min_row=2, min_col=col, max_col=col, values_only=True)
    )


def extraer_items(ws_respuestas) -> list[tuple[int, int]]:
    """Devuelve [(columna_excel, numero_item), ...] leyendo los headers
    'Item NN - S1' de Resp_respuestas, en vez de asumir numero_item = 26 + idx.

    El examen tiene 41 items, pero el ultimo esta en una columna SIN
    encabezado, justo despues del item 65: la clave de respuestas trae 41
    valores, y los totales que el propio Excel calcula para 10B solo cuadran
    (36 de 36 estudiantes) contando esa columna. Si la columna siguiente al
    ultimo item no tiene encabezado pero si respuestas A-D, se toma como el
    item siguiente. SUPUESTO: que sea el 66 (el Excel no dice su numero); el
    componente (Critico) lo confirmo el autor del proyecto."""
    items = []
    col = 2
    while True:
        header = ws_respuestas.cell(row=1, column=col).value
        if not header:
            break
        m = re.match(r"Item (\d+)", str(header))
        if not m:
            break
        items.append((col, int(m.group(1))))
        col += 1
    if items and not ws_respuestas.cell(row=1, column=col).value and _tiene_respuestas(ws_respuestas, col):
        items.append((col, items[-1][1] + 1))
    return items


def cursos_que_respondieron(ws_respuestas, col: int, num_estudiantes: int) -> set[str]:
    """Cursos con al menos una respuesta en esa columna. El item 66 solo se
    aplico en 10B: en 10A la columna esta vacia para todos. Sin esto, a
    cada estudiante de 10A se le registraria una omision (incorrecta) en una
    pregunta que nunca se le hizo, bajandole el porcentaje injustamente."""
    return {
        curso_de_estudiante(num)
        for num in range(1, num_estudiantes + 1)
        if ws_respuestas.cell(row=num + 1, column=col).value not in (None, "")
    }


def extraer_claves(ws_clave, items: list[tuple[int, int]]) -> dict[int, str]:
    """Alinea por posicion con la hoja de items (columna 3 en adelante en
    'matriz respuestas 10 a' corresponde a columna 2 en adelante en
    Resp_respuestas)."""
    claves = {}
    for idx, (_col_resp, numero_item) in enumerate(items):
        col_clave = 3 + idx
        claves[numero_item] = ws_clave.cell(row=2, column=col_clave).value
    return claves


def componente_de_item(numero_item: int) -> str:
    if numero_item <= 35:
        return "Literal"
    if numero_item <= 50:
        return "Inferencial"
    return "Critico"


def migrar_estudiantes(cur, num_estudiantes: int) -> None:
    for num in range(1, num_estudiantes + 1):
        cur.execute(
            """
            INSERT INTO estudiantes_anonimizado (codigo_anonimizado, curso)
            VALUES (%s, %s)
            ON CONFLICT (codigo_anonimizado) DO NOTHING
            """,
            (generar_codigo_anonimizado(num), curso_de_estudiante(num)),
        )


def migrar_items_saber(cur, items: list[tuple[int, int]], claves: dict[int, str]) -> None:
    for _col, numero_item in items:
        cur.execute(
            """
            INSERT INTO items_saber (numero_item, componente, opcion_correcta, tipo_pregunta)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (numero_item) DO NOTHING
            """,
            (numero_item, componente_de_item(numero_item), claves[numero_item], "Opcion multiple"),
        )


def migrar_evaluaciones(cur, num_estudiantes: int) -> dict[str, int]:
    """Devuelve {codigo_anonimizado: id_evaluacion} para usar en el siguiente paso."""
    ids_evaluacion = {}
    fecha = datetime.now()
    for num in range(1, num_estudiantes + 1):
        codigo = generar_codigo_anonimizado(num)
        cur.execute(
            "SELECT id_estudiante FROM estudiantes_anonimizado WHERE codigo_anonimizado = %s",
            (codigo,),
        )
        id_estudiante = cur.fetchone()[0]
        # Reutiliza la evaluacion si ya existe: sin esto, volver a correr la
        # migracion (p. ej. para agregar el item 66) creaba 73 evaluaciones
        # duplicadas, porque la tabla no tiene una restriccion UNIQUE que lo impida.
        cur.execute(
            """
            SELECT id_evaluacion FROM evaluaciones
            WHERE id_estudiante = %s AND periodo_academico = %s AND tipo_evaluacion = %s
            """,
            (id_estudiante, PERIODO_ACADEMICO, TIPO_EVALUACION),
        )
        existente = cur.fetchone()
        if existente is None:
            cur.execute(
                """
                INSERT INTO evaluaciones (id_estudiante, periodo_academico, fecha_evaluacion, tipo_evaluacion)
                VALUES (%s, %s, %s, %s)
                RETURNING id_evaluacion
                """,
                (id_estudiante, PERIODO_ACADEMICO, fecha, TIPO_EVALUACION),
            )
            existente = cur.fetchone()
        ids_evaluacion[codigo] = existente[0]
    return ids_evaluacion


def migrar_respuestas_itemizadas(
    cur,
    ws_respuestas,
    num_estudiantes: int,
    items: list[tuple[int, int]],
    claves: dict[int, str],
    ids_evaluacion: dict[str, int],
) -> None:
    cur.execute("SELECT numero_item, id_item FROM items_saber")
    id_item_por_numero = dict(cur.fetchall())
    cursos_por_item = {numero: cursos_que_respondieron(ws_respuestas, col, num_estudiantes) for col, numero in items}

    for num in range(1, num_estudiantes + 1):
        codigo = generar_codigo_anonimizado(num)
        id_evaluacion = ids_evaluacion[codigo]
        fila_excel = num + 1

        for col, numero_item in items:
            if curso_de_estudiante(num) not in cursos_por_item[numero_item]:
                continue  # item no aplicado a su curso: no es una omision
            opcion_seleccionada = ws_respuestas.cell(row=fila_excel, column=col).value
            es_correcta = opcion_seleccionada == claves[numero_item] if opcion_seleccionada else False
            cur.execute(
                """
                INSERT INTO respuestas_itemizadas (id_evaluacion, id_item, opcion_seleccionada, es_correcta)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (id_evaluacion, id_item) DO NOTHING
                """,
                (id_evaluacion, id_item_por_numero[numero_item], opcion_seleccionada, es_correcta),
            )


def migrar(ruta_archivo: str, simular: bool = False) -> None:
    """Idempotente: se puede volver a correr y solo agrega lo que falta.
    Con simular=True hace todo y termina en ROLLBACK, para ver el efecto
    antes de aplicarlo."""
    wb = cargar_excel(ruta_archivo)
    ws_respuestas = wb[HOJA_RESPUESTAS]
    ws_clave = wb[HOJA_CLAVE]

    items = extraer_items(ws_respuestas)
    claves = extraer_claves(ws_clave, items)
    num_estudiantes = ws_respuestas.max_row - 1

    conn = conectar()
    try:
        cur = conn.cursor()
        migrar_estudiantes(cur, num_estudiantes)
        migrar_items_saber(cur, items, claves)
        ids_evaluacion = migrar_evaluaciones(cur, num_estudiantes)
        migrar_respuestas_itemizadas(cur, ws_respuestas, num_estudiantes, items, claves, ids_evaluacion)
        cur.execute("SELECT count(*) FROM items_saber")
        total_items = cur.fetchone()[0]
        cur.execute("SELECT count(*) FROM respuestas_itemizadas")
        total_respuestas = cur.fetchone()[0]
        print(f"Items en el Excel: {len(items)} | items en la base: {total_items} | respuestas: {total_respuestas}")
        if simular:
            conn.rollback()
            print("SIMULACION: se hizo ROLLBACK, la base de datos no cambio.")
            return
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    import sys

    argumentos = [a for a in sys.argv[1:] if a != "--simular"]
    migrar(
        argumentos[0] if argumentos else "../Repositorio de datos/items_por_curso.xlsx.enc",
        simular="--simular" in sys.argv,
    )
