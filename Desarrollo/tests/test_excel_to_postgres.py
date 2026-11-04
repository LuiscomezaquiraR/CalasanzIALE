import openpyxl

from lectura_critica.ingest.excel_to_postgres import CORTE_10A, cursos_que_respondieron, extraer_items


def _hoja(encabezados, filas):
    ws = openpyxl.Workbook().active
    ws.append([None, *encabezados])
    for fila in filas:
        ws.append([None, *fila])
    return ws


def test_columna_sin_encabezado_con_respuestas_es_el_item_siguiente():
    ws = _hoja(["Item 64 - S1", "Item 65 - S1", None], [["A", "B", "C"], ["B", "C", None]])
    assert extraer_items(ws) == [(2, 64), (3, 65), (4, 66)]


def test_columna_sin_encabezado_con_numeros_no_es_un_item():
    # las columnas de totales del Excel (28, "68.3 %") no son respuestas
    ws = _hoja(["Item 65 - S1", None], [["A", 28], ["B", 30]])
    assert extraer_items(ws) == [(2, 65)]


def test_item_solo_aplicado_a_10b():
    filas = [["A", None]] * CORTE_10A + [["B", "C"]] * 3
    ws = _hoja(["Item 65 - S1", None], filas)
    total = CORTE_10A + 3
    assert cursos_que_respondieron(ws, 2, total) == {"10A", "10B"}
    assert cursos_que_respondieron(ws, 3, total) == {"10B"}
