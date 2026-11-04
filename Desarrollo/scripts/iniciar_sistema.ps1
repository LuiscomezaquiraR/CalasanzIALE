# Arranca CalasanzIALE en el equipo del colegio (instalacion con Docker):
#   1. PostgreSQL y Qdrant en contenedores (docker compose)
#   2. Comprueba que Ollama responde
#   3. Arranca el trabajador de la cola de documentos (sigue con la ventana cerrada)
#   4. Arranca la aplicacion y abre el navegador cuando este lista
#
# Uso (o con el acceso directo del escritorio, ver docs/09-despliegue-colegio.md):
#   powershell -ExecutionPolicy Bypass -File scripts\iniciar_sistema.ps1
#
# Cerrar esta ventana detiene la aplicacion; el trabajador de la cola y los
# contenedores siguen corriendo (no hace falta detenerlos): los planes en
# cola se terminan y el docente los recibe al volver a abrir la aplicacion.
# En el equipo de desarrollo, donde
# PostgreSQL y Qdrant corren nativos en los mismos puertos, NO usar este
# script: los contenedores no podrian tomar los puertos 5432 y 6333.

$raiz = Split-Path -Parent $PSScriptRoot
Set-Location $raiz
$python = Join-Path $raiz "agentesIA\Scripts\python.exe"
$url = "http://localhost:8000"

function Detener($mensaje) {
    Write-Host ""
    Write-Host "ERROR: $mensaje" -ForegroundColor Red
    Read-Host "Presione Enter para cerrar"
    exit 1
}

Write-Host "== CalasanzIALE ==" -ForegroundColor Cyan

if (-not (Test-Path (Join-Path $raiz ".env"))) { Detener "No existe el archivo .env en $raiz." }
if (-not (Test-Path $python)) { Detener "No existe el entorno de Python (agentesIA). Ver docs/09-despliegue-colegio.md." }

Write-Host "[1/4] Base de datos e indice (Docker)..."
docker info *> $null
if ($LASTEXITCODE -ne 0) { Detener "Docker Desktop no esta corriendo. Abralo, espere a que diga 'Engine running' y vuelva a intentar." }
docker compose up -d --wait
if ($LASTEXITCODE -ne 0) { Detener "No arrancaron los contenedores. Revise: docker compose logs" }

Write-Host "[2/4] Modelo de lenguaje (Ollama)..."
try {
    Invoke-WebRequest "http://127.0.0.1:11434/api/version" -UseBasicParsing -TimeoutSec 5 | Out-Null
} catch {
    Detener "Ollama no responde. Abra la aplicacion Ollama y vuelva a intentar."
}

Write-Host "[3/4] Trabajador de la cola de documentos..."
# Proceso aparte y sin ventana: sigue generando planes aunque se cierre esta
# ventana o el navegador. Si ya hay uno corriendo, el nuevo se cierra solo.
# Su registro queda en trabajador_cola.log / trabajador_cola.err.
Start-Process -FilePath $python -ArgumentList "scripts/trabajador_cola.py" -WorkingDirectory $raiz `
    -RedirectStandardOutput (Join-Path $raiz "trabajador_cola.log") `
    -RedirectStandardError (Join-Path $raiz "trabajador_cola.err") -WindowStyle Hidden

Write-Host "[4/4] Aplicacion (puede tardar un minuto)..."
# Abre el navegador cuando la aplicacion responda, sin bloquear el arranque.
Start-Job -ArgumentList $url -ScriptBlock {
    param($url)
    for ($i = 0; $i -lt 60; $i++) {
        Start-Sleep -Seconds 3
        try {
            Invoke-WebRequest $url -UseBasicParsing -TimeoutSec 3 | Out-Null
            Start-Process $url
            return
        } catch {}
    }
} | Out-Null

Write-Host "Listo: $url  (cierre esta ventana para detener la aplicacion)" -ForegroundColor Green
& $python -m chainlit run frontend/app.py --headless
