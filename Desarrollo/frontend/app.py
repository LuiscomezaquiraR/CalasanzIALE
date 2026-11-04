import asyncio
import hmac
import html
import logging
import re
import time
import uuid
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import chainlit as cl
import psycopg2
from chainlit.data.sql_alchemy import SQLAlchemyDataLayer
from chainlit.input_widget import Select, Switch, TextInput
from chainlit.server import app as servidor_http
from fastapi import Form, Request
from fastapi.responses import HTMLResponse

from lectura_critica.agents import analisis_grupal, conversacion
from lectura_critica.agents.cadena_v7 import SEMANAS_DEFAULT, SEMANAS_MAX, SEMANAS_MIN, semanas_pedidas
from lectura_critica.agents.nodes.generar_plan_v7 import crear_cadena
from lectura_critica import cola
from lectura_critica.cifrado import cifrar_bytes
from lectura_critica.config import ARCHIVOS, AUTH, CHATGPT, CLAUDE, DB, GEMINI, NUBE, OLLAMA
from lectura_critica.db.connection import conectar
from lectura_critica.db.docentes import crear_docente, verificar_credenciales
from lectura_critica.db.historial_cifrado import SQLAlchemyDataLayerCifrado
from lectura_critica.agents.refinamiento import refinar_plan
from lectura_critica.ingest.ingesta_drive import generar_codigo
from lectura_critica.llm import LimiteTokensExcedido
from lectura_critica.llm.ollama import listar_modelos

_logger = logging.getLogger("lectura_critica.frontend")
# Los registros INFO del proyecto (reintentos de cada etapa, tiempos) van
# a la salida de Chainlit: sin ellos, un ajuste lento no se podia
# diagnosticar (17-oct-2026).
if not logging.getLogger("lectura_critica").handlers:
    _manejador = logging.StreamHandler()
    _manejador.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.getLogger("lectura_critica").addHandler(_manejador)
    logging.getLogger("lectura_critica").setLevel(logging.INFO)


@cl.password_auth_callback
async def autenticar(usuario: str, password: str) -> cl.User | None:
    conn = conectar()
    try:
        cur = conn.cursor()
        docente = verificar_credenciales(cur, usuario, password)
    finally:
        conn.close()
    if docente is None:
        return None
    return cl.User(identifier=docente["usuario"], display_name=docente["nombre"])


@cl.data_layer
def obtener_data_layer() -> SQLAlchemyDataLayer:
    # Cifra en reposo los mensajes y nombres de conversacion (los planes
    # citan el texto del estudiante); ver db/historial_cifrado.py.
    conninfo = f"postgresql+asyncpg://{DB.user}:{DB.password}@{DB.host}:{DB.port}/{DB.database}"
    return SQLAlchemyDataLayerCifrado(conninfo=conninfo)

# Fijo, no elegible: las 82 producciones indexadas en Qdrant son todas del
# componente critico, y recuperar_vectorial filtra por componente -- con
# "Inferencial" o "Literal" la busqueda volvia siempre vacia, sin avisar.
# Si algun dia se indexan textos de otros componentes, volver a ofrecer un
# Select con los que tengan corpus.
COMPONENTE = "Critico"
# Un solo tipo de plan desde el 15-oct-2026: la cadena de agentes v7
# (agents/cadena_v7.py). El plan breve v5 fue el anterior por defecto; queda
# documentado en docs/06 y sus prompts se conservan para la evaluacion. Cada
# plan tarda decenas de minutos: los documentos van a una cola que procesa un
# trabajador aparte (lectura_critica/cola.py), asi que el docente puede
# cerrar el navegador y recibir los planes al volver.
VERSION_PLAN = "v7"
_CODIGO_EST = re.compile(r"\bEST_\w+\b", re.IGNORECASE)

def _borrar_subida(ruta: str) -> None:
    # Chainlit guarda cada archivo subido, sin anonimizar, en .files/<sesion>/.
    # Para que el uso siga siendo efimero, se borra apenas termina el
    # procesamiento.
    archivo = Path(ruta)
    archivo.unlink(missing_ok=True)
    try:
        archivo.parent.rmdir()
    except OSError:
        pass


def _borrar_adjuntos(message: cl.Message) -> None:
    # TODOS los adjuntos del mensaje, no solo el que se procesa: antes se
    # borraba unicamente archivos[0], y cualquier otro adjunto (un segundo
    # documento, o una imagen, que Chainlit clasifica como cl.Image y el
    # filtro de documentos ignora) se quedaba en disco sin anonimizar.
    for elemento in message.elements:
        if getattr(elemento, "path", None):
            _borrar_subida(elemento.path)


def _nuevo_paso(nombre: str) -> cl.Step:
    return cl.Step(name=nombre, type="tool", default_open=True, show_input=False)


_INTERVALO_TICKER_SEGUNDOS = 15


async def _tick_progreso(paso: cl.Step, texto_base: str) -> None:
    """Actualiza el step abierto cada pocos segundos mientras un nodo lento
    sigue trabajando.

    generar_plan puede llamar al LLM varias veces (borrador + hasta 2 rondas
    de revision) y, con Ollama recien iniciado (modelo en frio), el conjunto
    tarda varios minutos -- verificado end-to-end: ~5-6 minutos con
    qwen2.5:7b. Sin este ticker, el paso se queda con el mismo texto todo ese
    tiempo y, desde la interfaz, es indistinguible de estar colgado.
    """
    inicio = time.monotonic()
    while True:
        await asyncio.sleep(_INTERVALO_TICKER_SEGUNDOS)
        transcurrido = int(time.monotonic() - inicio)
        paso.output = f"{texto_base} ({transcurrido}s transcurridos, sigue trabajando)"
        await paso.update()


async def _cancelar_ticker(tarea: asyncio.Task) -> None:
    tarea.cancel()
    try:
        await tarea
    except asyncio.CancelledError:
        pass


def _mensaje_de_error(accion: str, e: Exception) -> str:
    """El texto completo de una excepcion puede traer detalles internos
    (rutas, SQL, credenciales en un error de conexion): se registra en el
    log y al docente solo se le muestra el tipo. El limite de tokens es la
    excepcion: su mensaje no tiene nada interno y le dice que hacer."""
    if isinstance(e, LimiteTokensExcedido):
        return f"⛔ No se pudo {accion} el plan: {e}"
    return f"No se pudo {accion} el plan (error interno: {type(e).__name__}). Avísale a quien administra el sistema."


_NOMBRE_PROVEEDOR = {"ollama": "Ollama (local)", "claude": "Claude", "gemini": "Gemini", "chatgpt": "ChatGPT"}
_MODELO_NUBE = {"claude": CLAUDE, "gemini": GEMINI, "chatgpt": CHATGPT}


def _proveedores_disponibles() -> list[str]:
    """Ollama siempre; un proveedor en la nube solo si LLM_NUBE_EN_FRONTEND
    lo permite y tiene API key y modelo en .env. Por defecto la lista es
    solo ["ollama"]: los textos son de menores de edad (ver NubeConfig)."""
    if not NUBE.permitir_en_frontend:
        return ["ollama"]
    return ["ollama"] + [p for p, conf in _MODELO_NUBE.items() if conf.api_key and conf.model]


async def _enviar_configuracion() -> None:
    try:
        instalados = listar_modelos()
    except Exception:
        instalados = []
    modelos = [OLLAMA.model] + [m for m in instalados if m != OLLAMA.model] if instalados else [OLLAMA.model]
    proveedores = _proveedores_disponibles()

    selector_proveedor = []
    if len(proveedores) > 1:
        selector_proveedor = [
            Select(
                id="proveedor",
                label="Proveedor del modelo",
                items={_NOMBRE_PROVEEDOR[p]: p for p in proveedores},
                initial_value="ollama",
                description=(
                    "Ollama corre en este equipo. Claude, Gemini y ChatGPT envían el texto anonimizado del "
                    "estudiante a servidores externos."
                ),
            )
        ]

    await cl.ChatSettings(
        [
            *selector_proveedor,
            Select(id="modelo", label="Modelo (solo para Ollama)", values=modelos, initial_index=0),
            Switch(
                id="modo_avanzado",
                label="Modo avanzado: prompt personalizado",
                initial=False,
                description=(
                    "Reemplaza el prompt completo del sistema por el que escribas abajo. Pierdes la "
                    "verificación automática de citas y el catálogo cerrado de lecturas: el modelo queda "
                    "libre de inventar. Úsalo solo si sabes lo que haces."
                ),
            ),
            TextInput(
                id="prompt_personalizado",
                label="Prompt personalizado (solo si activas el modo avanzado)",
                multiline=True,
                placeholder=(
                    "Escribe tu propio prompt. Puedes usar estos marcadores, que se reemplazan por los "
                    "datos reales antes de enviarlo al modelo: $texto_estudiante, $componente, $fragmentos, "
                    "$desempenio, $marco, $catalogo, $instrucciones. Si omites $texto_estudiante, el modelo "
                    "nunca ve lo que escribió el estudiante."
                ),
            ),
        ]
    ).send()
    cl.user_session.set("proveedor", "ollama")
    cl.user_session.set("modelo", modelos[0])
    cl.user_session.set("modo_avanzado", False)
    cl.user_session.set("prompt_personalizado", "")


_BIENVENIDA = (
    "Sube las producciones textuales de tus estudiantes (Word o PDF, con el 📎; **hasta 20 por mensaje**) y "
    "escribe el grupo en el mismo mensaje, por ejemplo **GRUPO 10A**. Cada documento entra a una cola con un "
    "identificador (10A-01, 10A-02…): los planes se generan de a uno, en orden, y aparecen en esta conversación "
    "a medida que terminan. Cada plan tarda de 20 a 40 minutos, y te digo a qué hora estará cada uno. "
    "**Puedes cerrar el navegador**: la cola sigue trabajando, y al volver a abrir esta conversación desde el "
    "historial (panel izquierdo) encuentras lo que terminó.\n\n"
    "Cada plan analiza el componente **crítico** de lectura: diagnóstico en párrafos académicos, con referentes "
    "teóricos y oficiales, y un plan de **7 semanas** (puedes pedir de 2 a 12 escribiendo en el mismo mensaje, "
    "por ejemplo, \"hazlo de 10 semanas\"). Ahí mismo puedes dar instrucciones cortas para todos los documentos "
    "de ese mensaje (\"sé más exigente citando evidencia\"). Si subes un solo documento y conoces el código de un "
    "estudiante histórico (`EST_XXX`), inclúyelo.\n\n"
    "Escribe **estado** para ver la cola, o **cancelar 10A-03** / **cancelar cola** para sacar documentos que aún "
    "no empiezan.\n\n"
    "**Después de recibir un plan puedes seguir conversando** con tus palabras, y solo se rehace la parte que "
    "pidas: \"cambia la tercera semana por una actividad oral\", \"desarrolla más la fortaleza 2\", \"hazlo más "
    "sencillo\", \"otras lecturas\". También puedes preguntar (\"¿por qué elegiste esa oración?\") sin que cambie "
    "nada, y corregir el diagnóstico: \"el nivel es inferencial\", \"el área 2 es una fortaleza\". **Tú tienes la "
    "última palabra.** Si algo va a tardar más de 10 minutos, te pregunto antes. Los ajustes van al último plan "
    "entregado; para otro, nombra su identificador: \"10A-02: cambia la semana 3\".\n\n"
    "Con al menos 3 planes de un grupo, escribe **informe 10A** (o **informe 10A y 10B**, **informe grado 10**) para "
    "recibir el análisis del grupo: niveles, lo que más le cuesta, subgrupos y un plan de aula para todo el curso.\n\n"
    "Cuando un plan te sirva, pulsa **✅ Aprobar plan** (o escribe **aprobar 10A-02**): solo los planes que "
    "apruebes quedan como validados para que el agente aprenda de ellos. En ⚙️ (junto al cuadro de mensaje) "
    "cambias el **modelo**, y está el **modo avanzado** para usar tu propio prompt."
)


@cl.on_chat_start
async def inicio():
    await _enviar_configuracion()
    await cl.Message(content=_BIENVENIDA).send()
    _vigilar_cola()


@cl.on_chat_resume
async def reanudar(thread: dict):
    """El docente vuelve a abrir una conversacion del historial: se recupera
    el grupo y el ultimo plan entregado (para seguir ajustandolo), y el
    vigilante entrega lo que termino mientras no estaba."""
    await _enviar_configuracion()
    thread_id = thread["id"]
    if grupo := await _con_bd(cola.ultimo_grupo, thread_id):
        cl.user_session.set("grupo", grupo)
    if entregado := await _con_bd(cola.resultado_entregado, thread_id):
        cl.user_session.set("analisis", _analisis_desde(entregado))
    _vigilar_cola()


@cl.on_chat_end
async def fin():
    if vigilante := cl.user_session.get("vigilante"):
        vigilante.cancel()


@cl.on_settings_update
async def actualizar_configuracion(settings: dict):
    cl.user_session.set("proveedor", settings.get("proveedor") or "ollama")
    cl.user_session.set("modelo", settings["modelo"])
    cl.user_session.set("modo_avanzado", settings.get("modo_avanzado", False))
    cl.user_session.set("prompt_personalizado", settings.get("prompt_personalizado") or "")


_LIMITE_INSTRUCCIONES_CARACTERES = 600
# El prompt personalizado del modo avanzado no tenia NINGUN tope -- a
# diferencia de instrucciones_docente, que sabiamos que la gente podia pegar
# ahi un prompt entero por error. Este limite es mas generoso (esta pensado
# para prompts completos, no instrucciones cortas): el candidato mas
# elaborado probado hasta ahora tenia ~12 000 caracteres sin sustituir
# variables y funciono bien dentro de OLLAMA_NUM_CTX=8192 incluso en el peor
# caso simulado (~3800 tokens). 15 000 deja margen para eso sin permitir un
# pegado descontrolado de decenas de miles de caracteres.
_LIMITE_PROMPT_PERSONALIZADO_CARACTERES = 15000


@cl.on_message
async def main(message: cl.Message):
    # Un solo finally para todos los caminos de salida (sin archivo, error,
    # excepcion, exito): ningun adjunto puede quedarse en disco porque un
    # return o un error lo salto. Los documentos encolados ya se copiaron,
    # cifrados, a la carpeta de la cola antes de llegar aqui.
    try:
        await _procesar_mensaje(message)
    finally:
        _borrar_adjuntos(message)


_COMANDO_ESTADO = re.compile(r"^\s*(estado|estado de la cola|cola)\s*[.?!]*\s*$", re.IGNORECASE)
_COMANDO_CANCELAR = re.compile(r"^\s*cancelar\b(.*)$", re.IGNORECASE | re.DOTALL)
_COMANDO_APROBAR = re.compile(r"^\s*aprobar\b(.*)$", re.IGNORECASE | re.DOTALL)


_COMANDO_INFORME = re.compile(
    r"^\s*(?:informe|an[aá]lisis\s+(?:grupal|del\s+grupo|del\s+grado|de\s+(?:los\s+)?grupos?))\b", re.IGNORECASE
)


def _proveedor_y_modelo() -> tuple[str, str]:
    # Se valida aqui y no solo al armar el panel: la configuracion la envia el
    # navegador, y un cliente modificado podria pedir "claude" aunque la nube
    # no se haya ofrecido. Cualquier valor no disponible cae a Ollama.
    proveedor = cl.user_session.get("proveedor") or "ollama"
    if proveedor not in _proveedores_disponibles():
        proveedor = "ollama"
    # En la nube, el selector de modelo (que lista los de Ollama) no aplica:
    # se usa el modelo configurado en .env para ese proveedor.
    modelo = (cl.user_session.get("modelo") or OLLAMA.model) if proveedor == "ollama" else _MODELO_NUBE[proveedor].model
    return proveedor, modelo


async def _pedir_informe(texto: str) -> None:
    """Fase 3 (agents/analisis_grupal.py): "informe 10A", "informe 10A y 10B",
    "informe grado 10", con "desde el 1 de octubre" o "de 6 semanas"
    opcionales. Va a la cola como cualquier documento."""
    seleccion = analisis_grupal.interpretar_seleccion(texto)
    if not seleccion["grupos"] and seleccion["grado"] is None:
        grupo = cl.user_session.get("grupo") or await _con_bd(cola.ultimo_grupo, _thread_id())
        if not grupo:
            await cl.Message(
                content="¿De qué grupo quieres el informe? Escribe, por ejemplo, **informe 10A**, **informe 10A y 10B** "
                "o **informe grado 10**."
            ).send()
            return
        seleccion["grupos"] = [grupo]
    nombre = analisis_grupal.nombre_de_la_seleccion(seleccion)
    planes = len(await _con_bd(analisis_grupal.cargar_diagnosticos, seleccion))
    if planes < analisis_grupal.MINIMO_PLANES:
        await cl.Message(
            content=f"Para {nombre} hay {planes} {'plan entregado' if planes == 1 else 'planes entregados'}. El informe "
            f"necesita al menos {analisis_grupal.MINIMO_PLANES}: con menos, los porcentajes no dicen nada."
        ).send()
        return
    proveedor, modelo = _proveedor_y_modelo()
    parametros = {
        "seleccion": {**seleccion, "desde": seleccion["desde"] and seleccion["desde"].isoformat(),
                      "hasta": seleccion["hasta"] and seleccion["hasta"].isoformat()},
        "proveedor": proveedor,
        "modelo": modelo,
    }
    docente = cl.user_session.get("user").identifier
    nuevo = await _con_bd(
        lambda cur: cola.encolar_informe(cur, thread_id=_thread_id(), docente=docente, nombre=nombre, modelo=modelo,
                                         parametros=parametros)
    )
    await cl.Message(
        content=f"📥 Pedí el informe **{nuevo['identificador']}** de {nombre}: {planes} planes y un plan de aula de "
        f"{seleccion['semanas']} semanas. Llega a esta conversación cuando esté listo."
    ).send()
    await _mostrar_cola(nuevo=True)


async def _procesar_mensaje(message: cl.Message):
    # cl.Pdf NO hereda de cl.File (son hermanas, ambas heredan directo de
    # Element) -- Chainlit clasifica un adjunto como Pdf/File/Image/Audio/
    # Video segun su mime type (element.py:infer_type_from_mime). Con solo
    # isinstance(el, cl.File), CUALQUIER PDF subido pasaba desapercibido.
    archivos = [el for el in message.elements if isinstance(el, (cl.File, cl.Pdf))]
    # El informe va antes de interpretar_grupo: "informe del grupo 10A y 10B"
    # perderia el 10A si se tomara como el grupo de la conversacion.
    if not archivos and _COMANDO_INFORME.match(message.content or ""):
        await _pedir_informe(message.content)
        return
    grupo, texto = cola.interpretar_grupo(message.content or "")
    if grupo:
        cl.user_session.set("grupo", grupo)
    if archivos:
        await _encolar_documentos(archivos, texto)
    else:
        await _mensaje_sin_archivo(texto, grupo)


async def _mensaje_sin_archivo(texto: str, grupo: str | None) -> None:
    if _COMANDO_ESTADO.match(texto):
        if not await _mostrar_cola(nuevo=True):
            await cl.Message(content="No hay documentos en cola en esta conversación.").send()
        return
    if m := _COMANDO_CANCELAR.match(texto):
        await _cancelar(m.group(1))
        return
    if m := _COMANDO_APROBAR.match(texto):
        await _aprobar(cola.buscar_identificador(m.group(1)))
        return
    if grupo and not texto:
        await cl.Message(content=f"Listo: los próximos documentos que subas quedarán en el grupo **{grupo}**.").send()
        return

    # "10A-02: cambia la semana 3" -> el ajuste va a ese plan y no al ultimo.
    if ident := cola.buscar_identificador(texto):
        entregado = await _con_bd(cola.resultado_entregado, _thread_id(), ident)
        if entregado is None:
            await cl.Message(content=f"No encuentro en esta conversación un plan entregado con el identificador **{ident}**.").send()
            return
        cl.user_session.set("analisis", _analisis_desde(entregado))
        texto = cola.IDENTIFICADOR.sub("", texto, count=1).strip(" :,.-")
        if not texto:
            await cl.Message(content=f"Listo: los próximos ajustes se aplicarán al plan **{ident}**.").send()
            return

    analisis = cl.user_session.get("analisis")
    if analisis and texto:
        await _refinar(texto, analisis)
        return
    if len(texto) > 100:
        # El caso real que motivo este mensaje: alguien escribe un texto
        # largo (a veces un prompt completo copiado de otro lado) pensando
        # que asi se "potencia" el analisis, pero olvida adjuntar el
        # documento -- sin archivo no hay nada que analizar.
        aviso = (
            "Recibí tu mensaje pero no venía ningún documento adjunto (usa el 📎 junto al cuadro de texto). "
            "El texto que escribiste se puede usar como instrucciones para el plan, pero **tiene que ir en el "
            "mismo mensaje en el que adjuntas los documentos**, y es una instrucción corta, no un prompt completo."
        )
    else:
        aviso = "Adjunta uno o varios documentos (Word o PDF) para generar sus planes de mejora."
    await cl.Message(content=aviso).send()


async def _cancelar(resto: str) -> None:
    ident = cola.buscar_identificador(resto)
    if not ident and not re.search(r"\b(cola|todo|todos)\b", resto, re.IGNORECASE):
        await cl.Message(
            content="Escribe **cancelar 10A-03** para sacar un documento, o **cancelar cola** para todos los pendientes."
        ).send()
        return
    cancelados = await _con_bd(cola.cancelar, _thread_id(), ident)
    for c in cancelados:
        if c["ruta_archivo"]:
            Path(c["ruta_archivo"]).unlink(missing_ok=True)
    if not cancelados:
        await cl.Message(
            content="No había nada pendiente que cancelar (un documento que ya empezó no se puede cancelar)."
        ).send()
    else:
        await cl.Message(content="Cancelado: " + ", ".join(f"**{c['identificador']}**" for c in cancelados) + ".").send()
    await _mostrar_cola()


async def _preguntar_grupo(n_documentos: int) -> str:
    cual = "estos documentos" if n_documentos > 1 else "este documento"
    for _ in range(2):
        respuesta = await cl.AskUserMessage(
            content=f"¿De qué grupo son {cual}? Escribe, por ejemplo, **10A** o **11B**.", timeout=600
        ).send()
        grupo, _ = cola.interpretar_grupo("grupo " + ((respuesta or {}).get("output") or ""))
        if grupo:
            return grupo
    await cl.Message(content="No reconocí el grupo; los documentos quedan como **SG** (sin grupo).").send()
    return cola.SIN_GRUPO


async def _encolar_documentos(archivos: list, texto: str) -> None:
    thread_id = _thread_id()
    grupo = cl.user_session.get("grupo") or await _con_bd(cola.ultimo_grupo, thread_id)
    if not grupo:
        grupo = await _preguntar_grupo(len(archivos))
    cl.user_session.set("grupo", grupo)

    codigo_historico = None
    if coincidencia := _CODIGO_EST.search(texto):
        texto = (texto[: coincidencia.start()] + texto[coincidencia.end() :]).strip()
        if len(archivos) == 1:
            codigo_historico = coincidencia.group(0).upper()
        else:
            await cl.Message(
                content="ℹ️ El código `EST_XXX` solo se usa cuando subes un documento: con varios no se sabe a cuál "
                "corresponde, así que se ignoró."
            ).send()

    instrucciones = texto
    if len(instrucciones) > _LIMITE_INSTRUCCIONES_CARACTERES:
        # Las instrucciones se insertan dentro de los prompts que ya traen las
        # reglas, el marco ICFES y el catalogo. Un bloque largo -- sobre todo
        # otro prompt completo con su propio "rol" -- compite con esas reglas y
        # puede hacer que el prompt no quepa en el contexto del modelo
        # (OLLAMA_NUM_CTX en config.py). Se recorta y se avisa.
        instrucciones = instrucciones[:_LIMITE_INSTRUCCIONES_CARACTERES]
        await cl.Message(
            content=(
                f"Tu instrucción tenía más de {_LIMITE_INSTRUCCIONES_CARACTERES} caracteres y se recortó a ese "
                "tamaño. Este campo es para instrucciones cortas (p. ej. \"sé más exigente citando evidencia\"), no "
                "para reemplazar el prompt completo del sistema."
            )
        ).send()

    proveedor, modelo = _proveedor_y_modelo()

    modo_avanzado = bool(cl.user_session.get("modo_avanzado"))
    prompt_personalizado = (cl.user_session.get("prompt_personalizado") or "").strip()
    # El plan es de 7 semanas, salvo que el docente pida otra cifra en sus
    # instrucciones ("hazlo de 10 semanas"); de 2 a 12.
    semanas = max(SEMANAS_MIN, min(SEMANAS_MAX, semanas_pedidas(instrucciones) or SEMANAS_DEFAULT))
    parametros_grafo = {
        "componente": COMPONENTE,
        "instrucciones_docente": instrucciones,
        "proveedor": proveedor,
        "modelo": modelo,
        "version_prompt": VERSION_PLAN,
        "semanas": semanas,
    }
    aviso_modo_avanzado = ""
    if modo_avanzado and not prompt_personalizado:
        aviso_modo_avanzado = (
            "\n\n⚠️ Activaste el modo avanzado pero no escribiste ningún prompt personalizado en el panel de "
            "configuración, así que se generó el plan con el proceso normal del sistema."
        )
    elif modo_avanzado:
        if len(prompt_personalizado) > _LIMITE_PROMPT_PERSONALIZADO_CARACTERES:
            prompt_personalizado = prompt_personalizado[:_LIMITE_PROMPT_PERSONALIZADO_CARACTERES]
        parametros_grafo["prompt_override"] = prompt_personalizado
        aviso_modo_avanzado = (
            "\n\n⚠️ Tu prompt personalizado no incluye el marcador `$texto_estudiante`, así que el modelo generó el "
            "plan **sin ver lo que escribió el estudiante**."
            if "$texto_estudiante" not in prompt_personalizado
            else "\n\n⚠️ Modo avanzado: este plan se generó con tu prompt personalizado, sin la verificación "
            "automática de citas ni la restricción al catálogo de lecturas."
        )

    encolados = await asyncio.to_thread(
        _guardar_y_encolar,
        archivos,
        thread_id=thread_id,
        docente=cl.user_session.get("user").identifier,
        grupo=grupo,
        codigo_historico=codigo_historico,
        modelo=modelo,
        parametros={"grafo": parametros_grafo, "aviso": aviso_modo_avanzado},
    )
    lista = "\n".join(f"- **{e['identificador']}** · {e['nombre_archivo']}" for e in encolados)
    detalles = [
        f"{_NOMBRE_PROVEEDOR[proveedor]} / {modelo}",
        "modo avanzado" if "prompt_override" in parametros_grafo else f"plan de {semanas} semanas",
    ]
    await cl.Message(
        content=(
            f"📥 {'Recibí ' + str(len(encolados)) + ' documentos' if len(encolados) > 1 else 'Recibí el documento'} "
            f"del grupo **{grupo}** ({', '.join(detalles)}):\n{lista}"
            + (
                f"\n\n🌐 Con {_NOMBRE_PROVEEDOR[proveedor]}, el texto anonimizado de cada estudiante se envía a "
                "servidores externos, fuera de este equipo."
                if proveedor != "ollama"
                else ""
            )
        )
    ).send()
    await _mostrar_cola(nuevo=True)


def _guardar_y_encolar(archivos, *, thread_id, docente, grupo, codigo_historico, modelo, parametros) -> list[dict]:
    """Copia cada documento CIFRADO a la carpeta de la cola (lo que Chainlit
    guardo en .files/ se borra al terminar este mensaje) y crea sus trabajos
    en una sola transaccion: o se encolan todos o ninguno."""
    carpeta = Path(ARCHIVOS.carpeta_cola)
    carpeta.mkdir(parents=True, exist_ok=True)
    escritos, encolados = [], []
    conn = conectar()
    try:
        cur = conn.cursor()
        cola.asegurar_tablas(cur)
        for archivo in archivos:
            destino = carpeta / f"{uuid.uuid4().hex}.enc"
            destino.write_bytes(cifrar_bytes(Path(archivo.path).read_bytes()))
            escritos.append(destino)
            nuevo = cola.encolar(
                cur,
                thread_id=thread_id,
                docente=docente,
                grupo=grupo,
                nombre_archivo=archivo.name,
                ruta_archivo=str(destino),
                extension=Path(archivo.name).suffix.lower(),
                codigo_estudiante=codigo_historico or generar_codigo(),
                modelo=modelo,
                parametros=parametros,
            )
            encolados.append({**nuevo, "nombre_archivo": archivo.name})
        conn.commit()
        return encolados
    except Exception:
        conn.rollback()
        for ruta in escritos:
            ruta.unlink(missing_ok=True)
        raise
    finally:
        conn.close()


# ------------------------------------------------- vigilante de la cola
#
# Una tarea por sesion abierta revisa la base cada pocos segundos: entrega
# en orden los planes que el trabajador termino y actualiza el mensaje con
# el estado de la cola. Lo que termine con la sesion cerrada se entrega al
# reabrir la conversacion (on_chat_resume).

_INTERVALO_VIGILANTE_SEGUNDOS = 10
_tablas_aseguradas = False


def _thread_id() -> str:
    return cl.context.session.thread_id


def _ejecutar_bd(funcion, *args):
    global _tablas_aseguradas
    conn = conectar()
    try:
        cur = conn.cursor()
        if not _tablas_aseguradas:
            cola.asegurar_tablas(cur)
            conn.commit()
            _tablas_aseguradas = True
        resultado = funcion(cur, *args)
        conn.commit()
        return resultado
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


async def _con_bd(funcion, *args):
    return await asyncio.to_thread(_ejecutar_bd, funcion, *args)


def _analisis_desde(entregado: dict) -> dict:
    """Lo que _refinar necesita para ajustar un plan entregado por la cola."""
    r = entregado["resultado"]
    return {
        "id_trabajo": entregado["id"],
        "identificador": entregado["identificador"],
        "estado": r["estado_refinamiento"],
        "plan_v7": r.get("plan_v7"),
        "plan": r["plan"],
        "proveedor": r["proveedor"],
        "modelo": r["modelo"],
    }


def _vigilar_cola() -> None:
    if not cl.user_session.get("vigilante"):
        cl.user_session.set("vigilante", asyncio.create_task(_vigilante()))


async def _vigilante() -> None:
    while True:
        try:
            await _entregar_terminados()
            await _mostrar_cola()
        except asyncio.CancelledError:
            raise
        except Exception:
            _logger.exception("Error revisando la cola de documentos")
        await asyncio.sleep(_INTERVALO_VIGILANTE_SEGUNDOS)


async def _entregar_terminados() -> None:
    for trabajo in await _con_bd(cola.por_entregar, _thread_id()):
        # Se marca antes de mostrarlo: con la conversacion abierta en dos
        # pestanas, solo una lo entrega.
        if not await _con_bd(cola.reclamar_entrega, trabajo["id"]):
            continue
        try:
            await _entregar(trabajo)
        except Exception:
            await _con_bd(cola.desmarcar_entrega, trabajo["id"])
            raise


async def _entregar(trabajo: dict) -> None:
    encabezado = f"**{trabajo['identificador']} · {trabajo['nombre_archivo']}**"
    if trabajo["estado"] == "error":
        await cl.ErrorMessage(content=f"❌ {encabezado}: no se pudo generar el plan ({trabajo['error']})").send()
        return
    r = trabajo["resultado"]
    duracion = f" (listo en {trabajo['minutos']} min)" if trabajo["minutos"] is not None else ""
    if r.get("informe"):
        await cl.Message(
            content=f"✅ {encabezado}{duracion}\n\n{r['informe']}", actions=_boton_aprobar(trabajo["identificador"])
        ).send()
        if r["pendientes"]:
            await cl.Message(
                content="**Revisa estos puntos del informe.** Se detectaron automáticamente:\n"
                + "\n".join(f"- {p}" for p in r["pendientes"])
            ).send()
        return
    await cl.Message(
        content=f"✅ {encabezado}{duracion}\n\n{r['plan']}{r.get('aviso', '')}", actions=_boton_aprobar(trabajo["identificador"])
    ).send()
    if r["pendientes"]:
        await cl.Message(
            content=(
                f"**Revisa estos puntos de {trabajo['identificador']} antes de usar el plan.** Se detectaron "
                "automáticamente:\n" + "\n".join(f"- {p}" for p in r["pendientes"])
            )
        ).send()
    if nota := r.get("nota_aprendizaje"):
        await cl.Message(content=nota).send()
    cl.user_session.set("analisis", _analisis_desde(trabajo))


def _hora(momento) -> str:
    local = momento.astimezone()
    return local.strftime("%H:%M") if local.date() == datetime.now().astimezone().date() else local.strftime("%d/%m %H:%M")


def _texto_cola(filas: list[dict], trabajador_activo: bool) -> str:
    lineas = ["📋 **Cola de documentos de esta conversación**", ""]
    for f in filas:
        base = f"**{f['identificador']}** · {f['nombre_archivo']}"
        if f["estado"] == "en_curso":
            lineas.append(f"- ⏳ {base}: en curso ({f['etapa'] or 'empezando'}); listo hacia las {_hora(f['termina'])}")
        else:
            lineas.append(f"- 🕒 {base}: empieza hacia las {_hora(f['empieza'])}; listo hacia las {_hora(f['termina'])}")
    lineas += ["", "Los planes aparecen aquí a medida que terminan. Puedes cerrar el navegador: la cola sigue trabajando."]
    if not trabajador_activo:
        lineas += [
            "",
            "⚠️ **El trabajador de la cola no está corriendo**, así que los documentos esperan. Quien administra "
            "el sistema debe iniciarlo (`scripts/iniciar_sistema.ps1` o `python scripts/trabajador_cola.py`).",
        ]
    return "\n".join(lineas)


def _estado_y_trabajador(cur, thread_id: str) -> tuple[list[dict], bool]:
    return cola.estado_de_la_cola(cur, thread_id), cola.trabajador_activo(cur)


async def _mostrar_cola(nuevo: bool = False) -> bool:
    """Crea o actualiza el mensaje con el estado de la cola. nuevo=True lo
    escribe abajo de todo (al encolar o con el comando "estado"). False si
    no hay nada en cola."""
    filas, activo = await _con_bd(_estado_y_trabajador, _thread_id())
    mensaje = cl.user_session.get("mensaje_cola")
    if not filas:
        if mensaje is not None:
            mensaje.content = "✅ No quedan documentos en cola en esta conversación."
            await mensaje.update()
            cl.user_session.set("mensaje_cola", None)
        return False
    texto = _texto_cola(filas, activo)
    if mensaje is None or nuevo:
        mensaje = cl.Message(content=texto)
        await mensaje.send()
        cl.user_session.set("mensaje_cola", mensaje)
    elif mensaje.content != texto:
        mensaje.content = texto
        await mensaje.update()
    return True


_LIMITE_PEDIDO_REFINAMIENTO_CARACTERES = 1500


def _boton_aprobar(identificador: str | None) -> list:
    if not identificador:
        return []
    return [cl.Action(name="aprobar_plan", payload={"identificador": identificador}, label="✅ Aprobar plan")]


async def _aprobar(identificador: str | None) -> None:
    """El docente tiene la ultima palabra: solo un plan aprobado alimentara el
    conocimiento del agente (fase 4). Un ajuste posterior quita la aprobacion."""
    aprobado = await _con_bd(cola.aprobar, _thread_id(), identificador)
    if aprobado is None:
        await cl.Message(content="No encuentro en esta conversación un plan entregado con ese identificador.").send()
        return
    if aprobado.upper().startswith(cola.GRUPO_INFORMES + "-"):
        await cl.Message(
            content=f"✅ Plan de aula de **{aprobado}** aprobado. Sus actividades entran al banco que usa el agente para "
            "diseñar las semanas de todos los docentes del colegio."
        ).send()
        return
    await cl.Message(
        content=f"✅ Plan **{aprobado}** aprobado, con su nivel. Esta versión queda guardada como validada por ti, y sus "
        "actividades entran al banco que usa el agente para diseñar las semanas de todos los docentes. Si lo "
        "ajustas después, sale del banco hasta que lo vuelvas a aprobar."
    ).send()


@cl.action_callback("aprobar_plan")
async def accion_aprobar(action: cl.Action):
    await _aprobar(action.payload.get("identificador"))


def _encabezado_ajuste(analisis: dict) -> str:
    return f"✏️ **{analisis['identificador']} (ajustado)**\n\n" if analisis.get("identificador") else ""


async def _guardar_ajuste(analisis: dict, cambia_diagnostico: bool = False) -> None:
    """El ajuste queda en la sesion y, si el plan vino de la cola, tambien en
    la base: al nombrarlo despues o al reabrir la conversacion se recupera
    ya ajustado. Si el docente cambio el nivel o la categoria de un punto,
    el diagnostico que cuenta el analisis grupal pasa a ser el suyo."""
    cl.user_session.set("analisis", analisis)
    if not analisis.get("id_trabajo"):
        return
    await _con_bd(cola.actualizar_resultado, analisis["id_trabajo"], {"plan": analisis["plan"], "plan_v7": analisis["plan_v7"]})
    if cambia_diagnostico and analisis.get("plan_v7"):
        diagnostico = cola.diagnostico_de(analisis["plan_v7"], analisis["proveedor"], analisis["modelo"])
        await _con_bd(cola.actualizar_diagnostico, analisis["id_trabajo"], diagnostico)


async def _tick_avance(paso: cl.Step, avance: dict) -> None:
    """Como _tick_progreso, pero con la etapa que va informando la cadena
    (avance["texto"], que cambia desde el hilo que trabaja)."""
    inicio = time.monotonic()
    while True:
        await asyncio.sleep(_INTERVALO_TICKER_SEGUNDOS)
        paso.output = f"{avance['texto']}… ({int(time.monotonic() - inicio)}s transcurridos)"
        await paso.update()


async def _con_paso(texto: str, funcion, *args, avance: dict | None = None):
    """Corre funcion en un hilo con un paso visible que muestra la etapa en
    curso y el tiempo. En la prueba del 17-oct el paso dijo "Entendiendo tu
    pedido" durante todo el ajuste, aunque ya estaba rehaciendo la semana."""
    avance = avance if avance is not None else {"texto": texto}
    paso = _nuevo_paso(texto)
    await paso.__aenter__()
    ticker = asyncio.create_task(_tick_avance(paso, avance))
    try:
        resultado = await asyncio.to_thread(funcion, *args)
    except Exception:
        await _cancelar_ticker(ticker)
        await paso.__aexit__(None, None, None)
        raise
    await _cancelar_ticker(ticker)
    paso.output = "Listo."
    await paso.__aexit__(None, None, None)
    return resultado


async def _conversar(pedido: str, analisis: dict) -> None:
    """G2 (agents/conversacion.py): entiende el pedido y rehace solo lo
    necesario, o responde sin cambiar nada."""
    artefactos = analisis["plan_v7"]
    avance = {"texto": "Entendiendo tu pedido"}
    nueva_cadena = lambda: crear_cadena(
        analisis["proveedor"], analisis["modelo"], artefactos.get("instrucciones") or "",
        lambda etapa: avance.__setitem__("texto", etapa),
    )
    try:
        res = await _con_paso("Atendiendo tu pedido", conversacion.atender, nueva_cadena(), artefactos, pedido, avance=avance)
        if res["estado"] == "confirmar":
            minutos = max(1, round(res["minutos"]))
            eleccion = await cl.AskActionMessage(
                content=f"Para eso voy a **{res['descripcion']}**. Tarda unos **{minutos} minutos**. ¿Sigo?",
                actions=[
                    cl.Action(name="confirmar_ajuste", payload={"si": True}, label="Sí, hazlo"),
                    cl.Action(name="confirmar_ajuste", payload={"si": False}, label="No, déjalo así"),
                ],
                timeout=900,
            ).send()
            if not eleccion or not (eleccion.get("payload") or {}).get("si"):
                await cl.Message(content="Listo, no cambié nada.").send()
                return
            res = await _con_paso(
                f"Ajustando: {res['descripcion']} (unos {minutos} min)",
                conversacion.atender, nueva_cadena(), artefactos, pedido, res["operaciones"], avance=avance,
            )
    except Exception as e:
        _logger.exception("No se pudo atender el pedido sobre el plan")
        await cl.ErrorMessage(content=_mensaje_de_error("ajustar", e)).send()
        return

    if res.get("respuesta"):
        await cl.Message(content=res["respuesta"]).send()
    for aviso in res.get("avisos") or []:
        await cl.Message(content=f"ℹ️ {aviso}").send()
    if res["estado"] != "listo":
        return

    analisis["plan_v7"], analisis["plan"] = res["artefactos_nuevos"], res["plan"]
    await _guardar_ajuste(analisis, res.get("cambia_diagnostico", False))
    ident = analisis.get("identificador")
    titulo = f"✏️ **{ident} ajustado**" if ident else "✏️ **Plan ajustado**"
    if res["secciones"] == res["plan"]:
        await cl.Message(content=f"{titulo} · Rehice el plan completo.\n\n{res['plan']}", actions=_boton_aprobar(ident)).send()
    else:
        await cl.Message(
            content=f"{titulo} · Cambié: {res['resumen']}. Lo demás quedó igual.\n\n{res['secciones']}",
            actions=_boton_aprobar(ident),
        ).send()
        # El plan completo, plegado: hoy son ~3 000 palabras y casi todo igual.
        async with cl.Step(name="Plan completo actualizado", type="tool", default_open=False, show_input=False) as paso:
            paso.output = res["plan"]
    if res["pendientes"]:
        await cl.Message(
            content="**Revisa estos puntos antes de usar el plan ajustado.**\n" + "\n".join(f"- {p}" for p in res["pendientes"])
        ).send()


async def _refinar(pedido: str, analisis: dict) -> None:
    """El docente escribe sin adjuntar archivo despues de recibir un plan: un
    plan v7 lo atiende G2 (_conversar); uno del modo avanzado, sin piezas que
    rehacer por separado, se reescribe completo (agents/refinamiento.py)."""
    if len(pedido) > _LIMITE_PEDIDO_REFINAMIENTO_CARACTERES:
        pedido = pedido[:_LIMITE_PEDIDO_REFINAMIENTO_CARACTERES]
        await cl.Message(
            content=f"Tu pedido se recortó a {_LIMITE_PEDIDO_REFINAMIENTO_CARACTERES} caracteres para que quepa con el plan."
        ).send()

    if analisis.get("plan_v7"):
        await _conversar(pedido, analisis)
        return

    texto_paso = "Ajustando el plan según tu pedido (puede tardar unos minutos)"
    paso = _nuevo_paso(texto_paso)
    await paso.__aenter__()
    ticker = asyncio.create_task(_tick_progreso(paso, texto_paso))
    try:
        res = await asyncio.to_thread(
            refinar_plan, analisis["estado"], analisis["plan"], pedido, analisis["proveedor"], analisis["modelo"]
        )
    except Exception as e:
        await _cancelar_ticker(ticker)
        await paso.__aexit__(None, None, None)
        _logger.exception("No se pudo refinar el plan")
        await cl.ErrorMessage(
            content=f"No se pudo ajustar el plan (error interno: {type(e).__name__}). Avísale a quien administra el sistema."
        ).send()
        return
    await _cancelar_ticker(ticker)
    rondas = res["rondas"]
    paso.output = (
        "Plan ajustado; pasó las verificaciones de fidelidad."
        if not rondas
        else f"Plan ajustado y corregido en {rondas} {'ronda' if rondas == 1 else 'rondas'} de verificación."
    )
    await paso.__aexit__(None, None, None)

    analisis["plan"] = res["plan"]
    await _guardar_ajuste(analisis)
    await cl.Message(content=_encabezado_ajuste(analisis) + res["plan"]).send()
    if res["problemas_pendientes"]:
        await cl.Message(
            content=(
                "**Revisa estos puntos antes de usar el plan ajustado.** Se detectaron automáticamente:\n"
                + "\n".join(f"- {p}" for p in res["problemas_pendientes"])
            )
        ).send()


# ============================================================================
# Registro de docentes desde el navegador (sin CLI)
#
# Chainlit expone su propio servidor FastAPI en chainlit.server.app; se
# montan aqui dos rutas normales de FastAPI para no depender de la CLI
# (scripts/crear_docente.py sigue existiendo como alternativa). Protegido con
# una clave de invitacion (AUTH.clave_registro) para que no cualquiera que
# encuentre la URL pueda crearse una cuenta con acceso a la herramienta --
# sin esto, la tabla docentes dejaria de servir para "evitar altercados
# entre docentes" y pasaria a ser un registro publico.
# ============================================================================

_registro_logger = logging.getLogger("lectura_critica.registro_docente")

# Limite de intentos por IP -- sin esto, alguien podria probar la clave de
# invitacion por fuerza bruta (son pocos caracteres random, pero sin limite
# de intentos igual es mala practica) o crear cuentas en cadena. En memoria
# del proceso: se reinicia si Chainlit se reinicia, suficiente para una sola
# instancia como esta, no para un despliegue con varias replicas.
_INTENTOS_REGISTRO: dict[str, list[float]] = defaultdict(list)
_LIMITE_INTENTOS_REGISTRO = 5
_VENTANA_INTENTOS_SEGUNDOS = 300.0


def _demasiados_intentos_registro(ip: str) -> bool:
    ahora = time.monotonic()
    intentos = _INTENTOS_REGISTRO[ip]
    intentos[:] = [t for t in intentos if ahora - t < _VENTANA_INTENTOS_SEGUNDOS]
    if len(intentos) >= _LIMITE_INTENTOS_REGISTRO:
        return True
    intentos.append(ahora)
    return False


_PLANTILLA_REGISTRO = """<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Registro de docente - LE_Calasanz_IA</title>
<style>
  body {{ font-family: system-ui, sans-serif; max-width: 420px; margin: 4rem auto; padding: 0 1rem; color: #1f2937; }}
  h1 {{ font-size: 1.4rem; }}
  label {{ display: block; margin-top: 1rem; font-weight: 600; }}
  input {{ width: 100%; padding: 0.5rem; margin-top: 0.25rem; box-sizing: border-box; border: 1px solid #d1d5db; border-radius: 6px; }}
  button {{ margin-top: 1.5rem; width: 100%; padding: 0.6rem; background: #4f46e5; color: white; border: none; border-radius: 6px; font-weight: 600; cursor: pointer; }}
  .mensaje {{ margin-top: 1rem; padding: 0.75rem; border-radius: 6px; }}
  .error {{ background: #fee2e2; color: #991b1b; }}
  .exito {{ background: #dcfce7; color: #166534; }}
  a {{ color: #4f46e5; }}
</style>
</head>
<body>
  <h1>LE_Calasanz_IA - Registrar cuenta de docente</h1>
  <p>Pide la clave de invitación al coordinador del colegio.</p>
  {mensaje}
  <form method="post" action="/registro-docente">
    <label>Usuario (para iniciar sesión)</label>
    <input name="usuario" required value="{usuario}">
    <label>Nombre completo</label>
    <input name="nombre" required value="{nombre}">
    <label>Contraseña</label>
    <input type="password" name="password" required minlength="8">
    <label>Repite la contraseña</label>
    <input type="password" name="confirmacion" required minlength="8">
    <label>Clave de invitación</label>
    <input type="password" name="clave" required>
    <button type="submit">Crear cuenta</button>
  </form>
  <p><a href="/login">Ya tengo cuenta, ir a iniciar sesión</a></p>
</body>
</html>
"""


def _pagina_registro(mensaje: str = "", usuario: str = "", nombre: str = "") -> str:
    # usuario/nombre se reflejan en el formulario si hay un error (para no
    # obligar a reescribirlos); escapados por si alguien mete HTML ahi.
    return _PLANTILLA_REGISTRO.format(
        mensaje=mensaje, usuario=html.escape(usuario), nombre=html.escape(nombre)
    )


@servidor_http.get("/registro-docente", response_class=HTMLResponse)
async def formulario_registro_docente() -> str:
    return _pagina_registro()


@servidor_http.post("/registro-docente", response_class=HTMLResponse)
async def procesar_registro_docente(
    request: Request,
    usuario: str = Form(...),
    nombre: str = Form(...),
    password: str = Form(...),
    confirmacion: str = Form(...),
    clave: str = Form(...),
) -> HTMLResponse:
    usuario = usuario.strip()
    nombre = nombre.strip()

    def _error(texto: str, status: int = 400) -> HTMLResponse:
        return HTMLResponse(
            _pagina_registro(f'<div class="mensaje error">{texto}</div>', usuario, nombre),
            status_code=status,
        )

    ip_cliente = request.client.host if request.client else "desconocida"
    if _demasiados_intentos_registro(ip_cliente):
        return _error(
            "Demasiados intentos. Espera unos minutos antes de volver a intentarlo.", status=429
        )

    if not AUTH.clave_registro:
        return _error(
            "El registro está deshabilitado: falta configurar "
            "REGISTRO_DOCENTES_CLAVE en el servidor.",
            status=503,
        )
    # compare_digest: comparacion en tiempo constante, para que el tiempo de
    # respuesta no revele cuantos caracteres iniciales de la clave acerto.
    if not hmac.compare_digest(clave.encode(), AUTH.clave_registro.encode()):
        _registro_logger.warning("Clave de invitación incorrecta desde %s", ip_cliente)
        return _error("Clave de invitación incorrecta.")
    if not usuario or not nombre or not password:
        return _error("Usuario, nombre y contraseña son obligatorios.")
    if len(password) < 8:
        return _error("La contraseña debe tener al menos 8 caracteres.")
    if password != confirmacion:
        return _error("Las contraseñas no coinciden.")

    conn = conectar()
    try:
        cur = conn.cursor()
        crear_docente(cur, usuario, password, nombre)
        conn.commit()
    except psycopg2.errors.UniqueViolation:
        conn.rollback()
        # usuario va escapado: _error inserta el mensaje como HTML.
        return _error(f'Ya existe un docente con el usuario "{html.escape(usuario)}".')
    except Exception:
        conn.rollback()
        # El detalle de la excepcion (podria incluir nombres de columnas,
        # fragmentos de la consulta SQL, etc.) se queda en el log del
        # servidor -- nunca se le devuelve tal cual a quien hizo la peticion.
        _registro_logger.exception("No se pudo crear la cuenta '%s'", usuario)
        return _error("No se pudo crear la cuenta. Intenta de nuevo más tarde.", status=500)
    finally:
        conn.close()

    mensaje = (
        f'<div class="mensaje exito">Cuenta "{html.escape(usuario)}" creada correctamente. '
        'Ya puedes <a href="/login">iniciar sesión</a>.</div>'
    )
    return HTMLResponse(_pagina_registro(mensaje))


# chainlit.server ya se importo COMPLETO (con su catch-all "GET
# /{full_path:path}" ya incluido via app.include_router) antes de que este
# archivo se ejecutara -- chainlit carga su propio servidor primero y recien
# despues el script del usuario. Starlette usa la PRIMERA ruta de la lista
# que matchee path+metodo, asi que sin reordenar, ese catch-all le gana
# siempre a las rutas de arriba y nunca se alcanzarian (se comprobo: GET
# /registro-docente devolvia el index.html del SPA en vez del formulario).
# Se mueven al principio las 2 rutas que se acaban de registrar.
_rutas_registro_docente = servidor_http.router.routes[-2:]
del servidor_http.router.routes[-2:]
servidor_http.router.routes[0:0] = _rutas_registro_docente
