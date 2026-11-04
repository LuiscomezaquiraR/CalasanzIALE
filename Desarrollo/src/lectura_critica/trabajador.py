"""Trabajador de la cola de documentos (ver lectura_critica/cola.py): toma
los trabajos pendientes de a uno, corre el grafo de siempre y guarda el
resultado. Se arranca con scripts/trabajador_cola.py, como un proceso
aparte de la app, para que siga trabajando con el navegador o la app
cerrados.
"""

import logging
import tempfile
import threading
import time
from pathlib import Path

from lectura_critica import cola
from lectura_critica.cifrado import leer_archivo
from lectura_critica.config import APRENDIZAJE
from lectura_critica.llm.uso import LimiteTokensExcedido, RespuestaRechazada

_logger = logging.getLogger("lectura_critica.trabajador")

ESPERA_SIN_TRABAJO_SEGUNDOS = 5
# Errores pasajeros: el trabajo vuelve a la cola hasta este total de
# intentos. El 17-oct-2026 dos planes fallaron por un tiempo de espera de
# Qdrant con el equipo saturado, y el docente tuvo que volver a subirlos.
MAX_INTENTOS = 3
ESPERA_ANTES_DE_REINTENTAR_SEGUNDOS = 30
INTERVALO_LATIDO_SEGUNDOS = 30
# Un solo trabajador a la vez: dos procesos no deben tomar trabajos en
# paralelo (compartirian Ollama). Clave arbitraria del candado de PostgreSQL.
CLAVE_CANDADO = 72_100_016

_ETAPAS = {
    "leer_documento": "Documento leído y anonimizado",
    "recuperar_vectorial": "Lecturas del catálogo preseleccionadas",
    "generar_plan": "Plan terminado; guardando",
}


def procesar(trabajo: dict, grafo, avisar_etapa) -> dict:
    """Corre el grafo sobre el documento del trabajo y devuelve lo que la app
    necesita para entregarlo y para los ajustes por chat. El documento se
    descifra a una carpeta temporal solo mientras se lee (Docling necesita un
    archivo con su extension) y se borra al terminar."""
    parametros = trabajo["parametros"]
    with tempfile.TemporaryDirectory(prefix="calasanz_cola_") as carpeta:
        ruta = Path(carpeta) / f"documento{trabajo['extension']}"
        ruta.write_bytes(leer_archivo(trabajo["ruta_archivo"]))
        entrada = {
            **parametros["grafo"],
            "codigo_estudiante": trabajo["codigo_estudiante"],
            "ruta_documento": str(ruta),
        }
        estado = dict(entrada)
        # "custom": el avance de cada agente de la cadena v7 (get_stream_writer).
        for modo, evento in grafo.stream(entrada, stream_mode=["updates", "custom"]):
            if modo == "custom":
                if mensaje := evento.get("progreso"):
                    avisar_etapa(mensaje)
                continue
            for nodo, salida in evento.items():
                estado.update(salida)
                avisar_etapa(_ETAPAS.get(nodo, nodo))

    g = parametros["grafo"]
    return {
        "plan": estado["plan_mejora"],
        "pendientes": estado.get("problemas_pendientes") or [],
        "aviso": parametros.get("aviso", ""),
        "plan_v7": estado.get("plan_v7"),
        "proveedor": g["proveedor"],
        "modelo": g["modelo"],
        # lo que _refinar necesita para ajustar este plan desde el chat
        "estado_refinamiento": {
            "texto_documento": estado["texto_documento"],
            "componente": g["componente"],
            "ejemplos_similares": estado.get("ejemplos_similares") or [],
            "catalogo_seleccionado": estado.get("catalogo_seleccionado") or "",
            "version_prompt": g["version_prompt"],
        },
        "oraciones_documento": estado.get("oraciones_documento") or [],
    }


def es_pasajero(e: Exception) -> bool:
    """Fallas del entorno, no del documento: reintentar puede funcionar.
    Se reconocen por nombre para no importar aqui httpx, requests ni el
    cliente de Qdrant."""
    if isinstance(e, (LimiteTokensExcedido, RespuestaRechazada)):
        return False
    nombres = {c.__name__ for c in type(e).__mro__}
    if nombres & {"TimeoutException", "ReadTimeout", "ConnectTimeout", "ConnectError", "ConnectionError",
                   "Timeout", "ResponseHandlingException", "TimeoutError", "ConnectionResetError"}:
        return True
    # El runner de Ollama se reinicio a mitad de una llamada (17-oct-2026:
    # "use of closed network connection").
    return isinstance(e, RuntimeError) and str(e).startswith("Ollama:")


def procesar_informe(trabajo: dict, conn, avisar_etapa) -> dict:
    """Informe grupal (fase 3, agents/analisis_grupal.py)."""
    from datetime import date

    from lectura_critica.agents.analisis_grupal import generar_informe
    from lectura_critica.agents.nodes.generar_plan_v7 import crear_cadena

    p = trabajo["parametros"]
    seleccion = dict(p["seleccion"])
    for campo in ("desde", "hasta"):
        if seleccion.get(campo):
            seleccion[campo] = date.fromisoformat(str(seleccion[campo])[:10])
    cadena = crear_cadena(p["proveedor"], p["modelo"], notificar=avisar_etapa)
    r = generar_informe(cadena, conn.cursor(), seleccion)
    return {
        "informe": r["informe"],
        "pendientes": r["pendientes"],
        "planes": r["agregado"]["total"],
        # para aprender del plan de aula si el docente lo aprueba (fase 4)
        "semanas": r["semanas"],
        "evidencias_plan": [f["codigo"] for f in r["agregado"]["debilidades"][:3]],
    }


def mensaje_para_el_docente(e: Exception) -> str:
    """Lo que se guarda en trabajos.error y ve el docente. Como en la app:
    el texto completo de una excepcion puede traer detalles internos, salvo
    los errores propios que explican que paso (limite de tokens, respuesta
    bloqueada por el proveedor)."""
    if isinstance(e, (LimiteTokensExcedido, RespuestaRechazada)):
        return str(e)
    return f"error interno: {type(e).__name__}. Avísale a quien administra el sistema."


def _incorporar(conn, resultado: dict) -> str:
    """Aprendizaje continuo (ingest/aprendizaje.py), igual que antes en la
    app. Un fallo aqui no tumba el plan: queda como nota."""
    from lectura_critica.ingest.aprendizaje import incorporar_produccion

    try:
        res = incorporar_produccion(
            conn.cursor(),
            resultado["estado_refinamiento"]["texto_documento"],
            resultado["oraciones_documento"],
            resultado["estado_refinamiento"]["componente"],
        )
        conn.commit()
    except Exception:
        conn.rollback()
        _logger.exception("No se pudo incorporar la produccion a la base de ejemplos")
        return "ℹ️ El plan está listo, pero este trabajo no se pudo agregar a la base de ejemplos."
    if not res["incorporada"]:
        return f"ℹ️ Este trabajo no se agregó a la base de ejemplos: {res['motivo']}."
    return (
        f"📚 Este trabajo quedó guardado, anonimizado, en la base de ejemplos ({res['oraciones']} oraciones), "
        "para enriquecer los próximos análisis."
    )


def sincronizar_actividades(conn) -> None:
    """Fase 4: agrega al banco las actividades de lo recien aprobado y quita
    las de lo que perdio la aprobacion. Va entre trabajo y trabajo: el
    trabajador ya tiene cargado el modelo de embeddings. Si Qdrant falla, se
    reintenta en la siguiente vuelta; la cola sigue."""
    from lectura_critica.rag import actividades

    cur = conn.cursor()
    try:
        for id_trabajo in cola.por_desindexar(cur):
            actividades.quitar(id_trabajo)
            cola.marcar_indexadas(cur, id_trabajo, False)
            conn.commit()
            _logger.info("Banco de actividades: se quitaron las del trabajo %s (perdio la aprobacion)", id_trabajo)
        for t in cola.por_indexar(cur):
            n = actividades.indexar(t["id"], t["identificador"], actividades.actividades_de(t["resultado"], t["tipo"]))
            cola.marcar_indexadas(cur, t["id"], True)
            conn.commit()
            _logger.info("Banco de actividades: %s actividad(es) aprobada(s) de %s", n, t["identificador"])
    except Exception:
        conn.rollback()
        _logger.warning("No se pudo sincronizar el banco de actividades; se reintenta luego", exc_info=True)


def atender_uno(conn, grafo) -> bool:
    """Procesa el siguiente pendiente. False si no habia ninguno."""
    cur = conn.cursor()
    trabajo = cola.tomar_siguiente(cur)
    conn.commit()
    if trabajo is None:
        return False
    _logger.info("Trabajo %s (%s): empieza", trabajo["identificador"], trabajo["modelo"])

    def avisar_etapa(etapa: str) -> None:
        cola.registrar_etapa(cur, trabajo["id"], etapa)
        conn.commit()

    try:
        if trabajo.get("tipo") == "informe":
            resultado = procesar_informe(trabajo, conn, avisar_etapa)
            cola.terminar(cur, trabajo, resultado, None)
            conn.commit()
            _logger.info("Trabajo %s: listo", trabajo["identificador"])
            return True
        resultado = procesar(trabajo, grafo, avisar_etapa)
        if APRENDIZAJE.activo:
            resultado["nota_aprendizaje"] = _incorporar(conn, resultado)
        g = trabajo["parametros"]["grafo"]
        cola.terminar(cur, trabajo, resultado, cola.diagnostico_de(resultado["plan_v7"], g["proveedor"], g["modelo"]))
        conn.commit()
        _logger.info("Trabajo %s: listo", trabajo["identificador"])
    except Exception as e:
        conn.rollback()
        if es_pasajero(e) and trabajo["intentos"] + 1 < MAX_INTENTOS:
            _logger.warning("Trabajo %s: error pasajero (%s), vuelve a la cola", trabajo["identificador"], type(e).__name__)
            cola.reintentar(cur, trabajo["id"], f"{type(e).__name__}: se reintenta")
            conn.commit()
            # se conserva el documento cifrado para el reintento
            time.sleep(ESPERA_ANTES_DE_REINTENTAR_SEGUNDOS)
            return True
        _logger.exception("Trabajo %s: fallo", trabajo["identificador"])
        cola.fallar(cur, trabajo["id"], mensaje_para_el_docente(e))
        conn.commit()
    # Con el plan guardado (o el error definitivo registrado), el documento
    # original ya no hace falta: no queda ninguna copia, ni siquiera cifrada.
    if trabajo["ruta_archivo"]:
        Path(trabajo["ruta_archivo"]).unlink(missing_ok=True)
    return True


def _latir_en_segundo_plano(conectar, detener: threading.Event) -> None:
    """Un plan tarda decenas de minutos y una sola llamada al modelo puede
    tardar varios: el latido va en su propio hilo y conexion para que la app
    no crea que el trabajador murio mientras espera a Ollama."""
    conn = conectar()
    conn.autocommit = True
    try:
        while not detener.is_set():
            cola.latir(conn.cursor())
            detener.wait(INTERVALO_LATIDO_SEGUNDOS)
    finally:
        conn.close()


def ejecutar(conectar, construir_grafo) -> None:
    candado = conectar()
    candado.autocommit = True
    cur = candado.cursor()
    cur.execute("SELECT pg_try_advisory_lock(%s)", (CLAVE_CANDADO,))
    if not cur.fetchone()[0]:
        _logger.error("Ya hay un trabajador de la cola corriendo; este se cierra.")
        return

    conn = conectar()
    cur = conn.cursor()
    cola.asegurar_tablas(cur)
    if n := cola.recuperar_interrumpidos(cur):
        _logger.warning("%s trabajo(s) interrumpido(s) vuelven a la cola", n)
    conn.commit()

    detener = threading.Event()
    latido = threading.Thread(target=_latir_en_segundo_plano, args=(conectar, detener), daemon=True)
    latido.start()
    _logger.info("Cargando el grafo (modelos de lectura y de embeddings)...")
    grafo = construir_grafo()
    _logger.info("Trabajador listo; esperando documentos.")
    try:
        while True:
            sincronizar_actividades(conn)
            if not atender_uno(conn, grafo):
                time.sleep(ESPERA_SIN_TRABAJO_SEGUNDOS)
    finally:
        detener.set()
        conn.close()
        candado.close()
