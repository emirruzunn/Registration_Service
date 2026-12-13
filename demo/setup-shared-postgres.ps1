# Ortak PostgreSQL Kurulum Script'i (14 Aralik Gorev 1 - Veritabani Birlestirme)
#
# Render (veya herhangi bir bulut PostgreSQL) External Database URL'i verildiginde:
#   1) Docker icindeki psql araciyla sunucuya baglanir (bilgisayara psql kurmaya gerek yok).
#   2) Grup 2 (auth), Grup 3 (event) ve Grup 4 (registration) icin ayri schema'lari olusturur.
#   3) Sunucu CREATEROLE yetkisi veriyorsa her grup icin ayri kullanici (auth_svc, event_svc,
#      registration_svc) olusturup diger schema'lari kapatir; Render Free Tier gibi yonetilen
#      ortamlarda CREATEROLE kapaliysa otomatik olarak schema izolasyonlu baglanti adreslerini uretir.
#   4) Her gruba ozelden gonderilecek hazir baglanti adreslerini ekrana yazar (dosyaya kaydetmez).
#
# Kullanim:
#   powershell -ExecutionPolicy Bypass -File demo\setup-shared-postgres.ps1 -DatabaseUrl "postgres://..."

param(
    [Parameter(Mandatory = $true)]
    [string]$DatabaseUrl
)

$ErrorActionPreference = "Stop"

function New-RandomPassword([int]$Bytes = 16) {
    $buf = New-Object byte[] $Bytes
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($buf)
    return ($buf | ForEach-Object { $_.ToString("x2") }) -join ""
}

# SSL zorunlulugu yoksa ekle (Render External URL icin gerekli)
$connUrl = $DatabaseUrl.Trim()
if ($connUrl -notmatch "sslmode=") {
    $sep = if ($connUrl.Contains("?")) { "&" } else { "?" }
    $connUrl = "${connUrl}${sep}sslmode=require"
}

$uri = [System.Uri]$connUrl
$hostName = $uri.Host
$port = if ($uri.Port -gt 0) { $uri.Port } else { 5432 }
$dbName = $uri.AbsolutePath.TrimStart('/')
$userParts = $uri.UserInfo.Split(':', 2)
$adminUser = [System.Uri]::UnescapeDataString($userParts[0])
$adminPass = if ($userParts.Length -gt 1) { [System.Uri]::UnescapeDataString($userParts[1]) } else { "" }

Write-Host "=== CampusHub Ortak PostgreSQL Kurulumu ===" -ForegroundColor Cyan
Write-Host "Sunucu : ${hostName}:${port}"
Write-Host "Veritabani : $dbName"

# 1) Schema'lari olustur
$schemaSql = @"
CREATE SCHEMA IF NOT EXISTS auth;
CREATE SCHEMA IF NOT EXISTS event;
CREATE SCHEMA IF NOT EXISTS registration;
"@

Write-Host "`n[1/3] Schema'lar (auth, event, registration) olusturuluyor..." -ForegroundColor Yellow
$schemaSql | docker run --rm -i postgres:16-alpine psql "$connUrl" -v ON_ERROR_STOP=1
if ($LASTEXITCODE -ne 0) {
    throw "PostgreSQL baglantisi veya schema olusturma basarisiz oldu."
}

# 2) Ayri kullanici (ROLE) olusturmayi dene (CREATEROLE yetkisi varsa tam veritabani yalitimi kurar)
$authPw = New-RandomPassword
$eventPw = New-RandomPassword
$regPw = New-RandomPassword

$roleSql = @"
REVOKE ALL ON DATABASE "$dbName" FROM PUBLIC;
REVOKE ALL ON SCHEMA public FROM PUBLIC;

DO `$`$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'auth_svc') THEN
        CREATE ROLE auth_svc LOGIN PASSWORD '$authPw';
    ELSE
        ALTER ROLE auth_svc WITH LOGIN PASSWORD '$authPw';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'event_svc') THEN
        CREATE ROLE event_svc LOGIN PASSWORD '$eventPw';
    ELSE
        ALTER ROLE event_svc WITH LOGIN PASSWORD '$eventPw';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'registration_svc') THEN
        CREATE ROLE registration_svc LOGIN PASSWORD '$regPw';
    ELSE
        ALTER ROLE registration_svc WITH LOGIN PASSWORD '$regPw';
    END IF;
END
`$`$;

GRANT CONNECT, CREATE ON DATABASE "$dbName" TO auth_svc, event_svc, registration_svc;
ALTER SCHEMA auth OWNER TO auth_svc;
ALTER SCHEMA event OWNER TO event_svc;
ALTER SCHEMA registration OWNER TO registration_svc;
ALTER ROLE auth_svc SET search_path = auth;
ALTER ROLE event_svc SET search_path = event;
ALTER ROLE registration_svc SET search_path = registration;
"@

Write-Host "`n[2/3] Servis bazli kullanici yalitimi (auth_svc, event_svc, registration_svc) deneniyor..." -ForegroundColor Yellow
$rolesCreated = $false
try {
    $roleSql | docker run --rm -i postgres:16-alpine psql "$connUrl" -v ON_ERROR_STOP=1 2>&1 | Out-Host
    if ($LASTEXITCODE -eq 0) { $rolesCreated = $true }
} catch {
    $rolesCreated = $false
}

Write-Host "`n[3/3] Baglanti bilgileri hazirlandi (Lutfen gruplara OZELDEN iletin, GitHub'a yazmayin!):" -ForegroundColor Green

if ($rolesCreated) {
    Write-Host "`n[TAM KULLANICI + SCHEMA YALITIMI AKTIF]" -ForegroundColor Cyan
    Write-Host "`n--- Grup 2 (Auth Service - Java / Spring Boot) ---" -ForegroundColor White
    Write-Host "SPRING_DATASOURCE_URL=jdbc:postgresql://${hostName}:${port}/${dbName}?sslmode=require"
    Write-Host "SPRING_DATASOURCE_USERNAME=auth_svc"
    Write-Host "SPRING_DATASOURCE_PASSWORD=$authPw"

    Write-Host "`n--- Grup 3 (Club/Event Service - Python / FastAPI) ---" -ForegroundColor White
    Write-Host "DATABASE_URL=postgresql://event_svc:${eventPw}@${hostName}:${port}/${dbName}?sslmode=require"

    Write-Host "`n--- Grup 4 (Registration Service - C# / Oguz'a iletilecek) ---" -ForegroundColor White
    Write-Host "DATABASE_URL=postgres://registration_svc:${regPw}@${hostName}:${port}/${dbName}?sslmode=require"
    Write-Host "DB_SCHEMA=registration"
} else {
    Write-Host "`n[NOT: Render Free Tier CREATEROLE yetkisi vermedigi icin schema bazli ayrim kullaniliyor]" -ForegroundColor Yellow
    Write-Host "Schema'lar (auth, event, registration) basariyla acildi. Her gruba kendi schema parametreli adresini gonderin:"

    Write-Host "`n--- Grup 2 (Auth Service - Java / Spring Boot) ---" -ForegroundColor White
    Write-Host "SPRING_DATASOURCE_URL=jdbc:postgresql://${hostName}:${port}/${dbName}?currentSchema=auth&sslmode=require"
    Write-Host "SPRING_DATASOURCE_USERNAME=$adminUser"
    Write-Host "SPRING_DATASOURCE_PASSWORD=$adminPass"

    Write-Host "`n--- Grup 3 (Club/Event Service - Python / FastAPI) ---" -ForegroundColor White
    Write-Host "DATABASE_URL=postgresql://${adminUser}:${adminPass}@${hostName}:${port}/${dbName}?options=-csearch_path%3Devent&sslmode=require"

    Write-Host "`n--- Grup 4 (Registration Service - C# / Oguz'a iletilecek) ---" -ForegroundColor White
    Write-Host "DATABASE_URL=postgres://${adminUser}:${adminPass}@${hostName}:${port}/${dbName}?sslmode=require"
    Write-Host "DB_SCHEMA=registration"
}
