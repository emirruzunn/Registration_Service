# Registration Service - REST API demo
#
# Servise gercek HTTP istekleri atar, her istek icin BEKLENEN ve GELEN
# HTTP kodunu yan yana yazar. Hepsi tutarsa sonda "X/X basarili" cikar.
#
# Once servisi ayaga kaldirin (Registration Service + sahte Event Service):
#   docker compose up -d --build
#
# Calistirma (proje klasorunden):
#   powershell -ExecutionPolicy Bypass -File demo\demo.ps1
#   powershell -ExecutionPolicy Bypass -File demo\demo.ps1 -Dayaniklilik   # Event Service kapali senaryosu da
#
param(
    [string]$Base = "http://localhost:8004",
    [string]$EventBase = "http://localhost:8002",
    [string]$Token = "",
    [switch]$Dayaniklilik
)

$ErrorActionPreference = "Stop"
$script:ok = 0
$script:total = 0

function Call([string]$Method, [string]$Url, [string]$Body = $null) {
    try {
        $headers = @{}
        if ($Token) { $headers["Authorization"] = "Bearer $Token" }
        $p = @{ Uri = $Url; Method = $Method; UseBasicParsing = $true; TimeoutSec = 30; Headers = $headers }
        if ($Body) { $p.Body = [Text.Encoding]::UTF8.GetBytes($Body); $p.ContentType = "application/json" }
        $r = Invoke-WebRequest @p
        return @{ Code = [int]$r.StatusCode; Body = $r.Content }
    }
    catch {
        $resp = $_.Exception.Response
        if ($null -eq $resp) { return @{ Code = 0; Body = $_.Exception.Message } }
        $body = $_.ErrorDetails.Message
        if (-not $body -and $resp -is [System.Net.HttpWebResponse]) {
            # Windows PowerShell 5.1: hata govdesini cevap akisindan oku
            $reader = New-Object System.IO.StreamReader($resp.GetResponseStream())
            $body = $reader.ReadToEnd()
            $reader.Close()
        }
        return @{ Code = [int]$resp.StatusCode; Body = $body }
    }
}

function Step([string]$Title, [int]$Expected, [string]$Method, [string]$Url, [string]$Body = $null) {
    $script:total++
    $r = Call $Method $Url $Body
    $pass = ($r.Code -eq $Expected)
    if ($pass) { $script:ok++ }
    $mark = if ($pass) { "[OK]  " } else { "[HATA]" }
    $color = if ($pass) { "Green" } else { "Red" }
    Write-Host ""
    Write-Host ("{0} {1}" -f $mark, $Title) -ForegroundColor $color
    Write-Host ("       {0} {1}" -f $Method, $Url.Replace($Base, "")) -ForegroundColor DarkGray
    if ($Body) { Write-Host ("       istek : {0}" -f $Body) -ForegroundColor DarkGray }
    Write-Host ("       beklenen {0} / gelen {1}" -f $Expected, $r.Code)
    Write-Host ("       cevap : {0}" -f $r.Body)
    return $r
}

function Json([string]$s) { if ($s) { return $s | ConvertFrom-Json } else { return $null } }

Write-Host "=== CampusHub Registration Service - REST API demo ===" -ForegroundColor Cyan
Write-Host "Servis: $Base   Event Service: $EventBase"

# Her calistirmada farkli kullanici id'leri: onceki denemelerle cakismasin
$u = Get-Random -Minimum 1000 -Maximum 900000

# Kapasitesi 1 olan etkinlik 7'yi temizle (onceki calistirmadan dolu kalmis olabilir)
$prev = Json (Call GET "$Base/registrations?eventId=7").Body
foreach ($r in @($prev)) {
    if ($r -and $r.status -eq "REGISTERED") { Call DELETE "$Base/registrations/$($r.registrationId)" | Out-Null }
}

Write-Host "`n--- 1) Servisler ayakta mi? ---" -ForegroundColor Cyan
Step "Registration Service saglik kontrolu" 200 GET "$Base/health" | Out-Null
Step "Event Service'te etkinlik 31 var mi (bizim servisin soracagi adres)" 200 GET "$EventBase/events/31" | Out-Null

Write-Host "`n--- 2) Basarili akis ---" -ForegroundColor Cyan
$created = Step "Kullanici $u etkinlik 31'e kayit olur" 201 POST "$Base/registrations" "{`"userId`":$u,`"eventId`":31}"
$regId = (Json $created.Body).registrationId
Step "Kayit detayi" 200 GET "$Base/registrations/$regId" | Out-Null
Step "Kullanicinin kayitlari" 200 GET "$Base/registrations?userId=$u" | Out-Null
Step "Bu kullanici bu etkinlige kayitli mi?" 200 GET "$Base/registrations?userId=$u&eventId=31" | Out-Null

Write-Host "`n--- 3) Hatali istekler dogru kodla reddediliyor mu? ---" -ForegroundColor Cyan
Step "Ayni etkinlige ikinci kez kayit -> ALREADY_REGISTERED" 409 POST "$Base/registrations" "{`"userId`":$u,`"eventId`":31}" | Out-Null
Step "Olmayan etkinlik -> EVENT_NOT_FOUND" 404 POST "$Base/registrations" "{`"userId`":$u,`"eventId`":999}" | Out-Null
Step "Gecersiz userId (0) -> INVALID_INPUT" 400 POST "$Base/registrations" "{`"userId`":0,`"eventId`":31}" | Out-Null
Step "Bozuk JSON -> INVALID_INPUT" 400 POST "$Base/registrations" "bu json degil" | Out-Null
Step "Olmayan kayit -> REGISTRATION_NOT_FOUND" 404 GET "$Base/registrations/99999999" | Out-Null

Write-Host "`n--- 4) Kapasite kontrolu (etkinlik 7, kapasite 1) ---" -ForegroundColor Cyan
Step "Ilk kisi kayit olur" 201 POST "$Base/registrations" "{`"userId`":$($u+1),`"eventId`":7}" | Out-Null
Step "Ikinci kisi -> EVENT_FULL" 409 POST "$Base/registrations" "{`"userId`":$($u+2),`"eventId`":7}" | Out-Null

Write-Host "`n--- 5) Iptal ve tekrar kayit ---" -ForegroundColor Cyan
Step "Kaydi iptal et" 200 DELETE "$Base/registrations/$regId" | Out-Null
Step "Tekrar iptal -> ALREADY_CANCELLED" 409 DELETE "$Base/registrations/$regId" | Out-Null
Step "Iptalden sonra tekrar kayit (ayni registrationId geri gelir)" 201 POST "$Base/registrations" "{`"userId`":$u,`"eventId`":31}" | Out-Null

Write-Host "`n--- 6) Event Service'in hata dondurmesi ---" -ForegroundColor Cyan
Step "Event Service 500 donerse -> EVENT_SERVICE_ERROR (servis cokmez)" 503 POST "$Base/registrations" "{`"userId`":$u,`"eventId`":500}" | Out-Null

if ($Dayaniklilik) {
    Write-Host "`n--- 7) Event Service tamamen kapali ---" -ForegroundColor Cyan
    docker compose stop event-service | Out-Null
    Step "Event Service kapaliyken kayit -> EVENT_SERVICE_UNAVAILABLE" 503 POST "$Base/registrations" "{`"userId`":$($u+3),`"eventId`":31}" | Out-Null
    Step "Registration Service hala ayakta" 200 GET "$Base/health" | Out-Null
    docker compose start event-service | Out-Null
    Write-Host "       (Event Service yeniden baslatildi)" -ForegroundColor DarkGray
}

Write-Host ""
$color = if ($script:ok -eq $script:total) { "Green" } else { "Red" }
Write-Host ("=== Sonuc: {0}/{1} istek beklenen cevabi verdi ===" -f $script:ok, $script:total) -ForegroundColor $color
if ($script:ok -ne $script:total) { exit 1 }
