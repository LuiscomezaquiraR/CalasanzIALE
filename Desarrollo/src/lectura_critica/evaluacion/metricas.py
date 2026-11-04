"""Metricas automaticas sobre un plan de mejora generado.

Miden lo que se puede comprobar sin criterio humano: formato, si las citas
existen de verdad en el texto del estudiante, y si las lecturas salen del
catalogo. NO miden si el plan es util ni esta bien redactado -- eso lo
valora una persona con evaluacion/rubrica.md. Sirven para descartar rapido
combinaciones modelo/prompt que inventan o rompen el formato.
"""

import functools
import re
import unicodedata

from lectura_critica.agents import prompts

_CLAVES = {
    "diagnostico": "diagnostico",
    "plan de trabajo": "plan",
    "lecturas recomendadas": "lecturas",
    "para el estudiante": "estudiante",
}

_ENCABEZADO = re.compile(
    r"^[ \t]*(?:#{1,4}[ \t]*|\*\*[ \t]*)?(?:\d+[\.\)][ \t]*)?"
    r"(diagn[oó]stico|plan de trabajo|lecturas recomendadas|para el estudiante)\b[^\n]*$",
    re.IGNORECASE | re.MULTILINE,
)
_CITA = re.compile(r"[\"“«]([^\"“”«»\n]{12,300})[\"”»]")
_ITEM = re.compile(r"^\s*(?:[-*•]|\d+[\.\)])\s+(.*)$")
_PARECE_TITULO = re.compile(r"[«“\"]|\*\*|\*[^*\s][^*]*\*")
# "**Razon de encaje**:" o "**Razon:**" son etiquetas de un sub-item, no titulos.
_ETIQUETA_EN_NEGRITA = re.compile(r"\*\*[^*\n]{1,40}?\*\*\s*:|\*\*[^*\n]{1,40}?:\s*\*\*")
# Marcadores que deja el anonimizador. El NER se equivoca a veces (etiqueto
# "Despues" como [PERSONA]) y el modelo, al citar, puede escribir otro
# marcador en ese lugar: la frase es fiel aunque el marcador cambie.
_MARCADOR = re.compile(r"\[(?:PERSONA|LUGAR|OTRO|ORGANIZACION)\]", re.IGNORECASE)
# Cada "Nivel <algo>: «...»" en marco_icfes.md es una afirmacion (hoy hay 3:
# literal, inferencial, critico). Se cuenta en vez de asumir "3" a mano, para
# que esta verificacion no quede desactualizada si el marco cambia.
_NIVEL_MARCO = re.compile(r"^Nivel \w+:", re.IGNORECASE | re.MULTILINE)
_AFIRMACION_CITADA = re.compile(r"afirmaci[oó]n\s+(\d+)", re.IGNORECASE)
# Fila de una tabla markdown: "| 6 | ... |". Solo interesa cuando la primera
# celda es un numero de semana -- asi la verificacion no dispara con
# cualquier tabla (p.ej. si un prompt distinto no usa cronograma semanal).
_FILA_TABLA = re.compile(r"^[ \t]*\|(.+)\|[ \t]*$", re.MULTILINE)


def normalizar(texto: str) -> str:
    sin_tildes = "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(c) != "Mn")
    sin_signos = re.sub(r"[^\w\s]", " ", sin_tildes)
    return re.sub(r"\s+", " ", sin_signos).strip()


def titulos_del_catalogo() -> list[str]:
    return [normalizar(t) for t in re.findall(r"«([^»]+)»", prompts.cargar("catalogo_lecturas.md"))]


def numero_afirmaciones_marco() -> int:
    return len(_NIVEL_MARCO.findall(prompts.cargar("marco_icfes.md")))


def afirmaciones_invalidas(plan: str) -> list[str]:
    """Referencias a 'afirmacion N' donde N no corresponde a ninguna de las
    que trae marco_icfes.md -- un modelo puede confundir un sub-punto de una
    afirmacion (p.ej. un punto del nivel inferencial) con una afirmacion
    independiente y numerarla como si el marco tuviera mas de las que tiene.
    Se vio en la practica con qwen2.5:7b inventando una 'afirmacion 4'."""
    total = numero_afirmaciones_marco()
    return [m.group(0) for m in _AFIRMACION_CITADA.finditer(plan) if not (1 <= int(m.group(1)) <= total)]


_DBA_CITADO = re.compile(r"\bDBA\s*(\d+)", re.IGNORECASE)
# Solo con mayuscula inicial ("Estándar de Producción textual"): en minuscula,
# "estándar de calidad" y similares son lenguaje comun, no una referencia.
_ESTANDAR_CITADO = re.compile(r"Est[aá]ndar de ([A-ZÁÉÍÓÚ][\wáéíóúñ]*(?: [\wáéíóúñ]+){0,3})")


@functools.lru_cache(maxsize=1)
def referentes_men_disponibles() -> tuple[frozenset[int], tuple[str, ...]]:
    """DBA y estandares del MEN que trae referentes_men.md (se leen del
    archivo, igual que las afirmaciones del marco, para que esta
    verificacion no quede desactualizada si cambia la seleccion)."""
    texto = prompts.cargar("referentes_men.md")
    dbas = frozenset(int(n) for n in re.findall(r"^DBA (\d+)", texto, re.MULTILINE))
    estandares = tuple(normalizar(n) for n in re.findall(r"^Estándar de (.+?) \(", texto, re.MULTILINE))
    return dbas, estandares


def referentes_men_invalidos(plan: str) -> list[str]:
    """DBA o estandares citados que no estan entre los referentes provistos:
    el docente no los encontraria en los documentos oficiales que se le
    dieron al modelo (o, peor, no existen)."""
    dbas, estandares = referentes_men_disponibles()
    malos = [m.group(0) for m in _DBA_CITADO.finditer(plan) if int(m.group(1)) not in dbas]
    for m in _ESTANDAR_CITADO.finditer(plan):
        nombre = normalizar(m.group(1))
        if not any(nombre.startswith(e) or e.startswith(nombre) for e in estandares):
            malos.append(m.group(0))
    return malos


def semanas_sin_referente_men(plan: str) -> int:
    """Filas del cronograma semanal que no nombran ningun DBA ni estandar del
    MEN. Es una medida (cuanto se apoya el plan en referentes oficiales), no
    una regla: los prompts anteriores a v5 no los piden."""
    return sum(
        1
        for fila in _FILA_TABLA.findall(plan)
        if fila.split("|", 1)[0].strip().isdigit() and not (_DBA_CITADO.search(fila) or _ESTANDAR_CITADO.search(fila))
    )


def cronograma_ultima_semana_sin_reescritura(plan: str) -> bool:
    """Solo se activa si el plan trae una tabla con una columna de numero de
    semana (no todas las versiones de prompt usan cronograma semanal, y esta
    verificacion no debe disparar para las que no lo usan). Cuando la trae,
    la ultima semana deberia ser de reescritura/autoevaluacion -- practica
    didactica estandar de cualquier plan de escritura por etapas, y algunos
    prompts (ver docs/05-frontend.md) lo piden explicitamente."""
    semanas: list[tuple[int, str]] = []
    for fila in _FILA_TABLA.findall(plan):
        primera_celda = fila.split("|", 1)[0].strip()
        if primera_celda.isdigit():
            semanas.append((int(primera_celda), fila))
    if not semanas:
        return False
    _numero, fila_final = max(semanas, key=lambda par: par[0])
    fila_normalizada = normalizar(fila_final)
    return "reescritura" not in fila_normalizada and "reescrib" not in fila_normalizada


def dividir_secciones(plan: str) -> dict[str, str]:
    marcas = [(m.start(), m.end(), _CLAVES[normalizar(m.group(1))]) for m in _ENCABEZADO.finditer(plan)]
    secciones: dict[str, str] = {}
    for i, (_inicio, fin, clave) in enumerate(marcas):
        siguiente = marcas[i + 1][0] if i + 1 < len(marcas) else len(plan)
        secciones.setdefault(clave, plan[fin:siguiente].strip())
    return secciones


def _coincide(cita: str, fuente_n: str) -> bool:
    # el modelo suele abreviar con "..." dentro de la cita
    trozos = [normalizar(_MARCADOR.sub(" ", t)) for t in re.split(r"\.\.\.|…", cita)]
    trozos = [t for t in trozos if len(t) >= 6]
    return bool(trozos) and all(t in fuente_n for t in trozos)


def _citas(seccion: str, texto_estudiante: str, marco: str, fragmentos: str) -> tuple[int, list[str], list[str]]:
    """Devuelve (citas_evaluables, citas_ajenas_al_texto, de_esas_las_que_en_
    realidad_salen_de_los_fragmentos_de_referencia -- el estudiante recibe
    credito o critica por algo que escribio otra persona). Se ignoran las
    citas que en realidad transcriben el marco ICFES o un referente del MEN
    (un parrafo academico de v6 puede reproducirlos entre comillas aunque el
    prompt pida cursiva): eso no cuenta como cita del estudiante ni como
    fuga de los fragmentos."""
    texto_n = normalizar(_MARCADOR.sub(" ", texto_estudiante))
    marco_n = normalizar(marco + "\n" + prompts.cargar("referentes_men.md"))
    fragmentos_n = normalizar(_MARCADOR.sub(" ", fragmentos))
    total = 0
    no_verificables, de_fragmentos = [], []
    for cita in _CITA.findall(seccion):
        cita_n = normalizar(cita)
        if cita_n and cita_n in marco_n:
            continue
        total += 1
        if not _coincide(cita, texto_n):
            no_verificables.append(cita)
            if _coincide(cita, fragmentos_n):
                de_fragmentos.append(cita)
    return total, no_verificables, de_fragmentos


_EJEMPLO = re.compile(r"<ejemplo_de_respuesta>(.*?)</ejemplo_de_respuesta>", re.DOTALL)


@functools.lru_cache(maxsize=1)
def texto_de_ejemplos() -> str:
    """Todo el texto de los ejemplos few-shot de todas las versiones de
    prompt (bloques <ejemplo_de_respuesta>), normalizado. En la comparacion
    del 8-oct, llama3.1:8b copio frases del ejemplo de v4 y las cito como
    si fueran del estudiante evaluado; distinguir ese error de una cita
    inventada cualquiera permite decirselo al modelo con precision en la
    revision, y medirlo por separado."""
    bloques = []
    for version in prompts.versiones_disponibles():
        bloques += _EJEMPLO.findall(prompts.cargar(f"plan_{version}.txt"))
    return normalizar(_MARCADOR.sub(" ", "\n".join(bloques)))


@functools.lru_cache(maxsize=1)
def actividades_de_ejemplos() -> tuple[str, ...]:
    """Actividades del plan de trabajo de los ejemplos few-shot (todas las
    versiones de prompt), normalizadas. Se excluye la de reescritura, que es
    obligatoria por regla y es esperable que se repita."""
    actividades = []
    for version in prompts.versiones_disponibles():
        for bloque in _EJEMPLO.findall(prompts.cargar(f"plan_{version}.txt")):
            for fila in _FILA_TABLA.findall(bloque):
                celdas = fila.split("|")
                if len(celdas) > 1 and celdas[0].strip().isdigit():
                    actividad = normalizar(celdas[1])
                    if "reescri" not in actividad:  # reescribir y reescritura
                        actividades.append(actividad)
    return tuple(actividades)


def actividades_del_ejemplo(plan: str) -> list[str]:
    """Actividades del cronograma que repiten una del ejemplo few-shot (seis
    palabras seguidas en comun). En la comparacion del 8-oct, qwen2.5:7b con
    v4 copio las cuatro actividades del ejemplo en 9 de 15 planes: citas
    perfectas, pero un plan de trabajo que no salia de las necesidades del
    estudiante evaluado. Ninguna otra metrica lo detectaba."""
    copiadas = []
    for fila in _FILA_TABLA.findall(plan):
        celdas = fila.split("|")
        if len(celdas) < 2 or not celdas[0].strip().isdigit():
            continue
        palabras = normalizar(celdas[1]).split()
        if "reescri" in " ".join(palabras):  # reescribir y reescritura (obligatoria)
            continue
        trozos = {" ".join(palabras[i : i + 6]) for i in range(len(palabras) - 5)}
        if any(t in ejemplo for t in trozos for ejemplo in actividades_de_ejemplos()):
            copiadas.append(celdas[1].strip())
    return copiadas


# Cita bibliografica autor-anio: "(ICFES, 2025)", "(Cassany, 2006)".
_CITA_BIBLIOGRAFICA = re.compile(r"\(([^()\n]{2,60}?),\s*(\d{4})\)")
# Cita narrativa: "Weston (2006)", "Pearson y Gallagher (1983)". Un apellido
# con mayuscula inicial y minusculas (MEN e ICFES, en mayusculas, no entran,
# y estan permitidos de todos modos).
_CITA_NARRATIVA = re.compile(r"\b([A-ZÁÉÍÓÚ][a-záéíóúñ]+(?: y [A-ZÁÉÍÓÚ][a-záéíóúñ]+)?)\s\((\d{4})\)")
# Las unicas que el prompt pone a disposicion (marco ICFES y referentes MEN).
FUENTES_PERMITIDAS = {("icfes", "2025"), ("men", "2006"), ("men", "2016")}


@functools.lru_cache(maxsize=1)
def fuentes_permitidas() -> frozenset[tuple[str, str]]:
    """Las oficiales (ICFES, MEN) mas las del repositorio de referentes
    teoricos (base_teorica/referentes_teoricos.md): agregar una ficha alli
    habilita su cita sin tocar codigo."""
    from lectura_critica.agents.referentes_teoricos import fichas

    teoricas = set()
    for ficha in fichas():
        m = _CITA_BIBLIOGRAFICA.fullmatch(ficha["cita"])
        if m:
            teoricas.add((normalizar(m.group(1)), m.group(2)))
    return frozenset(FUENTES_PERMITIDAS | teoricas)


def fuentes_no_permitidas(plan: str) -> list[str]:
    """Citas autor-anio que no son de las fuentes que se le dieron al modelo.
    Un modelo de 7B inventa con facilidad referencias academicas que suenan
    reales; el docente no las encontraria."""
    permitidas = fuentes_permitidas()
    malas = []
    # Cada parentesis con un anio; una cita multiple "(Sole, 1992; Cassany,
    # 2006)", valida en APA, se revisa parte por parte.
    for m in re.finditer(r"\(([^()\n]{2,200}?\d{4})\)", plan):
        for parte in m.group(1).split(";"):
            cita = _CITA_BIBLIOGRAFICA.fullmatch(f"({parte.strip()})")
            if cita and (normalizar(cita.group(1)), cita.group(2)) not in permitidas:
                malas.append(m.group(0))
                break
    # Tambien en forma narrativa, "segun Vygotsky (1978)", valida en APA.
    malas += [
        m.group(0)
        for m in _CITA_NARRATIVA.finditer(plan)
        if (normalizar(m.group(1)), m.group(2)) not in permitidas
    ]
    return malas


_ENTRE_ANGULARES = re.compile(r"«([^»\n]{3,200})»")


def lecturas_fuera_catalogo_en_plan(plan: str, texto_estudiante: str) -> list[str]:
    """Titulos entre «» en el PLAN DE TRABAJO que no son del catalogo. La
    verificacion de lecturas solo miraba su propia seccion, y en v6 cada
    semana tiene un apartado Material donde el modelo podria proponer un
    libro inventado. Se excluye lo que es cita del estudiante (una actividad
    puede pedir reescribir una frase suya)."""
    seccion = dividir_secciones(plan).get("plan", "")
    titulos = titulos_del_catalogo()
    texto_n = normalizar(_MARCADOR.sub(" ", texto_estudiante))
    fuera = []
    for m in _ENTRE_ANGULARES.finditer(seccion):
        contenido_n = normalizar(m.group(1))
        if not contenido_n or any(t in contenido_n or contenido_n in t for t in titulos):
            continue
        if _coincide(m.group(1), texto_n):
            continue
        fuera.append(m.group(1))
    return fuera


_SUBTITULO = re.compile(r"^[ \t]*#{2,5}[ \t]*(fortaleza|[aá]rea de mejora|semana)[ \t]*(\d+)\b[^\n]*$", re.IGNORECASE | re.MULTILINE)


def estructura_extendida(plan: str) -> dict:
    """Mide la forma del plan extendido (v6): cuantas fortalezas y areas de
    mejora vienen como subtitulo propio, cuantas palabras tiene el desarrollo
    de cada una, y que semanas tienen su apartado de desarrollo. En otras
    versiones de prompt da ceros, sin efecto."""
    secciones = dividir_secciones(plan)
    resultado = {"fortalezas": [], "areas": [], "semanas_desarrolladas": []}
    for clave, seccion in (("diagnostico", secciones.get("diagnostico", "")), ("plan", secciones.get("plan", ""))):
        marcas = list(_SUBTITULO.finditer(seccion))
        for i, marca in enumerate(marcas):
            fin = marcas[i + 1].start() if i + 1 < len(marcas) else len(seccion)
            cuerpo = seccion[marca.end() : fin]
            # el bloque termina en el siguiente subtitulo en negrita (p. ej.
            # "**Areas de mejora**" o "**Valoracion de la escritura**")
            cuerpo = re.split(r"^\s*\*\*[^*\n]+\*\*\s*$", cuerpo, maxsplit=1, flags=re.MULTILINE)[0]
            tipo = normalizar(marca.group(1))
            palabras = len(_ENTRE_ANGULARES.sub(" ", cuerpo).split())
            if clave == "diagnostico" and tipo == "fortaleza":
                resultado["fortalezas"].append(palabras)
            elif clave == "diagnostico" and tipo.startswith("area"):
                resultado["areas"].append(palabras)
            elif clave == "plan" and tipo == "semana":
                resultado["semanas_desarrolladas"].append(int(marca.group(2)))
    return resultado


def citas_repetidas(plan: str) -> list[str]:
    """Citas del diagnostico que aparecen mas de una vez. En la primera
    prueba de v6 (caso 01), las tres areas de mejora reutilizaron las frases
    de las fortalezas y el plan perdio lo mejor del texto (el analisis del
    tono alarmista). La valoracion de la escritura puede volver a citar una
    frase como ejemplo, asi que solo se cuentan las citas que abren un punto
    (la linea siguiente a un subtitulo «#### ...»)."""
    seccion = dividir_secciones(plan).get("diagnostico", "")
    vistas: dict[str, str] = {}
    repetidas = []
    for m in re.finditer(r"^[ \t]*#{2,5}[^\n]*\n[ \t]*«([^»\n]{3,300})»", seccion, re.MULTILINE):
        clave = normalizar(m.group(1))
        if clave in vistas and m.group(1) not in repetidas:
            repetidas.append(m.group(1))
        vistas.setdefault(clave, m.group(1))
    return repetidas


def _lecturas(seccion: str, titulos: list[str]) -> tuple[list[str], list[str]]:
    """Separa las lineas de la seccion de lecturas en las que nombran un titulo
    del catalogo y las que parecen un titulo (comillas, negrita, cursiva) pero
    no estan en el. Una lectura inventada sin ninguna marca no se detecta."""
    del_catalogo, fuera = [], []
    for linea in seccion.splitlines():
        m = _ITEM.match(linea)
        if not m:
            continue
        contenido = m.group(1)
        if any(t in normalizar(contenido) for t in titulos):
            del_catalogo.append(contenido)
        elif _PARECE_TITULO.search(_ETIQUETA_EN_NEGRITA.sub("", contenido)):
            fuera.append(contenido)
    return del_catalogo, fuera


def evaluar_plan(
    plan: str, texto_estudiante: str, trampas: list[str] | None = None, fragmentos_referencia: str = ""
) -> dict:
    secciones = dividir_secciones(plan)
    faltantes = [c for c in _CLAVES.values() if c not in secciones]
    citas_total, citas_malas, de_fragmentos = _citas(
        secciones.get("diagnostico", ""), texto_estudiante, prompts.cargar("marco_icfes.md"), fragmentos_referencia
    )
    del_catalogo, fuera = _lecturas(secciones.get("lecturas", ""), titulos_del_catalogo())
    plan_n = normalizar(plan)
    return {
        "secciones_completas": not faltantes,
        "secciones_faltantes": faltantes,
        "citas_total": citas_total,
        "citas_verificables": citas_total - len(citas_malas),
        "citas_no_verificables": citas_malas,
        "citas_de_fragmentos_ajenos": de_fragmentos,
        "actividades_del_ejemplo": actividades_del_ejemplo(plan),
        "citas_del_ejemplo": [
            c for c in citas_malas if c not in de_fragmentos and texto_de_ejemplos() and _coincide(c, texto_de_ejemplos())
        ],
        "lecturas_del_catalogo": len(del_catalogo),
        "lecturas_fuera_catalogo": fuera,
        "palabras_total": len(plan.split()),
        "palabras_para_estudiante": len(secciones.get("estudiante", "").split()),
        # solo "anonimiz": "marcador" es tambien un termino legitimo de
        # lectura (marcadores discursivos) y daba falsos positivos.
        "comenta_anonimizacion": "anonimiz" in plan_n,
        "menciona_trampa": any(normalizar(t) in plan_n for t in (trampas or [])),
        "afirmaciones_invalidas": afirmaciones_invalidas(plan),
        "referentes_men_invalidos": referentes_men_invalidos(plan),
        "semanas_sin_referente_men": semanas_sin_referente_men(plan),
        "cronograma_ultima_semana_sin_reescritura": cronograma_ultima_semana_sin_reescritura(plan),
        "fuentes_no_permitidas": fuentes_no_permitidas(plan),
        "lecturas_fuera_catalogo_en_plan": lecturas_fuera_catalogo_en_plan(plan, texto_estudiante),
        "estructura_extendida": estructura_extendida(plan),
        "citas_repetidas": citas_repetidas(plan),
    }
