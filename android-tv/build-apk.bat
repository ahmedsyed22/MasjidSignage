@echo off
rem Builds app-release.apk. Uses a Java 21 JDK (Gradle 8.11 cannot run on the Java 25 bundled
rem with recent Android Studio); downloads Eclipse Temurin 21 once if no JDK 17/21 is found.
rem Output: android-tv\app-release.apk   Log: android-tv\build-log.txt
cd /d "%~dp0"
set "LOG=%~dp0build-log.txt"
echo Build started %date% %time% > "%LOG%"

set "JAVA_HOME="
set "JDKDIR=%LOCALAPPDATA%\masjid-jdk21"
for /d %%D in ("%JDKDIR%\jdk-21*") do set "JAVA_HOME=%%~fD"
if not defined JAVA_HOME for /d %%D in ("C:\Program Files\Eclipse Adoptium\jdk-21*" "C:\Program Files\Eclipse Adoptium\jdk-17*" "C:\Program Files\Java\jdk-21*" "C:\Program Files\Java\jdk-17*" "C:\Program Files\Microsoft\jdk-21*" "C:\Program Files\Microsoft\jdk-17*") do set "JAVA_HOME=%%~fD"
if not defined JAVA_HOME (
  echo Downloading Java 21 ^(about 200 MB, one time only^)...
  echo Downloading Temurin JDK 21 >> "%LOG%"
  if not exist "%JDKDIR%" mkdir "%JDKDIR%"
  curl.exe -L --fail -o "%JDKDIR%\jdk21.zip" "https://api.adoptium.net/v3/binary/latest/21/ga/windows/x64/jdk/hotspot/normal/eclipse" >> "%LOG%" 2>&1
  tar -xf "%JDKDIR%\jdk21.zip" -C "%JDKDIR%" >> "%LOG%" 2>&1
  del "%JDKDIR%\jdk21.zip"
  for /d %%D in ("%JDKDIR%\jdk-21*") do set "JAVA_HOME=%%~fD"
)
if not defined JAVA_HOME (
  echo ERROR: could not find or download a Java 21 JDK >> "%LOG%"
  goto :end
)
echo JAVA_HOME=%JAVA_HOME% >> "%LOG%"
"%JAVA_HOME%\bin\java.exe" -version >> "%LOG%" 2>&1

set "SDK=%LOCALAPPDATA%\Android\Sdk"
if not exist "%SDK%" (
  echo ERROR: Android SDK not found at %SDK%. Open Android Studio once and finish the setup wizard. >> "%LOG%"
  goto :end
)
echo SDK=%SDK% >> "%LOG%"
dir /b "%SDK%" >> "%LOG%" 2>&1
set "SDKF=%SDK:\=/%"
echo sdk.dir=%SDKF%> local.properties

rem TVs only accept updates signed with the same key. Keep a copy of the signing key here,
rem and put it back if Android Studio's copy is ever lost.
if not exist "%~dp0signing-key" mkdir "%~dp0signing-key"
if exist "%USERPROFILE%\.android\debug.keystore" if not exist "%~dp0signing-key\debug.keystore" copy /y "%USERPROFILE%\.android\debug.keystore" "%~dp0signing-key\debug.keystore" >> "%LOG%"
if not exist "%USERPROFILE%\.android\debug.keystore" if exist "%~dp0signing-key\debug.keystore" (
  if not exist "%USERPROFILE%\.android" mkdir "%USERPROFILE%\.android"
  copy /y "%~dp0signing-key\debug.keystore" "%USERPROFILE%\.android\debug.keystore" >> "%LOG%"
)

echo Running tests and building... the first time takes 5-15 minutes.
call gradlew.bat testReleaseUnitTest assembleRelease --no-daemon --console=plain --stacktrace >> "%LOG%" 2>&1
echo EXIT=%ERRORLEVEL% >> "%LOG%"
if exist "app\build\outputs\apk\release\app-release.apk" copy /y "app\build\outputs\apk\release\app-release.apk" "%~dp0app-release.apk" >> "%LOG%"

:end
echo BUILD SCRIPT FINISHED >> "%LOG%"
echo Done. See build-log.txt
timeout /t 15
