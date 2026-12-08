# Installs and pairs the Masjid Signage app on several Onn Android TV boxes over Wi-Fi.
#
# 1. Edit $Server, $Apk and the $Tvs list below (IP, screen code, pairing PIN from Admin -> Screens).
# 2. Make sure "USB debugging" is ON in each box's Developer options.
# 3. Run from PowerShell:   powershell -ExecutionPolicy Bypass -File .\install-tvs.ps1
#    The first time, each TV shows "Allow USB debugging?" - tick "Always allow" and choose Allow.

$Server = "https://yourname.pythonanywhere.com"
$Apk    = "..\app\build\outputs\apk\release\app-release.apk"
$Tvs = @(
    @{ Ip = "192.168.1.50"; Code = "HALL-01";  Pin = "123456" },
    @{ Ip = "192.168.1.51"; Code = "LOBBY-01"; Pin = "654321" }
)

if (-not (Get-Command adb -ErrorAction SilentlyContinue)) {
    Write-Error "adb not found. Install Android SDK Platform-Tools and add it to PATH."
    exit 1
}
if (-not (Test-Path $Apk)) {
    Write-Error "APK not found at $Apk. Build it first (gradlew.bat assembleRelease)."
    exit 1
}

foreach ($tv in $Tvs) {
    $target = "$($tv.Ip):5555"
    Write-Host "=== $($tv.Code) at $target ===" -ForegroundColor Cyan
    adb connect $target | Out-Host
    Start-Sleep -Seconds 2
    adb -s $target install -r $Apk | Out-Host
    # Lets the app reopen itself after a power cut (Android 10+ background-start rule).
    adb -s $target shell appops set com.masjid.signage SYSTEM_ALERT_WINDOW allow | Out-Host
    adb -s $target shell am start -n com.masjid.signage/.MainActivity `
        --es server_url $Server --es screen_code $tv.Code --es pin $tv.Pin | Out-Host
    Write-Host "Done: check the TV shows the signage screen." -ForegroundColor Green
}
