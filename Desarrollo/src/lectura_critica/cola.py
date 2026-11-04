"""Cola de documentos: el docente sube varios a la vez y un trabajador
aparte (scripts/trabajador_cola.py) genera los planes de a uno.

Por que de a uno: Ollama corre en el mismo equipo, y dos planes a la vez
no terminan antes; cada uno va a mitad de velocidad.

Reparto de responsabilidades:
- La app (frontend/app.py) encola: guarda el documento CIFRADO en disco y
  crea un trabajo por documento. Tambien ENTREGA: muestra en el mismo chat
  los planes terminados, en orden.
- El trabajador procesa: toma el siguiente pendiente, corre el grafo y
  guarda el resultado cifrado y el diagnostico estructurado. No toca las
  tablas internas de Chainlit (cambian entre versiones); solo esta tabla.

Asi la cola sigue aunque el docente cierre el navegador o la app: lo que
termine mientras no esta se le entrega al volver a abrir la conversacion.

Todas las funciones reciben un cursor de psycopg2; quien llama hace commit.
"""

import json
import re
import statistics
from datetime import datetime, timedelta, timezone

from lectura_critica.cifrado import cifrar_bytes, descifrar_bytes

# Estimado por plan mientras no hay historia con ese modelo. Decision del
# 16-oct-2026: 40 min (lo medido con v7 fue de 18 a 33 min), para no
# prometer menos de lo que tarda.
DURACION_POR_DEFECTO_SEGUNDOS = 40 * 60
# Informe grupal (fase 3): una sintesis y 4 semanas de plan de aula.
DURACION_INFORME_POR_DEFECTO_SEGUNDOS = 20 * 60
# Mediana de los ultimos planes terminados con el mismo modelo, solo si hay
# al menos 3: con uno o dos, un caso muy corto (17 min en la prueba del
# 16-oct) bajaria el estimado de todos.
MUESTRA_PARA_ESTIMAR = 10
MUESTRA_MINIMA = 3
# Lo minimo que se estima que le falta al plan en curso, aunque ya se haya
# pasado del estimado: nunca se muestra "listo hace 5 min".
MINIMO_RESTANTE_SEGUNDOS = 2 * 60
# Si el trabajador no da senales en este tiempo, la app avisa que no corre.
LATIDO_VENCIDO_SEGUNDOS = 90
SIN_GRUPO = "SG"

ESTADOS_TERMINADOS = ("listo", "error", "cancelado")

ESQUEMA_SQL = """
CREATE TABLE IF NOT EXISTS trabajos (
    id                      SERIAL PRIMARY KEY,
    thread_id               VARCHAR(64) NOT NULL,
    docente                 VARCHAR(50) NOT NULL,
    grupo                   VARCHAR(10) NOT NULL,
    consecutivo             INTEGER NOT NULL,
    -- el nombre del archivo suele traer el nombre del estudiante
    nombre_archivo_cifrado  BYTEA NOT NULL,
    ruta_archivo            TEXT,
    extension               VARCHAR(10) NOT NULL,
    codigo_estudiante       VARCHAR(30) NOT NULL,
    modelo                  VARCHAR(100) NOT NULL,
    -- instrucciones del docente, proveedor, semanas, prompt propio
    parametros_cifrados     BYTEA NOT NULL,
    estado                  VARCHAR(12) NOT NULL DEFAULT 'pendiente'
                            CHECK (estado IN ('pendiente', 'en_curso', 'listo', 'error', 'cancelado')),
    etapa                   TEXT,
    error                   TEXT,
    resultado_cifrado       BYTEA,
    creado_en               TIMESTAMPTZ NOT NULL DEFAULT now(),
    iniciado_en             TIMESTAMPTZ,
    terminado_en            TIMESTAMPTZ,
    entregado_en            TIMESTAMPTZ,
    UNIQUE (grupo, consecutivo)
);
CREATE INDEX IF NOT EXISTS idx_trabajos_estado ON trabajos(estado, id);
CREATE INDEX IF NOT EXISTS idx_trabajos_thread ON trabajos(thread_id, id);

-- Diagnostico estructurado de cada plan: base del analisis grupal. Solo
-- codigos del marco ICFES, sin texto del estudiante, por eso va en claro
-- y se puede contar con SQL.
CREATE TABLE IF NOT EXISTS diagnosticos (
    id_trabajo              INTEGER PRIMARY KEY REFERENCES trabajos(id),
    grupo                   VARCHAR(10) NOT NULL,
    identificador           VARCHAR(20) NOT NULL,
    fecha                   TIMESTAMPTZ NOT NULL DEFAULT now(),
    proveedor               VARCHAR(20) NOT NULL,
    modelo                  VARCHAR(100) NOT NULL,
    afirmacion              SMALLINT,
    evidencias_fortalezas   TEXT[] NOT NULL,
    evidencias_areas        TEXT[] NOT NULL,
    semanas                 SMALLINT,
    palabras_texto          INTEGER
);
CREATE INDEX IF NOT EXISTS idx_diagnosticos_grupo ON diagnosticos(grupo, fecha);

-- Fase 2 (17-oct-2026): el docente tiene la ultima palabra. Lo que ajusta
-- en el diagnostico queda marcado, y solo los planes que APRUEBA alimentan
-- el conocimiento del agente (fase 4).
ALTER TABLE trabajos ADD COLUMN IF NOT EXISTS aprobado_en TIMESTAMPTZ;
ALTER TABLE diagnosticos ADD COLUMN IF NOT EXISTS ajustado_por_docente BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE diagnosticos ADD COLUMN IF NOT EXISTS aprobado BOOLEAN NOT NULL DEFAULT FALSE;

-- Fase 3 (17-oct-2026): ademas de documentos, la cola atiende informes
-- grupales (lectura_critica/agents/analisis_grupal.py).
ALTER TABLE trabajos ADD COLUMN IF NOT EXISTS tipo VARCHAR(12) NOT NULL DEFAULT 'documento';

-- Fase 4 (17-oct-2026): cuando se indexaron en el banco de actividades
-- aprobadas (rag/actividades.py) las semanas de este trabajo.
ALTER TABLE trabajos ADD COLUMN IF NOT EXISTS actividades_indexadas_en TIMESTAMPTZ;

-- Reintentos ante errores pasajeros (17-oct-2026): ver reintentar().
ALTER TABLE trabajos ADD COLUMN IF NOT EXISTS intentos SMALLINT NOT NULL DEFAULT 0;

CREATE TABLE IF NOT EXISTS trabajador_latido (
    id      SMALLINT PRIMARY KEY CHECK (id = 1),
    latido  TIMESTAMPTZ NOT NULL
);
"""


def asegurar_tablas(cur) -> None:
    """Idempotente: las bases ya creadas (la del equipo de desarrollo, la que
    se lleva al colegio con importar_datos.ps1) no pasan por schema.sql."""
    cur.execute(ESQUEMA_SQL)


# ------------------------------------------------------------------ grupo

# "GRUPO 10A", "grupo 10 a", "Curso: 9-2", "grupo 11°B"
_GRUPO = re.compile(r"\b(?:grupo|curso)\s*[:#]?\s*(\d{1,2})\s*[°º]?\s*-?\s*([A-Za-z]|\d{1,2})\b", re.IGNORECASE)
IDENTIFICADOR = re.compile(r"\b(\d{1,2}(?:[A-Z]|-\d{1,2})|SG|INF)-(\d{2,})\b", re.IGNORECASE)
# Los informes grupales se numeran aparte: INF-01, INF-02...
GRUPO_INFORMES = "INF"


def interpretar_grupo(texto: str) -> tuple[str | None, str]:
    """(grupo normalizado o None, texto sin la mencion del grupo).
    Sirve para cualquier grado de 0 (transicion) a 11: 10A, 11B, 9-2."""
    m = _GRUPO.search(texto or "")
    if not m or not 0 <= int(m.group(1)) <= 11:
        return None, (texto or "").strip()
    grado, seccion = int(m.group(1)), m.group(2)
    grupo = f"{grado}{seccion.upper()}" if seccion.isalpha() else f"{grado}-{int(seccion)}"
    return grupo, (texto[: m.start()] + texto[m.end() :]).strip()


def identificador(grupo: str, consecutivo: int) -> str:
    return f"{grupo}-{consecutivo:02d}"


def buscar_identificador(texto: str) -> str | None:
    m = IDENTIFICADOR.search(texto or "")
    return f"{m.group(1).upper()}-{m.group(2)}" if m else None


# --------------------------------------------------------------- cifrado


def _cifrar(valor) -> bytes:
    return cifrar_bytes(json.dumps(valor, ensure_ascii=False, default=str).encode("utf-8"))


def _descifrar(datos) -> object:
    return json.loads(descifrar_bytes(bytes(datos)).decode("utf-8"))


# ------------------------------------------------------------ la app encola


def encolar(
    cur,
    *,
    thread_id: str,
    docente: str,
    grupo: str,
    nombre_archivo: str,
    ruta_archivo: str,
    extension: str,
    codigo_estudiante: str,
    modelo: str,
    parametros: dict,
    tipo: str = "documento",
) -> dict:
    # Dos docentes pueden subir del mismo grupo a la vez: el candado por
    # grupo evita que ambos tomen el mismo consecutivo.
    cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (grupo,))
    cur.execute("SELECT COALESCE(MAX(consecutivo), 0) + 1 FROM trabajos WHERE grupo = %s", (grupo,))
    consecutivo = cur.fetchone()[0]
    cur.execute(
        """INSERT INTO trabajos (thread_id, docente, grupo, consecutivo, nombre_archivo_cifrado, ruta_archivo,
                                 extension, codigo_estudiante, modelo, parametros_cifrados, tipo)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (
            thread_id, docente, grupo, consecutivo, _cifrar(nombre_archivo), ruta_archivo,
            extension, codigo_estudiante, modelo, _cifrar(parametros), tipo,
        ),
    )
    return {"id": cur.fetchone()[0], "identificador": identificador(grupo, consecutivo)}


def encolar_informe(cur, *, thread_id: str, docente: str, nombre: str, modelo: str, parametros: dict) -> dict:
    """Un informe grupal (fase 3) va por la misma cola que los documentos:
    sigue con el navegador cerrado y no compite con ellos por Ollama."""
    return encolar(
        cur, thread_id=thread_id, docente=docente, grupo=GRUPO_INFORMES, nombre_archivo=f"Informe {nombre}",
        ruta_archivo=None, extension="", codigo_estudiante="INFORME", modelo=modelo, parametros=parametros,
        tipo="informe",
    )


def cancelar(cur, thread_id: str, ident: str | None = None) -> list[dict]:
    """Solo los que aun no empezaron. Devuelve el identificador y la ruta del
    archivo cifrado de cada uno, para que quien llama lo borre."""
    filtro, valores = "", [thread_id]
    if ident:
        grupo, _, numero = ident.rpartition("-")
        filtro, valores = " AND grupo = %s AND consecutivo = %s", [thread_id, grupo, int(numero)]
    cur.execute(
        f"""UPDATE trabajos SET estado = 'cancelado', terminado_en = now(), entregado_en = now()
            WHERE thread_id = %s AND estado = 'pendiente'{filtro}
            RETURNING grupo, consecutivo, ruta_archivo""",
        valores,
    )
    return [{"identificador": identificador(g, c), "ruta_archivo": r} for g, c, r in cur.fetchall()]


# ------------------------------------------------------ el trabajador procesa


def latir(cur) -> None:
    cur.execute(
        "INSERT INTO trabajador_latido (id, latido) VALUES (1, now()) ON CONFLICT (id) DO UPDATE SET latido = now()"
    )


def trabajador_activo(cur) -> bool:
    cur.execute("SELECT latido > now() - make_interval(secs => %s) FROM trabajador_latido WHERE id = 1",
                (LATIDO_VENCIDO_SEGUNDOS,))
    fila = cur.fetchone()
    return bool(fila and fila[0])


def recuperar_interrumpidos(cur) -> int:
    """Un plan que estaba en curso cuando se apago el equipo se rehace desde
    cero; los demas siguen intactos."""
    cur.execute("UPDATE trabajos SET estado = 'pendiente', iniciado_en = NULL, etapa = NULL WHERE estado = 'en_curso'")
    return cur.rowcount


def tomar_siguiente(cur) -> dict | None:
    cur.execute(
        """UPDATE trabajos SET estado = 'en_curso', iniciado_en = now(), etapa = 'Empezando'
           WHERE id = (SELECT id FROM trabajos WHERE estado = 'pendiente' ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED)
           RETURNING id, grupo, consecutivo, nombre_archivo_cifrado, ruta_archivo, extension, codigo_estudiante,
                     modelo, parametros_cifrados, intentos, tipo"""
    )
    fila = cur.fetchone()
    if fila is None:
        return None
    id_, grupo, consecutivo, nombre, ruta, extension, codigo, modelo, parametros, intentos, tipo = fila
    return {
        "id": id_,
        "grupo": grupo,
        "identificador": identificador(grupo, consecutivo),
        "nombre_archivo": _descifrar(nombre),
        "ruta_archivo": ruta,
        "extension": extension,
        "codigo_estudiante": codigo,
        "modelo": modelo,
        "parametros": _descifrar(parametros),
        "intentos": intentos,
        "tipo": tipo,
    }


def registrar_etapa(cur, id_trabajo: int, etapa: str) -> None:
    cur.execute("UPDATE trabajos SET etapa = %s WHERE id = %s", (etapa[:200], id_trabajo))


def terminar(cur, trabajo: dict, resultado: dict, diagnostico: dict | None) -> None:
    cur.execute(
        """UPDATE trabajos SET estado = 'listo', terminado_en = now(), etapa = NULL, resultado_cifrado = %s,
                               ruta_archivo = NULL
           WHERE id = %s""",
        (_cifrar(resultado), trabajo["id"]),
    )
    if diagnostico:
        cur.execute(
            """INSERT INTO diagnosticos (id_trabajo, grupo, identificador, proveedor, modelo, afirmacion,
                                         evidencias_fortalezas, evidencias_areas, semanas, palabras_texto)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
               ON CONFLICT (id_trabajo) DO NOTHING""",
            (
                trabajo["id"], trabajo["grupo"], trabajo["identificador"], diagnostico["proveedor"],
                diagnostico["modelo"], diagnostico["afirmacion"], diagnostico["evidencias_fortalezas"],
                diagnostico["evidencias_areas"], diagnostico["semanas"], diagnostico["palabras_texto"],
            ),
        )


def reintentar(cur, id_trabajo: int, motivo: str) -> None:
    """Un error pasajero (tiempo de espera, Ollama reiniciado): el trabajo
    vuelve a la cola en su mismo lugar, con su documento, y se rehace desde
    cero. Quien llama decide si quedan intentos."""
    cur.execute(
        """UPDATE trabajos SET estado = 'pendiente', iniciado_en = NULL, etapa = NULL, intentos = intentos + 1,
                               error = %s
           WHERE id = %s""",
        (motivo[:500], id_trabajo),
    )


def fallar(cur, id_trabajo: int, mensaje: str) -> None:
    cur.execute(
        """UPDATE trabajos SET estado = 'error', terminado_en = now(), etapa = NULL, error = %s, ruta_archivo = NULL
           WHERE id = %s""",
        (mensaje[:500], id_trabajo),
    )


def diagnostico_de(artefactos: dict | None, proveedor: str, modelo: str) -> dict | None:
    """Del plan v7 a una fila de diagnosticos. None en modo avanzado (prompt
    propio): ese plan no tiene estructura que contar."""
    if not artefactos:
        return None
    puntos = artefactos.get("puntos") or []
    return {
        "proveedor": proveedor,
        "modelo": modelo,
        "afirmacion": artefactos.get("afirmacion"),
        "evidencias_fortalezas": [p["evidencia"] for p in puntos if p.get("tipo") == "fortaleza"],
        "evidencias_areas": [p["evidencia"] for p in puntos if p.get("tipo") == "area"],
        "semanas": artefactos.get("n_semanas"),
        "palabras_texto": len((artefactos.get("texto") or "").split()),
    }


# ------------------------------------------------------------ la app entrega


def por_entregar(cur, thread_id: str) -> list[dict]:
    """Terminados y aun no entregados de esta conversacion, EN ORDEN: se
    detiene en el primero que no ha terminado, para no entregar el 3 antes
    que el 2."""
    cur.execute(
        """SELECT id, grupo, consecutivo, nombre_archivo_cifrado, estado, error, resultado_cifrado,
                  iniciado_en, terminado_en, entregado_en
           FROM trabajos WHERE thread_id = %s AND estado <> 'cancelado' ORDER BY id""",
        (thread_id,),
    )
    listos = []
    for id_, grupo, consecutivo, nombre, estado, error, resultado, inicio, fin, entregado in cur.fetchall():
        if estado not in ESTADOS_TERMINADOS:
            break
        if entregado is not None:
            continue
        listos.append(
            {
                "id": id_,
                "identificador": identificador(grupo, consecutivo),
                "nombre_archivo": _descifrar(nombre),
                "estado": estado,
                "error": error,
                "resultado": _descifrar(resultado) if resultado is not None else None,
                "minutos": round((fin - inicio).total_seconds() / 60) if inicio and fin else None,
            }
        )
    return listos


def reclamar_entrega(cur, id_trabajo: int) -> bool:
    """True solo para quien lo marca primero: si el docente tiene la misma
    conversacion abierta en dos pestanas, el plan se entrega una sola vez."""
    cur.execute("UPDATE trabajos SET entregado_en = now() WHERE id = %s AND entregado_en IS NULL", (id_trabajo,))
    return cur.rowcount == 1


def desmarcar_entrega(cur, id_trabajo: int) -> None:
    """Si mostrarlo fallo, vuelve a quedar por entregar."""
    cur.execute("UPDATE trabajos SET entregado_en = NULL WHERE id = %s", (id_trabajo,))


def actualizar_resultado(cur, id_trabajo: int, cambios: dict) -> None:
    """Guarda un ajuste hecho desde el chat, para que al volver a nombrar el
    plan (o al reabrir la conversacion) se recupere ya ajustado."""
    cur.execute("SELECT resultado_cifrado FROM trabajos WHERE id = %s FOR UPDATE", (id_trabajo,))
    fila = cur.fetchone()
    if fila is None or fila[0] is None:
        return
    resultado = {**_descifrar(fila[0]), **cambios}
    # Una aprobacion vale para la version que el docente vio: si despues
    # ajusta el plan, tiene que volver a aprobarlo.
    cur.execute("UPDATE trabajos SET resultado_cifrado = %s, aprobado_en = NULL WHERE id = %s", (_cifrar(resultado), id_trabajo))
    cur.execute("UPDATE diagnosticos SET aprobado = FALSE WHERE id_trabajo = %s", (id_trabajo,))


def actualizar_diagnostico(cur, id_trabajo: int, diagnostico: dict) -> None:
    """El docente cambio el nivel o la categoria de un punto: el diagnostico
    que cuenta el analisis grupal es el suyo."""
    cur.execute(
        """UPDATE diagnosticos SET afirmacion = %s, evidencias_fortalezas = %s, evidencias_areas = %s, semanas = %s,
                                   ajustado_por_docente = TRUE
           WHERE id_trabajo = %s""",
        (diagnostico["afirmacion"], diagnostico["evidencias_fortalezas"], diagnostico["evidencias_areas"],
         diagnostico["semanas"], id_trabajo),
    )


def aprobar(cur, thread_id: str, ident: str | None = None) -> str | None:
    """Marca como aprobado el plan nombrado o, si no se nombra, el ultimo
    entregado de la conversacion. Devuelve su identificador, o None."""
    # Los informes (INF-01) se aprueban por su identificador: es su plan de aula.
    tipo = "informe" if ident and ident.upper().startswith(GRUPO_INFORMES + "-") else "documento"
    entregado = resultado_entregado(cur, thread_id, ident, tipo)
    if entregado is None:
        return None
    cur.execute("UPDATE trabajos SET aprobado_en = now() WHERE id = %s", (entregado["id"],))
    cur.execute("UPDATE diagnosticos SET aprobado = TRUE WHERE id_trabajo = %s", (entregado["id"],))
    return entregado["identificador"]


def resultado_entregado(cur, thread_id: str, ident: str | None = None, tipo: str = "documento") -> dict | None:
    """El plan sobre el que se aplican los ajustes por chat: el que nombra el
    docente (p. ej. "10A-03") o, si no nombra ninguno, el ultimo entregado."""
    filtro, valores = "", [thread_id]
    if ident:
        grupo, _, numero = ident.rpartition("-")
        filtro, valores = " AND grupo = %s AND consecutivo = %s", [thread_id, grupo, int(numero)]
    cur.execute(
        f"""SELECT id, grupo, consecutivo, resultado_cifrado FROM trabajos
            WHERE thread_id = %s AND estado = 'listo' AND entregado_en IS NOT NULL AND tipo = %s{filtro}
            ORDER BY entregado_en DESC, id DESC LIMIT 1""",
        [valores[0], tipo, *valores[1:]],
    )
    fila = cur.fetchone()
    if fila is None:
        return None
    return {"id": fila[0], "identificador": identificador(fila[1], fila[2]), "resultado": _descifrar(fila[3])}


def por_indexar(cur) -> list[dict]:
    """Trabajos aprobados cuyas actividades aun no estan en el banco."""
    cur.execute(
        """SELECT id, grupo, consecutivo, tipo, resultado_cifrado FROM trabajos
           WHERE estado = 'listo' AND aprobado_en IS NOT NULL AND actividades_indexadas_en IS NULL ORDER BY id"""
    )
    return [{"id": i, "identificador": identificador(g, c), "tipo": t, "resultado": _descifrar(r)}
            for i, g, c, t, r in cur.fetchall()]


def por_desindexar(cur) -> list[int]:
    """Trabajos que perdieron la aprobacion (el docente los ajusto) y cuyas
    actividades siguen en el banco."""
    cur.execute("SELECT id FROM trabajos WHERE aprobado_en IS NULL AND actividades_indexadas_en IS NOT NULL")
    return [i for (i,) in cur.fetchall()]


def marcar_indexadas(cur, id_trabajo: int, indexadas: bool) -> None:
    cur.execute(
        "UPDATE trabajos SET actividades_indexadas_en = CASE WHEN %s THEN now() END WHERE id = %s",
        (indexadas, id_trabajo),
    )


def ultimo_grupo(cur, thread_id: str) -> str | None:
    cur.execute("SELECT grupo FROM trabajos WHERE thread_id = %s AND tipo = 'documento' ORDER BY id DESC LIMIT 1", (thread_id,))
    fila = cur.fetchone()
    return fila[0] if fila else None


# ---------------------------------------------------------- tiempo estimado


def duracion_estimada(cur, modelo: str, tipo: str = "documento") -> float:
    cur.execute(
        """SELECT EXTRACT(EPOCH FROM terminado_en - iniciado_en) FROM trabajos
           WHERE estado = 'listo' AND modelo = %s AND tipo = %s AND iniciado_en IS NOT NULL
           ORDER BY terminado_en DESC LIMIT %s""",
        (modelo, tipo, MUESTRA_PARA_ESTIMAR),
    )
    duraciones = [float(d) for (d,) in cur.fetchall()]
    if len(duraciones) >= MUESTRA_MINIMA:
        return statistics.median(duraciones)
    return DURACION_INFORME_POR_DEFECTO_SEGUNDOS if tipo == "informe" else DURACION_POR_DEFECTO_SEGUNDOS


def estado_de_la_cola(cur, thread_id: str, ahora: datetime | None = None) -> list[dict]:
    """Los trabajos sin terminar de esta conversacion, con la hora estimada
    de inicio y de fin. La cola es una sola para todos los docentes: el
    estimado cuenta tambien los documentos de otros que van adelante."""
    ahora = ahora or datetime.now(timezone.utc)
    cur.execute(
        """SELECT id, thread_id, grupo, consecutivo, nombre_archivo_cifrado, estado, etapa, modelo, iniciado_en, tipo
           FROM trabajos WHERE estado IN ('en_curso', 'pendiente')
           ORDER BY (estado = 'en_curso') DESC, id"""
    )
    filas = cur.fetchall()
    estimados: dict[tuple, float] = {}

    def estimado(modelo: str, tipo: str) -> float:
        if (modelo, tipo) not in estimados:
            estimados[(modelo, tipo)] = duracion_estimada(cur, modelo, tipo)
        return estimados[(modelo, tipo)]

    reloj, resultado = ahora, []
    for id_, thread, grupo, consecutivo, nombre, estado, etapa, modelo, inicio, tipo in filas:
        if estado == "en_curso":
            restante = max(estimado(modelo, tipo) - (ahora - inicio).total_seconds(), MINIMO_RESTANTE_SEGUNDOS)
            empieza, termina = inicio, reloj + timedelta(seconds=restante)
        else:
            empieza, termina = reloj, reloj + timedelta(seconds=estimado(modelo, tipo))
        reloj = termina
        if thread == thread_id:
            resultado.append(
                {
                    "id": id_,
                    "identificador": identificador(grupo, consecutivo),
                    "nombre_archivo": _descifrar(nombre),
                    "estado": estado,
                    "etapa": etapa,
                    "empieza": empieza,
                    "termina": termina,
                }
            )
    return resultado
