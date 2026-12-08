@echo off
rem Installs Masjid Signage on one Onn TV box over Wi-Fi and pairs it with the server.
rem Works with newer Google TV boxes that use "Wireless debugging" (pairing code).
cd /d "%~dp0"
set "ADB=%LOCALAPPDATA%\Android\Sdk\platform-tools\adb.exe"
set "APK=%~dp0app-release.apk"
set "SERVER=https://ahmedsyed22.pythonanywhere.com/masjid"
if not exist "%ADB%" ( echo adb not found at %ADB% & pause & exit /b 1 )
if not exist "%APK%" ( echo app-release.apk not found. Run build-apk.bat first. & pause & exit /b 1 )

echo On the TV: Settings - System - Developer options - Wireless debugging (turn ON).
echo.
echo STEP 1 - PAIR (one time per box)
echo On the TV select "Pair device with pairing code". Keep that box open on the TV.
set /p PAIRADDR=IP:port shown in the PAIRING box (leave blank if already paired): 
if not "%PAIRADDR%"=="" (
  set /p PAIRCODE=6-digit pairing code shown on the TV: 
  call "%ADB%" pair %PAIRADDR% %%PAIRCODE%%
)
echo.
echo STEP 2 - CONNECT
set /p CONNADDR=IP:port shown at the top of the Wireless debugging screen [192.168.68.100:33613]: 
if "%CONNADDR%"=="" set "CONNADDR=192.168.68.100:33613"
"%ADB%" connect %CONNADDR%
"%ADB%" -s %CONNADDR% get-state
if errorlevel 1 ( echo Could not connect. Check Wireless debugging is still ON and the IP:port. & pause & exit /b 1 )

echo.
echo STEP 3 - INSTALL AND PAIR WITH THE SERVER
set /p CODE=Screen code [HALL-01]: 
if "%CODE%"=="" set "CODE=HALL-01"
set /p PIN=Pairing PIN for %CODE% (Admin - Screens - Manage): 
"%ADB%" -s %CONNADDR% install -r "%APK%"
if errorlevel 1 ( echo Install failed - see the message above. & pause & exit /b 1 )
"%ADB%" -s %CONNADDR% shell appops set com.masjid.signage SYSTEM_ALERT_WINDOW allow
"%ADB%" -s %CONNADDR% shell appops set com.masjid.signage REQUEST_INSTALL_PACKAGES allow
"%ADB%" -s %CONNADDR% shell am start -n com.masjid.signage/.MainActivity --es server_url %SERVER% --es screen_code %CODE% --es pin %PIN%
echo.
echo Done. The TV should show the Masjid As-Salam prayer screen, reopen it after a power cut,
echo and install future app updates by itself between 1 and 3 AM.
pause
