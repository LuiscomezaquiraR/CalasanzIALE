import re

from lectura_critica.agents import catalogo
from lectura_critica.evaluacion.metricas import titulos_del_catalogo


def test_selecciona_el_maximo_con_minimo_de_obras_cercanas_a_los_jovenes():
    seleccion = catalogo.seleccionar("Un texto cualquiera sobre la televisión y la censura.")
    lineas = seleccion.splitlines()
    assert lineas[0] == catalogo.ENCABEZADO
    obras = lineas[1:]
    assert len(obras) == catalogo.MAX_OBRAS
    assert sum(catalogo.MARCA_CERCANA in o for o in obras) >= catalogo.MIN_CERCANAS
    assert len(set(obras)) == len(obras)


def test_las_obras_seleccionadas_salen_del_catalogo_y_lo_valida_el_verificador():
    completas = set(catalogo.obras())
    titulos = titulos_del_catalogo()
    assert len(titulos) == len(completas) == 36
    for obra in catalogo.seleccionar("texto").splitlines()[1:]:
        assert obra in completas


def test_catalogo_con_notas_para_el_docente_en_obras_de_temas_fuertes():
    obras = {re.search(r"«([^»]+)»", o).group(1): o for o in catalogo.obras()}
    for titulo in ("Maus", "Persépolis", "Ensayo sobre la ceguera", "La siempreviva", "Del Llano llano: relatos y testimonios"):
        assert "Nota para el docente" in obras[titulo]


def test_la_nota_de_una_lectura_recomendada_se_agrega_aunque_el_modelo_la_omita():
    plan = (
        "### 1. Diagnóstico\nx\n### 2. Plan de trabajo\nx\n### 3. Lecturas recomendadas\n"
        "- «El señor de las moscas», William Golding — sirve para discutir el poder.\n"
        "- «Ficciones», Jorge Luis Borges — sirve para inferir.\n### 4. Para el estudiante\nx\n"
    )
    assert catalogo.notas_de_lecturas_recomendadas(plan) == ["«El señor de las moscas»: contiene violencia."]
