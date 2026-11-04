# CalasanzIALE — sistema multiagente de lectura crítica

Agente que analiza las producciones textuales de estudiantes de grado
décimo (IED Buenavista Calasanz) y genera planes de mejora en lectura
crítica y escritura, orquestado con grafos de estados (LangGraph),
recuperación aumentada por generación (RAG) y un modelo de lenguaje local
(Ollama), y operado por un docente a través de una aplicación de chat
(Chainlit) sin que tenga que tocar código. Los tres objetivos específicos
del proyecto están construidos y documentados:

| Objetivo | Qué hace | Documentación |
|---|---|---|
| 1 — Base de conocimiento | Migra el histórico de pruebas tipo Saber a PostgreSQL, indexa producciones anonimizadas en Qdrant y mantiene dos RAG para el agente: referentes teóricos verificados y el banco de actividades que aprueban los docentes | [`docs/01-base-conocimiento.md`](docs/01-base-conocimiento.md) |
| 2 — Agentes | Tres grafos: el **plan individual** (leer, recuperar y generar con una cadena de agentes especializados, `v7`), la **conversación sobre un plan** (G2: entiende el pedido del docente y rehace solo lo necesario) y el **informe del grupo** (G3: conteos exactos, síntesis y plan de aula). Una cola de trabajo con un trabajador aparte los ejecuta | [`docs/04-diseno-agentes.md`](docs/04-diseno-agentes.md) |
| 3 — Interfaz | Aplicación Chainlit con autenticación, varios documentos por mensaje en cola con hora estimada, entrega en el mismo chat aunque el navegador se cierre, ajustes y preguntas por chat, aprobación de planes e informes por grupo | [`docs/05-frontend.md`](docs/05-frontend.md) |

**El plan que genera (versión final de este ciclo, `v7`).** Detecta si la
producción es un ensayo de opinión propio o el comentario de un texto
leído, y con eso elige qué evidencias del marco ICFES se pueden observar.
Entrega:
- un diagnóstico en párrafos académicos: síntesis del nivel (propuesto,
  que el docente confirma), tres fortalezas y tres áreas de mejora con la
  cita literal del estudiante, la evidencia del marco, un referente
  teórico y uno del MEN;
- la valoración de la escritura;
- un plan de **7 semanas**, de 2 a 12, ajustable desde el chat;
- lecturas del catálogo, referencias APA y un mensaje para el estudiante.

Tarda de 17 a 47 minutos en el equipo de desarrollo, según la memoria
libre. La historia completa, de `v1` a la versión actual, está en
[`docs/10-historial-de-versiones.md`](docs/10-historial-de-versiones.md).

Documentación adicional:
- infraestructura y entorno: [`docs/02-infraestructura-entorno.md`](docs/02-infraestructura-entorno.md);
- decisiones de diseño, limitaciones conocidas y lo planeado frente a lo
  construido: [`docs/03-decisiones-y-limitaciones.md`](docs/03-decisiones-y-limitaciones.md);
- ingeniería de prompts y evaluación: [`docs/06-evaluacion-prompts.md`](docs/06-evaluacion-prompts.md);
- anexos, evidencias y resultados por objetivo para el documento de grado:
  [`docs/07-anexos-y-resultados.md`](docs/07-anexos-y-resultados.md);
- historial de versiones: [`docs/10-historial-de-versiones.md`](docs/10-historial-de-versiones.md);
- instalación en el equipo del colegio con Docker:
  [`docs/09-despliegue-colegio.md`](docs/09-despliegue-colegio.md).

**En desarrollo:** un lector de fotos de borradores manuscritos que
señala posibles errores de ortografía, en la rama `prueba/manuscritos`. No
se integra a `main` hasta que cumpla las metas del piloto (ver
`docs/08-lector-de-borradores.md` en esa rama).

## Instalación

Python 3.11 (probado con 3.11.9), en una carpeta **fuera de OneDrive** u
otra carpeta sincronizada:

```bash
python -m venv agentesIA
agentesIA\Scripts\activate
pip install -e .
pip install -r requirements.txt
pip install -r requirements-agents.txt
# PyTorch con GPU (PyPI instala por defecto la versión solo CPU); probado con 2.6.0+cu124
pip install torch torchvision --index-url https://download.pytorch.org/whl/cu124
python -m spacy download es_core_news_md
ollama pull qwen2.5:7b
cp .env.example .env   # completar con credenciales reales (ver abajo)
```

La primera vez, BGE-M3 y los modelos de Docling se descargan solos al
usarlos: hay que poner `PERMITIR_DESCARGA_MODELOS=true` en el `.env`,
analizar un documento de prueba y volver a `false`. La instalación
completa en el colegio (Docker, claves, traslado de datos y lista de
chequeo) está en [`docs/09-despliegue-colegio.md`](docs/09-despliegue-colegio.md).

**Requisitos del equipo**: GPU NVIDIA con 4 GB de VRAM o más, 16 GB de RAM
(mejor 24), unos 40 GB libres y Windows 10/11 de 64 bits. Solo se ha
probado en el equipo de desarrollo (detalle y alternativas sin GPU:
`docs/09-despliegue-colegio.md`, §2).

### Si `pip install` falla con `CERTIFICATE_VERIFY_FAILED`

Algunos antivirus (Norton, Kaspersky, ESET...) inspeccionan el tráfico HTTPS
con su propio certificado raíz. Windows confía en ese certificado, pero
Python no lo conoce por defecto y cualquier descarga (pip, HuggingFace,
Docling, Google API) falla con este error. Solución (sin desactivar la
verificación SSL): exportar el certificado raíz del antivirus e incluirlo
en el bundle de certificados que usa Python. Detalle completo en
`docs/02-infraestructura-entorno.md`.

```powershell
Get-ChildItem Cert:\LocalMachine\Root | Where-Object { $_.Subject -match "Norton|Kaspersky|ESET|Avast|Bitdefender" }
# Exportar ese certificado y agregarlo a un bundle combinado
# (ver agentesIA/certs/combined-ca-bundle.pem como referencia del formato)
setx PIP_CERT "<ruta al bundle combinado>"
setx REQUESTS_CA_BUNDLE "<ruta al bundle combinado>"
setx SSL_CERT_FILE "<ruta al bundle combinado>"
```

`agentesIA/certs/` está en `.gitignore` (es específico de esta máquina, no
se sube al repo).

**Si se mueve la carpeta del proyecto**, las tres variables siguen
apuntando a la ruta vieja. `pip` falla con «Could not find a suitable TLS CA
certificate bundle», y la app y el trabajador no se conectan a Qdrant
(`FileNotFoundError` al crear el cliente). Hay que volver a ejecutar los
tres `setx` con la ruta nueva y abrir una terminal nueva.

## Servicios que deben estar corriendo

PostgreSQL y Ollama arrancan solos con la máquina. Qdrant, la aplicación y
el trabajador de la cola se inician a mano en el equipo de desarrollo (en
el colegio los arranca `scripts/iniciar_sistema.ps1`). Qdrant se inicia
desde su carpeta, para que lea `config/config.yaml` (solo `127.0.0.1` y
clave de API):

| Servicio | Cómo se inicia | Verificación |
|---|---|---|
| PostgreSQL | Servicio de Windows, automático | `psql` o cualquier cliente contra `localhost:5432` |
| Qdrant | `C:\Users\<usuario>\AppData\Local\Qdrant\bin\qdrant.exe` | `curl http://localhost:6333/` |
| Ollama | Aplicación residente, automática | `ollama list` |
| Trabajador de la cola | `python scripts/trabajador_cola.py` | «Trabajador listo» en su registro |
| Chainlit (frontend) | `python -m chainlit run frontend/app.py --headless` | `http://localhost:8000` |

El trabajador es un proceso aparte: genera los planes y los informes de a
uno y sigue aunque se cierren el navegador o la app. Si no está corriendo,
la app lo advierte en el mensaje de estado de la cola.

## Variables de entorno (`.env`)

Ver `.env.example` para la lista completa y comentada. Grupos:

- **PostgreSQL / Qdrant / Ollama**: conexión y parámetros de generación
  (`OLLAMA_NUM_CTX`, `OLLAMA_NUM_PREDICT`, `OLLAMA_TEMPERATURE`).
- **Proveedores de LLM**: `LLM_PROVEEDOR` (`ollama` por defecto), y las
  API keys y modelos de `claude`/`gemini`/`chatgpt`, todos opcionales, con
  límite de tokens por plan y por mes (`LLM_NUBE_LIMITE_TOKENS_PLAN`,
  `LLM_NUBE_LIMITE_TOKENS_MES`). `LLM_NUBE_EN_FRONTEND=false` mantiene la
  nube fuera de la interfaz (textos de menores de edad); ver
  `docs/04-diseno-agentes.md`, §7.2.
- **Google Drive**: cuenta de servicio para la ingesta por lotes.
- **Autenticación del frontend**: `CHAINLIT_AUTH_SECRET` (generar con
  `chainlit create-secret`) y `REGISTRO_DOCENTES_CLAVE` (clave de
  invitación para dar de alta docentes desde `/registro-docente`; ver
  `docs/05-frontend.md`, §6).
- **Cifrado**: `ARCHIVOS_CLAVE`, clave AES-256 con la que se cifran en
  reposo el Excel de resultados, el historial de conversaciones, los
  documentos en espera de la cola y los planes guardados. **Guardar una
  copia fuera del equipo**: sin ella nada de eso se recupera. Ver
  `docs/02-infraestructura-entorno.md`.
- **Aprendizaje**: `APRENDER_DE_PRODUCCIONES=false` (por defecto, desde el
  17-oct-2026). El agente solo aprende de las actividades de los planes
  que aprueba el docente.

## Uso rápido

Con los servicios corriendo, entrar a `http://localhost:8000`. El primer
docente se crea con `python scripts/crear_docente.py` (no hay cuentas por
defecto); después se pueden registrar más desde `/registro-docente`.

En el chat:

| Para | Escribir |
|---|---|
| Analizar producciones | Adjuntar de 1 a 20 documentos (Word o PDF) con `GRUPO 10A` en el mismo mensaje |
| Ver la cola | `estado` |
| Sacar documentos que no empezaron | `cancelar 10A-03` o `cancelar cola` |
| Ajustar o preguntar sobre un plan | Con sus palabras: «cambia la tercera semana», «¿por qué la fortaleza 2?», «el nivel es inferencial». Para otro plan: «10A-02: …» |
| Aprobar un plan | Botón «✅ Aprobar plan», o `aprobar 10A-02` |
| Informe del grupo | `informe 10A`, `informe 10A y 10B`, `informe grado 10` (con «desde el 1 de octubre» o «de 6 semanas» opcionales) |

La primera vez, y cada vez que se agreguen o corrijan fichas en
`base_teorica/referentes_teoricos.md`, hay que indexar los referentes
teóricos en Qdrant:

```bash
python scripts/indexar_referentes.py
```

La lista de evidencias del marco que se pueden observar según el tipo de
producción está en `base_teorica/evidencias_por_tipo.md`: es provisional,
la valida un docente de lenguaje del colegio, y el sistema la lee en cada
plan, sin tocar código.

## Estructura

```
src/lectura_critica/
├── config.py       # toda la configuración leída de .env, un solo punto de entrada
├── cifrado.py      # AES-256-GCM para archivos, historial, cola y planes guardados
├── cola.py         # cola de documentos e informes: trabajos, tiempo estimado, entrega, aprobación
├── trabajador.py   # proceso que atiende la cola y sincroniza el banco de actividades
├── db/             # esquema PostgreSQL, conexión, consultas, docentes, historial cifrado
├── ingest/         # migración Excel→PostgreSQL, ingesta de Drive, anonimización
├── rag/            # embeddings (BGE-M3), producciones, referentes teóricos y actividades aprobadas en Qdrant
├── agents/         # grafo del plan, cadena v7, G2 (conversacion.py), G3 (analisis_grupal.py),
│                   # tipo de producción, prompts, revisión, refinamiento, catálogo
├── evaluacion/     # métricas automáticas sobre los planes generados
└── llm/            # abstracción multi-proveedor (ollama, claude, gemini, chatgpt), límite de tokens

frontend/app.py     # aplicación Chainlit (objetivo 3)
base_teorica/       # referentes teóricos verificados y evidencias observables por tipo de producción
scripts/            # trabajador_cola, crear_docente, indexar_referentes, comparar_modelos,
                    # evaluar_interprete, consolidar_resultados, uso_nube, preparar_rubrica,
                    # resultados_rubrica, cifrar_archivos, rotar_clave_db, iniciar_sistema,
                    # exportar_datos, importar_datos, verificar_datos, agregar_repeticiones
evaluacion/          # casos de prueba, pedidos de docente para G2, rúbrica, resultados
tests/               # pruebas unitarias e integradas (pytest)
docs/                # documentación por objetivo, ver arriba
.chainlit/ public/   # configuración e identidad visual de Chainlit
```

`docker-compose.yml` levanta PostgreSQL 18.6 y Qdrant 1.19.1 en
contenedores, solo en `127.0.0.1` y con clave en Qdrant: es el camino de
instalación para el colegio, con arranque de un doble clic
(`scripts/iniciar_sistema.ps1`, que también arranca el trabajador). Guía
completa, incluido cómo llevar los datos:
[`docs/09-despliegue-colegio.md`](docs/09-despliegue-colegio.md). El
equipo de desarrollo sigue usando los servicios nativos descritos arriba
(comparten los puertos 5432 y 6333, así que no se usan las dos cosas a la
vez).

## Pruebas

```bash
pytest tests/
```

176 pruebas (17-oct-2026). Las de la cola, el informe grupal y el banco de
actividades corren contra PostgreSQL y Qdrant reales, en esquemas y
colecciones temporales que se borran al terminar, y se saltan si esos
servicios no están disponibles. Ninguna llama a Ollama: el modelo se
simula.

## Convención de nombres

Infraestructura (`db`, `ingest`, `rag`, `agents`, `llm`) en inglés,
siguiendo la convención estándar de paquetes Python. Identificadores de
dominio (nodos, tablas, columnas, variables de estado) en español, igual
que el resto del proyecto.
