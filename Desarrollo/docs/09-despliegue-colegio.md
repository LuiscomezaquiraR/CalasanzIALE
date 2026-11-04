# Despliegue en el equipo del colegio

Guía paso a paso para dejar CalasanzIALE funcionando en un computador de
la IED Buenavista Calasanz, **sin servicios en la nube** y con los datos
cifrados. Está pensada para quien instala (el autor del proyecto o un
técnico), no para el docente que lo usa: el docente solo hace doble clic
en un acceso directo (§9).

## 1. Qué queda instalado y dónde

```mermaid
flowchart LR
    subgraph PC["Equipo del colegio (Windows 10/11, BitLocker)"]
        subgraph Docker["Docker Desktop (WSL2)"]
            PG[("PostgreSQL 18.6<br/>127.0.0.1:5432")]
            QD[("Qdrant 1.19.1<br/>127.0.0.1:6333")]
        end
        OL["Ollama (nativo, GPU)<br/>qwen2.5:7b"]
        APP["Aplicación Python (nativa)<br/>Chainlit · G2 (ajustes por chat)<br/>localhost:8000"]
        TRA["Trabajador de la cola (nativo, sin ventana)<br/>G1 (planes) · G3 (informes)<br/>BGE-M3 · spaCy · Docling"]
        NAV[Navegador del docente]
    end
    NAV --> APP
    APP --> PG & QD & OL
    TRA --> PG & QD & OL
```

| Componente | Cómo corre | Por qué |
|---|---|---|
| PostgreSQL y Qdrant | Contenedores (`docker-compose.yml`) | Instalación y respaldo con comandos fijos, versiones fijas, sin configurar servicios a mano |
| Ollama | Aplicación nativa | Necesita la GPU directamente; en Windows, Docker no siempre la expone bien |
| Aplicación (Chainlit) | Python nativo, entorno `agentesIA` | Atiende al docente: encola documentos, entrega planes y resuelve los ajustes por chat (G2) |
| Trabajador de la cola | Python nativo, proceso aparte | Genera los planes y los informes de a uno, aunque se cierre el navegador o la app. Los dos procesos se comunican por PostgreSQL y por la carpeta cifrada `cola_documentos/` |

Todo escucha solo en `127.0.0.1`: ningún otro equipo de la red del
colegio puede conectarse a la base, al índice ni al modelo.

## 2. Requisitos

**Hardware.**

| Componente | Mínimo | Recomendado | Probado (equipo de desarrollo) |
|---|---|---|---|
| GPU | NVIDIA, 4 GB de VRAM | NVIDIA, 8 GB o más (el modelo cabe entero) | RTX 3050 Laptop, 4 GB |
| RAM | 16 GB | 24-32 GB (Docker, el modelo y la aplicación comparten la memoria) | 24 GB |
| Procesador | 6 núcleos (orientativo) | 6 núcleos / 12 hilos o más | Intel Core i5-11400H, 6 núcleos / 12 hilos |
| Disco | ~40 GB libres | SSD | SSD |
| Red | Internet **solo durante la instalación** | — | — |

Solo se ha probado esa configuración. Con 4 GB de VRAM, el modelo de 7B
queda repartido entre la GPU y el procesador. Con 8 GB cabe entero y
debería generar bastante más rápido, aunque no se midió.

**Sin GPU, o con una GPU más pequeña.** El modelo no es fijo: se elige
con `OLLAMA_MODEL` en el `.env`.
- Ollama reparte el modelo entre la GPU y el procesador según la memoria
  que encuentre, y sin GPU corre solo en el procesador.
- BGE-M3 usa la GPU si existe y, si no, el procesador
  (`rag/embeddings.py`).

Con el mismo `qwen2.5:7b` sin GPU el sistema funciona igual, pero más
lento (no medido). Un modelo más pequeño (por ejemplo `qwen2.5:3b`)
necesita menos memoria, pero no se ha evaluado. Todas las cifras de
calidad del proyecto (100 % de citas verificables, 90 % de pedidos bien
interpretados) son de `qwen2.5:7b`. Antes de usar otro modelo hay que
medirlo con `scripts/comparar_modelos.py` y `scripts/evaluar_interprete.py`.

**Equipo dedicado mientras procesa la cola.** La memoria es lo que más
pesa en el tiempo. El 17-oct-2026, en el equipo de desarrollo (24 GB),
con un navegador de 24 pestañas, el IDE, Notion, Slack, Teams y Spotify
abiertos, quedaban 2,5 GB libres y Windows comprimía 4 GB. Un plan tardó
72 minutos (el día anterior, el mismo tipo de caso, 17) y rehacer una sola
semana desde el chat, 12 minutos. Mientras la cola genera planes, el
equipo no debería usarse para otra cosa: idealmente uno dedicado, o dejar
la cola trabajando de un día para otro con el resto de programas cerrados.

**Software.** Windows 10/11 de 64 bits con virtualización activada en la
BIOS (la necesita WSL2), una cuenta de administrador para instalar, y una
cuenta de usuario normal para el uso diario.

**Licencia de Docker Desktop.** Es gratuito para uso educativo, personal y
organizaciones pequeñas; confirmar que la institución cumple las
condiciones vigentes en <https://www.docker.com/pricing/> antes de
instalarlo.

## 3. Preparar Windows (como administrador)

1. **Cifrado del disco**: activar BitLocker en la unidad donde quedará el
   proyecto. Las claves del sistema viven en el `.env` del mismo equipo;
   BitLocker es lo que protege los datos si se roban el disco o el equipo.
2. **WSL2**: en PowerShell como administrador, `wsl --install`, y
   reiniciar.
3. **Docker Desktop**: instalarlo con el motor WSL2. En *Settings →
   General*, activar *Start Docker Desktop when you sign in*. Verificar
   con `docker version`: debe mostrar *Server*.
4. **Drivers de NVIDIA** actualizados.
5. **Ollama**: instalarlo (queda en el inicio de Windows) y descargar el
   modelo: `ollama pull qwen2.5:7b`. Verificar con `ollama list`.
6. **Python 3.11** (probado con 3.11.9; marcar *Add to PATH*) y **Git**.

## 4. Instalar la aplicación

En PowerShell, en la carpeta donde vivirá el proyecto (fuera de OneDrive
u otra carpeta sincronizada):

```powershell
git clone <url del repositorio> Proyecto_de_grado
cd Proyecto_de_grado\Desarrollo
python -m venv agentesIA
agentesIA\Scripts\activate
pip install -e .
pip install -r requirements.txt
pip install -r requirements-agents.txt
# PyTorch con soporte de GPU (PyPI instala por defecto la versión solo CPU);
# probado con torch 2.6.0+cu124. Sin GPU NVIDIA, omitir esta línea.
pip install torch torchvision --index-url https://download.pytorch.org/whl/cu124
python -m spacy download es_core_news_md
python -c "import torch; print(torch.cuda.is_available())"   # debe decir True
```

Si `pip` falla con `CERTIFICATE_VERIFY_FAILED`, hay un antivirus que
intercepta HTTPS: seguir la sección correspondiente de `README.md`. Si se
configuraron `PIP_CERT`, `REQUESTS_CA_BUNDLE` y `SSL_CERT_FILE`, tienen que
apuntar a la ruta **actual** del bundle. Si apuntan a una carpeta que ya no
existe, `pip` no instala y la aplicación no se conecta a Qdrant (§13).

## 5. Configurar el `.env`

```powershell
copy .env.example .env
notepad .env
```

Hay que distinguir dos tipos de claves:

| Clave | ¿Nueva o copiada? | Por qué |
|---|---|---|
| `DB_PASSWORD` | Nueva | Contraseña del usuario de PostgreSQL del contenedor |
| `QDRANT_API_KEY` | Nueva | El contenedor de Qdrant la toma de aquí |
| `CHAINLIT_AUTH_SECRET` | Nueva (`chainlit create-secret`) | Firma las sesiones del navegador |
| `REGISTRO_DOCENTES_CLAVE` | Nueva | Clave de invitación para registrar docentes |
| `DB_ENCRYPTION_KEY` | **Copiada** del equipo de origen si se traen datos | Con otra clave, los textos cifrados que se traen no se pueden leer |
| `ARCHIVOS_CLAVE` | **Copiada** del equipo de origen si se traen datos | Cifra el historial de conversaciones y el Excel |

Las contraseñas nuevas se generan con
`python -c "import secrets; print(secrets.token_urlsafe(24))"`. Si se
instala con la base vacía (§7, opción B), las dos claves de cifrado
también pueden ser nuevas (`ARCHIVOS_CLAVE`: `python
scripts/cifrar_archivos.py generar-clave`). Si se traen datos y se quiere
cambiar `DB_ENCRYPTION_KEY`, se hace **después** de restaurar con
`python scripts/rotar_clave_db.py` (re-cifra todo en una transacción y
verifica).

`DB_HOST` y `QDRANT_HOST` se quedan en `localhost`; `DB_PORT` en 5432 y
`QDRANT_PORT` en 6333.

**Copia de seguridad de las claves**: guardar el `.env` (o al menos las
dos claves de cifrado) fuera del equipo, en un lugar seguro. Si se
pierden, lo cifrado no se recupera.

## 6. Levantar la base de datos y el índice

```powershell
docker compose up -d --wait
docker compose ps
```

Ambos contenedores deben aparecer *healthy*/*running* y publicados en
`127.0.0.1`. La primera vez, PostgreSQL crea automáticamente todas las
tablas (`schema.sql` y `chainlit_schema.sql`) y la extensión pgcrypto.

**Primera descarga de modelos** (BGE-M3 y los de Docling, que se bajan
la primera vez que se usan): poner `PERMITIR_DESCARGA_MODELOS=true` en el
`.env`, crear una cuenta (§8), arrancar la aplicación (§9) y **analizar un
documento de prueba**: un caso inventado de `evaluacion/casos/` copiado a
un Word y a un PDF (cada formato carga modelos distintos de Docling).
Después, volver a `PERMITIR_DESCARGA_MODELOS=false` y reiniciar la
aplicación. Desde ahí, el sistema no contacta servidores externos.

## 7. Cargar los datos

### Opción A — Llevar los datos del equipo de desarrollo (la elegida)

Lleva todo: el histórico del simulacro, las producciones cifradas, las
cuentas de docentes, el historial de conversaciones y el índice de Qdrant.
Dos scripts lo hacen y lo verifican; el docente no tiene que copiar
comandos.

**1. En el equipo de desarrollo** (PostgreSQL y Qdrant corriendo), con una
memoria USB **cifrada** (BitLocker To Go) conectada, por ejemplo en `E:`:

```powershell
cd ...\Proyecto_de_grado\Desarrollo
powershell -ExecutionPolicy Bypass -File scripts\exportar_datos.ps1 -Destino E:\traslado
```

Deja en `E:\traslado`:

| Archivo | Contenido | Tamaño aproximado |
|---|---|---|
| `base.dump` | Respaldo de PostgreSQL (`pg_dump`) | ~260 KB |
| `qdrant.snapshot` | Snapshot de la colección de Qdrant | ~470 MB (Qdrant guarda su estructura interna completa) |
| `manifiesto.json` | Conteos por tabla, puntos de Qdrant, verificación de las claves y SHA-256 de los dos archivos | 1 KB |

Antes de exportar, el script comprueba que todo se descifra con las claves
actuales (`scripts/verificar_datos.py`, que solo cuenta y nunca muestra
contenido). **Las claves no se exportan**: llevar `DB_ENCRYPTION_KEY` y
`ARCHIVOS_CLAVE` aparte (no en la misma memoria) y ponerlas en el `.env`
del colegio (§5).

**2. En el colegio**, con el `.env` listo y Docker Desktop corriendo:

```powershell
cd ...\Proyecto_de_grado\Desarrollo
powershell -ExecutionPolicy Bypass -File scripts\importar_datos.ps1 -Origen E:\traslado
```

El script:
1. Comprueba que los archivos no se dañaron en el camino (SHA-256 contra
   el manifiesto).
2. Levanta los contenedores.
3. Restaura PostgreSQL con el `pg_restore` del contenedor
   (`--clean --if-exists` reemplaza las tablas vacías creadas al
   levantarlo).
4. Restaura la colección de Qdrant desde el snapshot.
5. Compara con el manifiesto: mismos conteos, mismas producciones
   descifradas con su hash correcto, mismo historial descifrado.

Si algo no coincide, lo dice y termina con error. Si fallan las
producciones o el historial, casi siempre es que las claves del `.env` no
son las del origen.

**3. Borrar los archivos** de la memoria USB al terminar.

**El banco de actividades no viaja en el snapshot.** El snapshot lleva
solo la colección `producciones_textuales`. Mientras no haya planes
aprobados en el origen, no hay nada que llevar (al 19-oct-2026: 0
aprobados). Si los hubiera, esos planes llegan marcados como «ya
indexados» y el trabajador no los volvería a indexar. Después de importar,
hay que pedirle que reconstruya el banco, con la aplicación y el
trabajador detenidos:

```powershell
docker exec lectura_critica_postgres psql -U lectura_critica_admin -d lectura_critica_db -c "UPDATE trabajos SET actividades_indexadas_en = NULL WHERE aprobado_en IS NOT NULL"
```

Al arrancar, el trabajador vuelve a indexar las actividades de todos los
planes aprobados («Banco de actividades: N actividad(es) aprobada(s)» en
`trabajador_cola.log`).

**Prueba realizada (13-oct-2026)**: exportación de los datos reales de
este equipo e importación en contenedores nuevos (en puertos alternos,
sin tocar los servicios nativos): 157 estudiantes, 2 956 respuestas, 84
producciones (84/84 descifradas con hash correcto), 21/21 mensajes del
historial descifrados, 1 026 puntos en Qdrant, y la búsqueda semántica
devolvió 5 ejemplos. Después se borraron los contenedores, los volúmenes y
los archivos exportados.

<details>
<summary>Los mismos pasos a mano (por si hay que hacerlos sin los scripts)</summary>

En el origen:

```powershell
$env:PGPASSWORD = "<DB_PASSWORD de origen>"
& "C:\Program Files\PostgreSQL\18\bin\pg_dump.exe" -h 127.0.0.1 -U lectura_critica_admin -d lectura_critica_db -Fc -f base.dump
$clave = "<QDRANT_API_KEY de origen>"
curl.exe -s -X POST -H "api-key: $clave" "http://127.0.0.1:6333/collections/producciones_textuales/snapshots?wait=true"
curl.exe -s -H "api-key: $clave" -o qdrant.snapshot "http://127.0.0.1:6333/collections/producciones_textuales/snapshots/<nombre>.snapshot"
```

En el colegio:

```powershell
docker cp base.dump lectura_critica_postgres:/tmp/base.dump
docker exec lectura_critica_postgres pg_restore -U lectura_critica_admin -d lectura_critica_db --clean --if-exists --no-owner /tmp/base.dump
curl.exe -s -X POST -H "api-key: <QDRANT_API_KEY del colegio>" -F "snapshot=@qdrant.snapshot" "http://127.0.0.1:6333/collections/producciones_textuales/snapshots/upload?priority=snapshot&wait=true"
python scripts/verificar_datos.py
```

En PowerShell hay que escribir `curl.exe`: `curl` a secas es otro comando.
</details>

### Opción B — Base vacía y carga desde las fuentes

1. Migrar el simulacro: copiar `items_por_curso.xlsx.enc` (y tener la
   misma `ARCHIVOS_CLAVE` con que se cifró) y ejecutar
   `python -m lectura_critica.ingest.excel_to_postgres "<ruta>\items_por_curso.xlsx.enc"`
   (con `--simular` primero, que termina en `ROLLBACK`).
2. Ingerir las producciones desde Drive: requiere la cuenta de servicio
   (`02-infraestructura-entorno.md`, Google Drive). **Hoy no hay un
   comando para esto** (`ingest/ingesta_drive.ingerir_carpeta_curso` se
   ejecutó desde Python); conviene agregarle uno antes de elegir esta
   opción.
3. Sin producciones, el sistema funciona igual: desde el 15-oct-2026 el
   agente no usa textos de otros estudiantes, y desde el 17-oct el
   aprendizaje automático está apagado. Lo que el agente aprende en el
   colegio son las actividades de los planes que aprueben los docentes
   (colección `actividades_validadas`, que empieza vacía).

### En cualquiera de las dos opciones: indexar los referentes teóricos

El agente se apoya en la colección `referentes_teoricos`, que **no viaja
en el snapshot**: se reconstruye desde `base_teorica/referentes_teoricos.md`,
que viene con el repositorio. Con los contenedores arriba:

```powershell
python scripts/indexar_referentes.py
```

Debe decir "13 fichas indexadas" (o más, si se agregaron) y mostrar una
búsqueda de prueba. Repetirlo cada vez que se agreguen o corrijan fichas.

## 8. Crear las cuentas de los docentes

```powershell
python scripts/crear_docente.py
```

Con la opción A, las cuentas del equipo de origen ya vienen en la base.
Desde la aplicación también se pueden registrar en `/registro-docente`
con la clave de invitación.

## 9. Uso diario: arrancar con un doble clic

`scripts/iniciar_sistema.ps1` levanta los contenedores (si no estaban
arriba), comprueba Ollama, arranca el **trabajador de la cola de
documentos**, arranca la aplicación y abre el navegador cuando está lista. Crear un acceso directo en el escritorio con este
destino (ajustando la ruta):

```
powershell.exe -ExecutionPolicy Bypass -File "C:\...\Proyecto_de_grado\Desarrollo\scripts\iniciar_sistema.ps1"
```

Cerrar la ventana detiene la aplicación. El trabajador sigue en segundo
plano, sin ventana, terminando los planes en cola; los docentes los reciben
al volver a abrir la aplicación. Su registro queda en
`trabajador_cola.log` y `trabajador_cola.err`. Si se apaga el equipo con un
plan a medias, ese plan se rehace al volver a arrancar. Los contenedores
siguen arriba, y como tienen `restart: unless-stopped`, Docker Desktop los
vuelve a levantar solo al iniciar sesión.

Las tablas de la cola (`trabajos`, `diagnosticos`, `trabajador_latido`) se
crean solas la primera vez que arrancan la app o el trabajador, también en
una base traída del equipo de desarrollo. Los documentos en espera quedan
cifrados en `Desarrollo/cola_documentos/` y se borran al procesarse.

## 10. Verificación final (lista de chequeo)

- [ ] `python -m pytest tests/ -q` pasa completo.
- [ ] `netstat -ano | findstr ":5432 :6333 :8000 :11434"` muestra solo
      `127.0.0.1` (o `[::1]`), nunca `0.0.0.0`.
- [ ] Sin clave, Qdrant responde 401:
      `curl.exe -s -o NUL -w "%{http_code}" http://127.0.0.1:6333/collections`.
- [ ] `python scripts/indexar_referentes.py` indexó las fichas teóricas.
- [ ] Iniciar sesión, subir un caso inventado de `evaluacion/casos/`
      (copiado a Word) y recibir el plan con sus cuatro secciones.
- [ ] Subir dos casos inventados en un mismo mensaje con `GRUPO 10A`:
      reciben `10A-01` y `10A-02`, la app muestra la hora estimada, y los
      planes llegan en orden.
- [ ] Cerrar la ventana de `iniciar_sistema.ps1` con un plan en cola: al
      volver a abrir la conversación, el plan está ahí.
- [ ] El archivo subido no queda en `.files/` y `cola_documentos/` queda
      vacía al terminar la cola.
- [ ] Con un plan entregado, escribir «¿por qué elegiste la fortaleza 1?»:
      responde sin cambiar el plan.
- [ ] Aprobar el plan (botón o `aprobar 10A-01`) y, unos segundos
      después, ver en `trabajador_cola.log` «Banco de actividades: N
      actividad(es) aprobada(s)».
- [ ] Con 3 planes de un grupo, `informe 10A` llega a la conversación.
- [ ] `APRENDER_DE_PRODUCCIONES=false` en el `.env` (o ausente).
- [ ] Un docente de lenguaje revisó `base_teorica/evidencias_por_tipo.md`.
- [ ] `PERMITIR_DESCARGA_MODELOS=false` y `LLM_NUBE_EN_FRONTEND=false`
      en el `.env`.
- [ ] Copia de las claves guardada fuera del equipo.
- [ ] Memoria USB con los respaldos borrada.

## 11. Respaldos

Semanal o al final de cada periodo, con los contenedores arriba:

```powershell
docker exec lectura_critica_postgres pg_dump -U lectura_critica_admin -d lectura_critica_db -Fc -f /tmp/base.dump
docker cp lectura_critica_postgres:/tmp/base.dump "respaldo_$(Get-Date -Format yyyyMMdd).dump"
curl.exe -s -X POST -H "api-key: <QDRANT_API_KEY>" "http://127.0.0.1:6333/collections/producciones_textuales/snapshots?wait=true"
```

Los snapshots de Qdrant quedan en el volumen `qdrant_snapshots`. Guardar
los respaldos en un medio cifrado; se restauran con los comandos del
§7, opción A.

**Cuidado:** `docker compose down -v` **borra los volúmenes, es decir,
todos los datos**. Para detener los contenedores sin perder nada:
`docker compose stop` (o `docker compose down`, sin `-v`).

## 12. Actualizar el sistema

```powershell
cd ...\Proyecto_de_grado\Desarrollo
git pull
agentesIA\Scripts\activate
pip install -e . -r requirements.txt -r requirements-agents.txt
```

y volver a arrancar con el acceso directo. Hacer un respaldo (§11) antes
de actualizar. Cambiar la versión de las imágenes de `docker-compose.yml`
es una decisión aparte: una versión mayor nueva de PostgreSQL exige
migrar los datos con `pg_dump`/`pg_restore`.

## 13. Problemas frecuentes

| Síntoma | Causa probable | Solución |
|---|---|---|
| "Docker Desktop no está corriendo" | No arrancó al iniciar sesión | Abrir Docker Desktop y esperar *Engine running* |
| `docker compose up` falla con *port is already allocated* | Hay un PostgreSQL o Qdrant nativo usando el puerto | Detener el servicio nativo, o cambiar `DB_PORT`/`QDRANT_PORT` en el `.env` |
| "Ollama no responde" | La aplicación Ollama está cerrada | Abrirla desde el menú Inicio |
| El plan tarda más de una hora | En la evaluación, un plan tardó en promedio 28 minutos (unas 18 llamadas al modelo); en uso real, de 17 a 72 según la memoria libre. Si tarda más, el modelo corre casi todo en CPU, falta memoria u otro programa usa la GPU | Cerrar otros programas; revisar con `ollama ps` |
| `pip`: «Could not find a suitable TLS CA certificate bundle», o el trabajador registra `FileNotFoundError` al conectarse a Qdrant | `SSL_CERT_FILE`, `REQUESTS_CA_BUNDLE` o `PIP_CERT` apuntan a una ruta que ya no existe (por ejemplo, tras mover la carpeta del proyecto) | Volver a ejecutar los `setx` del `README.md` con la ruta actual, o borrar las variables si no hay antivirus que intercepte HTTPS; abrir una terminal nueva |
| La app avisa que el trabajador no está corriendo | Se cerró el proceso o falló al arrancar | Revisar `trabajador_cola.err` y volver a abrir el acceso directo |
| "No existe la colección 'referentes_teoricos'" | No se indexaron los referentes teóricos | `python scripts/indexar_referentes.py` (§7) |
| Error de clave al leer producciones o el historial | `DB_ENCRYPTION_KEY` o `ARCHIVOS_CLAVE` no son las de origen | Restaurar las claves correctas del respaldo |
| La búsqueda de ejemplos devuelve 0 | La colección de Qdrant está vacía | Restaurar el snapshot (§7) |
