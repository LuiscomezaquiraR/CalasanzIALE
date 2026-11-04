# Infraestructura y entorno de desarrollo

Este documento cuenta cómo terminó configurada la máquina de desarrollo y,
sobre todo, por qué se tomó cada decisión —varias de ellas no fueron el
plan original, sino ajustes obligados por cosas que se encontraron sobre
la marcha. Si el proyecto se despliega en otra máquina, sirve como guía;
si algo de lo que describe ya no aplica, hay que actualizarlo aquí mismo
en vez de dejar que la única fuente de verdad sea la memoria de quien lo
configuró.

## Python y las dependencias

El proyecto corre sobre Python 3.11, instalado limpio en esta máquina
porque no había ninguna versión previa. El entorno virtual se llama
`agentesIA` —un nombre elegido por el autor del proyecto, no una
convención estándar, lo cual importa porque el `.gitignore` tiene que
excluirlo explícitamente en vez de confiar en los patrones genéricos
`venv/` o `.venv/` que ya traía.

Las dependencias se separaron en dos archivos a propósito, y los dos se
instalan hoy (ver `README.md`): `requirements.txt` trae lo que necesita
la base de conocimiento —base de datos e ingesta RAG—, y
`requirements-agents.txt` trae LangGraph, Chainlit y todo lo del agente y
el frontend. Esta separación no es solo prolijidad: la primera vez que se
intentó instalar todo junto, pip entró en un backtracking descontrolado
probando decenas de versiones de `docling` buscando una combinación
compatible con el resto del árbol de dependencias, y separar las
librerías de agentes del resto fue lo que permitió instalar cada grupo
sin ese problema.

Durante la primera instalación apareció además un obstáculo que no tenía
que ver con las dependencias en sí: cualquier descarga por HTTPS —pip,
HuggingFace, Google API— fallaba con `CERTIFICATE_VERIFY_FAILED`. La
causa resultó ser Norton, que intercepta el tráfico HTTPS de la máquina
con su propio certificado raíz para poder inspeccionarlo; Windows confía
en ese certificado, pero Python trae su propia lista de certificados
confiables y no lo conocía. La solución no fue desactivar la verificación
SSL, sino exportar el certificado raíz de Norton e incorporarlo a un
bundle de certificados combinado
(`Desarrollo/agentesIA/certs/combined-ca-bundle.pem`), y apuntar Python
hacia ese bundle mediante tres variables de entorno de usuario
persistentes: `PIP_CERT`, `REQUESTS_CA_BUNDLE` y `SSL_CERT_FILE`. Vale la
pena repetir este diagnóstico si el error reaparece en otra máquina con
antivirus similar (Kaspersky, ESET, Avast suelen hacer lo mismo) — los
pasos exactos de reproducción están en `Desarrollo/README.md`.

**Las tres variables guardan una ruta absoluta.** El 19-oct-2026 el
proyecto ya se había movido de `OneDrive\Documents\Proyecto_de_grado` a
`C:\Dev\Proyecto_de_grado`, pero las variables seguían apuntando a la ruta
vieja. El síntoma no fue `CERTIFICATE_VERIFY_FAILED`, sino dos errores
menos obvios:
- `pip` respondía «Could not find a suitable TLS CA certificate bundle,
  invalid path».
- El cliente de Qdrant fallaba al crearse con `FileNotFoundError` dentro
  de `ssl.create_default_context`: `httpx` lee `SSL_CERT_FILE` aunque la
  conexión a Qdrant sea HTTP local.

Con eso, la app y el trabajador no pueden buscar en Qdrant. Cada vez que
se mueva la carpeta del proyecto hay que actualizar las tres variables
(README, «Si `pip install` falla…»).

## PostgreSQL

Esta máquina ya tenía una instancia nativa de PostgreSQL 18 corriendo en
el puerto 5432 desde antes de que arrancara este trabajo de
reestructuración —algo que no se verificó a tiempo, y que llevó a
instalar por error una segunda versión (17) que terminó compitiendo por
el mismo puerto. Esa instalación redundante se desinstaló apenas se
detectó el problema. La instancia 18 existente se recreó desde cero (rol
y base de datos anteriores eliminados) para partir de un estado limpio y
consistente con `db/schema.sql`, en vez de intentar adivinar qué
contenía la configuración previa. El rol se llama
`lectura_critica_admin`, la base `lectura_critica_db`, y las credenciales
viven únicamente en `Desarrollo/.env`, nunca en el código ni en el
repositorio. La autenticación exige contraseña incluso para conexiones
locales (`scram-sha-256` en `pg_hba.conf`, sin excepción de confianza
para `localhost`), lo cual es más estricto que el mínimo necesario para
desarrollo, pero es la configuración que ya traía la instancia existente
y no había razón para relajarla.

## Qdrant

Qdrant corre como binario standalone, no como contenedor —la razón de
fondo es que Docker no funciona en esta máquina (ver más abajo). El
binario y su carpeta de almacenamiento se ubicaron deliberadamente fuera
de OneDrive, en `C:\Users\<usuario>\AppData\Local\Qdrant\`, porque el
índice vectorial reescribe archivos constantemente y tenerlo dentro de
una carpeta sincronizada habría arriesgado bloqueos de archivo o
corrupción si OneDrive intentaba subir un archivo a mitad de escritura.
Por ahora se arranca a mano (`.\bin\qdrant.exe` desde esa carpeta) porque
no hay todavía un servicio de Windows configurado para que inicie solo; verificar
que responde es tan simple como pedir `http://localhost:6333/` y
confirmar que devuelve la versión.

**Corrección posterior: Qdrant estaba abierto a toda la red.** Este
párrafo decía que no tener clave era aceptable "mientras solo escuche en
`localhost`", pero eso no se había verificado: sin archivo de
configuración, Qdrant usa sus valores por defecto, que escuchan en todas
las interfaces (`0.0.0.0`) y sin autenticación. Cualquiera en la misma red
podía leer o borrar el corpus. Se agregó `config/config.yaml` en la
carpeta de Qdrant con `service.host: 127.0.0.1` y una `api_key` (la misma
de `QDRANT_API_KEY` en `.env`), y se verificó con `netstat` (solo
`127.0.0.1:6333`/`6334`) y con peticiones directas (sin clave, 401; con
clave, 200). Activar la clave destapó un segundo problema:
`qdrant-client` cambia a HTTPS por su cuenta en cuanto recibe una clave, y
el servidor local sirve HTTP, así que el proyecto dejó de conectarse con
un error SSL. `rag/qdrant_client.py` ahora fija `https=False`.

**PostgreSQL también escucha en todas las interfaces** (`SHOW
listen_addresses` devuelve `*`). La autenticación exige contraseña, pero
el puerto no tiene por qué estar expuesto a la red. Cambiarlo requiere
permisos de administrador: en `postgresql.conf`, `listen_addresses =
'localhost'` y reiniciar el servicio. Queda como paso obligatorio de la
instalación en el colegio, salvo que se decida dar acceso desde otros
equipos.

**Sin conexiones de red innecesarias.** `src/lectura_critica/__init__.py`
fija, antes de que se importe cualquier librería de modelos, que BGE-M3 y
Docling se carguen solo desde la caché local (`HF_HUB_OFFLINE`), sin
telemetría de HuggingFace y con el rastreo de LangSmith apagado (si
alguien lo activara, LangGraph enviaría los prompts, con el texto del
estudiante, a un servidor externo). Se verificó que los embeddings y la
extracción de `.docx` funcionan sin conexión; la de PDF queda por
verificar en ese modo. Para instalar en un equipo nuevo, la primera
descarga de modelos se habilita con `PERMITIR_DESCARGA_MODELOS=true`.

**Tres colecciones.** Qdrant guarda:
- `producciones_textuales`: oraciones anonimizadas de las producciones. Congelada desde el 17-oct-2026, cuando se apagó el aprendizaje continuo; el agente no la usa desde el 15-oct.
- `referentes_teoricos`: las fichas de `base_teorica/referentes_teoricos.md`, que usa el agente.
- `actividades_validadas` (desde el 17-oct-2026): las actividades de los planes que aprueban los docentes, que el agente usa como referencia al diseñar semanas.

`referentes_teoricos` se reconstruye en cualquier momento con
`python scripts/indexar_referentes.py`, así que no hace falta respaldarla:
basta el archivo `.md` (ver `01-base-conocimiento.md`). `actividades_validadas`
sí se respalda con el snapshot de Qdrant, aunque también se puede rehacer:
si se borra, el trabajador vuelve a indexar lo aprobado al poner en
nulo `trabajos.actividades_indexadas_en`.

## Ollama

Corre como aplicación residente nativa en el host (no como contenedor),
sirviendo en `localhost:11434`. Se instalaron y probaron cuatro modelos
(`qwen2.5:7b`, `llama3.1:8b`, `gemma2:9b`, `mistral:7b`); `qwen2.5:7b` es
el que usa el sistema por defecto (`OLLAMA_MODEL` en `.env`). Con la RTX
3050 de 4 GB, un modelo de 7-9B queda repartido entre CPU y GPU
(aproximadamente 55%/45%); un modelo de 13-14B es viable pero más lento,
y algo del orden de 30B empezaría a competir con el resto del sistema por
los 24 GB de RAM totales de la máquina. Las descargas de modelos
adicionales se vieron limitadas por el ancho de banda de la red (1-7
MB/s), no por la máquina — la parte lenta de agregar un modelo nuevo
suele ser bajarlo, no generar con él. Detalle de tiempos de generación y
comparación entre modelos en `06-evaluacion-prompts.md`.

**Salidas estructuradas y ventana por llamada (desde `v7`).** La cadena de
agentes le pide a Ollama respuestas en JSON con un esquema
(`format` de su API: el modelo no puede devolver un formato roto), a
través de `llm.generar(..., formato=esquema)`. Los proveedores en la nube
reciben el mismo esquema por su propia salida estructurada
(`04-diseno-agentes.md`, §7.2). Cada llamada puede fijar
además su propio tope de salida y su ventana de contexto
(`max_tokens`, `num_ctx`); si no lo hace, se usan los de `.env`. Las
etapas de `v7` son cortas y caben en los 8 192 tokens por defecto. Un plan
completo son unas 18 llamadas y tardó de 17 a 47 minutos en las pruebas
(`06-evaluacion-prompts.md`).

**La memoria es lo que más pesa en el tiempo.** El 17-oct-2026, con 2,5 GB
libres de 24 (navegador con 24 procesos, IDE, Notion, Slack, Teams y
Spotify abiertos) y Windows comprimiendo 4 GB, un plan tardó 72 minutos y
una sola llamada para rehacer una semana, 12. El día anterior, un plan del
mismo tipo tardó 17. Mientras la cola trabaja, el equipo no debería usarse
para otra cosa (`09-despliegue-colegio.md`, §2).

**Modelos de visión (solo para el lector de borradores, en desarrollo).**
En la rama `prueba/manuscritos` se descargaron además `qwen2.5vl:3b`,
`qwen2.5vl:7b` y `deepseek-ocr:3b` para el piloto de transcripción de
borradores manuscritos; el motor elegido al final no usa Ollama
(`08-lector-de-borradores.md`, en esa rama).

## Qué arranca solo con la máquina y qué no

PostgreSQL es un servicio de Windows y arranca automáticamente. Ollama se
instaló como aplicación de usuario y quedó registrada en el inicio de
Windows (`Get-CimInstance Win32_StartupCommand`, carpeta `Startup`), así
que también arranca sola en cada inicio de sesión. Qdrant (binario
standalone, sin instalador que se registre en el inicio), la aplicación
de Chainlit y el trabajador de la cola no: hay que iniciarlos a mano en
cada sesión de trabajo. Ver `README.md` para los comandos exactos.

**Dos procesos de Python desde el 16-oct-2026.** La aplicación (Chainlit)
y el trabajador de la cola (`scripts/trabajador_cola.py`) son procesos
separados que se comunican solo por PostgreSQL (tablas `trabajos` y
`diagnosticos`). El trabajador carga el grafo y el modelo de embeddings
(unos 2 GB) y genera los planes de a uno; la app solo encola, entrega y
atiende los ajustes por chat. Un candado de PostgreSQL impide que corran
dos trabajadores a la vez. Si el equipo se apaga con un plan a medias, ese
trabajo vuelve a la cola al arrancar el trabajador, y un error pasajero
(tiempo de espera, Ollama reiniciado) se reintenta hasta 3 veces.

## El problema con Docker

El plan original era levantar PostgreSQL y Qdrant con un solo
`docker compose up -d`, y el `docker-compose.yml` del repositorio sigue
reflejando esa intención. En la práctica, Docker Desktop no logra iniciar
su motor en esta máquina: `docker info` devuelve un error 500 del
endpoint del engine, y la causa raíz es que WSL2 no está registrado
correctamente en este Windows (`wsl --status` falla con
`REGDB_E_CLASSNOTREG`), que es el backend del que depende Docker Desktop
por defecto. Arreglar esto implica correr PowerShell como Administrador
—típicamente `wsl --install` o reparar la instalación existente— y
probablemente reiniciar el equipo, algo que quedó fuera del alcance de lo
que se podía resolver sin intervención directa del usuario en el momento.
Mientras tanto, tanto PostgreSQL como Qdrant se instalaron y configuraron
a mano, como se describe arriba.

**Actualización (13-oct-2026): Docker ya funciona** (motor 29.8 sobre
WSL2, reparado por el autor del proyecto). La suposición de que el
`docker-compose.yml` serviría "sin ningún cambio adicional" resultó falsa:
al revisarlo antes de usarlo aparecieron cinco problemas, dos de ellos de
seguridad.

| Problema del compose original | Consecuencia | Corrección |
|---|---|---|
| Puertos publicados en todas las interfaces | Base e índice accesibles desde la red del colegio, deshaciendo la corrección de Qdrant descrita arriba | Solo `127.0.0.1` |
| `QDRANT_API_KEY` como variable del contenedor | Qdrant no la lee (su variable es `QDRANT__SERVICE__API_KEY`): arrancaba **sin clave** | Variable correcta; verificado: 401 sin clave, 200 con clave |
| `postgres:16` y `qdrant:latest` | Versión distinta de la de los datos actuales (PostgreSQL 18.6, Qdrant 1.19.1); `latest` puede cambiar sin aviso | Versiones fijas iguales a las actuales |
| Solo cargaba `schema.sql` | Sin las tablas de Chainlit: no habría login ni historial | Carga también `chainlit_schema.sql` |
| Volumen en la ruta de PostgreSQL ≤ 17 | La imagen 18 guarda los datos en otra ruta | Volumen en `/var/lib/postgresql` |

Se probó en puertos alternos (5433 y 6343), sin tocar los servicios
nativos: se crean las 12 tablas con pgcrypto, la aplicación se conecta
sin cambios de código, y un respaldo (`pg_dump` + snapshot de Qdrant) se
restauró completo sobre contenedores recién creados. **Este equipo sigue
usando los servicios nativos**; Docker es el camino de instalación para
el colegio (`09-despliegue-colegio.md`).

## GPU y CUDA

La máquina tiene una NVIDIA RTX 3050 Laptop con 4 GB de VRAM, lo cual es
suficiente para correr BGE-M3 pero no deja mucho margen. La primera
instalación de `torch` a través de `pip install torch` sin más
instrucciones trajo la build CPU-only —contra lo que uno esperaría, PyPI
no sirve por defecto la build con soporte CUDA— y hubo que reinstalar
explícitamente apuntando al índice de PyTorch para CUDA 12.4:

```
pip install torch torchvision --index-url https://download.pytorch.org/whl/cu124
```

Con eso, `torch.cuda.is_available()` pasó a devolver `True` y la GPU
quedó correctamente detectada. Queda pendiente de observar qué pasa
cuando Docling (que también puede usar GPU para OCR) y BGE-M3 necesiten
estar cargados al mismo tiempo durante la ingesta real —con solo 4 GB de
VRAM no sería sorprendente encontrar un error de memoria, y si pasa, la
solución más simple es liberar el modelo de Docling antes de cargar el de
embeddings en vez de mantener ambos residentes.

## Google Drive

Para traer las producciones textuales desde Drive se eligió una cuenta de
servicio con acceso de solo lectura a una carpeta compartida, en vez de
sincronizar esa carpeta con Drive Desktop —la razón, como ya se explicó
en `01-base-conocimiento.md`, es que la ingesta no debería depender de
una sesión de escritorio abierta. Esta parte del setup no se puede
resolver desde el código del repositorio porque requiere pasos en la
consola de Google Cloud que solo el dueño de la cuenta puede hacer: crear
el proyecto y habilitar la Drive API, generar la cuenta de servicio y
descargar su credencial JSON, guardar ese archivo en
`Desarrollo/credentials/` (ya excluido del control de versiones), y
compartir la carpeta de Drive con el correo de la cuenta de servicio
antes de completar `GOOGLE_DRIVE_FOLDER_ID` en `.env`.

## Datos reales en disco: qué se conserva y cómo

El principio es que un dato real que no existe no se puede filtrar, así
que primero se eliminó todo lo redundante y solo después se cifró lo que
sí tiene que quedarse.

**Lo que se eliminó.** La carpeta de staging de la ingesta
(`_staging_producciones/`) conservaba los 82 documentos originales, sin
anonimizar ni cifrar, después de procesarlos. Eran redundantes: el texto
de cada uno ya está en `producciones_textuales`, cifrado con
`pgp_sym_encrypt`. Antes de borrarlos se comprobó, sin mostrar
contenido, que los 82 tenían su fila, que los 82 textos se descifraban y
que su hash SHA-256 coincidía con el `texto_hash` guardado al
ingerirlos. Se pierde el formato original (Word/PDF), no el texto; el
documento original sigue además en la carpeta de Drive del colegio. Se
borraron también dos PDF que el frontend había dejado en `.files/` por un
defecto ya corregido (`05-frontend.md`, §8).

**Lo que se cifró.** El Excel de resultados (`items_por_curso.xlsx`) es
la fuente de la migración y tiene que conservarse, así que se cifró con
AES-256-GCM (`lectura_critica/cifrado.py`, `scripts/cifrar_archivos.py`)
y quedó como `items_por_curso.xlsx.enc`. GCM, además de cifrar,
autentica: con una clave equivocada o un archivo alterado, descifrar
falla en vez de devolver datos corruptos. La migración
(`ingest/excel_to_postgres.py`) descifra el archivo en memoria y nunca
escribe la versión en claro a disco; se verificó que el contenido
descifrado es idéntico, byte a byte, al original. El script nunca borra
un original sin antes haber descifrado su versión cifrada y comprobado
que coincide.

**La clave** (`ARCHIVOS_CLAVE` en `.env`) es distinta de
`DB_ENCRYPTION_KEY` a propósito, para que filtrarse una no abra lo que
protege la otra. Vive en el mismo equipo que los datos, así que protege
contra la copia o la sincronización de un archivo suelto (un USB, una
carpeta en la nube), no contra quien ya tenga acceso completo a la
máquina; para eso está el cifrado de disco (BitLocker) previsto para la
instalación en el colegio. Si la clave se pierde, el Excel cifrado es
irrecuperable: debe guardarse una copia fuera del equipo.

**Rotación de la clave de la base.** Si `DB_ENCRYPTION_KEY` pudo quedar
expuesta (por ejemplo, un `.env` que estuvo en una carpeta sincronizada
a la nube), `scripts/rotar_clave_db.py` vuelve a cifrar con una clave
nueva todos los textos de `producciones_textuales` en **una sola
transacción**: descifra con la clave vieja, cifra con la nueva, verifica
que cada fila se descifra con la nueva y que su SHA-256 coincide con
`texto_hash`, y solo entonces hace `COMMIT` y reemplaza `.env` (antes
deja `.env.nuevo`, por si algo falla después del `COMMIT`). Con
`--simular` hace todo y termina en `ROLLBACK`.

**Inventario de lo cifrado en reposo:**

| Dato | Dónde | Cómo | Clave |
|---|---|---|---|
| Texto de las producciones (original de Drive; anonimizado si viene del frontend) | `producciones_textuales.texto_original_cifrado` | `pgp_sym_encrypt` (pgcrypto) + hash SHA-256 | `DB_ENCRYPTION_KEY` |
| Excel de resultados del simulacro | `items_por_curso.xlsx.enc` | AES-256-GCM (`cifrado.py`) | `ARCHIVOS_CLAVE` |
| Mensajes y nombres de las conversaciones del frontend | tablas `steps` y `threads` de Chainlit | AES-256-GCM con prefijo `enc1:` (`db/historial_cifrado.py`, ver `05-frontend.md`, §6) | `ARCHIVOS_CLAVE` |
| Documentos en espera de la cola | `Desarrollo/cola_documentos/*.enc` (se borran al procesarse) | AES-256-GCM (`cifrado.py`) | `ARCHIVOS_CLAVE` |
| Nombre del archivo, instrucciones y plan resultante de cada trabajo | `trabajos.nombre_archivo_cifrado`, `parametros_cifrados`, `resultado_cifrado` | AES-256-GCM (`cola.py`) | `ARCHIVOS_CLAVE` |
| Contraseñas de los docentes | `docentes.password_hash` | hash bcrypt (no reversible) | — |

Qdrant no se cifra: solo guarda oraciones ya anonimizadas, fichas de
autores publicados y actividades sin texto del estudiante, y escucha
únicamente en `127.0.0.1` con clave de API. La tabla `diagnosticos` tampoco:
solo tiene códigos del marco ICFES y conteos.
