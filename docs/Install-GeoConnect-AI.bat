@echo off
setlocal EnableDelayedExpansion
title Installer Otomatis QGIS + Plugin GeoConnect-AI

echo ================================================================
echo   GeoConnect-AI - Installer Otomatis QGIS dan Plugin
echo ================================================================
echo.

:: 1. Cek instalasi QGIS yang sudah ada
set "QGIS_EXE="
for /d %%D in ("C:\Program Files\QGIS*") do (
    if exist "%%D\bin\qgis-ltr-bin.exe" set "QGIS_EXE=%%D\bin\qgis-ltr-bin.exe"
    if not defined QGIS_EXE if exist "%%D\bin\qgis-bin.exe" set "QGIS_EXE=%%D\bin\qgis-bin.exe"
)
if not defined QGIS_EXE if exist "C:\OSGeo4W64\bin\qgis-ltr-bin.exe" set "QGIS_EXE=C:\OSGeo4W64\bin\qgis-ltr-bin.exe"
if not defined QGIS_EXE if exist "C:\OSGeo4W64\bin\qgis-bin.exe" set "QGIS_EXE=C:\OSGeo4W64\bin\qgis-bin.exe"
if not defined QGIS_EXE if exist "C:\OSGeo4W\bin\qgis-ltr-bin.exe" set "QGIS_EXE=C:\OSGeo4W\bin\qgis-ltr-bin.exe"
if not defined QGIS_EXE if exist "C:\OSGeo4W\bin\qgis-bin.exe" set "QGIS_EXE=C:\OSGeo4W\bin\qgis-bin.exe"

if defined QGIS_EXE (
    echo [OK] QGIS terdeteksi di: "!QGIS_EXE!"
) else (
    echo [INFO] QGIS belum terdeteksi. Mencoba instalasi resmi QGIS LTR...
    set "QGIS_OK=0"
    where winget >nul 2>&1
    if not errorlevel 1 (
        echo [INFO] Memasang QGIS LTR melalui Windows Package Manager ^(winget^)...
        winget install --id OSGeo.QGIS.LTR -e --accept-package-agreements --accept-source-agreements
        if not errorlevel 1 set "QGIS_OK=1"
    )
    if "!QGIS_OK!"=="0" (
        echo [INFO] Mengunduh installer resmi QGIS LTR dari qgis.org...
        set "MSI_URL=https://qgis.org/downloads/QGIS-OSGeo4W-3.34.15-1.msi"
        set "MSI_PATH=%TEMP%\QGIS-LTR-Installer.msi"
        powershell -NoProfile -ExecutionPolicy Bypass -Command "try { Start-BitsTransfer -Source '!MSI_URL!' -Destination '!MSI_PATH!' } catch { Invoke-WebRequest -Uri '!MSI_URL!' -OutFile '!MSI_PATH!' -UseBasicParsing }"
        if errorlevel 1 (
            echo [GAGAL] Tidak dapat mengunduh installer QGIS. Pastikan koneksi internet aktif atau unduh manual dari https://qgis.org
            pause
            exit /b 1
        )
        echo [INFO] Menjalankan instalasi QGIS LTR ^(tunggu hingga selesai^)...
        msiexec /i "!MSI_PATH!" /passive
        if errorlevel 1 (
            echo [GAGAL] Instalasi QGIS dibatalkan atau gagal.
            pause
            exit /b 1
        )
    )
    for /d %%D in ("C:\Program Files\QGIS*") do (
        if exist "%%D\bin\qgis-ltr-bin.exe" set "QGIS_EXE=%%D\bin\qgis-ltr-bin.exe"
        if not defined QGIS_EXE if exist "%%D\bin\qgis-bin.exe" set "QGIS_EXE=%%D\bin\qgis-bin.exe"
    )
)

echo.
echo [INFO] Menyiapkan paket plugin GeoConnect-AI...

set "SCRIPT_DIR=%~dp0"
set "ZIP_PATH=%SCRIPT_DIR%geoconnect_ai.zip"

:: Jika geoconnect_ai.zip tidak ada di folder yang sama, unduh dari URL repositori jika diisi
if not exist "%ZIP_PATH%" (
    set "REPO_ZIP_URL=https://pln-uid-kaltimtara.github.io/geoconnect-ai/geoconnect_ai.zip"
    echo [INFO] Mengunduh geoconnect_ai.zip dari !REPO_ZIP_URL!...
    powershell -NoProfile -ExecutionPolicy Bypass -Command "try { Invoke-WebRequest -Uri '!REPO_ZIP_URL!' -OutFile '%ZIP_PATH%' -UseBasicParsing } catch { exit 1 }"
    if errorlevel 1 (
        echo [GAGAL] Berkas geoconnect_ai.zip tidak ditemukan di folder ini dan gagal diunduh.
        echo         Unduh geoconnect_ai.zip lalu letakkan di folder yang sama dengan skrip ini.
        pause
        exit /b 1
    )
)

for %%V in (QGIS3 QGIS4) do (
    set "PLUGIN_DIR=%APPDATA%\QGIS\%%V\profiles\default\python\plugins"
    set "INI_DIR=%APPDATA%\QGIS\%%V\profiles\default\QGIS"
    set "INI_PATH=!INI_DIR!\%%V.ini"

    if not exist "!PLUGIN_DIR!" mkdir "!PLUGIN_DIR!"
    if exist "!PLUGIN_DIR!\geoconnect_ai" rmdir /s /q "!PLUGIN_DIR!\geoconnect_ai"

    echo [INFO] Mengekstrak plugin ke "!PLUGIN_DIR!"...
    powershell -NoProfile -ExecutionPolicy Bypass -Command "Expand-Archive -Path '%ZIP_PATH%' -DestinationPath '!PLUGIN_DIR!' -Force"
    if errorlevel 1 (
        echo [GAGAL] Gagal mengekstrak geoconnect_ai.zip ke %%V.
        pause
        exit /b 1
    )

    if not exist "!INI_DIR!" mkdir "!INI_DIR!"
    echo [INFO] Mengaktifkan GeoConnect-AI di !INI_PATH!...
    powershell -NoProfile -ExecutionPolicy Bypass -Command ^
      "$ini = '!INI_PATH!'; " ^
      "if (-not (Test-Path $ini)) { Set-Content -Path $ini -Value \"[PythonPlugins]`ngeoconnect_ai=true\" -Encoding UTF8; exit 0 } " ^
      "$lines = Get-Content -Path $ini -Encoding UTF8; " ^
      "$out = New-Object System.Collections.Generic.List[string]; " ^
      "$inSec = $false; $foundSec = $false; $updated = $false; " ^
      "foreach ($l in $lines) { " ^
      "  if ($l -match '^\[(.+)\]$') { " ^
      "    if ($inSec -and -not $updated) { $out.Add('geoconnect_ai=true'); $updated = $true } " ^
      "    $inSec = ($matches[1] -eq 'PythonPlugins'); " ^
      "    if ($inSec) { $foundSec = $true } " ^
      "  } elseif ($inSec -and $l -match '^geoconnect_ai=') { " ^
      "    $l = 'geoconnect_ai=true'; $updated = $true " ^
      "  } " ^
      "  $out.Add($l) " ^
      "} " ^
      "if ($inSec -and -not $updated) { $out.Add('geoconnect_ai=true'); $updated = $true } " ^
      "if (-not $foundSec) { $out.Add(''); $out.Add('[PythonPlugins]'); $out.Add('geoconnect_ai=true') } " ^
      "Set-Content -Path $ini -Value $out -Encoding UTF8"
)

echo [OK] GeoConnect-AI berhasil terpasang dan diaktifkan!
echo.

if defined QGIS_EXE (
    echo [INFO] Membuka QGIS...
    start "" "!QGIS_EXE!"
) else (
    echo [INFO] Silakan buka QGIS dari Start Menu. Plugin GeoConnect-AI sudah aktif.
)

pause
endlocal
