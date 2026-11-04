# Frontend del docente (objetivo específico 3)

## 1. Propósito y alcance

Este documento especifica la aplicación con la que un docente opera el
agente descrito en `04-diseno-agentes.md` sin escribir ni leer código:
autenticación, subida de documentos, configuración del análisis,
visibilidad de progreso, persistencia de conversaciones y las medidas de
seguridad que endurecen la superficie expuesta. Es una aplicación
Chainlit (`frontend/app.py`) construida directamente sobre el mismo
servidor FastAPI que Chainlit expone (`chainlit.server.app`), lo que
permite montar rutas HTTP propias (alta de docentes) sin una capa de API
intermedia.

## 2. Cómo se ejecuta

```bash
python -m chainlit run frontend/app.py --headless
```

disponible en `http://localhost:8000`. Requiere cuatro servicios activos:
PostgreSQL (servicio de Windows, automático), Ollama (aplicación
residente, automático), Qdrant (proceso manual, ver
`02-infraestructura-entorno.md`) y el propio Chainlit.

**Latencia medida de punta a punta.** Con `qwen2.5:7b` y Ollama recién
iniciado (modelo descargado de memoria por inactividad), procesar una
producción completa tomó **~6.4 minutos**: 3s en `leer_documento`, 36s en
`recuperar_vectorial` (carga en frío del modelo de embeddings) y **~342s
en `generar_plan`**, porque ese nodo puede llamar al LLM hasta 3 veces
(borrador + hasta 2 rondas de revisión automática). Ese último número es
la razón concreta detrás del mecanismo de progreso visible (§5).

**Con la cadena `v7`, desde el 15-oct-2026,** un plan tarda de 28 a 34
minutos en el equipo de desarrollo: son unas 18 llamadas cortas al modelo.
El docente ve en qué etapa va ("Escribiendo el análisis 3 de 6…",
"Diseñando la semana 4 de 7…") y **puede cerrar la pestaña**: Chainlit no
cancela la tarea al desconectarse (comprobado en su código,
`socket.py`), el plan queda guardado en el historial y la sesión se
conserva 2 horas (`session_timeout = 7200` en `.chainlit/config.toml`).

## 3. Flujo de uso

```
Inicia sesión (usuario y contraseña de docente)
        │
Ajusta, si quiere, el modelo y el modo avanzado
  desde el panel de configuración (⚙️)
        │
Adjunta de 1 a 20 documentos (.docx o .pdf) con el clip y escribe el
  grupo en el mismo mensaje ("GRUPO 10A"); ahí mismo puede dar
  instrucciones cortas y el número de semanas ("hazlo de 10 semanas")
        │
Cada documento entra a la cola con un identificador (10A-01, 10A-02…)
  y la app dice a qué hora empieza y termina cada uno
  (puede cerrar el navegador: la cola sigue trabajando)
        │
Recibe en la misma conversación, en orden, cada plan apenas termina,
  con sus advertencias
        │
Ajusta por chat solo la parte que quiera cambiar, del último plan
  o del que nombre ("10A-02: cambia la semana 3")
```

Puede volver más tarde a una conversación del historial: al abrirla,
recibe los planes que terminaron mientras no estaba (§5.1).

## 4. Decisiones de interfaz

**Selección de modelo vía panel de configuración** (`cl.ChatSettings`,
un `Select`), no como preguntas secuenciales en el chat: es más rápido de
usar y deja el cuadro de mensaje libre para instrucciones y el archivo.
El modelo por defecto es el de `.env` (`OLLAMA_MODEL`); los demás
instalados se detectan automáticamente (`llm/ollama.listar_modelos`).

**Proveedor del modelo: la nube no se ofrece por defecto.** El agente
puede generar con Ollama (local) o con Claude, Gemini y ChatGPT
(`04-diseno-agentes.md`, §7.2), pero el panel solo muestra el selector de
proveedor si `LLM_NUBE_EN_FRONTEND=true` en `.env`, y aun así solo lista
los proveedores que tienen API key y modelo configurados. El valor por
defecto es `false` porque los textos son de estudiantes menores de edad:
aunque viajan anonimizados, el NER no es perfecto
(`03-decisiones-y-limitaciones.md`), y enviarlos a un servidor externo es
una decisión del proyecto, no algo que deba quedar activo por omisión.
Sin esa decisión, la nube se usa solo desde `scripts/comparar_modelos.py`
con los casos inventados de `evaluacion/casos/`. Cuando sí se usa desde
el frontend, el mensaje de "Trabajando…" avisa explícitamente que el
texto sale del equipo. El proveedor elegido se valida otra vez al
procesar el mensaje, no solo al armar el panel: la configuración la envía
el navegador, y un cliente modificado podría pedir un proveedor que no se
le ofreció; cualquier valor no disponible cae a Ollama.

**El componente es fijo (Crítico), no elegible.** La interfaz ofrecía
elegir entre Literal, Inferencial y Crítico, pero las 82 producciones del
corpus son todas del componente crítico (confirmado con el colegio y en
`producciones_textuales`), y `recuperar_vectorial` filtra la búsqueda por
componente: con Inferencial o Literal la recuperación devolvía siempre
cero ejemplos, sin ningún aviso, y el plan se generaba sin referencias.
Ofrecer una opción que en la práctica rompía la mitad del sistema era
peor que no ofrecerla. Si en el futuro se indexan producciones de otros
componentes, basta con volver a mostrar el selector con los que tengan
corpus (`COMPONENTE` en `frontend/app.py`).

**Identificación del estudiante.** Si el mensaje contiene un código
`EST_XXX`, se usa tal cual para enriquecer el plan con desempeño
histórico; si no, se genera un código `PROD_xxxxxxxx` (la misma función
que usa la ingesta por lotes), y el plan sale sin la parte histórica —el
caso normal para cualquier estudiante nuevo. *Desde el 15-oct-2026 la
cadena `v7` no usa todavía ese desempeño histórico* (pendiente;
`04-diseno-agentes.md`, §10): el código `EST_XXX` hoy solo tiene efecto
en el modo avanzado.

**Instrucciones cortas vs. modo avanzado — una distinción que se volvió
necesaria en la práctica.** El campo de instrucciones (`instrucciones_docente`)
se inserta dentro del prompt junto al resto del contexto, no lo
reemplaza; está pensado para ajustes de énfasis ("sé más exigente
citando evidencia"), no para un prompt completo. Se detectó en uso real
que alguien intentó "potenciar" el análisis pegando un prompt entero
propio en ese campo —que además nunca llegó a ejecutarse, porque lo
escribió en un mensaje sin adjuntar el documento—. Se corrigieron ambos
problemas: el aviso cuando llega texto sin archivo adjunto ahora explica
la causa en vez de solo repetir "adjunta un documento", y el campo de
instrucciones tiene un tope de 600 caracteres (se recorta con aviso si se
excede, explicando por qué: un bloque largo compite por espacio con las
reglas del prompt y puede empujar el conjunto fuera del presupuesto de
contexto — ver `04-diseno-agentes.md`, §8).

Para quien sí necesita control total sobre el prompt, existe el **modo
avanzado** (`Switch` + `TextInput` multilínea en el panel de
configuración), que expone `prompt_override` (ver
`04-diseno-agentes.md`, §7.3). Tiene su propio tope, más generoso (15 000
caracteres, con recorte y aviso), y el frontend advierte explícitamente
si el prompt no incluye `$texto_estudiante` (el modelo generaría el plan
sin ver el texto real) y, siempre que se usa, que desactiva la
verificación automática de citas y catálogo.

**Conversación después del análisis.** Antes, una vez entregado el plan,
cualquier mensaje sin archivo adjunto respondía "adjunta un documento":
el docente no podía pedir nada sobre el plan. Ahora, si en la sesión ya
hay un plan, un mensaje sin archivo se toma como un pedido para ajustarlo
("amplía el diagnóstico", "explica cada actividad en un párrafo", "haz
el mensaje al estudiante más cercano"), y el plan se reescribe con
`agents/refinamiento.py`. El refinamiento va fuera del grafo, porque no
hay que volver a leer el documento ni a buscar en Qdrant, y usa un prompt
propio (`refinamiento_v1.txt`) más corto que `plan_v4`, sin el ejemplo ni
los fragmentos de otros estudiantes: así queda espacio en el contexto para
un plan más largo (se permiten hasta 3 072 tokens de salida, frente a los
2 048 normales) y no se invita a copiar del ejemplo. Después de reescribir
se verifica solo la **fidelidad** (citas inventadas, ajenas o copiadas
del ejemplo, lecturas fuera del catálogo, afirmaciones del marco que no
existen): el docente puede pedir otra extensión u organización, y el
sistema no debe "corregirle" lo que pidió, pero tampoco puede permitir
que el plan diga del estudiante cosas que no escribió. Si el plan
ajustado ya no tiene las cuatro secciones, se avisa que sus citas no se
verificaron. Los ajustes se aplican al último plan de la sesión; el
análisis no se guarda en disco, así que no se puede retomar el ajuste de
una conversación de otro día. En una prueba real con `qwen2.5:7b`, pedir
"explica cada fortaleza y área de mejora en un párrafo" amplió el
diagnóstico de 175 a 268 palabras, con sus 5 citas verificables, en
232 s.

**Con `v7`, del 15 al 16-oct-2026: un enrutador por patrones.** La sesión
guardaba las piezas del plan (`plan_v7`) y seis patrones de texto
(«semana N», «fortaleza N», «lecturas», «mensaje», «nivel», «N semanas»)
decidían qué etapa rehacer. Lo que no reconocían rehacía el plan
completo, y reconocían poco: «la tercera semana», «¿por qué elegiste esa
oración?» o «hazlo más sencillo» costaban 20 a 40 minutos, y «sube el nivel
de las actividades» reescribía la síntesis porque decía «nivel».

**Desde el 17-oct-2026: G2, un grafo que entiende el pedido**
(`agents/conversacion.py`; diseño en `04-diseno-agentes.md`, §4.5). Un
modelo traduce lo que escribe el docente a una o varias operaciones de una
lista cerrada, y solo se rehace lo necesario:

| El docente escribe | Qué pasa | Tiempo aprox. |
|---|---|---|
| «¿por qué elegiste la fortaleza 2?» | Responde con lo que está en el plan; no cambia nada | ~2 min |
| «cambia la tercera semana por una actividad oral» | Solo la semana 3 | ~3 min |
| «cambia las semanas 3 y 5, y pon otras lecturas» | Esas dos semanas y las lecturas | ~6 min |
| «desarrolla más el área 1» | Solo ese análisis | ~3 min |
| «el área 2 en realidad es una fortaleza» | La pasa a fortaleza y reescribe la síntesis | ~4 min |
| «el nivel es inferencial» | Ese nivel queda, y se reescribe la síntesis | ~3 min |
| «hazlo más sencillo», «quita la semana 6» | Todas las semanas, **con confirmación** | ~12 min |

**El docente tiene la última palabra.** Si cambia el nivel o la categoría
de un punto, se acepta su criterio, y el diagnóstico guardado (tabla
`diagnosticos`) pasa a ser el suyo, marcado `ajustado_por_docente`.

**Confirmación de lo largo.** Si lo pedido tarda más de 10 minutos, la app
dice qué va a hacer y cuánto tarda, con botones «Sí, hazlo» y «No, déjalo
así». El estimado solo cuenta lo que se puede ejecutar: «hazlo de 20
semanas» no pide confirmación para después decir que el máximo es 12.

**Solo lo que cambió.** La respuesta muestra un resumen («Cambié: semana 3.
Lo demás quedó igual»), las secciones nuevas y, plegado, el plan completo
actualizado: antes cada ajuste volvía a imprimir unas 3 000 palabras.

**Aprobación.** Cada plan entregado o ajustado trae un botón «✅ Aprobar
plan» (o el comando `aprobar 10A-02`). Solo los planes aprobados quedan
como validados por el docente, y son los únicos que el agente podrá usar
para aprender (fase 4, banco de actividades validadas). Si el docente
ajusta un plan ya aprobado, la aprobación se quita: vale para la versión
que vio.

**Informe del grupo (fase 3).** Con al menos 3 planes entregados de un
grupo, el docente escribe **«informe 10A»**, **«informe 10A y 10B»** o
**«informe grado 10»** (con «desde el 1 de octubre» o «de 6 semanas»
opcionales). El informe entra a la cola (`INF-01`) y llega a la misma
conversación: distribución por nivel con barras de texto, debilidades y
fortalezas más frecuentes, comparación entre grupos, subgrupos para
trabajo diferenciado, alertas de diagnósticos incoherentes, síntesis y un
plan de aula para todo el curso. Las barras son de texto y no gráficos
porque Chainlit no guarda los gráficos en el historial (no hay
almacenamiento de archivos configurado): al reabrir la conversación
desaparecerían. Diseño en `04-diseno-agentes.md`, §4.6.

Los planes del modo avanzado no tienen piezas separadas: esos se siguen
reescribiendo completos con el refinamiento descrito arriba.

## 5. Visibilidad de progreso

El grafo corre con `astream(stream_mode="updates")`, que emite un evento
cada vez que *termina* un nodo; como el orden es fijo, al terminar uno se
abre el `cl.Step` del siguiente con un resumen al cerrarse ("N oraciones
extraídas", "N ejemplos encontrados", "corregido en N rondas"). Esto
alcanzaba para los dos primeros nodos (segundos), pero no para
`generar_plan`: un paso inmóvil durante 5-6 minutos es indistinguible de
un cuelgue para quien lo usa. Se agregó un *ticker* (`_tick_progreso`):
una tarea de `asyncio` que, mientras un paso está abierto, actualiza su
texto cada 15 segundos con el tiempo transcurrido, cancelándose apenas el
nodo termina o falla. Si una etapa falla, el paso queda marcado como
error con un mensaje claro, nunca un *traceback* crudo (ver también §7.2
sobre qué tanto detalle del error se expone).

**Con `v7`, además, el avance de cada agente.** El nodo `generar_plan`
emite eventos propios con `get_stream_writer` de LangGraph, y el grafo
corre con `stream_mode=["updates", "custom"]`. Cada evento ("Seleccionando
las evidencias del texto", "Escribiendo el análisis 3 de 6", "Diseñando la
semana 4 de 7"…) reemplaza el texto del paso abierto y reinicia su ticker.

**Desde el 16-oct-2026 el plan lo genera el trabajador de la cola (§5.1).**
El trabajador corre el mismo grafo con los mismos eventos, pero los guarda
en `trabajos.etapa`, y la etapa aparece en el mensaje de estado de la cola.
Los pasos con ticker se siguen usando en los ajustes por chat, que corren
en la app.

### 5.1 Cola de documentos (desde el 16-oct-2026)

Un plan `v7` tarda de 20 a 40 minutos, y antes se procesaba un documento
por mensaje, con el navegador abierto. Para un curso de 30 estudiantes eso
no era usable. Ahora cada documento entra a una **cola** y un **trabajador**
aparte genera los planes de a uno (`lectura_critica/cola.py`,
`lectura_critica/trabajador.py`, `scripts/trabajador_cola.py`). Va de a uno
porque Ollama comparte el equipo: dos planes a la vez no terminan antes.

| Pieza | Qué hace |
|---|---|
| App (`frontend/app.py`) | Copia cada documento **cifrado** a `cola_documentos/`, crea un trabajo por documento y responde con los identificadores. Entrega los planes terminados en la misma conversación, en orden. |
| Trabajador (proceso aparte) | Toma el siguiente pendiente, corre el grafo de siempre, guarda el plan cifrado y el diagnóstico, y borra el documento. Sigue aunque se cierren el navegador o la app. |
| Tabla `trabajos` | Estado de cada documento: `pendiente → en_curso → listo / error / cancelado`, y la etapa en curso. El nombre del archivo, las instrucciones y el plan se guardan cifrados. |
| Tabla `diagnosticos` | Nivel y evidencias del marco de cada plan, en claro (son solo códigos): la base del análisis grupal. |

**Grupo e identificador.** El docente escribe el grupo en el mensaje
(`GRUPO 10A`, `grupo 11B`, `Curso 9-2`): sirve para cualquier grado. Queda
recordado en la conversación; si nunca se indicó, la app lo pregunta antes
de encolar. Cada documento recibe `grupo-consecutivo` (`10A-07`), que no se
repite aunque se suba otro día. En el chat se muestra junto al nombre del
archivo, para que el docente sepa de quién es; en la base, ese nombre va
cifrado.

**Tiempo estimado.** La duración de un plan es la mediana de los últimos 10
terminados con el mismo modelo, o **40 minutos** mientras haya menos de 3
(lo medido con `v7` fue de 17 a 33 min; se prefirió no prometer de menos,
y con uno o dos planes un caso muy corto bajaría el estimado de todos). La
hora de inicio de cada documento suma lo que le falta al que está en curso
y la duración de los que van adelante, incluidos los de otros docentes,
porque la cola es una sola. El mensaje de estado se actualiza solo con la
conversación abierta, y el docente puede pedirlo escribiendo `estado`.

**Entrega.** Una tarea por sesión abierta (`_vigilante`) revisa la base
cada 10 segundos y entrega, en orden, lo terminado. Para no entregar el 3
antes que el 2, se detiene en el primero que no ha terminado. Cada entrega
se marca en la base antes de mostrarse, así que con la misma conversación
abierta en dos pestañas el plan aparece una sola vez. Lo que termina con la
conversación cerrada se entrega al reabrirla desde el historial
(`on_chat_resume`), que además recupera el grupo y el último plan para
seguir ajustándolo.

**Comandos.** `estado` muestra la cola; `cancelar 10A-03` o `cancelar cola`
sacan lo que aún no empezó (lo que ya empezó no se cancela). Los ajustes
por chat van al último plan entregado o al que se nombre (`10A-02: cambia
la semana 3`), y se guardan en la base: al volver a nombrarlo se recupera
ya ajustado.

**Casos borde.** Si el equipo se apaga con un plan en curso, al arrancar el
trabajador ese trabajo vuelve a `pendiente` y se rehace; los demás siguen
intactos. Si un documento falla, se entrega el error (sin detalles
internos) y la cola sigue. Si el trabajador no está corriendo (no da señal
en 90 segundos), el mensaje de estado lo advierte. Solo puede correr un
trabajador a la vez: un segundo se cierra solo (candado de PostgreSQL).

## 6. Autenticación, autorización y persistencia de conversaciones

**Modelo de amenaza que motivó esto.** Sin autenticación, cualquiera que
llegara a `localhost:8000` podía usar la herramienta, y las
conversaciones se perdían al cerrar la pestaña — dos problemas concretos:
no había forma de que un docente volviera a una consulta anterior, y dos
docentes usando la herramienta a la vez podían pisarse el uno al otro sin
que quedara registro de quién hizo qué.

**Tabla `docentes` (`db/schema.sql`)**, exclusiva para autenticar el
acceso a la herramienta, sin ninguna relación con datos de estudiantes:
usuario, `password_hash` con bcrypt (nunca texto plano), nombre.
`@cl.password_auth_callback` (`frontend/app.py`) verifica contra esta
tabla; sin este *callback*, Chainlit no exige login en absoluto.

**Persistencia con `@cl.data_layer` + `SQLAlchemyDataLayer`**, sobre el
esquema oficial de Chainlit (`db/chainlit_schema.sql`: `users`, `threads`,
`steps`, `elements`, `feedbacks`). Cada docente ve y reabre sus propias
conversaciones. No se configuró `storage_provider`: los archivos
adjuntos no se persisten ahí, coherente con que ya se borran del disco
tras procesarse (§8); solo el texto de los mensajes queda en la base.

**El historial se guarda cifrado.** Chainlit guarda cada mensaje (tabla
`steps`, columnas `input`/`output`) y el nombre de cada conversación
(`threads.name`, que arma con el primer mensaje del docente) en texto
plano, y esos mensajes incluyen el plan, que cita literalmente el texto
del estudiante. `db/historial_cifrado.py` define
`SQLAlchemyDataLayerCifrado`, una subclase de la capa de datos de
Chainlit que cifra esos campos al escribir (AES-256-GCM, con la clave
`ARCHIVOS_CLAVE`, y el prefijo `enc1:` para reconocerlos) y los descifra
al leer: el docente ve su historial normal y la base solo guarda texto
cifrado. Se intercepta en los puntos por donde pasa todo en Chainlit
2.12, verificados en su código fuente: `create_step` y `update_thread`
al escribir; `get_all_user_threads`, `get_step` y `get_favorite_steps` al
leer (así la búsqueda del panel lateral sigue funcionando sobre texto ya
descifrado). Un valor sin el prefijo se lee tal cual, y
`migrar_historial()` cifró las filas anteriores al cambio.

**Defecto de esquema encontrado por verificación, no por síntoma
evidente.** El esquema de Chainlit tomado de su documentación web estaba
desactualizado respecto a la versión instalada (2.12.0): a la tabla
`steps` le faltaba la columna `autoCollapse`, que `chainlit/step.py`
incluye siempre al serializar un paso. Cada inserción de paso fallaba en
silencio —Chainlit dispara esa escritura con `asyncio.create_task` sin
esperarla, así que el error solo quedaba en el log como `WARNING`, sin
romper el flujo visible—. Se corrigió agregando la columna, verificando
contra el código fuente instalado en vez de confiar de nuevo en la
documentación.

**Alta de cuentas: dos vías, mismo destino.**

1. `scripts/crear_docente.py`: CLI interactiva, respaldo sin dependencia
   del servidor web.
2. `/registro-docente`: formulario HTML servido por dos rutas montadas
   directamente sobre `chainlit.server.app`. Protegido con una clave de
   invitación compartida (`REGISTRO_DOCENTES_CLAVE`), y enlazado desde la
   propia pantalla de login mediante un script inyectado vía
   `custom_js` (`public/registro-link.js`) — Chainlit no ofrece una
   opción de configuración para agregar enlaces a esa pantalla, así que
   el script detecta la ruta `/login` en tiempo de ejecución y agrega el
   enlace al DOM, reintentando por un momento porque esa pantalla la
   renderiza React después de cargar el script.

**Hallazgo de enrutamiento no evidente.** `chainlit.server` registra, al
importarse, una ruta *catch-all* (`GET /{full_path:path}`, la que sirve
el `index.html` de la aplicación) **antes** de que Chainlit cargue el
script del usuario. Starlette resuelve por la primera ruta de la lista
que coincida en *path* y método, así que las rutas agregadas después
quedaban tapadas por ese *catch-all* — se comprobó directamente: `GET
/registro-docente` devolvía el `index.html` del SPA en vez del
formulario. Se resolvió reordenando manualmente esas dos rutas al
principio de `app.router.routes` justo después de registrarlas.

**Lo que falta:** no hay autorregistro sin clave (a propósito), ni
recuperación de contraseña, ni panel para desactivar cuentas (requiere
`UPDATE docentes SET activo = FALSE` manual), ni roles — todo docente
autenticado tiene el mismo nivel de acceso.

## 7. Endurecimiento de seguridad

Esta sección documenta cuatro medidas implementadas y verificadas de
forma explícita, cada una motivada por una superficie de riesgo concreta
de esta aplicación (no una lista genérica de buenas prácticas).

### 7.1 Prompt del sistema no manipulable por el usuario final

El riesgo: el *texto del estudiante* —no el docente— es la entrada menos
confiable de todo el sistema, y en modo avanzado un docente puede escribir
un prompt sin ninguna defensa propia contra inyección. La mitigación
(diseño y verificación completos en `04-diseno-agentes.md`, §7.1) vive en
la capa de agente, no en el frontend: cualquier prompt que llegue a
`generar_plan`, sea una plantilla versionada o un `prompt_override`,
recibe siempre las reglas de `agents/prompts/reglas_sistema.txt`
independientemente de lo que el docente haya escrito.

### 7.2 Rigor en los endpoints HTTP propios

**Fuga de detalles internos en mensajes de error.** Tanto
`/registro-docente` como el manejador de mensajes del chat devolvían el
texto crudo de cualquier excepción (`str(e)`) a quien hizo la petición
—podía incluir fragmentos de una consulta SQL o rutas internas—. Se
corrigió registrando la excepción completa en el log del servidor
(`logging`, nunca al cliente) y devolviendo un mensaje genérico; en el
chat se conserva únicamente el *tipo* de excepción
(`type(e).__name__`), suficiente para que el docente lo reporte sin
exponer el detalle.

**Ausencia de límite de intentos.** `/registro-docente` no tenía ninguna
fricción contra probar la clave de invitación por fuerza bruta o crear
cuentas en cadena. Se agregó un limitador en memoria por IP (5 intentos
cada 5 minutos) — suficiente para una única instancia de este tamaño; no
sustituye un limitador distribuido si el despliegue creciera a varias
réplicas. La clave de invitación se compara en tiempo constante
(`hmac.compare_digest`), para que el tiempo de respuesta no revele
cuántos caracteres iniciales de un intento coinciden con la real.

**HTML reflejado sin escapar (XSS).** El formulario ya escapaba el
usuario al devolverlo en el campo `value`, pero no en los mensajes de
"usuario duplicado" y "cuenta creada", que se insertan como HTML: un
usuario como `<script>…</script>` se ejecutaba en el navegador de quien
hacía la petición. Explotarlo exigía conocer la clave de invitación, lo
que acotaba el riesgo, pero se corrigió escapando el usuario en ambos
mensajes y se verificó con ese mismo *payload* contra las dos rutas.

### 7.3 Manejo de credenciales y llaves de API

Se auditó, por búsqueda en todo `src/` (no solo por inspección puntual),
que ninguna credencial (`DB_PASSWORD`, `REGISTRO_DOCENTES_CLAVE`,
`CHAINLIT_AUTH_SECRET`, `ANTHROPIC_API_KEY`, `GOOGLE_API_KEY`,
`QDRANT_API_KEY`) se imprime, se registra en log ni se devuelve en un
mensaje de error en ningún punto del código. Todas se leen una única vez
en `config.py` desde variables de entorno (`.env`, excluido del
repositorio) y se usan solo para autenticar contra su servicio
correspondiente.

### 7.4 Presupuesto de tokens: contexto de entrada y longitud de salida

Documentado en detalle en `04-diseno-agentes.md` (§8), incluido el
hallazgo de que la primera implementación de la alarma de contexto
(comparar el conteo de tokens que devuelve Ollama después de generar)
estaba mal concebida y se reemplazó por una estimación previa al envío.
Desde el frontend, dos medidas adicionales: el prompt personalizado del
modo avanzado, que no tenía ningún tope, ahora lo tiene (15 000
caracteres); y `OLLAMA_NUM_PREDICT` (2048, antes inexistente) acota los
tokens de salida de cualquier generación.

## 8. Privacidad del documento subido

Cada archivo que un docente sube se copiaba a
`Desarrollo/.files/<sesión>/`, una carpeta dentro de OneDrive —es decir,
sincronizada a la nube—, contradiciendo el uso efímero definido para
`leer_documento`: el texto se anonimiza dentro del grafo, pero el archivo
original, con los datos reales adentro, quedaba guardado. `frontend/app.py`
borra el archivo apenas termina el procesamiento, haya salido bien o mal.

**Una primera versión de ese borrado dejaba archivos atrás.** Solo se
borraba el primer documento adjunto (el único que se procesa); cualquier
otro adjunto del mismo mensaje —un segundo documento, o una imagen, que
Chainlit clasifica como `cl.Image` y el filtro de documentos ignora— se
quedaba en disco sin anonimizar, y Chainlit aceptaba hasta 20 archivos
de cualquier tipo y 500 MB por mensaje. Se encontraron dos PDF así en
`.files/`. Se corrigió en dos capas: (1) el manejador del mensaje borra
**todos** los adjuntos en un único `finally` que cubre cualquier salida
—éxito, error del grafo, mensaje sin documento válido o una excepción
antes de llegar al grafo—, verificado simulando cada uno de esos
caminos; y (2) `.chainlit/config.toml` restringe la subida a archivos
`.docx` o `.pdf` de hasta 20 MB, restricción que Chainlit valida también
en el servidor (`server.py:validate_file_upload`), no solo en el
navegador.

**Con la cola (desde el 16-oct-2026)** se aceptan hasta 20 documentos por
mensaje, y el archivo ya no se puede borrar apenas se procesa, porque
espera su turno. Antes de que el `finally` borre lo que Chainlit guardó en
`.files/`, cada documento se copia **cifrado** (AES-256-GCM) a
`cola_documentos/`. El trabajador lo descifra en una carpeta temporal solo
mientras lo lee y lo borra al terminar, con éxito o con error definitivo.
Un error pasajero lo conserva para el reintento. El nombre del archivo, que
suele traer el nombre del estudiante, se guarda cifrado en la tabla
`trabajos` y solo se muestra en el chat del docente que lo subió.

Por la misma razón se eliminó `drive_client.descargar_carpeta()`, que
nadie usaba pero que guardaba cada archivo de Drive en disco con su
nombre original, es decir, con el nombre real del estudiante: el mismo
problema ya resuelto en la ingesta (`01-base-conocimiento.md`), latente
para quien la llamara en el futuro.

**Defecto de clasificación de adjuntos (`cl.Pdf` no es un `cl.File`).**
Chainlit clasifica cada archivo subido según su tipo MIME en clases
mutuamente excluyentes —`Image`, `Pdf`, `Audio`, `Video`, o `File` para
todo lo demás—, todas hermanas entre sí, ninguna subclase de otra
(`chainlit/element.py:infer_type_from_mime`). El filtro original
(`isinstance(el, cl.File)`) nunca iba a detectar un PDF adjunto, solo
`.docx` u otros formatos que caen en la categoría por defecto. Como el
propio mensaje de bienvenida promete soporte para "Word o PDF", cualquier
PDF subido se ignoraba en silencio —el síntoma reportado fue que la
interfaz parecía "quedarse pegada cargando el archivo" sin ningún error
visible—. Confirmado leyendo el código fuente de Chainlit, no solo por el
síntoma; corregido aceptando ambas clases (`isinstance(el, (cl.File, cl.Pdf))`).

**Aprendizaje: solo de lo que el docente aprueba (desde el 17-oct-2026).**
Hasta esa fecha, `ingest/aprendizaje.py` incorporaba cada producción
analizada, anonimizada, a la base de ejemplos, de forma automática y sin
aprobación del docente. Desde el 15-oct esa base ya no se usaba para
generar planes (la cadena `v7` se apoya en referentes teóricos), así que
solo acumulaba textos de menores sin un propósito. Por decisión del
proyecto quedó **apagado** (`APRENDER_DE_PRODUCCIONES=false`, el valor por
defecto), y el único aprendizaje es el **banco de actividades aprobadas**
(`04-diseno-agentes.md`, §4.7): cuando el docente aprueba un plan o el
plan de aula de un informe, sus actividades sirven de referencia para los
planes de todos los docentes del colegio. Del texto del estudiante no se
guarda nada para aprender. La regla de minimización de la versión anterior
(texto anonimizado y cifrado, código sin vínculo con el estudiante) sigue
en el código por si el proyecto decide volver a activarla.

## 9. Identidad visual

Nombre configurado en `.chainlit/config.toml` (`[UI].name`); logo y
favicon por convención de archivo en `public/` (`logo_light.png`,
`logo_dark.png`, `favicon.png`), que Chainlit detecta automáticamente sin
configuración adicional.

## 10. Qué se verificó y qué queda pendiente de verificar en navegador

**Verificado de forma programática (fuera de la interfaz), con
evidencia reproducible:**

- El grafo completo, de punta a punta, con los tiempos citados en §2.
- Login contra la tabla `docentes` (usuario/contraseña correctos e
  incorrectos) y creación automática de la fila en `users` al iniciar
  sesión.
- El formulario de registro: clave incorrecta rechazada, clave correcta
  crea la cuenta, usuario duplicado rechazado, límite de intentos activo.
- El modo avanzado (`prompt_override`): sustitución correcta de
  `$texto_estudiante`, comportamiento seguro sin ningún marcador `$`, y
  que la revisión automática efectivamente se salta salvo que el primer
  borrador ya tenga las cuatro secciones.
- La defensa contra inyección de prompt, con el caso de prueba real del
  proyecto (§7.1 de `04-diseno-agentes.md`).
- Las cuatro medidas de endurecimiento de seguridad (§7), cada una con su
  propia prueba positiva y negativa.
- Las 176 pruebas de `tests/` pasan sin regresión (17-oct-2026). Cubren
  formato, citas, catálogo, revisión, refinamiento, cifrado, historial
  cifrado, proveedores de LLM y límite de tokens, la cadena `v7` con un
  modelo simulado, el tipo de producción, G2, G3, la cola y el banco de
  actividades; estas tres últimas, contra PostgreSQL y Qdrant reales.

**Verificado en el navegador (16 y 17 de octubre de 2026)**, con Microsoft
Edge manejado por Playwright, una cuenta de docente temporal y casos
inventados (los datos de prueba se borraron después):
- **Cola:** subir 3 documentos con `GRUPO 10A`, identificadores
  `10A-01` a `10A-03` con hora estimada, `estado`, `cancelar 10A-03`.
- **Entrega:** el plan de 10A-01 apareció en el chat abierto; con el
  navegador cerrado, 10A-02 terminó y, al reabrir la conversación,
  apareció una sola vez.
- **G2:**
  - una pregunta respondida sin cambiar el plan, con la cita exacta del
    estudiante;
  - «la segunda semana» rehízo solo la semana 2;
  - «hazlo más sencillo» pidió confirmación con botones;
  - aprobar con botón y con comando;
  - «el nivel es inferencial» dejó ese nivel, y el diagnóstico quedó
    marcado como ajustado por el docente.
- **G3:** «informe 11C» (sin planes) se rechazó; «informe 10A» llegó con
  todas sus secciones en 13 minutos.

**Pendiente de verificación directa en el navegador:** el enlace de
registro en la pantalla de login y el modo avanzado operado desde los
controles reales de la interfaz.

## 11. Limitaciones conocidas

- Sin roles: cualquier docente autenticado tiene el mismo acceso.
- Un solo modelo de 7B en una GPU de 4 GB atiende una generación a la
  vez: los documentos de todos los docentes comparten una sola cola, y
  un ajuste por chat comparte Ollama con el plan que se esté generando.
- Los gráficos no se guardan en el historial (Chainlit no tiene
  almacenamiento de archivos configurado): por eso el informe grupal usa
  barras de texto.
- El botón «✅ Aprobar plan» puede no aparecer al reabrir una conversación
  antigua; el comando `aprobar 10A-02` funciona siempre.
- La respuesta llega completa al final, no palabra por palabra.
- Qdrant, Chainlit y el trabajador de la cola no arrancan solos con la
  máquina en el equipo de desarrollo (en el colegio los arranca
  `scripts/iniciar_sistema.ps1`).
- El limitador de intentos de `/registro-docente` es en memoria de
  proceso: se reinicia si Chainlit se reinicia, y no coordina entre
  varias réplicas si el despliegue creciera.
- El modo avanzado no valida el prompt personalizado más allá de avisar
  si falta `$texto_estudiante` (ver `04-diseno-agentes.md`, §10).

## 12. Trabajo pendiente

Verificar en el navegador lo que queda pendiente en §10; validar con un
docente el catálogo de lecturas y la lista de evidencias por tipo de
producción; usar el sistema un tiempo en el colegio y, con producciones
reales, volver a medir (ver `06-evaluacion-prompts.md`).
