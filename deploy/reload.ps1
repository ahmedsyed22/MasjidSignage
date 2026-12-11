# Run on the PC after deploy.sh says DEPLOY-OK. Reloads the live web app, then checks it.
#   powershell -ExecutionPolicy Bypass -File deploy\reload.ps1
#   powershell -ExecutionPolicy Bypass -File deploy\reload.ps1 -CheckOnly     (no reload)
# The reload restarts PriceBot too (same web app). The API token is never printed.
param([switch]$CheckOnly)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$site = 'https://ahmedsyed22.pythonanywhere.com'
$api = 'https://www.pythonanywhere.com/api/v0/user/ahmedsyed22'

$token = $env:PYTHONANYWHERE_API_TOKEN
if (-not $token) { $token = [Environment]::GetEnvironmentVariable('PYTHONANYWHERE_API_TOKEN', 'User') }
if (-not $token) { Write-Host 'PYTHONANYWHERE_API_TOKEN is not set.'; exit 1 }
$headers = @{ Authorization = "Token $($token.Trim())" }

function Get-Status($Uri, $Method = 'GET', $Headers = @{}) {
    try { (Invoke-WebRequest -UseBasicParsing -Uri $Uri -Method $Method -Headers $Headers -TimeoutSec 90).StatusCode }
    catch { if ($_.Exception.Response) { [int]$_.Exception.Response.StatusCode } else { 0 } }
}

# Which commit is in the server folder?
try {
    $commit = Invoke-RestMethod -Uri "$api/files/path/home/ahmedsyed22/masjid-signage/.git/refs/heads/main" -Headers $headers
    Write-Host "Server code: commit $("$commit".Trim().Substring(0, 7))"
} catch { Write-Host 'Server code: commit unknown (not a git checkout yet)' }

if (-not $CheckOnly) {
    $code = Get-Status "$api/webapps/ahmedsyed22.pythonanywhere.com/reload/" 'POST' $headers
    Write-Host "Reload: HTTP $code"
    if ($code -ne 200) { Write-Host 'Reload FAILED. Press Reload on the Web tab instead.'; exit 1 }
}

$failed = $false
foreach ($page in @(
    @('Admin sign-in', '/masjid/admin/login'),
    @('Prayer times', '/masjid/api/v1/public/prayer-times?days=1'),
    @('Website widget', '/masjid/static/widget.js'),
    @('PriceBot', '/'))) {
    $code = Get-Status ($site + $page[1])
    if ($code -ne 200) { $failed = $true }
    Write-Host ("{0,-15} HTTP {1} {2}" -f $page[0], $code, $(if ($code -eq 200) { 'ok' } else { 'PROBLEM' }))
}
if ($failed) { Write-Host 'Something is wrong. Check the error log on the Web tab.'; exit 1 }
Write-Host 'ALL OK'
