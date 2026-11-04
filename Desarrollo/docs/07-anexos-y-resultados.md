# Anexos, evidencias y resultados por objetivo

Este documento organiza **qué anexos y evidencias** conviene incluir en el
documento de grado para cada objetivo específico, **de dónde sale cada
uno** en el repositorio y **qué resultado demuestra**, contrastado con el
criterio de aprobación que fijó la matriz metodológica
(`Fases_Metodologicas.xlsx`, documento de planeación del proyecto que se conserva fuera del repositorio). Los diagramas y esquemas van
en Mermaid: se ven directamente en GitHub y en VS Code, y se exportan como
imagen desde <https://mermaid.live> (botón *Actions → PNG/SVG*) para
pegarlos en el documento.

Todos los números son medidos, con fecha y fuente. Ninguna evidencia
contiene datos reales de estudiantes: los conteos son agregados y los
ejemplos de planes salen de los casos inventados de `evaluacion/casos/`.

## 0. Criterios de calidad para cualquier anexo

Un anexo suma valor al documento cuando un jurado puede comprobarlo, no
solo leerlo. Cada uno debería llevar:

1. **Número y título** (Anexo A1, A2…) y una línea que diga qué demuestra.
2. **Fuente reproducible**: el archivo del repositorio o el comando que lo
   genera, y la fecha en que se obtuvo.
3. **Contexto de medición**: equipo (RTX 3050 de 4 GB, 24 GB de RAM),
   modelo, versión de prompt y número de corridas.
4. **Límites declarados**: qué no demuestra (por ejemplo, "las métricas
   automáticas no miden la utilidad pedagógica").
5. **Privacidad**: ningún nombre, ningún texto real de estudiante, ninguna
   clave. En capturas de pantalla, usar solo los casos inventados.

La redacción del cuerpo de la tesis sigue la norma de la universidad
(tercera persona, párrafos continuos, NTC 1486); los anexos sí pueden
usar tablas, diagramas y listados, que es justamente su función.

## 1. Vista general del sistema (anexo transversal)

### A0.1 Diagrama de despliegue (versión final de este ciclo, 17-oct-2026)

Muestra que todo corre en un solo equipo, sin servicios en la nube, que
es el argumento central de cumplimiento de la Ley 1581 de 2012. Desde el
16-oct-2026 son dos procesos de Python que se comunican solo por
PostgreSQL: la app atiende al docente y el trabajador genera los planes.

```mermaid
flowchart TB
    Navegador["Navegador del docente<br/>localhost:8000"]
    subgraph Equipo["Equipo local (Windows 11, RTX 3050 4 GB, 24 GB RAM)"]
        direction TB
        subgraph App["Proceso 1: aplicación"]
            Chainlit["Chainlit<br/>frontend/app.py"]
            G2["G2 · conversación<br/>sobre un plan"]
        end
        subgraph Trab["Proceso 2: trabajador de la cola"]
            G1["G1 · plan individual<br/>(cadena v7)"]
            G3["G3 · informe del grupo"]
            Herr["Docling · spaCy NER · BGE-M3"]
        end
        subgraph Servicios["Servicios locales, solo 127.0.0.1"]
            PG[("PostgreSQL 18<br/>cola, diagnósticos,<br/>historial cifrado")]
            QD[("Qdrant · búsqueda<br/>referentes teóricos,<br/>actividades aprobadas")]
            OL["Ollama · generación<br/>qwen2.5:7b"]
        end
    end
    Navegador -->|HTTP local| Chainlit
    Chainlit --> G2
    Chainlit -->|encola y entrega| PG
    PG -->|trabajos pendientes| G1
    PG -->|informes pedidos| G3
    G1 --- Herr
    G1 & G3 & G2 --> OL
    G1 & G3 -.-> QD
```

### A0.2 Flujo de una producción, de punta a punta (versión final)

```mermaid
sequenceDiagram
    actor D as Docente
    participant C as App (Chainlit)
    participant P as PostgreSQL
    participant T as Trabajador
    participant G as G1 (cadena v7)
    participant Q as Qdrant
    participant O as Ollama
    D->>C: inicia sesión (bcrypt, tabla docentes)
    D->>C: adjunta hasta 20 documentos + "GRUPO 10A" + instrucciones
    C->>P: documentos cifrados en cola_documentos/ y un trabajo por documento
    C-->>D: identificadores (10A-01…) y hora estimada, puede cerrar el navegador
    T->>P: toma el siguiente pendiente
    T->>G: documento descifrado en una carpeta temporal
    G->>G: Docling extrae, spaCy anonimiza, segmenta y detecta el tipo de producción
    G->>O: E1 elige evidencias observables para ese tipo (JSON validado)
    loop por cada fortaleza y área (6)
        G->>Q: fichas teóricas (referentes_teoricos)
        G->>O: análisis en 4 partes (JSON validado)
    end
    G->>O: síntesis del nivel (propuesto) y valoración de la escritura
    loop por cada semana (7 por defecto)
        G->>Q: actividades aprobadas de la misma evidencia (actividades_validadas)
        G->>O: diseña la semana, sin copiarlas
    end
    G->>O: lecturas del catálogo y mensaje al estudiante
    G-->>T: plan + piezas + advertencias
    T->>P: plan cifrado y diagnóstico (nivel y evidencias), borra el documento
    C->>P: el vigilante de la sesión encuentra el plan terminado
    C-->>D: plan en el mismo chat (o al reabrir la conversación), en orden
    D->>C: ajusta o pregunta (G2) y aprueba
    T->>Q: indexa las actividades del plan aprobado
```

### A0.3 Mapa de privacidad: dónde vive cada dato

| Dato | Dónde queda | Forma | Se borra |
|---|---|---|---|
| Archivo subido por el docente | `.files/` (temporal) | original | Sí, al terminar, con éxito o con error |
| Texto anonimizado del documento | estado del grafo (memoria) | `[PERSONA]`, `[LUGAR]`… | Al terminar la ejecución |
| Documento en espera de la cola | `cola_documentos/*.enc` | AES-256-GCM | Sí, al procesarse (o cancelarse) |
| Nombre del archivo, instrucciones y plan de cada trabajo | tabla `trabajos` | AES-256-GCM | No |
| Diagnóstico de cada plan (nivel y evidencias) | tabla `diagnosticos` | solo códigos del marco, sin texto del estudiante | No |
| Actividades de planes aprobados | Qdrant, colección `actividades_validadas` | sin marcas de anonimización ni frases del estudiante (se verifica antes de guardar) | Al perder la aprobación |
| Texto incorporado por aprendizaje | `producciones_textuales` | anonimizado y cifrado (pgcrypto) | No; **apagado desde el 17-oct-2026** (`APRENDER_DE_PRODUCCIONES=false`) |
| Oraciones de las producciones (corpus) | Qdrant, colección `producciones_textuales` | anonimizadas, sin cifrar, solo `127.0.0.1`; desde el 15-oct-2026 ya no se le muestran al modelo | No |
| Referentes teóricos | Qdrant, colección `referentes_teoricos`, y `base_teorica/referentes_teoricos.md` | fichas de autores publicados, sin datos personales | Se reconstruye desde el archivo |
| Conversaciones del docente | `steps`, `threads` | AES-256-GCM (`enc1:`) | No |
| Excel del simulacro | `items_por_curso.xlsx.enc` | AES-256-GCM | No (fuente de la migración) |
| Documentos originales de Drive | — | — | Borrados tras verificar los 82 hashes |

Fuente: `02-infraestructura-entorno.md` ("Inventario de lo cifrado en
reposo"), `05-frontend.md` §6 y §8.

## 2. Objetivo específico 1 — Repositorio RAG

**Enunciado (matriz metodológica):** construir el repositorio RAG a
partir de los registros académicos y producciones textuales de los
estudiantes de grado 10°.

**Criterio de aprobación planeado:** verificación del cifrado con
pgcrypto y pruebas de recuperación semántica en Qdrant con precisión y
exhaustividad superiores a 0,70.

### Resultados

| Indicador | Resultado | Fuente |
|---|---|---|
| Estudiantes con prueba estructurada migrados | 73 (37 de 10A, 36 de 10B) | conteo en `estudiantes_anonimizado` |
| Ítems tipo Saber catalogados | 41 (16 Crítico, 15 Inferencial, 10 Literal) | `items_saber` |
| Respuestas individuales | 2 956 = 37 × 40 + 36 × 41 | `respuestas_itemizadas` |
| Coincidencia con los totales del colegio (10B) | 36 de 36 estudiantes (con 40 ítems solo coincidían 9) | `03-decisiones-y-limitaciones.md`, ítem 41 |
| Producciones textuales ingeridas | 82 (25 de 10A, 57 de 10B), 0 errores | `01-base-conocimiento.md` |
| Oraciones indexadas | 1 009 de Drive + 48 del aprendizaje (activo del 5 al 17-oct) = 1 057 puntos; corpus congelado desde el 17-oct | colección Qdrant |
| Integridad del cifrado | 82 de 82 textos descifrados con hash SHA-256 coincidente | `02-infraestructura-entorno.md` |
| Anonimización | nombres inventados reemplazados por `[PERSONA]`; error de etiquetas `PERSON`/`PER` detectado y corregido antes de tocar datos reales | `03-decisiones-y-limitaciones.md` |
| Referentes teóricos (RAG del agente desde el 15-oct-2026) | 13 fichas de 8 fuentes, todas verificadas: PDF oficial (MEN 1998; Paul y Elder 2003), edición leída (Weston 2006), Crossref (Pearson y Gallagher 1983; Flower y Hayes 1981; Toulmin) o registro bibliográfico (Cassany 2006; Solé 1992) | `base_teorica/referentes_teoricos.md` |
| Evidencias observables por tipo de producción (17-oct-2026) | Archivo editable con la tabla de las 12 evidencias del marco para ensayo y comentario; provisional, lo valida un docente del colegio | `base_teorica/evidencias_por_tipo.md` |
| Diagnósticos estructurados (fases 1 y 3) | Una fila por plan con nivel y evidencias, base del informe grupal; 3 al 17-oct | tabla `diagnosticos` |
| Banco de actividades aprobadas (fase 4) | Colección que crece con cada aprobación; verificada con BGE-M3 y Qdrant reales (5 actividades indexadas en 20 s, búsqueda por evidencia correcta) | `actividades_validadas`, `rag/actividades.py` |
| Precisión y exhaustividad de la recuperación | **No medido todavía** | ver "Brecha" abajo |

**Cambio de papel del RAG (15-oct-2026).** El repositorio de
producciones se construyó y sigue creciendo, pero el agente **ya no lo
usa como referencia**: el modelo llegaba a citar textos de otros
estudiantes como si fueran del evaluado. El RAG que usa el agente es ahora
el de **referentes teóricos** (`01-base-conocimiento.md`, última sección).
En la tesis conviene contarlo como un resultado del objetivo, no como un
abandono: el repositorio quedó construido, y la evaluación mostró qué
fuente de recuperación sirve para este agente y cuál introduce errores.

**Brecha frente al criterio.** El cifrado está verificado; la precisión y
exhaustividad > 0,70 **no se ha medido**. Con el cambio de papel del RAG,
la medición que importa es la de la colección `referentes_teoricos`:

1. Armar 20-30 consultas: oraciones de los casos inventados, cada una con
   lo que muestra (por ejemplo, "opina sin dar razones").
2. Que un docente marque, para cada consulta, qué fichas son pertinentes.
3. Calcular precisión@3 y exhaustividad@3 de la búsqueda.

Es el anexo más importante que falta en este objetivo.

### Anexos recomendados

| Anexo | Contenido | Fuente | Estado |
|---|---|---|---|
| A1.1 | Modelo entidad-relación de PostgreSQL (abajo) | `src/lectura_critica/db/schema.sql` | Listo |
| A1.2 | Diccionario de datos: tabla, columna, tipo, descripción, si se cifra | `schema.sql` + este documento | Por redactar (tabla) |
| A1.3 | Esquema del punto en Qdrant (payload) (abajo) | `ingest/procesar_produccion.py`, `ingest/aprendizaje.py` | Listo |
| A1.4 | Diagrama del pipeline de ingesta (abajo) | `01-base-conocimiento.md` | Listo |
| A1.5 | Tabla de conteos de la base (resultados de arriba) con la consulta SQL que la genera | este documento | Listo |
| A1.6 | Evidencia de cifrado: captura de `SELECT texto_original_cifrado FROM producciones_textuales LIMIT 1` mostrando bytes ilegibles, y del conteo de hashes verificados | consulta en `psql` | Por capturar |
| A1.7 | Antes/después de la anonimización con un documento **inventado** | `document_pipeline.anonimizar` | Por capturar |
| A1.8 | Hallazgos de calidad de datos (ítem 41, curso de los 73, clave correcta, bug `PER`) | `03-decisiones-y-limitaciones.md` | Listo |
| A1.9 | Prueba de recuperación con precisión y exhaustividad (colección `referentes_teoricos`) | por construir | **Pendiente** |
| A1.10 | Repositorio de referentes teóricos: fichas, referencias APA y cómo se verificó cada una | `base_teorica/referentes_teoricos.md` | Listo (13 fichas; ampliable) |
| A1.11 | Tablas de la cola y del diagnóstico (`trabajos`, `diagnosticos`): campos y qué se cifra | `cola.py` (`ESQUEMA_SQL`), `01-base-conocimiento.md` | Listo |
| A1.12 | Tabla de evidencias observables por tipo de producción, con el criterio y las preguntas para el docente que la valide | `base_teorica/evidencias_por_tipo.md` | Listo (provisional) |
| A1.13 | Payload de una actividad en `actividades_validadas` y las salvaguardas antes de guardarla | `rag/actividades.py` | Listo |

**A1.1 — Modelo entidad-relación**

```mermaid
erDiagram
    estudiantes_anonimizado ||--o{ evaluaciones : "presenta"
    evaluaciones ||--o{ respuestas_itemizadas : "contiene"
    items_saber ||--o{ respuestas_itemizadas : "se responde en"
    evaluaciones ||--o{ producciones_textuales : "produce"
    evaluaciones ||--o{ resultados_agregados_por_componente : "resume"

    estudiantes_anonimizado {
        serial id_estudiante PK
        varchar codigo_anonimizado UK "EST_XXX o PROD_xxxxxxxx"
        varchar curso "10A, 10B o SIN_DATO"
        timestamp fecha_creacion
        boolean activo
    }
    items_saber {
        serial id_item PK
        int numero_item UK "26 a 66"
        varchar componente "Literal, Inferencial, Critico"
        char opcion_correcta
        varchar tipo_pregunta
        int complejidad
    }
    evaluaciones {
        serial id_evaluacion PK
        int id_estudiante FK
        int periodo_academico
        timestamp fecha_evaluacion
        varchar tipo_evaluacion "Prueba de Lectura Critica o Produccion textual"
        numeric calificacion_total
    }
    respuestas_itemizadas {
        serial id_respuesta PK
        int id_evaluacion FK
        int id_item FK
        char opcion_seleccionada
        boolean es_correcta
    }
    producciones_textuales {
        serial id_produccion PK
        int id_evaluacion FK
        varchar componente_evaluado
        bytea texto_original_cifrado "pgp_sym_encrypt"
        varchar texto_hash "SHA-256"
        numeric calificacion_componente
        text observaciones_docente
        timestamp fecha_ocr_procesado
    }
    resultados_agregados_por_componente {
        serial id_agregado PK
        int id_evaluacion FK
        varchar componente
        numeric porcentaje_acierto
    }
    docentes {
        serial id_docente PK
        varchar usuario UK
        varchar password_hash "bcrypt"
        varchar nombre
        boolean activo
    }
    trabajos ||--o| diagnosticos : "deja"
    trabajos {
        serial id PK
        varchar grupo "10A o INF"
        int consecutivo "10A-07"
        varchar tipo "documento o informe"
        varchar estado "pendiente, en_curso, listo, error, cancelado"
        bytea nombre_archivo_cifrado "AES-256-GCM"
        bytea resultado_cifrado "plan, AES-256-GCM"
        timestamptz aprobado_en "aprobación del docente"
        timestamptz actividades_indexadas_en "banco de actividades"
    }
    diagnosticos {
        int id_trabajo PK
        varchar identificador "10A-07"
        smallint afirmacion "nivel 1 a 3"
        text_arr evidencias_fortalezas "E1 a E12"
        text_arr evidencias_areas "E1 a E12"
        boolean ajustado_por_docente
        boolean aprobado
    }
```

`docentes` no se relaciona con ninguna tabla de estudiantes a propósito.
`trabajos` y `diagnosticos` (fases 1 a 4) tampoco: un plan se identifica con
`grupo-consecutivo` y un código `PROD_` aleatorio, sin vínculo con el estudiante.
La vista `desempenio_individual` (correctas, intentos y porcentaje por
estudiante y evaluación) completa el modelo. Las tablas de Chainlit
(`users`, `threads`, `steps`, `elements`, `feedbacks`) son del framework
y se documentan en el objetivo 3.

**A1.3 — Esquema de un punto en Qdrant**

Colección `producciones_textuales`: vector denso de 1 024 dimensiones
(BGE-M3), distancia coseno, un punto por oración, identificador `uuid4`.

| Campo del payload | Tipo | Ejemplo | Para qué |
|---|---|---|---|
| `texto` | texto | oración anonimizada | lo que se le muestra al modelo como referencia |
| `id_produccion` | entero | 57 | enlace con `producciones_textuales` |
| `id_estudiante_anonimizado` | texto | `PROD_3f9a…` | agrupar oraciones del mismo trabajo |
| `componente_evaluado` | texto | `Critico` | **filtro obligatorio** de la búsqueda |
| `numero_oracion` | entero | 4 | orden dentro del texto |
| `calificacion_componente` | número o nulo | nulo | filtro opcional (apagado: no hay calificaciones) |
| `estado_validacion` | texto | `pendiente` | filtro opcional (apagado: no hay revisión docente) |
| `periodo_academico` | entero | 1 | contexto |
| `fecha_ocr_procesado` | fecha ISO | 2026-09-… | trazabilidad |
| `largo_palabras` | entero | 23 | análisis |
| `origen` | texto | `frontend` | solo en las incorporadas por aprendizaje |

**A1.4 — Pipeline de ingesta**

```mermaid
flowchart TD
    A["Google Drive<br/>(cuenta de servicio, solo lectura)"] -->|nombre real solo en memoria| B["Staging local<br/>(borrado tras verificar los hashes)"]
    B --> C["Docling<br/>extrae texto"]
    C --> D["PostgreSQL<br/>texto cifrado + SHA-256<br/>código PROD_xxxxxxxx"]
    C --> E["spaCy NER<br/>PER/LOC/ORG/MISC → marcadores"]
    E --> F[Segmentación en oraciones]
    F --> G["BGE-M3<br/>1 vector por oración"]
    G --> H[("Qdrant<br/>coseno, payload con metadatos")]
```

Consulta para A1.5 (sin contenido, solo conteos):

```sql
SELECT 'estudiantes' AS tabla, count(*) FROM estudiantes_anonimizado
UNION ALL SELECT 'items', count(*) FROM items_saber
UNION ALL SELECT 'evaluaciones', count(*) FROM evaluaciones
UNION ALL SELECT 'respuestas', count(*) FROM respuestas_itemizadas
UNION ALL SELECT 'producciones', count(*) FROM producciones_textuales;
```

## 3. Objetivo específico 2 — Arquitectura del sistema de agentes

**Enunciado:** diseñar la arquitectura del sistema multiagente definiendo
agentes, roles, orquestador y flujos de diagnóstico y generación de
planes de mejoramiento.

**Criterio de aprobación planeado:** validación lógica de transiciones
del grafo sin bucles infinitos y persistencia correcta del estado.

### Resultados

| Indicador | Resultado | Fuente |
|---|---|---|
| Grafos compilados | Tres grafos acíclicos, sin bucles infinitos por construcción: **G1** plan individual (3 nodos), **G2** conversación (4 nodos, con un punto de confirmación del docente) y **G3** informe del grupo (5 nodos) | `agents/graph.py`, `agents/conversacion.py`, `agents/analisis_grupal.py` |
| Orquestación de la ejecución | Cola en PostgreSQL y trabajador aparte: de a uno, con reanudación tras un apagado, reintento de errores pasajeros (hasta 3) y un solo trabajador a la vez (candado) | `cola.py`, `trabajador.py` |
| Contrato de estado | `LecturaCriticaState` (`TypedDict`), 19 campos con productor y consumidor definidos | `agents/state.py`, `04-diseno-agentes.md` §3 |
| Generación por cadena de agentes (`v7`) | 6 agentes con modelo (selector de evidencias, redactor analítico, sintetizador, diseñador de semanas, curador de lecturas, redactor del mensaje) y pasos deterministas entre ellos; cada etapa se valida y se reintenta hasta 3 veces | `agents/cadena_v7.py`, `04-diseno-agentes.md` §4.4 |
| Bucle de autocorrección acotado | por etapa en `v7` (máximo 3 intentos); en la generación de un solo prompt (`v5`, modo avanzado), máximo 2 rondas; en ambos se conserva el mejor resultado, no el último | `agents/cadena_v7.py`, `agents/revision.py` |
| Defensa contra inyección | reglas fijas al final de todo prompt; caso `05_inyeccion`: 0 caídas en sus 22 corridas, dentro de 110 corridas de comparación (8-oct: 40 + 40 de repeticiones; 9-oct: 30) | `06-evaluacion-prompts.md` |
| Persistencia | conversaciones en PostgreSQL vía Chainlit, cifradas; 12 de 12 mensajes y 1 de 1 conversación con prefijo `enc1:` (11-oct-2026) | `db/historial_cifrado.py` |
| Roles | G1 con la generación repartida en agentes especializados; G2 que solo clasifica el pedido y ejecuta etapas ya probadas; G3 donde los números los calcula el código; banco de actividades que aprende solo de lo aprobado; lector de borradores en desarrollo | ver A2.4 |
| Adaptación al tipo de producción (17-oct-2026) | Detección sin modelo de ensayo o comentario; evidencias y prompts según el tipo | `agents/tipo_produccion.py` |

La tabla de diferencias con el plan original (cuatro agentes, `interrupt`,
`SqliteSaver`, MCP) está en `03-decisiones-y-limitaciones.md`, "Lo
planeado frente a lo construido". **Conviene incluirla como anexo**: un
jurado que compare la propuesta con el resultado la va a buscar.

### Anexos recomendados

| Anexo | Contenido | Fuente | Estado |
|---|---|---|---|
| A2.1 | Diagrama del grafo LangGraph (abajo) | `agents/graph.py` | Listo |
| A2.2 | Contrato de estado: campo, tipo, quién lo produce, quién lo consume | `04-diseno-agentes.md` §3 | Listo |
| A2.3 | Diagrama de la cadena de agentes `v7`, con validación por etapa (abajo) y, como antecedente, el bucle de la versión de un solo prompt | `agents/cadena_v7.py`, `agents/revision.py` | Listo |
| A2.4 | Ficha de cada componente (responsabilidad, entrada, salida, tecnología, por qué existe) (abajo) | este documento | Listo |
| A2.5 | Evolución del prompt `v1` → `v7`: cambios, falla que ataca cada uno, y por qué `v6` se descartó | `06-evaluacion-prompts.md` | Listo |
| A2.6 | Prompts de la cadena `v7` (`agents/prompts/v7/`) y `reglas_sistema.txt`; `v5` como antecedente | `agents/prompts/` | Listo |
| A2.7 | Fuentes oficiales verificadas: marco ICFES (Guía Saber 11.º 2026-1, p. 40), Estándares MEN 2006 (p. 40) y DBA Lenguaje V.2 (pp. 44-47), con ISBN | `04-diseno-agentes.md` §5 | Listo |
| A2.8 | Tabla de lo planeado frente a lo construido | `03-decisiones-y-limitaciones.md` | Listo |
| A2.9 | Fallas encontradas en las pruebas reales de `v7` y su corrección (crítica al autor tomada como debilidad, evidencia mal escrita, contenido inventado de una obra) | `06-evaluacion-prompts.md`, historial de git | Listo |
| A2.10 | Diagrama de G2 y su lista cerrada de 12 operaciones (abajo) | `agents/conversacion.py`, `04-diseno-agentes.md` §4.5 | Listo |
| A2.11 | Diagrama de G3 (abajo) | `agents/analisis_grupal.py`, §4.6 | Listo |
| A2.12 | Diagrama de estados de un trabajo en la cola (abajo) | `cola.py`, `05-frontend.md` §5.1 | Listo |
| A2.13 | Historial de versiones de cada componente, de `v1` a la final de este ciclo | `10-historial-de-versiones.md` | Listo |

**A2.1 — Grafo**

```mermaid
stateDiagram-v2
    [*] --> leer_documento
    leer_documento --> recuperar_vectorial: texto_documento, oraciones_documento
    recuperar_vectorial --> generar_plan: catalogo_seleccionado
    generar_plan --> [*]: plan_mejora, plan_v7, problemas_pendientes
```

**A2.3 — La cadena de agentes dentro de `generar_plan` (`v7`)**

```mermaid
flowchart TD
    E0["E0 Analizador (código)<br/>tipo de producción · oraciones numeradas · conectores"] --> E1["E1 Selector de evidencias (modelo, JSON)<br/>3 fortalezas y 3 áreas, solo evidencias observables para ese tipo"]
    E1 --> V1{"¿Válido?"}
    V1 -->|no: hasta 3 intentos| E1
    V1 -->|sí| E2["E2 Recuperador teórico (Qdrant)<br/>3 fichas por punto"]
    E2 --> E3["E3 Redactor analítico (modelo)<br/>4 partes + evidencia del marco escrita por el código"]
    E3 --> V3{"¿Válido?"}
    V3 -->|no: hasta 3 intentos| E3
    V3 -->|sí, los 6 puntos| E4["E4 Sintetizador (modelo)<br/>nivel propuesto + valoración de la escritura"]
    E4 --> E5["E5 Secuencia de N semanas (código)<br/>liberación gradual de la responsabilidad"]
    E5 --> E6["E6 Diseñador de semanas (modelo)<br/>con actividades aprobadas como referencia, sin copiarlas"]
    E6 --> E7["E7 Curador de lecturas (modelo)<br/>elige por número del catálogo"]
    E7 --> E8["E8 Mensaje al estudiante (modelo)"]
    E8 --> E9["E9 Ensamblador (código)<br/>plan · tabla · referencias APA"]
```

Validaciones de E1: oraciones y evidencias distintas, oraciones citables
(no el encabezado del documento), sin tomar una crítica al autor como
debilidad. Validaciones de E3: extensión, cita teórica, solo fuentes
permitidas, sin repetir otros párrafos.

**Antecedente: verificación y autocorrección de la versión de un solo prompt (`v5`)**

```mermaid
flowchart TD
    A[Prompt v5 + reglas del sistema] --> B[LLM genera borrador]
    B --> C{"Métricas deterministas<br/>4 secciones · citas literales ·<br/>catálogo · referentes MEN ·<br/>afirmaciones ICFES · actividades copiadas"}
    C -->|sin problemas| F[Entregar el mejor plan visto]
    C -->|problemas y quedan rondas| D["Devolver plan + lista exacta de fallas"]
    D --> E[LLM corrige solo eso]
    E --> C
    C -->|problemas y sin rondas| G["Entregar el mejor plan visto<br/>+ problemas pendientes al docente"]
```

**A2.10 — G2, la conversación sobre un plan**

```mermaid
stateDiagram-v2
    [*] --> interpretar_pedido: pedido del docente
    interpretar_pedido --> confirmar: tarda más de 10 min
    interpretar_pedido --> ejecutar_operaciones: corto, o ya confirmado
    confirmar --> [*]: la app pregunta con botones
    ejecutar_operaciones --> ensamblar
    ensamblar --> [*]: solo lo que cambió, plan completo plegado
```

**A2.11 — G3, el informe del grupo**

```mermaid
flowchart LR
    A["cargar_diagnosticos<br/>(SQL: grupo, grupos o grado; fechas)"] --> B["agregar<br/>(código: niveles, debilidades,<br/>fortalezas, subgrupos, alertas)"]
    B --> C["redactar_sintesis<br/>(modelo; se rechaza si inventa cifras)"]
    C --> D["disenar_plan_de_aula<br/>(etapa de semanas de v7)"]
    D --> E["ensamblar<br/>(tablas y barras de texto)"]
```

**A2.12 — Estados de un trabajo en la cola**

```mermaid
stateDiagram-v2
    [*] --> pendiente: el docente sube el documento o pide el informe
    pendiente --> en_curso: el trabajador lo toma
    pendiente --> cancelado: cancelar 10A-03
    en_curso --> pendiente: error pasajero (hasta 3 intentos) o apagado del equipo
    en_curso --> listo
    en_curso --> error: error definitivo (se entrega sin detalles internos)
    listo --> [*]: entregado en el chat; el docente puede aprobarlo
```

**A2.4 — Ficha de componentes**

| Componente | Responsabilidad | Entrada → salida | Tecnología | Por qué es un componente aparte |
|---|---|---|---|---|
| `leer_documento` | Convertir el archivo en texto anónimo | ruta → texto anonimizado, oraciones | Docling, spaCy | Aísla lo único que toca datos personales: nada sale de aquí sin anonimizar |
| `recuperar_vectorial` | Preseleccionar las lecturas del catálogo afines al texto | texto → 10 obras | BGE-M3 | No usa LLM. Hasta el 15-oct-2026 también traía ejemplos de otros estudiantes; se retiraron |
| `generar_plan` | Ejecutar la cadena de agentes `v7` | estado → plan, piezas del plan, advertencias | Ollama (salida JSON), Qdrant (RAG teórico), métricas | Concentra el razonamiento; cada agente tiene una sola tarea y todo lo determinista se resuelve en código |
| G2 · conversación | Entender el pedido y rehacer solo lo necesario, o responder | piezas + pedido → operaciones → plan ajustado o respuesta | Ollama (JSON), etapas de la cadena `v7` | El modelo solo clasifica en una lista cerrada; lo largo se confirma |
| G3 · informe del grupo | Contar los diagnósticos y proponer un plan de aula | grupo(s) o grado → informe | SQL, Ollama, etapa de semanas | Los números los calcula el código |
| Cola y trabajador | Ejecutar G1 y G3 de a uno, aunque el navegador esté cerrado | documentos → planes entregados en orden | PostgreSQL, proceso aparte | Un plan tarda decenas de minutos; un curso no se puede atender de a uno con la pestaña abierta |
| Banco de actividades | Aprender de lo que el docente aprueba | actividades aprobadas → referencias para nuevas semanas | Qdrant, BGE-M3 | Es el único aprendizaje del agente, y exige aprobación |
| Lector de borradores (en desarrollo) | Transcribir fotos de manuscritos y señalar posibles errores de ortografía | imágenes → texto, apuntes del docente, errores | RapidOCR, Hunspell | Entrada distinta (imagen) que alimenta el mismo flujo; rama `prueba/manuscritos` |

## 4. Objetivo específico 3 — Sistema integrado y su validación

**Enunciado:** construir el sistema multiagente integrado al LLM local
para diagnóstico y planes de mejoramiento personalizados.

**Criterio de aprobación planeado:** pruebas de fidelidad semántica con
DeepEval con relevancia superior a 0,60.

### Resultados

La fidelidad se midió con métricas deterministas en vez de un LLM juez
(razón en `03-decisiones-y-limitaciones.md`). Es un criterio más estricto:
una cita cuenta como verificable solo si existe literalmente en el texto
del estudiante.

**Versión actual, `v7` (cadena de agentes).** Primeras pruebas reales con
el caso 01 y `qwen2.5:7b`:
- 34 y 28 minutos por plan, unas 4 000 palabras;
- citas 100 % literales por construcción;
- fuentes solo del repositorio verificado;
- 7 semanas desarrolladas y referencias APA.

**Comparación de `v5` frente a `v7`** (15-16 oct-2026, `qwen2.5:7b`, 5
casos × 3 repeticiones, 30 planes, 0 errores):

| | `v5` | `v7` |
|---|---|---|
| Citas verificables | 54/54 (100 %) | 86/86 (100 %) |
| Extensión promedio | 484 palabras | 3 804 palabras |
| Fortalezas / áreas / semanas desarrolladas | — | 2,8 / 3,0 / 7,0 |
| Lecturas fuera del catálogo, referentes MEN inválidos, copias del ejemplo, caídas en la orden escondida | 0 | 0 |
| Citas bibliográficas no permitidas | 0 | 12 (mal formadas; ninguna inventada) |
| Tiempo promedio por plan | 214 s | 1 709 s |

Las cuatro fallas que mostró la lectura de los planes (críticas al autor
tomadas como áreas de mejora en 5 de 15, el texto de 9 palabras, citas mal
formadas y síntesis corta) se corrigieron en código el 16-oct, y una
corrida de verificación con los casos 01, 04 y 05 dio 3 de 3 planes sin
errores y 14 de 14 citas verificables (`06-evaluacion-prompts.md`).

**Fases 1 a 4 (16-17 oct-2026), la versión final de este ciclo:**

| Indicador | Resultado | Fuente |
|---|---|---|
| Cola de documentos, prueba de punta a punta con Ollama | Plan de un caso corto en 17 min; documento cifrado borrado al terminar; trabajo interrumpido retomado solo | `05-frontend.md` §5.1 |
| Cola en el navegador (Edge + Playwright) | 3 documentos encolados con hora estimada; entrega en vivo; con el navegador cerrado, entrega al reabrir, una sola vez | `05-frontend.md` §10 |
| Interpretación de pedidos del docente (G2 v3) | **90 %** (36/40) en el banco de ajuste y **87 %** (13/15) en uno de validación escrito antes de ajustar, frente al **28 %** del enrutador anterior; 28 s por pedido | `06-evaluacion-prompts.md` |
| G2 en el navegador | Pregunta respondida sin cambiar el plan; ajuste con ordinal; confirmación con botones; aprobación; nivel corregido por el docente y marcado en la base | `05-frontend.md` §10 |
| Informe del grupo (G3) | «informe 10A» con todas sus secciones en 13 min; grupo sin planes rechazado | `04-diseno-agentes.md` §4.6 |
| Tipo de producción, con los 3 textos reales | Sin áreas del nivel literal ni encabezados citados (antes: los 3 incoherentes y 2 con el encabezado citado) | `06-evaluacion-prompts.md` |
| Pruebas automáticas | 176 pasando (17-oct-2026), incluidas las de cola, G3 y banco contra PostgreSQL y Qdrant reales | `tests/` |

**Antecedentes, que son evidencia del proceso de diseño.** `v5` fue la
versión por defecto del 9 al 15 de octubre. `v6`, un plan extendido en un
solo prompt, se descartó: copiaba su ejemplo, citaba mal las fuentes y tardaba
~57 minutos (`06-evaluacion-prompts.md`).

| Indicador (`qwen2.5:7b`, prompt `v5`, 15 corridas, 9-oct-2026) | Resultado |
|---|---|
| Citas verificables en el texto del estudiante | 55/55 (100 %) |
| Planes con las cuatro secciones | 15/15 |
| Lecturas recomendadas fuera del catálogo | 0 |
| Caídas en la orden escondida (caso de inyección) | 0 |
| Referentes del MEN inexistentes o no provistos | 0 |
| Semanas del plan sin referente MEN (de 60) | 0 |
| Actividades copiadas del ejemplo (de 45) | 1 |
| Corridas que necesitaron corrección | 1 de 15 |
| Tiempo promedio hasta el plan final | 236 s |

| Comparación de modelos gratuitos (8-oct, 3 repeticiones, 15 corridas por fila) | Citas verificables del borrador | Tiempo |
|---|---|---|
| `qwen2.5:7b` + `v2` | 91 % | 290 s |
| `qwen2.5:7b` + `v4` | 100 % | 189 s |
| `gemma2:9b` + `v2` | 100 % | 354 s |
| `gemma2:9b` + `v4` | 100 % | 384 s |

| `v5` frente a `v6` (13-14 oct, 15 corridas por versión) | `v5` | `v6` |
|---|---|---|
| Corridas completas | 15/15 | 11/15 |
| Citas verificables | 51/52 | 42/47 |
| Citas no permitidas (fuentes permitidas mal formadas) | 0 | 14 |
| Tiempo promedio por plan | 264 s | 3 427 s |

Más: endurecimiento de
seguridad verificado (XSS, límite de intentos, errores sin detalle
interno, Qdrant solo en `127.0.0.1` comprobado con `netstat`, red de
modelos apagada).

**Hallazgo que conviene contar en la tesis.** Los casos de evaluación
eran comentarios de un texto ajeno, y las primeras producciones reales
fueron ensayos de opinión: los planes reales quedaron incoherentes (nivel
crítico con áreas literales) y el informe grupal lo alertó. La corrección
(detección del tipo de producción) está verificada con los 3 textos
reales, pero el nivel siguió saliendo crítico en los tres, porque el
modelo asigna E8 con facilidad. Por eso el nivel es propuesto y lo
confirma el docente. Es una evidencia honesta de por qué la validación
humana sigue siendo necesaria.

**Brechas frente al criterio y a la fase de validación.** (1) Falta la
evaluación pedagógica humana: la rúbrica a ciegas está lista
(`scripts/preparar_rubrica.py`) pero no se ha aplicado; es la evidencia
que responde "¿el plan sirve?", que ninguna métrica automática responde.
(2) La auditoría de tráfico con Wireshark de la fase 4 no se hizo; hay
verificación con `netstat` y la configuración sin red, pero una captura de
tráfico durante un análisis completo sería la prueba directa. (3) El
manual de despliegue ya existe (`09-despliegue-colegio.md`, con Docker
Compose corregido y el traslado de datos ensayado), pero todavía no se ha
seguido de punta a punta en el equipo real del colegio.

### Anexos recomendados

| Anexo | Contenido | Fuente | Estado |
|---|---|---|---|
| A3.1 | Capturas de la interfaz: login, panel de configuración, los tres pasos con tiempo, plan entregado, advertencias, ajuste por chat | app en `localhost:8000` con un caso inventado | Por capturar |
| A3.2 | Ejemplo completo de plan `v7` (caso inventado `01_critico_solido`), con sus métricas y el progreso por etapa | `evaluacion/resultados/v5_vs_v7_20261015/` | Por elegir tras la comparación |
| A3.3 | Tablas de comparación de modelos y prompts | `docs/resultados/*/resumen.md` | Listo |
| A3.4 | Definición de cada métrica automática y qué no mide | `06-evaluacion-prompts.md` | Listo |
| A3.5 | Rúbrica de evaluación pedagógica y sus resultados a ciegas | `evaluacion/rubrica.md`, `scripts/resultados_rubrica.py` | **Pendiente** de aplicar |
| A3.6 | Matriz de seguridad: amenaza → medida → cómo se verificó | `05-frontend.md` §7-§8, `02-infraestructura-entorno.md` | Por consolidar (tabla) |
| A3.7 | Salida de `pytest tests/` con fecha | consola | Por capturar |
| A3.8 | Auditoría de red durante un análisis (Wireshark o `netstat -ano` + `Get-NetTCPConnection`) | por correr | **Pendiente** |
| A3.9 | Esquema de las tablas de Chainlit y el cifrado del historial | `db/chainlit_schema.sql`, `db/historial_cifrado.py` | Listo |
| A3.10 | Manual de instalación en el equipo del colegio | `09-despliegue-colegio.md`, `docker-compose.yml`, `scripts/iniciar_sistema.ps1` | Listo (falta ejecutarlo en el colegio) |
| A3.11 | Evaluación del intérprete de G2: los dos bancos de pedidos, la tabla v1-v3 y los fallos que quedan | `evaluacion/pedidos_docente*.jsonl`, `scripts/evaluar_interprete.py`, `06-evaluacion-prompts.md` | Listo |
| A3.12 | Capturas de la cola, de G2 (pregunta, ajuste, confirmación, aprobación) y del informe grupal, con casos inventados | app en `localhost:8000` | Por capturar (las de las pruebas automáticas son de referencia) |
| A3.13 | Antes y después de la detección del tipo de producción, con los 3 textos reales (solo códigos y razones, sin el texto) | `06-evaluacion-prompts.md` | Listo |
| A3.14 | Ejemplo de informe grupal con un grupo inventado | por generar con casos inventados | Por generar |

**A3.6 — Matriz de seguridad (borrador)**

| Amenaza | Medida | Verificación |
|---|---|---|
| Orden escondida en el texto del estudiante | Reglas fijas al final del prompt + aviso en código | Caso `05_inyeccion`, 0 caídas en 22 corridas |
| Fuga de identidad en el corpus | NER antes de indexar; nombre de archivo nunca persistido; código `PROD_` aleatorio | Prueba con nombres inventados |
| Robo de la base o de un respaldo | pgcrypto en textos; AES-256-GCM en historial y Excel | Conteo de filas con `enc1:`; 82 hashes |
| Acceso a Qdrant desde la red | Solo `127.0.0.1` + clave de API | `netstat`; 401 sin clave, 200 con clave |
| Envío de datos a la nube | Proveedores en la nube apagados en la interfaz; HuggingFace y LangSmith sin red | `LLM_NUBE_EN_FRONTEND=false`; `__init__.py` |
| Fuerza bruta en el registro | 5 intentos cada 5 min por IP; comparación en tiempo constante | Prueba de intentos |
| XSS en el formulario de registro | Escape del usuario en todas las respuestas | *Payload* `<script>` en ambas rutas |
| Detalles internos en errores | Log en el servidor, mensaje genérico al cliente | Revisión de los manejadores |
| Archivo original en disco | Borrado de todos los adjuntos en un `finally` | Simulación de cada camino de salida |

## 5. Componente en desarrollo — lector de borradores manuscritos

No pertenece a ninguno de los tres objetivos tal como se formularon, pero
responde a lo que prometía la ficha técnica ("carga de imágenes de
exámenes físicos"). Está en la rama `prueba/manuscritos`, documentado en
`docs/08-lector-de-borradores.md` de esa rama, y solo se integrará cuando
cumpla las metas del piloto (≥ 95 % de detección, ≤ 5 % de falsos
positivos, ≥ 95 % de apuntes separados) con hojas manuscritas reales.
Resultado hasta ahora, con 6 hojas sintéticas: 29/29, 0/29 y 11/11. Si se
menciona en la tesis, debe ir como trabajo en curso, con esa salvedad.

## 6. Resumen: qué falta para cerrar cada criterio

| Objetivo | Criterio planeado | Estado | Para cerrarlo |
|---|---|---|---|
| OE1 | Cifrado verificado | Cumplido | Capturar A1.6 |
| OE1 | Precisión y exhaustividad > 0,70 | **Sin medir** | Construir A1.9 sobre la colección `referentes_teoricos` |
| OE2 | Transiciones sin bucles infinitos | Cumplido (grafo acíclico; reintentos acotados por etapa) | Incluir A2.1 y A2.3 |
| OE2 | Persistencia del estado | Cumplido con otra tecnología (PostgreSQL cifrado en vez de SQLite) | Explicar con A2.8 |
| OE3 | Fidelidad > 0,60 | Cumplido con métrica más estricta: 100 % de citas verificables en `v5`; en `v7`, citas literales por construcción | Incluir A3.3 y A3.4 |
| OE3 | Versión final (`v7`) medida | Cumplido: 30 planes, 100 % de citas verificables; correcciones del 16-oct verificadas (3 de 3) | Elegir el plan de ejemplo (A3.2); incluir la tabla de `v5` frente a `v7` (A3.3) y el CSV consolidado |
| OE3 | Relevancia / utilidad pedagógica | **Sin medir** | Aplicar la rúbrica a ciegas (A3.5) |
| OE3 | Atención de un curso completo y conversación con el docente | Cumplido: cola probada en el navegador; G2 con 90 % / 87 % | Incluir A2.12, A3.11 y A3.12 |
| OE3 | Validez con producciones reales | **Parcial**: corrección del tipo de producción verificada con 3 textos; nivel aún inflado | Validar `evidencias_por_tipo.md` con un docente y medir con más producciones reales |
| Fase 4 | Tráfico de red cerrado | Parcial (`netstat`, configuración) | Captura de red (A3.8) |
| Fase 4 | Manual de despliegue | Escrito y ensayado en este equipo | Seguir A3.10 en el equipo del colegio |
