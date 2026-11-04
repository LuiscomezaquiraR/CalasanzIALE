# Decisiones de diseño y limitaciones conocidas

Este documento reúne los problemas reales que fueron apareciendo al
convertir el diseño original en código funcional, y las decisiones que se
tomaron para resolverlos —o, en algunos casos, para dejarlos
explícitamente sin resolver en vez de improvisar una solución que
pudiera introducir un error silencioso. Sirve como insumo directo para la
sección de limitaciones de la tesis, y también como memoria de por qué
las cosas quedaron como quedaron, para no volver a investigar lo mismo en
una sesión futura.

## Lo que se encontró al portar el script de migración

El script original que migraba el Excel de resultados a PostgreSQL tenía
varios problemas que solo salieron a la luz al revisar los datos reales
con detenimiento, no al leer el código en abstracto.

El más importante es que la opción correcta de cada ítem estaba fijada en
`'A'` como valor por defecto —el propio comentario del script admitía que
era un placeholder pendiente de resolver. Revisando el Excel se encontró
que la respuesta correcta real sí estaba disponible, en una fila llamada
"Opción de clave correcta" dentro de las hojas `matriz respuestas 10 a` y
`10 b`. Antes de usarla hubo que confirmar que esa clave fuera la misma
para ambos cursos —tenía sentido que lo fuera, al ser el mismo examen, y
efectivamente los 40 valores coincidían entre las dos hojas— para poder
usarla como fuente única sin preocuparse por a qué curso pertenece cada
estudiante.

Un segundo problema, más sutil, era que el número de cada ítem se
calculaba como `26 + índice de columna`, asumiendo que las columnas
del Excel siempre vienen en ese orden exacto. Los encabezados reales de
la hoja `Resp_respuestas` sí traen el número de ítem explícito (algo como
`"Item 28 - S1"`), así que el script nuevo lo extrae de ahí directamente
en vez de confiar en una posición fija.

También apareció una inconsistencia de nombres: el script original creaba
una vista materializada llamada `desempenio_individual_materializado`,
pero tanto la guía de implementación como las consultas SQL de referencia
ya escritas usaban el nombre `desempenio_individual` en varios lugares.
Se optó por fijar `desempenio_individual` como nombre canónico —una vista
normal, no materializada, dado el volumen de datos actual— porque era el
nombre que ya tenía más referencias corriendo por el resto del proyecto.

## El curso de los 73 estudiantes: de "pendiente" a resuelto

`Resp_respuestas` mezcla en una sola lista a los estudiantes de 10A y de
10B, sin ninguna columna que diga a cuál pertenece cada fila. Al
principio se estimó, a partir de los porcentajes de omisión de cada hoja
de estadísticas (un 2,8% de omisión en un grupo solo puede corresponder a
1 estudiante de un total de 36), que ambos cursos tenían 36 estudiantes
—pero eso solo sumaba 72, uno menos de las 73 filas reales, sin explicar
de dónde salía la fila sobrante. Con esa incertidumbre, la migración
inicial marcó a los 73 estudiantes con `curso = 'PENDIENTE'` en vez de
asignarles un curso adivinado.

En el camino se consideró también asignar el curso al azar, con la idea
de que así ningún estudiante quedaría "en desventaja" frente al sistema
de agentes por pertenecer a una sección u otra. Se descartó: el curso
nunca fue un dato que comprometiera el anonimato —no identifica a nadie,
solo son las tablas sin nombres las que ya garantizan eso— así que
aleatorizarlo no sumaba privacidad, y en cambio sí habría fabricado un
dato falso con apariencia de real, capaz de arruinar silenciosamente
cualquier análisis que agrupara por curso. La preocupación de fondo —que
el sistema no trate distinto a un estudiante por su sección— se resolvió
mejor como principio de diseño de los agentes (ver
`01-base-conocimiento.md`) que corrompiendo el dato.

Poco después se confirmó el corte real: los primeros 37 estudiantes
migrados (`EST_001` a `EST_037`) son de 10A, y el resto (`EST_038` a
`EST_073`, 36 estudiantes) de 10B —37+36 sí explica las 73 filas
completas, y de paso aclara por qué la estimación por porcentaje de
omisión se quedaba corta en uno: no era un dato faltante, era que 10A
tiene un estudiante más de lo que esa estimación asumía. `curso_de_estudiante()`
en `ingest/excel_to_postgres.py` ya aplica este corte, y los 73 registros
en la base de datos real se actualizaron con una consulta puntual en vez
de tener que re-correr toda la migración desde cero.

## El ítem 41: una columna sin encabezado que cambiaba los porcentajes de 10B

La misma revisión encontró que la fila de clave de respuestas correctas
tiene 41 valores, uno más de los 40 ítems con encabezado en
`Resp_respuestas` (26 a 65). La primera versión de la migración usó solo
esos 40 e ignoró el valor 41 como una pregunta abierta menor. No lo era.

Al investigarlo, inspeccionando solo encabezados, la fila de la clave y
conteos (nunca nombres), apareció una columna **sin encabezado** justo
después del ítem 65 con respuestas A-D, pero únicamente para los 36
estudiantes de 10B; en 10A está vacía para todos. A su lado, también sin
encabezado, el Excel trae los totales que calculó el colegio para esos
mismos 36 estudiantes (por ejemplo, 28 correctas, 68,3 %). Esos totales
solo cuadran contando 41 preguntas: 28/41 = 68,3 %. Recalculados con la
clave de 41 valores coinciden en los 36 estudiantes; con solo las 40
preguntas con encabezado, coincidían en 9. Es decir, los porcentajes de
10B que había en la base de datos no eran los del colegio.

La corrección (`ingest/excel_to_postgres.py`) reconoce como ítem la
columna sin encabezado que sigue al último ítem si contiene respuestas
A-D, y solo registra respuestas de un ítem para los cursos donde alguien
lo respondió. Lo segundo es importante: registrar el ítem 41 como
"omitido" para los 37 estudiantes de 10A les habría bajado el porcentaje
por una pregunta que nunca se les hizo. Tras la corrección, 10B queda
evaluado sobre 41 preguntas, 10A sobre 40, y los 36 estudiantes de 10B
coinciden exactamente (correctas y porcentaje) con los totales del Excel.

Dos datos no se pueden derivar del archivo. El componente (Crítico) lo
confirmó el autor del proyecto. El número de la pregunta no: se asumió
**66**, el siguiente al 65, y queda como supuesto explícito hasta
contrastarlo con el cuadernillo del simulacro.

De paso se corrigió que la migración no se podía volver a correr: creaba
una evaluación nueva por estudiante en cada ejecución. Ahora reutiliza la
existente, es idempotente, y tiene un modo `--simular` que termina en
`ROLLBACK`; así se agregó el ítem 41 sobre la base real sin duplicar nada.

## Un bug de privacidad que se evitó a tiempo

Al probar el pipeline de anonimización con documentos de prueba, se
confirmó que el modelo de spaCy en español (`es_core_news_md`) no usa el
mismo esquema de etiquetas que el script original asumía. El script
original mapeaba etiquetas al estilo inglés —`PERSON`, `GPE`, `DATE`,
`ORG`— pero el modelo en español en realidad etiqueta con solo cuatro
categorías: `PER`, `LOC`, `ORG` y `MISC`. La consecuencia práctica es que
`"PERSON"` nunca coincidía con `"PER"`, así que los nombres de personas
—el dato más sensible de todos, tratándose de menores de edad— jamás se
habrían anonimizado si ese código hubiera corrido tal cual contra datos
reales. Se detectó al inspeccionar directamente qué etiquetas producía el
modelo instalado, antes de escribir el mapeo definitivo, y se corrigió
usando las etiquetas reales. La prueba con documentos dummy después
confirmó que un nombre inventado ("Pedro Ramírez") sí queda reemplazado
por `[PERSONA]` en el texto final.

En el mismo módulo se encontró un segundo problema, esta vez de
integridad de datos más que de privacidad: el indexador de Qdrant
asignaba a cada punto un identificador numérico que reiniciaba en cero en
cada lote (`id=i` dentro de un `for` que arrancaba de nuevo por cada
tanda de oraciones), lo que significa que el segundo lote de cualquier
documento habría sobrescrito silenciosamente los puntos del primero. Se
corrigió generando un identificador único (`uuid4`) por punto,
independiente del lote al que pertenece.

La misma prueba con documentos dummy también dejó ver que el NER de
spaCy no es perfecto: en una de las oraciones, la palabra "Según" (al
inicio de "Según ella, el autor...") se clasificó erróneamente como
persona y quedó reemplazada por `[PERSONA]`. No es un riesgo de
privacidad —el error va en la dirección seguridad, anonimizando de más,
no de menos— pero sí afecta la legibilidad del texto indexado, y conviene
tenerlo presente como una limitación conocida del modelo en vez de
asumir que la anonimización automática es perfecta.

## El nombre del archivo también es un dato de identidad, y casi se pasa por alto

Todo el diseño de anonimización hasta ese punto se había concentrado en
el *contenido* del texto —spaCy NER reemplazando nombres dentro del
documento— pero al listar por primera vez la carpeta real de Drive
apareció un ángulo que no se había considerado: los archivos venían
nombrados con el nombre y apellido real del estudiante (por ejemplo,
`"Apellido Nombre 10a.docx"`). Esos nombres de archivo se imprimieron una
vez en la salida de una consulta de diagnóstico, antes de notar el
problema —una exposición real, aunque acotada a esta conversación de
trabajo y sin que el dato saliera del entorno de desarrollo ni tocara el
repositorio.

La causa de fondo era que `drive_client.descargar_archivo()` conservaba
el nombre original del archivo al bajarlo a disco, así que aunque el
*contenido* quedara anonimizado, el nombre del archivo en el staging
local seguía revelando de quién era. La corrección, descrita con más
detalle en `01-base-conocimiento.md`, fue desacoplar las producciones
textuales del código `EST_XXX` de las pruebas de opción múltiple: cada
documento recibe un identificador nuevo (`PROD_xxxxxxxx`) en el momento
de procesarlo, el nombre real solo se usa en memoria para determinar la
extensión del archivo, y nunca se escribe a disco ni a ninguna base de
datos. La ingesta real de los 82 documentos ya corrió sobre esta versión
corregida.

## Un segundo problema de certificados, en una librería distinta

El fix de certificados SSL de Norton (`02-infraestructura-entorno.md`)
resultó no cubrir todo: al intentar listar la carpeta de Drive por
primera vez, `httplib2` —la librería que usa `google-api-python-client`
por debajo— falló con el mismo `CERTIFICATE_VERIFY_FAILED`, a pesar de
que `PIP_CERT`/`REQUESTS_CA_BUNDLE`/`SSL_CERT_FILE` ya estaban
configuradas. La razón es que `httplib2` no lee esas variables de
entorno: toma la ruta de `certifi.where()` directamente al importarse.
La solución más robusta no fue agregar una cuarta variable de entorno
especial para esta librería, sino agregar el certificado de Norton
directamente al archivo `cacert.pem` que trae instalado el paquete
`certifi` dentro del entorno virtual —así cualquier librería que dependa
de `certifi.where()`, no solo `httplib2`, queda cubierta de una vez.

## El umbral de similitud tuvo que recalibrarse con datos reales

La especificación original proponía un `score_threshold` de 0.7 para las
búsquedas en Qdrant, basado en ejemplos ilustrativos donde los resultados
relevantes rondaban 0.8-0.9. Al probar la búsqueda semántica contra los
seis puntos indexados de los documentos dummy, la consulta "crítica
social en la sociedad" devolvía una lista vacía —no por ningún error en
el código, sino porque el mejor resultado real puntuaba 0.68, justo por
debajo del umbral. Quitar temporalmente el filtro de score confirmó que
la búsqueda y los filtros de payload funcionaban correctamente; el
problema era solo el número mágico heredado de la especificación. El
umbral por defecto se bajó a 0.5, pero esto se hizo con una muestra de
apenas dos documentos y seis oraciones —hay que revisarlo de nuevo una
vez haya un volumen real de producciones textuales indexadas, porque el
comportamiento de los scores puede cambiar con más variedad de contenido.

## Limitación de hardware

La GPU disponible tiene 4 GB de VRAM, que alcanza para correr BGE-M3 pero
no deja demasiado margen si en algún momento Docling y el modelo de
embeddings necesitan estar cargados en memoria al mismo tiempo durante
una ingesta real de muchos documentos. Todavía no se ha probado ese
escenario de carga simultánea a fondo; es un riesgo identificado, no un
problema ya resuelto.

## Docker: bloqueado durante el desarrollo, resuelto para el despliegue

Durante casi todo el desarrollo, WSL2 no funcionó en esta máquina y eso
impidió usar `docker-compose.yml`; PostgreSQL y Qdrant se instalaron y
administran manualmente. El 13-oct-2026 se reparó WSL2. Al revisar el
compose antes de usarlo se encontró que, tal como estaba, habría
publicado la base y el índice a toda la red y arrancado Qdrant sin
clave; se corrigió y se probó (`02-infraestructura-entorno.md`). Queda
como el camino de instalación para el colegio, con un comando
(`docker compose up -d`) y una guía completa
(`09-despliegue-colegio.md`). El equipo de desarrollo sigue con los
servicios nativos.

## Sobre la documentación anterior

`ARQUITECTURA_RAG_ESPECIFICACION.md` y `GUIA_IMPLEMENTACION_LOCAL.md`,
junto con los scripts originales `migracion_excel_a_postgresql.py` y
`pipeline_rag_ingesta.py`, se retiraron del repositorio el 13-oct-2026
(siguen en el historial de git). Describían el diseño tal como se pensó
al principio del proyecto, antes de que aparecieran los problemas que se
documentan aquí (por ejemplo, asumían un despliegue con Docker sin las
correcciones de seguridad que resultaron necesarias, y una interfaz en
Streamlit), y su lógica ya estaba portada a `src/lectura_critica/`. La
descripción técnica vigente es la de esta carpeta.

## Lo planeado frente a lo construido

La matriz metodológica (`Fases_Metodologicas.xlsx`, documento de planeación del proyecto que se conserva fuera del repositorio) y el
cronograma se escribieron antes de construir. Varias herramientas y
roles cambiaron en el camino; esta tabla los reúne con su razón, para que
la tesis no describa un sistema distinto del que existe.

| Plan original | Lo construido | Razón del cambio |
|---|---|---|
| Cuatro agentes lógicos: Planner, Explainer, Quiz Generator, Progress Coach | Tres grafos. **G1, el plan individual:** `leer_documento` → `recuperar_vectorial` → `generar_plan`, donde `generar_plan` es una **cadena de agentes especializados** (`v7`): selector de evidencias, redactor analítico, sintetizador, diseñador de semanas, curador de lecturas y redactor del mensaje, con pasos deterministas entre ellos. **G2, la conversación sobre un plan:** interpreta el pedido del docente y rehace solo lo necesario o responde. **G3, el informe del grupo.** Una cola con un trabajador aparte los ejecuta. Además, un componente en desarrollo, el lector de borradores manuscritos | La necesidad real del colegio resultó ser una sola: un plan de mejora por producción, verificable por el docente. La planificación (*Planner*) quedó repartida en agentes con una sola tarea cada uno, porque un modelo de 7B no sostiene un documento largo en una sola llamada (`06-evaluacion-prompts.md`, `v6`). La explicación (*Explainer*) la cumplen el plan y los ajustes por chat. *Quiz Generator* y *Progress Coach* quedaron como trabajo futuro (`04-diseno-agentes.md`, §2-§4.4) |
| Interfaz en Streamlit | Chainlit | Chainlit trae de fábrica lo que el docente necesitaba: chat con archivos adjuntos, pasos de progreso por nodo, autenticación y persistencia de conversaciones (`05-frontend.md`) |
| Aprobación humana del plan con `interrupt()` de LangGraph | El plan se entrega con advertencias verificadas, el docente lo ajusta conversando y lo **aprueba** con un botón (17-oct-2026); lo largo pide confirmación antes de ejecutarse | La verificación automática (citas, catálogo, referentes) reemplaza la aprobación paso a paso; la aprobación final la da el docente, que tiene la última palabra en el diagnóstico. **Solo lo aprobado alimenta el aprendizaje del agente** (banco de actividades); el aprendizaje automático sin aprobación, que existió del 5 al 17-oct, se apagó |
| Persistencia de estado con `SqliteSaver` | Historial en PostgreSQL vía la capa de datos de Chainlit, cifrado | El grafo es acíclico y corre de una vez; lo que se necesitaba persistir eran las conversaciones del docente, no puntos de control intermedios del grafo |
| Evaluación con DeepEval (fidelidad y relevancia > 0,60, un LLM como juez) | Métricas deterministas (`evaluacion/metricas.py`) + rúbrica humana a ciegas | Un LLM juez de 7B en el mismo equipo es lento y no determinista: el mismo plan puede recibir notas distintas. Las métricas deterministas verifican lo verificable sin ambigüedad (cada cita existe o no en el texto), y lo pedagógico lo valora una persona con la rúbrica |
| Herramientas MCP para consultar Qdrant | Llamada directa desde el nodo (`rag/retriever.py`) | Con un único consumidor, MCP agregaba un proceso y un protocolo sin beneficio |
| Docker Compose | Servicios nativos en desarrollo; Docker Compose (corregido) para el colegio | WSL2 no funcionó en esta máquina hasta el 13-oct-2026 (`02-infraestructura-entorno.md`, `09-despliegue-colegio.md`) |
| Docling con OCR para imágenes de exámenes | Docling para `.docx` y `.pdf`; las fotos de borradores van por un módulo aparte, en desarrollo | El corpus real llegó en Word y PDF. Para fotos de manuscritos se midió que un modelo de visión corrige la ortografía al transcribir, lo que impide detectarla (`08-lector-de-borradores.md`, rama `prueba/manuscritos`) |
| Regla `TextoRevisadoHumano = True` antes de indexar | En el corpus de producciones se indexó todo como `pendiente` (corpus congelado desde el 17-oct). En el banco de actividades, la regla se cumple: **solo entra lo que el docente aprueba** | El corpus de producciones no tenía revisión docente y el agente dejó de usarlo; el aprendizaje que sí usa el agente exige aprobación (`04-diseno-agentes.md`, §4.7) |
| Un documento por análisis | Hasta 20 documentos por mensaje en una cola, con hora estimada; informes por grupo o grado | Un curso de 30 estudiantes a 20-40 minutos por plan no era usable de a uno, con el navegador abierto (`05-frontend.md`, §5.1) |
| Python 3.12 | Python 3.11 | Es la versión que se instaló en la máquina de desarrollo (`02-infraestructura-entorno.md`); no cambia el diseño |

Lo que se mantuvo tal cual: PostgreSQL con pgcrypto, spaCy para la
anonimización, BGE-M3 de 1 024 dimensiones, Qdrant con similitud coseno,
LangGraph con estado tipado, Ollama con `qwen2.5:7b` y operación
completamente local.

## Tres decisiones del 13 al 15 de octubre de 2026

**1. El análisis no usa textos de otros estudiantes.** El RAG sobre las
producciones nació para darle al modelo ejemplos de cómo escriben otros
estudiantes. En la práctica, el modelo llegó a citar esos fragmentos como
si fueran del estudiante evaluado (`06-evaluacion-prompts.md`). Ese error
en el análisis se redujo, pero ninguna regla del prompt lo eliminó. La
decisión fue cortarlo de raíz: el agente ya no recibe textos ajenos. El
RAG se reorientó a **referentes teóricos verificados**, en la colección
`referentes_teoricos` (`01-base-conocimiento.md`), que además le dan al
plan un sustento académico citable. Las producciones se siguieron
incorporando a su colección hasta el 17-oct-2026, cuando se apagó el
aprendizaje automático; los análisis agregados se hacen ahora con los
diagnósticos de cada plan (G3).

**2. De un prompt largo a una cadena de agentes.** El proyecto pidió un
plan más desarrollado: tres fortalezas y tres áreas en párrafos
académicos, semanas detalladas y citas autor-año. El primer intento,
`v6`, fue un solo prompt largo. Con un modelo de 7B, rellenó copiando
frases de su ejemplo, citó mal las fuentes (14 citas con formato incorrecto) y tardó ~57 minutos por plan. La
solución, `v7`, divide el trabajo en etapas cortas y deja en el código lo
que se puede garantizar: citas literales por número de oración, texto
exacto de la evidencia del marco, lecturas solo del catálogo, la tabla de
semanas coherente con su desarrollo y solo fuentes verificadas. El costo es
el tiempo: entre 28 y 34 minutos por plan en las primeras pruebas, y de 17
a 72 minutos en las del 16 y 17 de octubre, según la memoria libre.

**3. Un solo nodo de generación.** Durante unas horas el grafo tuvo dos
nodos de generación casi iguales, el plan breve `v5` y el extendido `v7`,
con una arista condicional entre ellos. Se unificaron en uno: `generar_plan`
ejecuta la cadena `v7`. `v5` queda documentado como versión histórica y
sus prompts se conservan para reproducir la evaluación. El modo avanzado,
el prompt propio del docente, sigue usando la generación de un solo
prompt dentro del mismo nodo.

**Limitación que se mantiene.** La cadena garantiza la forma, las citas y
las fuentes, pero el criterio pedagógico sigue siendo el de un modelo de
7B. En las pruebas reales confundió una crítica del estudiante al autor
con una debilidad del estudiante. Se agregó una verificación que detecta
las formulaciones típicas ("la autora omite…", "el texto no explica…"),
pero no cubre todas las formas posibles. La rúbrica humana sigue siendo
indispensable.

## Cinco decisiones del 16 y 17 de octubre de 2026

**1. Una cola con un trabajador aparte.** Generar un plan tarda decenas
de minutos con un modelo local. En vez de correr el grafo dentro de la
app, cada documento entra a una cola en PostgreSQL y un proceso aparte
lo procesa de a uno: dos a la vez no terminan antes, porque comparten
Ollama. El docente puede cerrar el navegador y recibe los planes en el
mismo chat al volver. Un error pasajero se reintenta en lugar de
perder el documento: el 17-oct dos planes reales fallaron por un tiempo
de espera con el equipo saturado.

**2. El chat entiende el pedido (G2).** El enrutador por patrones de
texto acertaba el 28 % de 40 pedidos realistas y rehacía el plan
completo cuando no reconocía uno. Un modelo que solo **clasifica** el
pedido en una lista cerrada de operaciones acierta el 90 % (87 % con 15
pedidos nuevos de validación). Se descartó un agente con herramientas
que decida sus pasos: con 7B no es confiable.

**3. Los números del informe grupal los calcula el código (G3).** El
modelo solo redacta la síntesis, y se rechaza si escribe una cifra que
no está en los conteos. El plan de aula reutiliza la etapa de semanas de
la cadena `v7`.

**4. El tipo de producción se detecta.** Los casos de evaluación eran
comentarios de un texto ajeno, pero las primeras producciones reales
fueron ensayos de opinión, y la cadena suponía siempre un autor. Ahora
el código detecta el tipo y ofrece al modelo solo las evidencias que se
pueden observar en él; la lista la valida un docente del colegio. Se
eligió que lo detecte el sistema, y no que lo diga el docente, porque
las consignas cambian entre actividades.

**5. El agente aprende solo de lo aprobado.** Se aprenden las
actividades de los planes aprobados, compartidas por todos los
docentes, y no los diagnósticos: cada estudiante y cada texto son
únicos. El aprendizaje automático de textos de estudiantes se apagó.

**Limitaciones que quedan al cerrar el ciclo.**
- E8 (validez de un enunciado) se sigue asignando con facilidad como
  fortaleza, y el nivel puede quedar inflado: por eso el plan lo
  presenta como propuesto y el docente lo confirma al aprobar.
- La lista de evidencias por tipo de producción es provisional hasta
  que la valide un docente de lenguaje.
- Los casos de evaluación no representaban las producciones reales:
  hacen falta más producciones reales para volver a medir.
- El tiempo por plan depende mucho de la memoria libre del equipo (de
  17 a 72 minutos en las pruebas).

Historia completa, versión por versión: `10-historial-de-versiones.md`.

## El alcance de este tramo de trabajo

Todo lo anterior corresponde únicamente al primer objetivo específico:
construir la base de conocimiento a partir de registros académicos y
producciones textuales, salvo la sección "Lo planeado frente a lo
construido" y las decisiones de octubre, que abarcan todo el proyecto.
Los grafos de LangGraph (`agents/`), la cola (`cola.py`, `trabajador.py`)
y la interfaz de chat en Chainlit (`frontend/`) ya están construidos
sobre esta base y tienen sus propios documentos de
decisiones, hallazgos y limitaciones: `04-diseno-agentes.md` (objetivo 2)
y `05-frontend.md` (objetivo 3), con la evaluación de prompts y modelos en
`06-evaluacion-prompts.md`. Los anexos y evidencias por objetivo están en
`07-anexos-y-resultados.md`.
