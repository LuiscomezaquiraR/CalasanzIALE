"""Plan extendido v7: una cadena de agentes especializados en vez de un
prompt largo.

Por que: v6 le pedia a un modelo de 7B un documento de ~1 800 palabras en
una sola llamada, y en la comparacion del 13/14-oct-2026 el modelo relleno
copiando frases de su ejemplo, atribuyo al estudiante diagnosticos del
ejemplo, propuso libros fuera del catalogo y tardo ~57 min por plan (las
rondas de correccion devolvian el plan sin cambios). Aqui cada agente hace
una tarea pequena con un prompt corto y SIN ejemplo que copiar, y el codigo
garantiza lo que se puede garantizar:

- E0 Analizador (codigo): oraciones numeradas, palabras, parrafos, conectores.
- E1 Selector de evidencias (JSON): por NUMERO de oracion. La cita la pega
  el codigo, asi que es literal por construccion.
- E2 Recuperador teorico (RAG, Qdrant `referentes_teoricos`).
- E3 Redactor analitico: un parrafo por punto, verificado y, si falla,
  rehecho solo ese parrafo.
- E4 Sintetizador: sintesis del nivel y valoracion de la escritura, esta
  con los datos medidos en E0 (no puede decir "carece de conectores" si los
  hay).
- E5/E6 Disenador didactico: la secuencia de N semanas la decide el codigo
  (liberacion gradual de la responsabilidad, Pearson y Gallagher, 1983); el
  modelo desarrolla cada semana. La ultima es la reescritura (plantilla).
- E7 Curador de lecturas: elige obras por numero; titulo y autor los
  escribe el codigo.
- E8 Redactor del mensaje al estudiante.
- E9 Ensamblador (codigo): el documento con los cuatro encabezados de
  siempre; la tabla resumen sale de las semanas, asi que siempre coinciden.

No se usan fragmentos de textos de otros estudiantes (decision del
proyecto, 15-oct-2026): el soporte es teorico y oficial.
"""

import json
import logging
import re
from typing import Callable

from lectura_critica.agents import prompts, tipo_produccion
from lectura_critica.agents.referentes_teoricos import referencias_completas
from lectura_critica.evaluacion import metricas

SEMANAS_DEFAULT = 7
SEMANAS_MIN = 2
SEMANAS_MAX = 12
PUNTOS_POR_TIPO = 3
INTENTOS_POR_ETAPA = 3
TOKENS_SELECCION = 900
TOKENS_PARRAFO = 700
TOKENS_SINTESIS = 600
TOKENS_SEMANA = 900
TOKENS_LECTURAS = 800
TOKENS_MENSAJE = 400
PALABRAS_PARRAFO = (95, 155)  # el prompt pide 100-150 en total; margen para no rehacer por 2 palabras
NIVELES = {1: "literal", 2: "inferencial", 3: "crítico"}
MIN_PALABRAS_ORACION = 4  # una oracion mas corta no sirve como evidencia citable
# El encabezado del documento no es una oracion del estudiante. En dos de
# los tres primeros planes reales (17-oct-2026) se cito como area de mejora
# «Nombre: [PERSONA] Grado: 10° Materia: ... ## El aire que nos toca».
_ENCABEZADO = re.compile(
    r"(?im)^\s*(nombre|nombres|grado|curso|materia|asignatura|[aá]rea|fecha|docente|profesora?|estudiante|"
    r"instituci[oó]n|colegio)\s*:|^\s*#"
)
RAZON_AREA_SUSTITUTA = (
    "Señala debilidades del texto que lee, pero no desarrolla por qué debilitan la tesis del autor "
    "ni sustenta su propia postura con razones o datos propios."
)
# Los DBA son de 2016 y los estandares de 2006: en la comparacion del 15-oct
# aparecio "(DBA 6, MEN, 2006)".
_DBA_CON_ANIO_MALO = re.compile(r"DBA\s*\d+[^.()]{0,60}\(MEN,\s*2006\)|DBA\s*\d+,\s*MEN,\s*2006", re.IGNORECASE)
_ESTANDAR_CON_ANIO_MALO = re.compile(r"Est[aá]ndar de [^.()]{0,80}\(MEN,\s*2016\)|Est[aá]ndar de [^,()]{0,60},\s*MEN,\s*2016", re.IGNORECASE)
_REFERENTE_DENTRO_DE_LA_CITA = re.compile(r"\((?:basado en (?:el )?)?(DBA\s*\d+|Est[aá]ndar de [^,()]+)[^()]*?,\s*MEN,\s*\d{4}\)", re.IGNORECASE)
# Una oracion en la que el estudiante CRITICA al autor ("la autora omite...",
# "el texto no explica...") muestra lectura critica: es una fortaleza. En las
# dos pruebas reales de v7 (caso 01) el modelo la tomo como area de mejora
# ("el estudiante omite..."). El prompt lo advierte; esto lo verifica.
_CRITICA_AL_AUTOR = re.compile(
    r"(autor|autora|columna|art[ií]culo|el texto|\[PERSONA\]|\[OTRO\])[^.]{0,120}?"
    r"(omite|no explica|no dice|no menciona|no presenta|no muestra|no propone|no ofrece|exagera|da por hecho|ignora|"
    r"busca asustar|es d[eé]bil)",
    re.IGNORECASE,
)

CONECTORES = (
    "sin embargo", "no obstante", "por eso", "por lo tanto", "por tanto", "por ello", "en consecuencia",
    "así que", "además", "también", "porque", "ya que", "debido a", "pero", "aunque", "en cambio",
    "mientras que", "por ejemplo", "es decir", "en conclusión", "finalmente", "primero", "por otro lado",
    "por una parte", "de modo que", "incluso",
)
FRASES_GENERICAS = ("es importante seguir", "seguir practicando", "tiene potencial", "debe mejorar su lectura")

# Referencias oficiales completas (verificadas: marco ICFES el 9-oct-2026,
# MEN 2006 y 2016 linea por linea; ver agents/prompts/__init__.py).
REFERENCIAS_OFICIALES = {
    "(ICFES, 2025)": "Instituto Colombiano para la Evaluación de la Educación. (2025). *Guía de orientación del examen Saber 11.º 2026-1*. ICFES.",
    "(MEN, 2006)": "Ministerio de Educación Nacional. (2006). *Estándares básicos de competencias en lenguaje, matemáticas, ciencias y ciudadanas*. MEN. ISBN 958-691-290-6.",
    "(MEN, 2016)": "Ministerio de Educación Nacional y Universidad de Antioquia. (2016). *Derechos básicos de aprendizaje: Lenguaje* (V.2). MEN. ISBN 978-958-691-924-1.",
}

FASES = {
    "unica": "Modelado y práctica: el docente muestra la estrategia en voz alta con un texto breve y el estudiante la aplica con su acompañamiento.",
    "modelado": "Modelado y práctica guiada: el docente muestra la estrategia en voz alta con un texto y el estudiante la practica con su apoyo.",
    "guiada": "Práctica guiada: el estudiante aplica la estrategia en un texto nuevo, con preguntas y retroalimentación del docente.",
    "independiente": "Práctica independiente: el estudiante aplica la estrategia por su cuenta a un texto nuevo y el docente retroalimenta el resultado.",
    "transferencia": "Transferencia: el estudiante integra lo trabajado en las áreas anteriores con un texto nuevo y más exigente.",
    "reescritura": "Reescritura y autoevaluación del texto original.",
}

_logger = logging.getLogger("lectura_critica.cadena_v7")

# (prompt, esquema JSON, max_tokens) -> texto de la respuesta
Llm = Callable[[str, dict, int], str]


class ErrorCadena(RuntimeError):
    pass


# ---------------------------------------------------------------- utilidades


def _texto(*nombres: str) -> dict:
    return {n: {"type": "string"} for n in nombres}


def _objeto(propiedades: dict, requeridas: list[str] | None = None) -> dict:
    return {"type": "object", "properties": propiedades, "required": requeridas or list(propiedades)}


def palabras(texto: str) -> int:
    return len(texto.split())


_ORACION_DEL_MARCO = re.compile(
    r"(Esta operación corresponde a la evidencia|En términos del marco, lo que falta desarrollar es la evidencia)[^\n]*?\(ICFES, 2025\)\."
)


def _tejas(texto: str, n: int = 8) -> set[str]:
    """Secuencias de n palabras, para detectar parrafos que repiten frases
    entre si (en v6 el modelo repetia la misma plantilla en cada punto). Se
    quitan antes lo que es legitimo repetir: citas (Autor, anio), nombres de
    referentes MEN y las evidencias del marco, que van en cursiva."""
    limpio = _ORACION_DEL_MARCO.sub(" ", texto)  # la escribe el codigo, igual en todos los parrafos
    limpio = re.sub(r"\*[^*\n]+\*", " ", limpio)
    limpio = metricas._CITA_BIBLIOGRAFICA.sub(" ", limpio)
    limpio = metricas._DBA_CITADO.sub(" ", limpio)
    limpio = metricas._ESTANDAR_CITADO.sub(" ", limpio)
    p = metricas.normalizar(limpio).split()
    return {" ".join(p[i : i + n]) for i in range(len(p) - n + 1)}


def _cita_presente(cita: str, texto: str) -> bool:
    """"(Weston, 2006)" esta en el texto como cita parentetica o narrativa
    ("según Weston (2006)"): las dos son formas validas en APA. En la
    primera prueba de v7, 6 de 9 avisos fueron citas narrativas correctas."""
    m = re.fullmatch(r"\((.+?),\s*(\d{4})\)", cita)
    if not m:
        return cita in texto
    autor, anio = m.groups()
    return cita in texto or re.search(rf"{re.escape(autor)}\s*\(\s*{anio}\s*\)", texto) is not None


def _interpretar_json(texto: str) -> dict | None:
    try:
        return json.loads(texto)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", texto, re.DOTALL)
        if m:
            try:
                return json.loads(m.group(0))
            except json.JSONDecodeError:
                return None
    return None


def evidencias_del_marco() -> list[dict]:
    """Las evidencias de marco_icfes.md, numeradas E1..En, con su afirmacion."""
    lista, afirmacion = [], 0
    for linea in prompts.cargar("marco_icfes.md").splitlines():
        if re.match(r"^Nivel \w+:", linea):
            afirmacion += 1
        elif linea.strip().startswith("- ") and afirmacion:
            lista.append({"codigo": f"E{len(lista) + 1}", "afirmacion": afirmacion, "texto": linea.strip()[2:]})
    return lista


def obras_del_catalogo(catalogo_seleccionado: str) -> list[dict]:
    obras = []
    for linea in catalogo_seleccionado.splitlines():
        m = re.match(r"^- «([^»]+)», ([^(]+?) \((.+)$", linea.strip())
        if m:
            obras.append({"titulo": m.group(1), "autor": m.group(2).strip(), "linea": linea.strip()[2:]})
    return obras


def distribuir_semanas(n_semanas: int, n_areas: int) -> list[dict]:
    """La secuencia la decide el codigo: liberacion gradual de la
    responsabilidad (Pearson y Gallagher, 1983). La ultima semana es siempre
    la reescritura; desde 5 semanas hay una de transferencia antes."""
    n = max(SEMANAS_MIN, min(SEMANAS_MAX, n_semanas))
    huecos = n - 1
    transferencia = n >= 5 and n_areas >= 2
    if transferencia:
        huecos -= 1
    plan: list[dict] = []
    if n_areas:
        base, extra = divmod(huecos, n_areas)
        for area in range(n_areas):
            k = base + (1 if area < extra else 0)
            fases = ["unica"] if k == 1 else (["modelado", "independiente"] if k == 2 else ["modelado", "guiada"] + ["independiente"] * (k - 2))
            plan += [{"tipo": "area", "area": area, "fase": f} for f in fases[:k]]
    if transferencia:
        plan.append({"tipo": "transferencia", "area": None, "fase": "transferencia"})
    plan.append({"tipo": "reescritura", "area": None, "fase": "reescritura"})
    for i, semana in enumerate(plan, start=1):
        semana["numero"] = i
    return plan


def _sin_progreso(_mensaje: str) -> None:
    pass


# ------------------------------------------------------------------ la cadena


class CadenaV7:
    def __init__(
        self,
        llm: Llm,
        buscar_referentes: Callable[[str, int], list[dict]] | None = None,
        notificar: Callable[[str], None] = _sin_progreso,
        instrucciones: str = "",
        buscar_actividades: Callable[[str, str, int], list[dict]] | None = None,
    ):
        self.llm = llm
        self.notificar = notificar
        self.instrucciones = instrucciones or "(ninguna)"
        if buscar_referentes is None:
            from lectura_critica.rag.referentes import buscar as buscar_referentes
        self.buscar_referentes = buscar_referentes
        # Banco de actividades aprobadas por los docentes (fase 4,
        # rag/actividades.py). Por defecto vacio: lo conecta crear_cadena.
        self.buscar_actividades = buscar_actividades or (lambda _evidencia, _consulta, _n: [])
        self.referentes_men = prompts.cargar("referentes_men.md")
        self.evidencias = evidencias_del_marco()
        # Lo fija ejecutar() al detectarlo; los ajustes (G2) lo toman de los
        # artefactos del plan. Antes del 17-oct-2026 era siempre un comentario.
        self.tipo_produccion = tipo_produccion.COMENTARIO
        self.pendientes: list[str] = []

    # -- llamada con validacion y reintento ---------------------------------

    def _pedir(self, etapa: str, prompt: str, esquema: dict, max_tokens: int, validar: Callable[[dict], list[str]]) -> dict:
        from lectura_critica.agents.nodes.generar_plan import _con_reglas_no_editables

        base = _con_reglas_no_editables(prompt)
        actual, mejor, mejores_errores = base, None, None
        for intento in range(INTENTOS_POR_ETAPA):
            obj = _interpretar_json(self.llm(actual, esquema, max_tokens))
            errores = ["La respuesta no es un JSON válido con los campos pedidos."] if obj is None else validar(obj)
            if obj is not None and (mejores_errores is None or len(errores) < len(mejores_errores)):
                mejor, mejores_errores = obj, errores
            if obj is not None and not errores:
                return obj
            _logger.info("%s, intento %s: %s", etapa, intento + 1, errores)
            actual = (
                base
                + "\n\nTu respuesta anterior tenía estos problemas. Corrígelos y responde de nuevo solo con el JSON:\n"
                + "\n".join(f"- {e}" for e in errores)
            )
        if mejor is None:
            raise ErrorCadena(f"La etapa «{etapa}» no produjo una respuesta válida tras {INTENTOS_POR_ETAPA} intentos.")
        self.pendientes += [f"{etapa}: {e}" for e in mejores_errores]
        return mejor

    def _errores_de_fuentes(self, texto: str) -> list[str]:
        errores = [f"Citaste {f}, que no está entre las fuentes dadas." for f in metricas.fuentes_no_permitidas(texto)]
        errores += [f"«{r}» no está entre los referentes MEN dados." for r in metricas.referentes_men_invalidos(texto)]
        errores += [f"'{a}' no existe: el marco solo tiene afirmaciones 1, 2 y 3." for a in metricas.afirmaciones_invalidas(texto)]
        errores += [f"Frase genérica prohibida: «{g}»." for g in FRASES_GENERICAS if g in texto.lower()]
        if _DBA_CON_ANIO_MALO.search(texto):
            errores.append("Los DBA se citan (MEN, 2016), no (MEN, 2006).")
        if _ESTANDAR_CON_ANIO_MALO.search(texto):
            errores.append("Los estándares se citan (MEN, 2006), no (MEN, 2016).")
        if m := _REFERENTE_DENTRO_DE_LA_CITA.search(texto):
            errores.append(f"No metas el referente dentro de la cita: escribe «el {m.group(1)} (MEN, año)», no «{m.group(0)}».")
        return errores

    # -- E0 -------------------------------------------------------------------

    @staticmethod
    def analizar(texto: str, oraciones: list[str]) -> dict:
        texto_min = texto.lower()
        conectores = [c for c in CONECTORES if re.search(rf"(?<!\w){re.escape(c)}(?!\w)", texto_min)]
        parrafos = [p for p in re.split(r"\n\s*\n", texto) if p.strip()]
        return {
            "palabras": palabras(texto),
            "oraciones": len(oraciones),
            "parrafos": len(parrafos),
            "palabras_por_oracion": round(palabras(texto) / max(1, len(oraciones)), 1),
            "conectores": conectores,
        }

    @staticmethod
    def _numeradas(oraciones: list[str]) -> str:
        return "\n".join(f"[{i}] {o}" for i, o in enumerate(oraciones, start=1))

    @staticmethod
    def elegibles(oraciones: list[str]) -> set[int]:
        """Numeros de las oraciones que pueden citarse: no las que son solo una
        marca de anonimizacion ("[OTRO].", el NER tapo la oracion entera) ni
        las de menos de 4 palabras. En la comparacion del 15-oct el caso de 9
        palabras termino citando «[OTRO].» como evidencia."""
        utiles = set()
        for i, o in enumerate(oraciones, start=1):
            if _ENCABEZADO.search(o):
                continue
            sin_marcas = metricas._MARCADOR.sub(" ", o)
            if palabras(re.sub(r"[^\wáéíóúñü ]", " ", sin_marcas)) >= MIN_PALABRAS_ORACION:
                utiles.add(i)
        return utiles

    def _numeradas_para_elegir(self, oraciones: list[str], utiles: set[int]) -> str:
        return "\n".join(
            f"[{i}] {o}" + ("" if i in utiles else "   (no se puede elegir: encabezado, muy corta o solo una marca de anonimización)")
            for i, o in enumerate(oraciones, start=1)
        )

    # -- E1 -------------------------------------------------------------------

    def seleccionar(self, oraciones: list[str], aviso_extension: str) -> dict:
        self.notificar("Seleccionando las evidencias del texto")
        utiles = self.elegibles(oraciones)
        insuficiente = aviso_extension.startswith("INSUFICIENTE")
        # Un texto corto no da para seis puntos: se piden menos, en vez de
        # forzar citas repetidas (comparacion del 15-oct, caso de 9 palabras).
        n_f = min(1 if insuficiente else PUNTOS_POR_TIPO, len(utiles))
        n_a = 2 if insuficiente else PUNTOS_POR_TIPO
        observables = self.evidencias_observables()
        codigos = {e["codigo"] for e in observables}
        punto = _objeto({"oracion": {"type": ["integer", "null"]}, **_texto("evidencia", "razon")})
        esquema = _objeto(
            {
                "fortalezas": {"type": "array", "items": punto, "minItems": n_f, "maxItems": n_f},
                "areas": {"type": "array", "items": punto, "minItems": n_a, "maxItems": n_a},
            }
        )

        def validar(obj: dict) -> list[str]:
            errores, usadas = [], []
            for clave, n, admite_nulo in (("fortalezas", n_f, False), ("areas", n_a, True)):
                elegidas = obj.get(clave) or []
                if len(elegidas) != n:
                    errores.append(f"Se pidieron {n} {clave} y hay {len(elegidas)}.")
                for e in elegidas:
                    o = e.get("oracion")
                    if o is None and not admite_nulo:
                        errores.append("Cada fortaleza necesita el número de una oración.")
                    elif o is not None and not (isinstance(o, int) and 1 <= o <= len(oraciones)):
                        errores.append(f"La oración {o} no existe (hay {len(oraciones)}).")
                    elif o is not None and o not in utiles:
                        errores.append(f"La oración {o} no se puede elegir (muy corta o solo una marca de anonimización).")
                    elif o is not None:
                        usadas.append(o)
                    if e.get("evidencia") not in codigos:
                        errores.append(
                            f"La evidencia «{e.get('evidencia')}» no se puede usar en un "
                            f"{tipo_produccion.NOMBRES[self.tipo_produccion]}; usa una de: {', '.join(e['codigo'] for e in observables)}."
                        )
                    if palabras(e.get("razon", "")) > 35:
                        errores.append("Cada razón debe tener máximo 25 palabras.")
            repetidas = sorted({o for o in usadas if usadas.count(o) > 1})
            if repetidas:
                errores.append(f"Repetiste las oraciones {repetidas}: cada número debe aparecer una sola vez.")
            for e in obj.get("areas") or []:
                o = e.get("oracion")
                if isinstance(o, int) and 1 <= o <= len(oraciones) and _CRITICA_AL_AUTOR.search(oraciones[o - 1]):
                    errores.append(
                        f"En la oración {o} el estudiante critica al autor: eso es una FORTALEZA suya, no un área de "
                        "mejora. Elige otra oración, o null si lo que falta no está en ninguna."
                    )
            # En la primera prueba las tres areas trataban lo mismo (fuentes) y
            # 6 de las 7 semanas repitieron "analisis de fuentes".
            for clave in ("fortalezas", "areas"):
                evidencias = [e.get("evidencia") for e in obj.get(clave) or []]
                if len(set(evidencias)) != len(evidencias):
                    errores.append(f"En {clave} repetiste una evidencia del marco: cada una debe tratar un aspecto distinto.")
            return errores

        prompt = prompts.renderizar_archivo(
            "v7/seleccion.txt",
            evidencias="\n".join(f"{e['codigo']} (afirmación {e['afirmacion']}): {e['texto']}" for e in observables),
            codigos=", ".join(e["codigo"] for e in observables),
            contexto_tarea=tipo_produccion.CONTEXTO_SELECCION[self.tipo_produccion],
            oraciones=self._numeradas_para_elegir(oraciones, utiles),
            aviso_extension=aviso_extension,
            n_fortalezas=str(n_f),
            n_areas=str(n_a),
        )
        seleccion = self._pedir("Selección de evidencias", prompt, esquema, TOKENS_SELECCION, validar)
        return self._depurar_seleccion(seleccion, oraciones, utiles)

    def evidencias_observables(self) -> list[dict]:
        """Las evidencias del marco que se pueden ver en este tipo de
        produccion (base_teorica/evidencias_por_tipo.md). En un ensayo propio
        no se ofrecen las que exigen un texto leido (E1, E2, E4...)."""
        permitidas = tipo_produccion.evidencias_observables(self.tipo_produccion)
        return [e for e in self.evidencias if permitidas is None or e["codigo"] in permitidas] or self.evidencias

    def _depurar_seleccion(self, seleccion: dict, oraciones: list[str], utiles: set[int]) -> dict:
        """Lo que el modelo no corrigio en sus intentos, lo corrige el codigo:
        - Un area de mejora que es una critica del estudiante al autor (5 de
          15 planes en la comparacion del 15-oct) se reemplaza por un area
          sin cita: lo que suele faltar cuando el estudiante critica es
          desarrollar esa critica con razones propias.
        - Una fortaleza sin oracion valida se descarta: no se imprime «None».
        - Un area que repite la oracion de una fortaleza (u otra area) queda
          sin cita: en la verificacion del 16-oct la misma frase salio como
          fortaleza 2 y como area 2.
        Las advertencias que ya no aplican se quitan de las pendientes."""
        resuelto = False
        fortalezas = [e for e in seleccion.get("fortalezas") or [] if isinstance(e.get("oracion"), int) and e["oracion"] in utiles]
        usadas = [e["oracion"] for e in fortalezas]
        repetidas_fortalezas = len(usadas) != len(set(usadas))
        areas = []
        for e in seleccion.get("areas") or []:
            o = e.get("oracion")
            if isinstance(o, int) and 1 <= o <= len(oraciones) and _CRITICA_AL_AUTOR.search(oraciones[o - 1]):
                areas.append({**e, "oracion": None, "razon": RAZON_AREA_SUSTITUTA})
                resuelto = True
            elif isinstance(o, int) and (o not in utiles or o in usadas):
                areas.append({**e, "oracion": None})
            else:
                areas.append(e)
            if isinstance(o, int):
                usadas.append(o)
        if not repetidas_fortalezas:
            self.pendientes = [p for p in self.pendientes if "Repetiste las oraciones" not in p]
        if resuelto:
            self.pendientes = [p for p in self.pendientes if "critica al autor" not in p]
        if len(fortalezas) < len(seleccion.get("fortalezas") or []):
            self.pendientes = [p for p in self.pendientes if "necesita el número de una oración" not in p and "no se puede elegir" not in p]
        return {**seleccion, "fortalezas": fortalezas, "areas": areas}

    # -- E2 + E3 --------------------------------------------------------------

    def _evidencia(self, codigo: str) -> dict:
        return next((e for e in self.evidencias if e["codigo"] == codigo), self.evidencias[0])

    def redactar_punto(self, tipo: str, eleccion: dict, oraciones: list[str], previos: list[dict], pedido: str = "") -> dict:
        n = eleccion.get("oracion")
        cita = oraciones[n - 1] if n else "(No hay una frase concreta: lo que se señala es algo que falta en el texto.)"
        contexto = " ".join(oraciones[max(0, n - 2) : n + 1]) if n else " ".join(oraciones[:3])
        evidencia = self._evidencia(eleccion.get("evidencia"))
        fichas = self.buscar_referentes(f"{cita} {eleccion.get('razon', '')} {evidencia['texto']}", 3)
        citas_fichas = [f["cita"] for f in fichas]
        nivel = NIVELES[evidencia["afirmacion"]]
        texto_evidencia = evidencia["texto"][0].lower() + evidencia["texto"][1:].rstrip(".")
        # La oracion que nombra la evidencia la escribe el codigo, con el texto
        # exacto del marco: en la primera prueba de v7 el modelo escribia
        # "*Se observa* (ICFES, 2025)" o copiaba "(*asi*)" de la instruccion.
        if tipo == "fortaleza":
            oracion_marco = f"Esta operación corresponde a la evidencia del nivel {nivel} *{texto_evidencia}* (ICFES, 2025)."
            estructura = (
                "- que_hace: qué hace el estudiante en esa frase, descrito con precisión.\n"
                "- teoria: cómo lo explica un concepto de <referentes_teoricos>, con su cita.\n"
                "- valor: por qué es valioso para su nivel y qué consecuencia tiene para su lectura o su escritura.\n"
                "- avance: cómo potenciarlo, con un referente de <referentes_men> nombrado exactamente y su cita."
            )
        else:
            oracion_marco = f"En términos del marco, lo que falta desarrollar es la evidencia del nivel {nivel} *{texto_evidencia}* (ICFES, 2025)."
            estructura = (
                "- que_hace: qué se observa en esa frase, o qué le falta al propio texto del estudiante.\n"
                "- teoria: qué dice un concepto de <referentes_teoricos> sobre lo que falta, con su cita.\n"
                "- valor: qué consecuencia tiene para su lectura o su argumentación.\n"
                "- avance: hacia dónde avanzar, con un referente de <referentes_men> nombrado exactamente y su cita."
            )
        instrucciones = self.instrucciones + (f"\nAjuste pedido por el docente para este punto: {pedido}" if pedido else "")
        prompt = prompts.renderizar_archivo(
            "v7/parrafo.txt",
            contexto_tarea=tipo_produccion.CONTEXTO_PARRAFO[self.tipo_produccion],
            tipo_punto="fortaleza" if tipo == "fortaleza" else "área de mejora",
            cita=cita,
            contexto=contexto,
            razon=eleccion.get("razon", ""),
            evidencia=f"Nivel {nivel} (afirmación {evidencia['afirmacion']}): {evidencia['texto']}",
            referentes_teoricos="\n".join(f"- {f['titulo']} {f['cita']}: {f['concepto']}" for f in fichas),
            referentes_men=self.referentes_men,
            instrucciones=instrucciones,
            titulos_previos="\n".join(f"- {p['titulo']}" for p in previos) or "(ninguno)",
            estructura=estructura,
        )
        tejas_previas = set().union(*(_tejas(p["parrafo"]) for p in previos)) if previos else set()
        cita_normalizada = metricas.normalizar(cita)

        def armar(obj: dict) -> str:
            partes = [obj.get("que_hace", ""), oracion_marco, obj.get("teoria", ""), obj.get("valor", ""), obj.get("avance", "")]
            return " ".join(" ".join(str(p).split()) for p in partes if str(p).strip())

        def validar(obj: dict) -> list[str]:
            titulo = obj.get("titulo", "")
            errores = [f"Falta la parte «{k}»." for k in ("que_hace", "teoria", "valor", "avance") if not str(obj.get(k, "")).strip()]
            parrafo = armar(obj)
            errores += self._errores_de_fuentes(parrafo)
            minimo, maximo = PALABRAS_PARRAFO
            if not minimo <= palabras(parrafo) <= maximo:
                errores.append(
                    f"El análisis completo tiene {palabras(parrafo)} palabras y deben ser entre 100 y 150: "
                    + ("desarrolla más cada parte." if palabras(parrafo) < minimo else "acorta las partes.")
                )
            if "«" in parrafo or "»" in parrafo or (n and len(cita_normalizada) > 30 and cita_normalizada in metricas.normalizar(parrafo)):
                errores.append("No copies la frase del estudiante ni pongas comillas: el sistema la inserta antes del análisis.")
            if not any(_cita_presente(c, parrafo) for c in citas_fichas):
                errores.append(f"Usa al menos un concepto de <referentes_teoricos> con su cita: {', '.join(citas_fichas)}.")
            if re.search(r"est[aá]ndar\s+DBA", parrafo, re.I):
                errores.append("Un DBA no es un estándar: escribe «el DBA 6» o «el Estándar de …», no «el estándar DBA».")
            if not titulo or palabras(titulo) > 10:
                errores.append("Falta el título, o tiene más de 8 palabras.")
            repetidas = _tejas(parrafo) & tejas_previas
            if repetidas:
                errores.append(f"Repites frases de un análisis anterior: «{sorted(repetidas)[0]}». Redáctalo distinto.")
            return errores

        esquema = _objeto(_texto("titulo", "que_hace", "teoria", "valor", "avance"))
        obj = self._pedir(f"Análisis de {'fortaleza' if tipo == 'fortaleza' else 'área de mejora'}", prompt, esquema, TOKENS_PARRAFO, validar)
        return {
            "tipo": tipo,
            "oracion": n,
            "cita": oraciones[n - 1] if n else None,
            "evidencia": evidencia["codigo"],
            "razon": eleccion.get("razon", ""),
            "titulo": obj.get("titulo", "").strip().rstrip("."),
            "parrafo": armar(obj),
            "referentes": [f["id"] for f in fichas],
            "fichas": [{"titulo": f["titulo"], "cita": f["cita"], "concepto": f["concepto"]} for f in fichas],
        }

    # -- E4 -------------------------------------------------------------------

    def sintetizar(self, puntos: list[dict], aviso_extension: str, pedido: str = "") -> dict:
        self.notificar("Escribiendo la síntesis del nivel")
        resumen = "\n".join(
            f"- {'Fortaleza' if p['tipo'] == 'fortaleza' else 'Área de mejora'}: {p['titulo']}. {p['razon']}" for p in puntos
        )
        prompt = prompts.renderizar_archivo(
            "v7/sintesis.txt",
            puntos=resumen,
            aviso_extension=aviso_extension,
            instrucciones=self.instrucciones + (f"\nAjuste pedido por el docente: {pedido}" if pedido else ""),
        )
        esquema = _objeto({"afirmacion": {"type": "integer", "enum": [1, 2, 3]}, **_texto("sintesis")})

        def validar(obj: dict) -> list[str]:
            errores = self._errores_de_fuentes(obj.get("sintesis", ""))
            if obj.get("afirmacion") not in (1, 2, 3):
                errores.append("La afirmación debe ser 1, 2 o 3.")
            # minimo 80: en la comparacion del 15-oct salio entre 39 y 97 palabras
            # en 12 de 15 planes, aunque se pedian 120-160
            if not 80 <= palabras(obj.get("sintesis", "")) <= 190:
                errores.append(
                    f"La síntesis tiene {palabras(obj.get('sintesis', ''))} palabras; deben ser entre 120 y 160: "
                    "escribe cinco o seis oraciones completas."
                )
            if "«" in obj.get("sintesis", ""):
                errores.append("Sin comillas « » en la síntesis.")
            # En la segunda prueba dijo "extension insuficiente" de un texto de 158 palabras.
            if aviso_extension.startswith("SUFICIENTE") and re.search(r"insuficiente|provisional", obj.get("sintesis", ""), re.I):
                errores.append("El texto tiene extensión SUFICIENTE: no digas que es insuficiente ni que el diagnóstico es provisional.")
            return errores

        return self._pedir("Síntesis del nivel", prompt, esquema, TOKENS_SINTESIS, validar)

    def valorar_escritura(self, oraciones: list[str], datos: dict) -> dict:
        self.notificar("Valorando la escritura")
        texto_datos = (
            f"Palabras: {datos['palabras']}. Oraciones: {datos['oraciones']}. Párrafos: {datos['parrafos']}. "
            f"Palabras por oración (promedio): {datos['palabras_por_oracion']}. "
            f"Conectores que usa: {', '.join(datos['conectores']) or 'ninguno de la lista revisada'}."
        )
        prompt = prompts.renderizar_archivo("v7/escritura.txt", datos=texto_datos, oraciones=self._numeradas(oraciones))
        esquema = _objeto({**_texto("valoracion"), "oracion_ejemplo": {"type": "integer"}})

        def validar(obj: dict) -> list[str]:
            v = obj.get("valoracion", "")
            errores = self._errores_de_fuentes(v)
            if not 80 <= palabras(v) <= 150:
                errores.append(f"La valoración tiene {palabras(v)} palabras; deben ser entre 100 y 130.")
            if datos["conectores"] and re.search(r"(carece|sin|no usa|faltan?|ausencia)( de)? (los |el uso de )?conectores", v, re.I):
                errores.append(f"El texto sí usa conectores ({', '.join(datos['conectores'])}); no digas que carece de ellos.")
            if obj.get("oracion_ejemplo") not in self.elegibles(oraciones):
                errores.append(f"oracion_ejemplo debe ser un número de 1 a {len(oraciones)}.")
            if "«" in v:
                errores.append("Sin comillas « » en la valoración.")
            return errores

        return self._pedir("Valoración de la escritura", prompt, esquema, TOKENS_SINTESIS, validar)

    # -- E5 + E6 --------------------------------------------------------------

    def semana_de_reescritura(self, numero: int, areas: list[dict]) -> dict:
        titulos = "; ".join(a["titulo"].lower() for a in areas) or "las áreas de mejora del diagnóstico"
        return {
            "numero": numero,
            "fase": FASES["reescritura"],
            "titulo": "Reescritura del texto original y autoevaluación",
            "afirmacion": 3,
            "referente_men": "DBA 8",
            "proposito": (
                "Integrar lo trabajado en las semanas anteriores revisando el propio texto, de modo que las "
                "observaciones del estudiante se conviertan en argumentos desarrollados. La revisión forma parte "
                "del proceso de escritura y no es solo una corrección final (Flower y Hayes, 1981); esta actividad "
                "corresponde a los procedimientos sistemáticos de corrección del DBA 8 (MEN, 2016)."
            ),
            "pasos": [
                f"Releer la primera versión e identificar en ella las áreas de mejora trabajadas: {titulos}.",
                "Planificar la segunda versión: anotar qué cambiar en cada párrafo y por qué.",
                "Escribir la segunda versión del texto.",
                "Autoevaluarse comparando ambas versiones con los criterios de claridad, exactitud y relevancia (Paul y Elder, 2003).",
                "Escribir un párrafo breve que explique qué cambió y por qué.",
            ],
            "material": "La primera versión del texto y una lista de chequeo construida con el docente a partir de las áreas de mejora.",
            "producto": "Segunda versión del texto y párrafo de autoevaluación.",
            "criterio_logro": "La segunda versión muestra avances en las áreas de mejora y el estudiante identifica por sí mismo al menos dos cambios.",
            "ayuda": "Trabajar un párrafo a la vez, con preguntas guía del docente.",
        }

    def desarrollar_semana(self, guia: dict, total: int, areas: list[dict], obras: list[dict], previas: list[dict], pedido: str = "") -> dict:
        numero = guia["numero"]
        if guia["tipo"] == "reescritura":
            return self.semana_de_reescritura(numero, areas)
        self.notificar(f"Diseñando la semana {numero} de {total}")
        aprobadas: list[dict] = []
        if guia["tipo"] == "area":
            a = areas[guia["area"]]
            texto_area = f"Área de mejora {guia['area'] + 1}: {a['titulo']}.\n{a['parrafo']}"
            fichas = a.get("fichas") or []
            aprobadas = self.buscar_actividades(a.get("evidencia"), f"{a['titulo']}. {a['parrafo']}", 2)
        else:
            texto_area = "Integración de las áreas de mejora:\n" + "\n".join(f"- {a['titulo']}: {a['razon']}" for a in areas)
            fichas = [f for a in areas for f in (a.get("fichas") or [])[:1]]
        titulos_catalogo = [metricas.normalizar(o["titulo"]) for o in obras]
        prompt = prompts.renderizar_archivo(
            "v7/semana.txt",
            total_semanas=str(total),
            numero=str(numero),
            fase=FASES[guia["fase"]],
            area=texto_area,
            referentes_teoricos="\n".join(f"- {f['titulo']} {f['cita']}: {f['concepto']}" for f in fichas) or "(ninguno)",
            referentes_men=self.referentes_men,
            semanas_previas="\n".join(f"- Semana {s['numero']}: {s['titulo']}" for s in previas) or "(ninguna)",
            actividades_aprobadas="\n".join(
                f"- {x['titulo']} ({x.get('fase') or ''}). Propósito: {x.get('proposito') or ''} "
                f"Pasos: {' '.join(x.get('pasos') or [])} Material: {x.get('material') or ''}"
                for x in aprobadas
            ) or "(todavía no hay actividades aprobadas para esta área)",
            instrucciones=self.instrucciones + (f"\nAjuste pedido por el docente para esta semana: {pedido}" if pedido else ""),
        )
        esquema = _objeto(
            {
                **_texto("titulo", "referente_men", "proposito", "material", "producto", "criterio_logro", "ayuda"),
                "afirmacion": {"type": "integer", "enum": [1, 2, 3]},
                "pasos": {"type": "array", "items": {"type": "string"}, "minItems": 3, "maxItems": 5},
            }
        )
        titulos_previos = {metricas.normalizar(s["titulo"]) for s in previas}
        titulos_aprobados = {metricas.normalizar(x["titulo"]) for x in aprobadas}
        tejas_aprobadas = set().union(*(_tejas(" ".join(x.get("pasos") or [])) for x in aprobadas)) if aprobadas else set()

        def validar(obj: dict) -> list[str]:
            # Los pasos tambien: en la verificacion del 16-oct el modelo cito ahi
            # «(referente teórico: Weston, 2006)», copiando el rotulo del prompt.
            pasos = " ".join(str(p) for p in obj.get("pasos") or [])
            errores = self._errores_de_fuentes(
                " ".join(str(obj.get(k, "")) for k in ("proposito", "referente_men", "material")) + " " + pasos
            )
            ref = obj.get("referente_men", "")
            if not (metricas._DBA_CITADO.search(ref) or metricas._ESTANDAR_CITADO.search(ref)):
                errores.append("referente_men debe ser el nombre exacto de un referente, p. ej. «DBA 6» o «Estándar de Producción textual».")
            if not 3 <= len(obj.get("pasos") or []) <= 5:
                errores.append("Deben ser de 3 a 5 pasos.")
            # Solo tipos de texto: en la primera prueba el modelo propuso una obra
            # del catalogo y le invento un contenido que no tiene.
            material = obj.get("material", "")
            material_n = metricas.normalizar(material)
            if "«" in material or '"' in material or any(t in material_n for t in titulos_catalogo):
                errores.append("El material debe ser un tipo de texto, sin títulos de libros ni de artículos.")
            if metricas.normalizar(obj.get("titulo", "")) in titulos_previos:
                errores.append("La actividad repite el título de una semana anterior; diseña otra.")
            # Referencia, no plantilla: con v4, el modelo copiaba las
            # actividades de su ejemplo (docs/06).
            if metricas.normalizar(obj.get("titulo", "")) in titulos_aprobados or (_tejas(pasos) & tejas_aprobadas):
                errores.append("Copiaste una actividad aprobada: úsala como referencia, pero diseña una actividad nueva.")
            if not obj.get("proposito") or not obj.get("criterio_logro"):
                errores.append("Faltan el propósito o el criterio de logro.")
            return errores

        obj = self._pedir(f"Semana {numero}", prompt, esquema, TOKENS_SEMANA, validar)
        return {
            "numero": numero,
            "fase": FASES[guia["fase"]],
            # De que planes aprobados se tomo referencia (para medir el uso del banco)
            "inspirada_en": [x.get("identificador") for x in aprobadas],
            **{k: obj.get(k) for k in ("titulo", "afirmacion", "referente_men", "proposito", "pasos", "material", "producto", "criterio_logro", "ayuda")},
        }

    def disenar_semanas(self, n_semanas: int, areas: list[dict], obras: list[dict], pedido: str = "") -> list[dict]:
        guias = distribuir_semanas(n_semanas, len(areas))
        semanas: list[dict] = []
        for guia in guias:
            semanas.append(self.desarrollar_semana(guia, len(guias), areas, obras, semanas, pedido))
        return semanas

    # -- E7 + E8 --------------------------------------------------------------

    def curar_lecturas(self, areas: list[dict], obras: list[dict], pedido: str = "") -> list[dict]:
        self.notificar("Eligiendo las lecturas recomendadas")
        if not obras:
            return []
        prompt = prompts.renderizar_archivo(
            "v7/lecturas.txt",
            areas="\n".join(f"- {a['titulo']}: {a['razon']}" for a in areas),
            catalogo="\n".join(f"[{i}] {o['linea']}" for i, o in enumerate(obras, start=1)),
            instrucciones=self.instrucciones + (f"\nAjuste pedido por el docente: {pedido}" if pedido else ""),
        )
        item = _objeto({"obra": {"type": "integer"}, **_texto("razon")})
        esquema = _objeto({"lecturas": {"type": "array", "items": item, "minItems": 2, "maxItems": 3}})

        def validar(obj: dict) -> list[str]:
            errores, elegidas = [], [l.get("obra") for l in obj.get("lecturas") or []]
            if not 2 <= len(elegidas) <= 3:
                errores.append("Elige de 2 a 3 obras.")
            if any(not (isinstance(o, int) and 1 <= o <= len(obras)) for o in elegidas):
                errores.append(f"Cada obra debe ser un número de 1 a {len(obras)}.")
            if len(set(elegidas)) != len(elegidas):
                errores.append("No repitas obras.")
            for l in obj.get("lecturas") or []:
                if not 25 <= palabras(l.get("razon", "")) <= 100:
                    errores.append("Cada razón debe tener entre 50 y 70 palabras.")
                    break
            errores += [f"Citaste {f}; las lecturas no llevan citas." for f in metricas.fuentes_no_permitidas(json.dumps(obj, ensure_ascii=False))]
            return errores

        obj = self._pedir("Lecturas recomendadas", prompt, esquema, TOKENS_LECTURAS, validar)
        resultado = []
        for l in obj.get("lecturas") or []:
            o = l.get("obra")
            if isinstance(o, int) and 1 <= o <= len(obras) and all(r["titulo"] != obras[o - 1]["titulo"] for r in resultado):
                resultado.append({"titulo": obras[o - 1]["titulo"], "autor": obras[o - 1]["autor"], "razon": l.get("razon", "").strip()})
        return resultado

    def escribir_mensaje(self, fortalezas: list[dict], areas: list[dict], semanas: list[dict], pedido: str = "") -> str:
        self.notificar("Escribiendo el mensaje para el estudiante")
        prompt = prompts.renderizar_archivo(
            "v7/mensaje.txt",
            fortaleza=f"{fortalezas[0]['titulo']}: {fortalezas[0]['razon']}" if fortalezas else "(sin fortaleza identificada)",
            area=f"{areas[0]['titulo']}: {areas[0]['razon']}" if areas else "(sin área identificada)",
            semanas="\n".join(f"- Semana {s['numero']}: {s['titulo']}" for s in semanas[:2]),
            instrucciones=self.instrucciones + (f"\nAjuste pedido por el docente: {pedido}" if pedido else ""),
        )

        def validar(obj: dict) -> list[str]:
            m = obj.get("mensaje", "")
            errores = []
            if not 40 <= palabras(m) <= 125:
                errores.append(f"El mensaje tiene {palabras(m)} palabras; deben ser entre 60 y 120.")
            if metricas._CITA_BIBLIOGRAFICA.search(m):
                errores.append("El mensaje no lleva citas bibliográficas.")
            return errores

        return self._pedir("Mensaje al estudiante", prompt, _objeto(_texto("mensaje")), TOKENS_MENSAJE, validar).get("mensaje", "").strip()

    # -- E9 -------------------------------------------------------------------

    @staticmethod
    def ensamblar(a: dict) -> str:
        fortalezas = [p for p in a["puntos"] if p["tipo"] == "fortaleza"]
        areas = [p for p in a["puntos"] if p["tipo"] == "area"]
        tipo = (a.get("tipo_produccion") or {}).get("tipo")
        partes = ["### 1. Diagnóstico", ""]
        if tipo:
            partes += [f"*Tipo de producción detectado: {tipo_produccion.NOMBRES[tipo]}.*", ""]
        partes += ["**Síntesis del nivel**", a["sintesis"], ""]
        if a.get("afirmacion") in NIVELES:
            # El docente puede confirmar el nivel (decision del 17-oct-2026).
            partes += [
                f"*Nivel propuesto: {NIVELES[a['afirmacion']]} (afirmación {a['afirmacion']}). Si no coincide con tu "
                "criterio, escribe en el chat el nivel correcto; al aprobar el plan, lo confirmas.*",
                "",
            ]
        partes += ["**Fortalezas**", ""]
        if not fortalezas:
            partes += ["El texto no tiene una oración con extensión suficiente para sustentar una fortaleza con evidencia.", ""]
        for i, p in enumerate(fortalezas, start=1):
            partes += [f"#### Fortaleza {i}: {p['titulo']}"] + ([f"«{p['cita']}»"] if p["cita"] else []) + [p["parrafo"], ""]
        partes += ["**Áreas de mejora**", ""]
        for i, p in enumerate(areas, start=1):
            partes += [f"#### Área de mejora {i}: {p['titulo']}"] + ([f"«{p['cita']}»"] if p["cita"] else []) + [p["parrafo"], ""]
        partes += ["**Valoración de la escritura**", a["escritura"]]
        if a.get("ejemplo_escritura"):
            partes += ["", f"Ejemplo del texto: «{a['ejemplo_escritura']}»"]

        partes += ["", "### 2. Plan de trabajo", "", "| Semana | Actividad | Para qué (ICFES y MEN) | Cómo se sabe que funcionó |", "|---|---|---|---|"]
        for s in a["semanas"]:
            celda = lambda t: str(t or "").replace("|", "/").replace("\n", " ")
            partes.append(f"| {s['numero']} | {celda(s['titulo'])} | Afirmación {s['afirmacion']}. {celda(s['referente_men'])} | {celda(s['criterio_logro'])} |")
        for s in a["semanas"]:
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

        partes += ["", "### 3. Lecturas recomendadas"]
        partes += [f"- «{l['titulo']}», {l['autor']} — {l['razon']}" for l in a["lecturas"]] or [
            "- Ninguna obra del catálogo encajó; el docente puede elegir un texto de opinión breve."
        ]

        # Referencias completas de todo lo citado, antes del mensaje (que no lleva citas)
        texto_hasta_aqui = "\n".join(partes)
        completas = {**REFERENCIAS_OFICIALES, **referencias_completas()}
        citadas = sorted({completas[c] for c in completas if c in texto_hasta_aqui})
        if citadas:
            # Parrafos sin vineta (como en APA): una vineta con un titulo en
            # cursiva dentro de la seccion de lecturas se confundiria con una
            # lectura recomendada fuera del catalogo.
            partes += ["", "**Referencias**", ""] + [p for r in citadas for p in (r, "")]

        partes += ["", "### 4. Para el estudiante", a["mensaje"]]
        return "\n".join(partes).strip() + "\n"

    # -- todo ------------------------------------------------------------------

    def ejecutar(self, texto: str, oraciones: list[str], catalogo_seleccionado: str, n_semanas: int = SEMANAS_DEFAULT) -> dict:
        from lectura_critica.agents.nodes.generar_plan import aviso_extension

        if not oraciones:
            raise ErrorCadena("El documento no tiene oraciones para analizar.")
        aviso = aviso_extension(texto)
        deteccion = tipo_produccion.detectar(texto)
        self.tipo_produccion = deteccion["tipo"]
        datos = self.analizar(texto, oraciones)
        seleccion = self.seleccionar(oraciones, aviso)

        puntos: list[dict] = []
        elegidas = [("fortaleza", e) for e in seleccion.get("fortalezas") or []] + [("area", e) for e in seleccion.get("areas") or []]
        for i, (tipo, eleccion) in enumerate(elegidas, start=1):
            self.notificar(f"Escribiendo el análisis {i} de {len(elegidas)} ({'fortaleza' if tipo == 'fortaleza' else 'área de mejora'})")
            puntos.append(self.redactar_punto(tipo, eleccion, oraciones, puntos))

        sintesis = self.sintetizar(puntos, aviso)
        escritura = self.valorar_escritura(oraciones, datos)
        obras = obras_del_catalogo(catalogo_seleccionado)
        areas = [p for p in puntos if p["tipo"] == "area"]
        semanas = self.disenar_semanas(n_semanas, areas, obras)
        lecturas = self.curar_lecturas(areas, obras)
        mensaje = self.escribir_mensaje([p for p in puntos if p["tipo"] == "fortaleza"], areas, semanas)

        ejemplo = escritura.get("oracion_ejemplo")
        artefactos = {
            "n_semanas": len(semanas),
            "oraciones": oraciones,
            "texto": texto,
            "catalogo": catalogo_seleccionado,
            "datos": datos,
            "aviso_extension": aviso,
            "puntos": puntos,
            "sintesis": sintesis.get("sintesis", "").strip(),
            "afirmacion": sintesis.get("afirmacion"),
            "escritura": escritura.get("valoracion", "").strip(),
            "ejemplo_escritura": oraciones[ejemplo - 1] if ejemplo in self.elegibles(oraciones) else None,
            "semanas": semanas,
            "lecturas": lecturas,
            "mensaje": mensaje,
            "instrucciones": self.instrucciones,
            "tipo_produccion": deteccion,
        }
        return {"plan": self.ensamblar(artefactos), "artefactos": artefactos, "pendientes": list(self.pendientes)}


# ------------------------------------------------------- ajustes desde el chat
#
# Desde el 17-oct-2026 los pedidos del chat los atiende G2
# (agents/conversacion.py). Estos patrones eran el enrutador anterior: se
# conservan como linea base de la evaluacion del interprete
# (conversacion.operacion_por_patrones) y _N_SEMANAS para semanas_pedidas.

_N_SEMANAS = re.compile(r"(?<!\w)(\d{1,2})\s*semanas(?!\w)", re.IGNORECASE)
_SEMANA = re.compile(r"(?<!\w)semana\s*(\d{1,2})(?!\w)", re.IGNORECASE)
_PUNTO = re.compile(r"(?<!\w)(fortaleza|[aá]rea(?: de mejora)?)\s*(\d)(?!\w)", re.IGNORECASE)
_LECTURAS = re.compile(r"(?<!\w)(lecturas?|libros?|obras?)(?!\w)", re.IGNORECASE)
_MENSAJE = re.compile(r"(?<!\w)(mensaje|para el estudiante)(?!\w)", re.IGNORECASE)
_SINTESIS = re.compile(r"(?<!\w)(s[ií]ntesis|nivel)(?!\w)", re.IGNORECASE)


def semanas_pedidas(texto: str) -> int | None:
    """"hazlo de 10 semanas" -> 10. None si el texto no pide un numero de semanas."""
    m = _N_SEMANAS.search(texto or "")
    return int(m.group(1)) if m else None
