# Run on the PC: copies the newest nightly database backup from PythonAnywhere to this PC.
#   powershell -ExecutionPolicy Bypass -File deploy\fetch-backup.ps1
# Saved next to the project folder, in files\masjid-backups. Keep it private: it holds
# password hashes and TV keys. Read-only on the server; the API token is never printed.
param([string]$To = (Join-Path $PSScriptRoot '..\..\masjid-backups'))
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$folder = 'https://www.pythonanywhere.com/api/v0/user/ahmedsyed22/files/path/home/ahmedsyed22/masjid-backups/daily'

$token = $env:PYTHONANYWHERE_API_TOKEN
if (-not $token) { $token = [Environment]::GetEnvironmentVariable('PYTHONANYWHERE_API_TOKEN', 'User') }
if (-not $token) { Write-Host 'PYTHONANYWHERE_API_TOKEN is not set.'; exit 1 }
$headers = @{ Authorization = "Token $($token.Trim())" }

try { $list = Invoke-RestMethod -Uri "$folder/" -Headers $headers -TimeoutSec 60 }
catch { Write-Host "No nightly backups could be read on the server: $($_.Exception.Message)"; exit 1 }
$name = $list.PSObject.Properties.Name | Where-Object { $_ -match '^masjid-\d{4}-\d{2}-\d{2}\.db$' } | Sort-Object | Select-Object -Last 1
if (-not $name) { Write-Host 'There are no nightly backups on the server yet.'; exit 1 }

New-Item -ItemType Directory -Force -Path $To | Out-Null
$target = Join-Path (Resolve-Path $To) $name
try {
    Invoke-WebRequest -UseBasicParsing -Uri "$folder/$name" -Headers $headers -OutFile "$target.part" -TimeoutSec 300
    $start = [Text.Encoding]::ASCII.GetString([byte[]](Get-Content "$target.part" -Encoding Byte -TotalCount 15))
    if ($start -ne 'SQLite format 3') { throw 'the download is not a database' }
    Move-Item -Force "$target.part" $target
} catch {
    Remove-Item "$target.part" -ErrorAction SilentlyContinue
    Write-Host "Backup not saved: $($_.Exception.Message)"; exit 1
}
Write-Host "Saved $target"
$age = ((Get-Date) - [datetime]$name.Substring(7, 10)).Days
if ($age -gt 2) { Write-Host "WARNING: the newest backup is $age days old. Check the daily task on PythonAnywhere."; exit 1 }
