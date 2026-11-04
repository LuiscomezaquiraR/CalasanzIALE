# Base de conocimiento del sistema multiagente

Este documento cubre el primer objetivo específico del proyecto: construir
una base de conocimiento mediante un repositorio RAG a partir de los
registros académicos y las producciones textuales de los estudiantes de
grado 10°, para estructurar la información que necesita el sistema
multiagente. Lo que sigue es exclusivamente esta capa de datos; los
objetivos 2 y 3 —el agente (`agents/`) y la interfaz con la que lo opera
un docente (`frontend/`)— ya están construidos sobre ella y se documentan
en `04-diseno-agentes.md` y `05-frontend.md` respectivamente.

## Por qué dos motores distintos

Desde el principio del diseño se decidió no meter todo en un único
almacén de datos. Los resultados de las pruebas tipo Saber son numéricos
y estructurados —una opción marcada, correcta o incorrecta, un
porcentaje— y ese tipo de dato se consulta mejor con SQL exacto que con
búsqueda semántica: no tiene mucho sentido preguntarle a un motor
vectorial qué tan "parecido" es un 85% a un 90%. Las producciones
textuales, en cambio, son texto libre donde lo que interesa es el
significado, no coincidencias exactas de palabras, y ahí sí tiene sentido
un motor de similitud vectorial. Por eso la base de conocimiento vive en
dos sistemas que se complementan: PostgreSQL para todo lo estructurado, y
Qdrant para las producciones textuales una vez anonimizadas y convertidas
en embeddings. Qdrant guarda además, desde el 15-oct-2026, una segunda
colección: los **referentes teóricos** que sustentan el análisis (ver la
última sección). El agente (`04-diseno-agentes.md`) consulta las fuentes
por separado y combina lo que encuentra, en vez de forzarlas a convivir en
un mismo índice.

## El modelo de datos en PostgreSQL

El esquema completo vive en
[`src/lectura_critica/db/schema.sql`](../src/lectura_critica/db/schema.sql)
y se organiza alrededor de un estudiante anonimizado que puede tener
varias evaluaciones, y cada evaluación puede tener respuestas de opción
múltiple, una producción textual asociada, y un resumen agregado por
componente:

```
estudiantes_anonimizado ──┬── evaluaciones ──┬── respuestas_itemizadas ── items_saber
                           │                   ├── producciones_textuales
                           │                   └── resultados_agregados_por_componente
                           └── (vista) desempenio_individual
```

`estudiantes_anonimizado` no guarda nada más que un código tipo `EST_XXX`
y el curso —ninguna identidad real toca esta base de datos. `items_saber`
es el catálogo de los 41 ítems del examen (26 a 66), clasificados en los
tres componentes de lectura crítica (Literal, Inferencial, Crítico) y con
su opción correcta; el ítem 66 solo se aplicó en 10B (ver
`03-decisiones-y-limitaciones.md`). `evaluaciones` une a un estudiante con una presentación
del examen, y `respuestas_itemizadas` guarda el detalle de cada respuesta
individual. La vista `desempenio_individual` calcula, para cada
estudiante y evaluación, cuántas respondió bien y qué porcentaje de
acierto tuvo —es el punto de entrada que usará un agente que necesite
saber rápido cómo le fue a alguien.

`producciones_textuales` es el puente hacia el RAG: guarda el texto de
una producción textual cifrado con `pgp_sym_encrypt` y su hash SHA-256 de
integridad, de modo que el contenido completo quede en PostgreSQL bajo
control de acceso, mientras que en Qdrant solo se indexan fragmentos ya
anonimizados para búsqueda semántica. Al 17-oct-2026 tiene 88 filas: las
82 de la ingesta desde Drive y 6 que incorporó el aprendizaje continuo
desde el frontend mientras estuvo activo (del 5 al 17-oct; hoy está
apagado, ver la última sección). `resultados_agregados_por_componente`
sigue creada y vacía: el porcentaje por estudiante se calcula al vuelo con
la vista `desempenio_individual`, y con 73 estudiantes no hace falta
materializarlo.

**Estado de la base (11-oct-2026, conteos sin contenido):**

| Tabla / colección | Filas o puntos | Qué son |
|---|---|---|
| `estudiantes_anonimizado` | 157 | 73 `EST_XXX` (37 de 10A, 36 de 10B) + 84 `PROD_xxxxxxxx` |
| `items_saber` | 41 | 16 Crítico, 15 Inferencial, 10 Literal |
| `evaluaciones` | 157 | 73 "Prueba de Lectura Critica" + 84 "Produccion textual" |
| `respuestas_itemizadas` | 2 956 | 37 × 40 (10A) + 36 × 41 (10B) |
| `producciones_textuales` | 84 | texto cifrado + hash, componente Crítico |
| `docentes` | 1 | cuentas de acceso al frontend (bcrypt) |
| Qdrant `producciones_textuales` | 1 026 puntos | 1 009 oraciones de Drive + 17 del aprendizaje; vectores de 1 024 dimensiones, coseno |

El promedio de acierto de los 73 estudiantes en el simulacro es 58,4 %
(vista `desempenio_individual`).

Vale la pena dejar clara la procedencia de este Excel para la tesis:
`items_por_curso.xlsx` corresponde a un simulacro tipo Saber aplicado por
una editorial privada (Los Tres Editores), no a un examen administrado
directamente por el ICFES. Los componentes Literal/Inferencial/Crítico
siguen la nomenclatura pública de ICFES (el simulacro está diseñado sobre
ese estándar), pero es un matiz relevante para la interpretación de los
resultados y para no presentarlos como si fueran puntajes oficiales de
Saber 11°.

La migración de los registros académicos —desde el Excel `items_por_curso.xlsx`
hasta estas tablas— ya se corrió contra la base de datos real y puede
revisarse en
[`src/lectura_critica/ingest/excel_to_postgres.py`](../src/lectura_critica/ingest/excel_to_postgres.py).
El proceso de escribirla reveló varios problemas en los datos de origen y
en el script del que partía, documentados con más detalle en
`03-decisiones-y-limitaciones.md` —incluyendo, en su momento, no poder
determinar con certeza a qué curso pertenecía cada uno de los 73
estudiantes. Ese dato ya se confirmó y corrigió (10A: `EST_001`-`EST_037`,
10B: `EST_038`-`EST_073`); el documento de decisiones cuenta cómo se
llegó ahí.

## El pipeline de producciones textuales

Para la mitad no estructurada, el flujo de trabajo es más largo porque
hay que pasar de un documento Word o PDF a fragmentos de texto anónimos e
indexados semánticamente:

```
Google Drive (carpeta compartida)
    │  cuenta de servicio, Drive API
    ▼
Staging local (fuera del repositorio)
    │  Docling extrae el texto del documento
    ▼
Texto extraído
    │  spaCy NER reemplaza nombres, lugares y organizaciones
    ▼
Texto anonimizado
    │  se segmenta en oraciones completas
    ▼
Oraciones
    │  BGE-M3 genera un embedding de 1024 dimensiones por oración
    ▼
Embeddings
    │  se indexan en Qdrant con metadatos (componente, calificación, estudiante)
    ▼
Colección "producciones_textuales", lista para búsqueda por similitud coseno
```

Cada paso de este flujo se decidió con una razón concreta, no por
comodidad. El acceso a Drive se hace con una cuenta de servicio en vez de
sincronizar la carpeta con Drive Desktop, porque la ingesta debe poder
correr sin que haya una sesión de escritorio abierta en la máquina —si
más adelante esto se automatiza o se mueve a un servidor, no puede
depender de que alguien tenga Google Drive abierto. La métrica de
similitud elegida en Qdrant es coseno, porque BGE-M3 está entrenado
específicamente para comparaciones de ese tipo y es el estándar para
embeddings de texto. Y antes de apuntar este pipeline a la carpeta real
con producciones de estudiantes menores de edad, se acordó probarlo
primero con un par de documentos inventados —con nombres ficticios— para
verificar que la anonimización funciona como se espera antes de
arriesgarse con datos reales.

Esa prueba con documentos dummy ya se hizo: se generaron dos documentos
Word con nombres inventados ("Pedro Ramírez", "María Fernanda López") y
el pipeline completo —extracción, anonimización, segmentación,
embeddings e indexado— corrió de punta a punta sobre ellos, confirmando
que los nombres efectivamente se reemplazan por marcadores genéricos
antes de que el texto llegue a Qdrant. Ese ejercicio, de hecho, sacó a la
luz un bug real en el mapeo de entidades que se explica en
`03-decisiones-y-limitaciones.md`.

Con el pipeline ya validado, se corrió la ingesta real contra la carpeta
de Drive del colegio: 82 documentos (25 de 10A, 57 de 10B) se procesaron
sin errores, quedaron cifrados en `producciones_textuales` y generaron
1009 oraciones indexadas en Qdrant. Los documentos originales se
borraron después de comprobar, fila por fila, que cada texto cifrado se
descifra y coincide con su hash (`02-infraestructura-entorno.md`). El detalle de cómo se identificó cada
documento —y por qué terminó siendo un esquema distinto al que se había
planeado— está en la siguiente sección.

## Por qué las dos mitades no comparten el mismo código de estudiante

El plan original era que `codigo_anonimizado` (el mismo `EST_XXX` que ya
tienen los 73 estudiantes de las pruebas de opción múltiple) fuera también
la llave para sus producciones textuales en Qdrant. Eso resultó
impráctico apenas se miró la carpeta real de Drive: los archivos venían
nombrados con el nombre y apellido real del estudiante (por ejemplo,
`"Apellido Nombre 10a.docx"`), y no existe ningún listado seguro que
permita traducir ese nombre real al `EST_XXX` correspondiente sin
manipular directamente datos de identidad —el mismo tipo de dato que todo
este proyecto existe para no tocar.

La decisión fue desacoplar los dos espacios de identificador: cada
producción textual recibe un código propio (`PROD_xxxxxxxx`, generado al
azar en el momento de procesarla), con su propio registro en
`estudiantes_anonimizado` y su propia `evaluación` de tipo "Producción
textual", sin ningún intento de vincularlo al `EST_XXX` de la misma
persona real en el otro conjunto de datos. El nombre real del archivo se
usa solo en memoria, únicamente para saber la extensión (`.docx`, `.pdf`)
al descargarlo, y nunca se guarda en disco ni llega a ninguna base de
datos.

La consecuencia práctica es que, por ahora, **no hay forma de saber si la
producción textual `PROD_a1b2c3d4` y el resultado de opción múltiple
`EST_015` son la misma persona** —las dos mitades de la base de
conocimiento existen, pero no están cruzadas a nivel individual. Para lo
que necesita el RAG en su uso principal (recuperar ejemplos anónimos de
buena calidad como referencia pedagógica, sin importar de quién son) esto
no es un problema. Si más adelante se necesita el cruce individual real
—por ejemplo, para que el nodo `generar_plan` combine el desempeño
objetivo de un estudiante con su propia producción textual, no la de
otro— hará falta que el colegio provea un mapeo seguro entre nombre real
y `EST_XXX`, y ese mapeo tendría que aplicarse antes de la ingesta, no
después.

## Un principio de diseño de los agentes: el curso no debe influir en el diagnóstico

Se dejó escrito antes de que existiera una sola línea de código de
agentes, y se cumple: `generar_plan.valores_prompt()` no le entrega el
curso al modelo. El campo `curso` es metadato descriptivo, no una señal
que el sistema deba usar para decidir nada. La razón no es de anonimato
—el curso no identifica a nadie, ya que no hay nombres en ninguna tabla—
sino de equidad: el diagnóstico y el plan de mejora de un estudiante
tienen que salir exclusivamente de su desempeño real (los ítems que
falló, su producción textual, los componentes donde tiene dificultades),
nunca de si pertenece a 10A o a 10B. `curso` puede usarse para filtrar o
para reportes agregados por sección, pero no entra como variable en el
razonamiento del LLM sobre un estudiante individual. Esto es
independiente de que el curso real de los 73 estudiantes ya se haya
confirmado (ver `03-decisiones-y-limitaciones.md`): el principio de no
usarlo como señal de diagnóstico se mantiene igual, tanto si el dato es
correcto como si hubiera seguido pendiente.

## El RAG de referentes teóricos y el nuevo papel de las producciones (desde el 15-oct-2026)

**Qué cambió.** Hasta el 15 de octubre de 2026, el agente recuperaba de
Qdrant oraciones de producciones de *otros* estudiantes y se las daba al
modelo como referencia. En la práctica el modelo llegó a citarlas como si
fueran del estudiante evaluado (`06-evaluacion-prompts.md`), un error en el
análisis que ninguna regla del prompt eliminó del todo. Por decisión del
proyecto, el agente **ya no usa textos de otros estudiantes**
(`recuperar_vectorial.USAR_EJEMPLOS_DE_ESTUDIANTES = False`). El análisis
se apoya en conocimiento teórico y oficial.

**La colección `referentes_teoricos`.** Es la segunda colección de Qdrant
(vectores BGE-M3 de 1 024 dimensiones, coseno). Su fuente es un archivo
legible y ampliable, `base_teorica/referentes_teoricos.md`, con fichas de
conceptos de autores reales. Cada ficha trae:

- el concepto en paráfrasis;
- la cita corta que usa el agente (por ejemplo, `(Weston, 2006)`);
- cuándo aplica;
- su relación con el marco del ICFES;
- cómo se verificó.

Al 15-oct-2026 tiene 13 fichas de 8 fuentes, todas verificadas en el PDF
oficial, en la edición o en Crossref:

| Fuente | Conceptos |
|---|---|
| MEN (1998), *Lineamientos curriculares: Lengua castellana* | Niveles literal, inferencial y crítico-intertextual |
| Cassany (2006), *Tras las líneas* | Leer las líneas, entre líneas y detrás de las líneas; ningún discurso es neutro |
| Weston (2006), *Las claves de la argumentación* | Qué es dar un argumento; evitar el lenguaje emotivo |
| Paul y Elder (2003), *Mini-guía para el pensamiento crítico* | Elementos del pensamiento; estándares intelectuales |
| Toulmin (2007), *Los usos de la argumentación* | Datos, conclusión y garantía |
| Pearson y Gallagher (1983) | Liberación gradual de la responsabilidad |
| Flower y Hayes (1981) | La escritura como proceso |
| Solé (1992), *Estrategias de lectura* | Antes, durante y después de leer |

`python scripts/indexar_referentes.py` reconstruye la colección a partir
del archivo, con un identificador estable por ficha, así que repetirlo es
seguro. Para cada fortaleza o área de mejora, el agente busca por similitud
las 3 fichas más pertinentes y solo puede citar esas. Las citas permitidas
se leen del mismo archivo, así que agregar una ficha habilita su cita sin
tocar el código.

**El corpus de producciones quedó congelado (17-oct-2026).** El
aprendizaje continuo, que incorporaba cada producción analizada sin
aprobación del docente, se apagó por decisión del proyecto
(`APRENDER_DE_PRODUCCIONES=false`): la colección no se usaba para generar
planes desde el 15-oct y solo acumulaba textos de menores. Queda con
1 057 puntos (17-oct) como resultado del objetivo y para volver al
comportamiento anterior si se decidiera. Los análisis agregados de un
curso, que antes se pensaban sobre este corpus, se hacen ahora con los
diagnósticos de cada plan (siguiente sección), que no contienen texto
del estudiante.

## Lo que se agregó en las fases 1 a 4 (16-17 oct-2026)

**Tablas de la cola y del diagnóstico** (las crea `lectura_critica/cola.py`
al arrancar, también en bases ya creadas):

| Tabla | Qué guarda | Cifrado |
|---|---|---|
| `trabajos` | Cada documento o informe en la cola: grupo, identificador (`10A-07`, `INF-01`), estado, etapa, intentos, fechas de entrega, aprobación e indexación en el banco | Nombre del archivo, instrucciones y plan resultante: sí (AES-256-GCM) |
| `diagnosticos` | Por plan: nivel (afirmación 1-3), evidencias de fortalezas y de áreas (E1-E12), semanas, palabras del texto, si el docente lo ajustó o lo aprobó | No: son solo códigos del marco, sin texto del estudiante |
| `trabajador_latido` | La última señal de vida del trabajador, para que la app avise si no corre | No |

`diagnosticos` es la base del informe grupal (G3): cuenta niveles,
debilidades y fortalezas por grupo o grado con SQL, sin leer textos.

**Tercera colección de Qdrant: `actividades_validadas`** (fase 4,
`rag/actividades.py`). Las actividades de los planes que el docente
aprueba, con su evidencia del marco, tipo de producción, fase y el
identificador del plan de origen; vectores BGE-M3 de 1 024 dimensiones,
coseno. Empieza vacía y crece con cada aprobación; un plan ajustado
después de aprobarlo sale de la colección hasta que se vuelva a aprobar.
No guarda diagnósticos ni frases del estudiante. Detalle:
`04-diseno-agentes.md`, §4.7.

**Segundo archivo de conocimiento editable: `base_teorica/evidencias_por_tipo.md`.**
Qué evidencias del marco ICFES se pueden observar en un ensayo de opinión
propio y cuáles en el comentario de un texto leído. Lo lee la cadena en
cada plan; es **provisional** y lo valida un docente de lenguaje del
colegio editando el archivo, sin tocar código.

**Estado de la base al 17-oct-2026 (conteos sin contenido):**
`estudiantes_anonimizado` y `evaluaciones` 161 (73 históricos + 88
producciones), `producciones_textuales` 88, `docentes` 1, `trabajos` 6,
`diagnosticos` 3; Qdrant `producciones_textuales` 1 057 puntos,
`referentes_teoricos` 13, `actividades_validadas` 0 (todavía no hay
planes aprobados).
