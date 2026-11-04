# Exporta los datos de ESTE equipo para llevarlos al colegio
# (ver docs/09-despliegue-colegio.md, seccion 7):
#   base.dump        respaldo de PostgreSQL (pg_dump, formato custom)
#   qdrant.snapshot  snapshot de la coleccion de Qdrant
#   manifiesto.json  conteos, verificacion de claves y SHA-256 de los archivos
#
# Uso, desde Desarrollo/ (PostgreSQL y Qdrant corriendo):
#   powershell -ExecutionPolicy Bypass -File scripts\exportar_datos.ps1 -Destino E:\traslado
#
# Los archivos contienen datos de menores (cifrados o anonimizados): el
# destino debe ser una memoria cifrada (BitLocker To Go), y se borran al
# terminar la importacion. Las CLAVES no se exportan: se llevan aparte
# (DB_ENCRYPTION_KEY y ARCHIVOS_CLAVE del .env).

param(
    [Parameter(Mandatory = $true)][string]$Destino,
    [string]$PgBin = "C:\Program Files\PostgreSQL\18\bin"
)

$ErrorActionPreference = "Stop"
$raiz = Split-Path -Parent $PSScriptRoot
Set-Location $raiz
$python = Join-Path $raiz "agentesIA\Scripts\python.exe"

# .env, con prioridad para las variables de entorno ya definidas
$cfg = @{}
Get-Content (Join-Path $raiz ".env") | Where-Object { $_ -match '^\s*([A-Z_]+)\s*=(.*)$' } | ForEach-Object { $cfg[$Matches[1]] = $Matches[2].Trim() }
foreach ($k in @("DB_PORT", "QDRANT_PORT")) { if ((Get-Item "env:$k" -ErrorAction SilentlyContinue)) { $cfg[$k] = (Get-Item "env:$k").Value } }
$coleccion = if ($cfg["QDRANT_COLLECTION"]) { $cfg["QDRANT_COLLECTION"] } else { "producciones_textuales" }
$qdrant = "http://127.0.0.1:$($cfg['QDRANT_PORT'])"
$cabecera = @{ "api-key" = $cfg["QDRANT_API_KEY"] }

New-Item -ItemType Directory -Force $Destino | Out-Null
$dump = Join-Path $Destino "base.dump"
$snapshot = Join-Path $Destino "qdrant.snapshot"

Write-Host "[1/4] Verificando datos y claves..."
$inventario = & $python scripts\verificar_datos.py
if ($LASTEXITCODE -ne 0) { throw "verificar_datos.py fallo" }

Write-Host "[2/4] Respaldo de PostgreSQL..."
$env:PGPASSWORD = $cfg["DB_PASSWORD"]
& (Join-Path $PgBin "pg_dump.exe") -h 127.0.0.1 -p $cfg["DB_PORT"] -U $cfg["DB_USER"] -d $cfg["DB_NAME"] -Fc -f $dump
$codigo = $LASTEXITCODE
Remove-Item env:PGPASSWORD
if ($codigo -ne 0) { throw "pg_dump fallo" }

Write-Host "[3/4] Snapshot de Qdrant..."
$nombre = (Invoke-RestMethod -Method Post -Headers $cabecera "$qdrant/collections/$coleccion/snapshots?wait=true").result.name
Invoke-WebRequest -Headers $cabecera "$qdrant/collections/$coleccion/snapshots/$nombre" -OutFile $snapshot -UseBasicParsing
# No dejar una copia extra del indice dentro de Qdrant
Invoke-RestMethod -Method Delete -Headers $cabecera "$qdrant/collections/$coleccion/snapshots/$nombre" | Out-Null

Write-Host "[4/4] Manifiesto..."
$manifiesto = [ordered]@{
    fecha            = (Get-Date).ToString("s")
    inventario       = ($inventario -join "`n" | ConvertFrom-Json)
    sha256_base      = (Get-FileHash $dump -Algorithm SHA256).Hash
    sha256_snapshot  = (Get-FileHash $snapshot -Algorithm SHA256).Hash
}
$manifiesto | ConvertTo-Json -Depth 5 | Set-Content (Join-Path $Destino "manifiesto.json") -Encoding UTF8

Write-Host ""
Write-Host "Exportado en $Destino :" -ForegroundColor Green
Get-ChildItem $Destino | Select-Object Name, @{ n = "KB"; e = { [math]::Round($_.Length / 1KB) } } | Format-Table -AutoSize
Write-Host "Inventario:" ($inventario -join " ")
Write-Host ""
Write-Host "Lleve APARTE las claves DB_ENCRYPTION_KEY y ARCHIVOS_CLAVE de este .env." -ForegroundColor Yellow
