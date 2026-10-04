# ==============================================================================
# VOLLAUTOMATISIERTE 3D-SCAN PIPELINE - V3 FINAL (INKL. LOGGING)
# ==============================================================================

# 1. KONFIGURATION
$PiUser         = "hausmesse"
$PiIP           = "10.0.0.2"
$PiScanScript   = "/home/hausmesse/stepmotor_with_new_cam.py"    
$PiImageFolder  = "/home/hausmesse/scan_photos/*.jpg"             
$BaseDir        = "V:\Hausmesse\Test_Skripte"

# RealityScan Parameter für das Logging
$RC_AlignType   = "-align"
$RC_ModelType   = "-calculateNormalModel"
$ExportModelName = "Model 1"

# 2. VARIABLEN-MANAGEMENT
$ScanNum = 1
$ScanFolder = "Scan_" + $ScanNum.ToString("000")
$WorkDir = Join-Path -Path $BaseDir -ChildPath $ScanFolder

while (Test-Path -Path $WorkDir) {
    $ScanNum++
    $ScanFolder = "Scan_" + $ScanNum.ToString("000")
    $WorkDir = Join-Path -Path $BaseDir -ChildPath $ScanFolder
}

$ImagesDir = Join-Path -Path $WorkDir -ChildPath "images"
$OutputDir = Join-Path -Path $WorkDir -ChildPath "output"
$OutputPly = Join-Path -Path $OutputDir -ChildPath "model.ply"
$LogFile   = Join-Path -Path $WorkDir -ChildPath "scan_log.txt"

New-Item -ItemType Directory -Path $ImagesDir -Force | Out-Null
New-Item -ItemType Directory -Path $OutputDir -Force | Out-Null

# --- LOG-DATEI INITIALISIEREN ---
$StartTime = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
"==================================================" | Out-File -FilePath $LogFile -Encoding UTF8
"3D SCAN DURCHLAUF: $ScanFolder" | Out-File -FilePath $LogFile -Encoding UTF8 -Append
"Startzeit: $StartTime" | Out-File -FilePath $LogFile -Encoding UTF8 -Append
"==================================================" | Out-File -FilePath $LogFile -Encoding UTF8 -Append
"VERWENDETE HARDWARE & NETZWERK:" | Out-File -FilePath $LogFile -Encoding UTF8 -Append
"- Raspberry Pi IP: $PiIP" | Out-File -FilePath $LogFile -Encoding UTF8 -Append
"- Pi Scan-Skript: $PiScanScript" | Out-File -FilePath $LogFile -Encoding UTF8 -Append
"--------------------------------------------------" | Out-File -FilePath $LogFile -Encoding UTF8 -Append

Write-Host "==================================================" -ForegroundColor Cyan
Write-Host " Starte Pipeline fuer Ordner: $WorkDir" -ForegroundColor Cyan
Write-Host "==================================================" -ForegroundColor Cyan

# ------------------------------------------------------------------------------
# SCHRITT 1: Aufnahmeskript starten
# ------------------------------------------------------------------------------
Write-Host "[1/4] Anstossen der Hardware-Steuerung auf dem Remote-System..." -ForegroundColor Yellow

ssh "$PiUser@$PiIP" "python3 $PiScanScript"

if ($LASTEXITCODE -ne 0) {
    Write-Host "FEHLER: Der Scan-Prozess ist fehlgeschlagen oder wurde abgebrochen." -ForegroundColor Red
    "FEHLER: Hardware-Steuerung auf dem Pi fehlgeschlagen!" | Out-File -FilePath $LogFile -Encoding UTF8 -Append
    exit
}
Write-Host "-> Foto-Durchlauf beendet!" -ForegroundColor Green

# ------------------------------------------------------------------------------
# SCHRITT 2: Bilder holen via SCP
# ------------------------------------------------------------------------------
Write-Host "[2/4] Hole Bilder via SCP..." -ForegroundColor Yellow

$ScpSource = "$PiUser@$PiIP`:$PiImageFolder"
scp $ScpSource "$ImagesDir\"

# Zähle die heruntergeladenen Bilder für das Log
$ImageCount = (Get-ChildItem -Path $ImagesDir -Filter *.jpg).Count
"BILDERFASSUNG:" | Out-File -FilePath $LogFile -Encoding UTF8 -Append
"- Verwendete Bilder: $ImageCount" | Out-File -FilePath $LogFile -Encoding UTF8 -Append
"--------------------------------------------------" | Out-File -FilePath $LogFile -Encoding UTF8 -Append

# ------------------------------------------------------------------------------
# SCHRITT 3: 3D-Rekonstruktion via RealityCapture CLI
# ------------------------------------------------------------------------------
Write-Host "[3/4] Starte RealityCapture Verarbeitung..." -ForegroundColor Yellow
$RC_Exe = "V:\Epic Games\RealityScan_2.2\RealityScan.exe"

"REALITYSCAN PARAMETER:" | Out-File -FilePath $LogFile -Encoding UTF8 -Append
"- Alignment: $RC_AlignType" | Out-File -FilePath $LogFile -Encoding UTF8 -Append
"- Meshing: $RC_ModelType" | Out-File -FilePath $LogFile -Encoding UTF8 -Append
"- Exportiertes Modell: $ExportModelName" | Out-File -FilePath $LogFile -Encoding UTF8 -Append
"- Export-Konfiguration: V:\Hausmesse\Test_Skripte\export_settings.xml" | Out-File -FilePath $LogFile -Encoding UTF8 -Append
"--------------------------------------------------" | Out-File -FilePath $LogFile -Encoding UTF8 -Append

$RC_Args = "-newScene -addFolder `"$ImagesDir`" $RC_AlignType $RC_ModelType -exportModel `"$ExportModelName`" `"$OutputPly`" `"V:\Hausmesse\Test_Skripte\export_settings.xml`" -quit"

Start-Process -FilePath $RC_Exe -ArgumentList $RC_Args -Wait -NoNewWindow

# ------------------------------------------------------------------------------
# SCHRITT 4: Visualisierung in Blender
# ------------------------------------------------------------------------------
Write-Host "[4/4] Oeffne rotierendes Modell in Blender..." -ForegroundColor Yellow
$BlenderExe    = "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe"
$BlenderScript = "V:\Hausmesse\Test_Skripte\setup_turntable.py"

"VISUALISIERUNG:" | Out-File -FilePath $LogFile -Encoding UTF8 -Append
"- Blender Version: 5.2" | Out-File -FilePath $LogFile -Encoding UTF8 -Append
"- Python Skript: setup_turntable.py" | Out-File -FilePath $LogFile -Encoding UTF8 -Append

& $BlenderExe --python $BlenderScript -- "$OutputPly"

$EndTime = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
"==================================================" | Out-File -FilePath $LogFile -Encoding UTF8 -Append
"Endzeit: $EndTime" | Out-File -FilePath $LogFile -Encoding UTF8 -Append
"DURCHLAUF ABGESCHLOSSEN" | Out-File -FilePath $LogFile -Encoding UTF8 -Append

Write-Host "==================================================" -ForegroundColor Green
Write-Host " FERTIG! Das 3D-Modell wurde verarbeitet & geoeffnet." -ForegroundColor Green
Write-Host " Log-Datei wurde erstellt unter: $LogFile" -ForegroundColor Green
Write-Host "==================================================" -ForegroundColor Green
