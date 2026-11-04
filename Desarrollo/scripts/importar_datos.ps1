# Importa en el equipo del colegio los datos exportados con
# scripts\exportar_datos.ps1 (ver docs/09-despliegue-colegio.md, seccion 7).
#
# Requisitos: .env configurado con DB_ENCRYPTION_KEY y ARCHIVOS_CLAVE
# IGUALES a las del equipo de origen, y Docker Desktop corriendo.
#
# Uso, desde Desarrollo/:
#   powershell -ExecutionPolicy Bypass -File scripts\importar_datos.ps1 -Origen E:\traslado
#
# Reemplaza lo que haya en la base y en la coleccion de Qdrant. Al final
# compara con el manifiesto: conteos, y que las claves abren los datos.

param([Parameter(Mandatory = $true)][string]$Origen)

$ErrorActionPreference = "Stop"
$raiz = Split-Path -Parent $PSScriptRoot
Set-Location $raiz
$python = Join-Path $raiz "agentesIA\Scripts\python.exe"
$contenedor = "lectura_critica_postgres"

$cfg = @{}
Get-Content (Join-Path $raiz ".env") | Where-Object { $_ -match '^\s*([A-Z_]+)\s*=(.*)$' } | ForEach-Object { $cfg[$Matches[1]] = $Matches[2].Trim() }
foreach ($k in @("DB_PORT", "QDRANT_PORT")) { if ((Get-Item "env:$k" -ErrorAction SilentlyContinue)) { $cfg[$k] = (Get-Item "env:$k").Value } }
$coleccion = if ($cfg["QDRANT_COLLECTION"]) { $cfg["QDRANT_COLLECTION"] } else { "producciones_textuales" }
$qdrant = "http://127.0.0.1:$($cfg['QDRANT_PORT'])"

$dump = Join-Path $Origen "base.dump"
$snapshot = Join-Path $Origen "qdrant.snapshot"
$manifiesto = Get-Content (Join-Path $Origen "manifiesto.json") -Raw | ConvertFrom-Json

Write-Host "[1/5] Integridad de los archivos..."
if ((Get-FileHash $dump -Algorithm SHA256).Hash -ne $manifiesto.sha256_base) { throw "base.dump no coincide con el manifiesto (archivo danado o alterado)" }
if ((Get-FileHash $snapshot -Algorithm SHA256).Hash -ne $manifiesto.sha256_snapshot) { throw "qdrant.snapshot no coincide con el manifiesto" }

Write-Host "[2/5] Contenedores..."
docker compose up -d --wait
if ($LASTEXITCODE -ne 0) { throw "No arrancaron los contenedores (docker compose logs)" }

Write-Host "[3/5] Restaurando PostgreSQL..."
docker cp $dump "${contenedor}:/tmp/base.dump"
if ($LASTEXITCODE -ne 0) { throw "docker cp fallo" }
docker exec $contenedor pg_restore -U $cfg["DB_USER"] -d $cfg["DB_NAME"] --clean --if-exists --no-owner /tmp/base.dump
$codigo = $LASTEXITCODE
docker exec $contenedor rm -f /tmp/base.dump | Out-Null
if ($codigo -ne 0) { throw "pg_restore fallo" }

Write-Host "[4/5] Restaurando Qdrant..."
$respuesta = curl.exe -s -X POST -H "api-key: $($cfg['QDRANT_API_KEY'])" -F "snapshot=@$snapshot" "$qdrant/collections/$coleccion/snapshots/upload?priority=snapshot&wait=true"
if ($respuesta -notmatch '"status":"ok"') { throw "La restauracion de Qdrant fallo: $respuesta" }

Write-Host "[5/5] Comparando con el manifiesto..."
$actual = (& $python scripts\verificar_datos.py) -join "`n" | ConvertFrom-Json
$esperado = $manifiesto.inventario
$diferencias = @()
foreach ($t in $esperado.filas.PSObject.Properties.Name) {
    if ($actual.filas.$t -ne $esperado.filas.$t) { $diferencias += "$t : esperado $($esperado.filas.$t), hay $($actual.filas.$t)" }
}
foreach ($c in @("qdrant_puntos", "producciones_descifradas_con_hash_correcto", "historial_descifrado")) {
    if ("$($actual.$c)" -ne "$($esperado.$c)") { $diferencias += "$c : esperado $($esperado.$c), hay $($actual.$c)" }
}

Write-Host ""
if ($diferencias.Count -eq 0) {
    Write-Host "Importacion completa y verificada:" -ForegroundColor Green
    Write-Host "  producciones descifradas: $($actual.producciones_descifradas_con_hash_correcto), historial: $($actual.historial_descifrado), puntos Qdrant: $($actual.qdrant_puntos)"
    Write-Host "Ahora borre los archivos de $Origen (y vacie la memoria USB)." -ForegroundColor Yellow
} else {
    Write-Host "La importacion NO coincide con el origen:" -ForegroundColor Red
    $diferencias | ForEach-Object { Write-Host "  $_" }
    Write-Host "Si fallan las producciones o el historial, las claves de cifrado del .env no son las del origen."
    exit 1
}
