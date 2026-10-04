# ==============================================================================
# VOLLAUTOMATISIERTE 3D-SCAN PIPELINE (VOM PC AUS GESTEUERT)
# ==============================================================================

# 1. KONFIGURATION
$PiUser         = "hausmesse"
$PiIP           = "10.0.0.2"
$PiScanScript   = "/home/hausmesse/stepmotor_with_new_cam.py"    
$PiImageFolder  = "/home/hausmesse/scan_photos/*.jpg"             
$BaseDir        = "V:\Hausmesse\Test_Skripte"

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

New-Item -ItemType Directory -Path $ImagesDir -Force | Out-Null
New-Item -ItemType Directory -Path $OutputDir -Force | Out-Null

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
    exit
}
Write-Host "-> Foto-Durchlauf beendet!" -ForegroundColor Green

# ------------------------------------------------------------------------------
# SCHRITT 2: Bilder holen via SCP
# ------------------------------------------------------------------------------
Write-Host "[2/4] Hole Bilder via SCP..." -ForegroundColor Yellow

# WICHTIG: Quellpfad in Anführungszeichen und Doppelpunkt maskiert!
$ScpSource = "$PiUser@$PiIP`:$PiImageFolder"
scp $ScpSource "$ImagesDir\"

# ------------------------------------------------------------------------------
# SCHRITT 3: 3D-Rekonstruktion via RealityCapture CLI
# ------------------------------------------------------------------------------
Write-Host "[3/4] Starte RealityCapture Verarbeitung..." -ForegroundColor Yellow
# RealityScan CLI Pfad (RealityScan_2.2/RealityScan.exe)
$RC_Exe = "V:\Epic Games\RealityScan_2.2\RealityScan.exe"

$RC_Args = "-newScene -addFolder `"$ImagesDir`" -align -calculateNormalModel -exportModel `"Model 1`" `"$OutputPly`" `"V:\Hausmesse\Test_Skripte\export_settings.xml`" -quit"

Start-Process -FilePath $RC_Exe -ArgumentList $RC_Args -Wait -NoNewWindow

# ------------------------------------------------------------------------------
# SCHRITT 4: Visualisierung in Blender
# ------------------------------------------------------------------------------
Write-Host "[4/4] Oeffne rotierendes Modell in Blender..." -ForegroundColor Yellow
$BlenderExe    = "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe"
$BlenderScript = "V:\Hausmesse\Test_Skripte\setup_turntable.py"

# Baut den Argumenten-String fuer Blender zusammen
# -W = Vollbildfenster (Ohne Titelleiste, wie ein Showcase)
# --python = Unser Skript laden
$BlenderArgs = "-W --python `"$BlenderScript`" -- `"$OutputPly`""

# Nutze Start-Process, damit Windows das Programm offiziell fokussiert
Start-Process -FilePath $BlenderExe -ArgumentList $BlenderArgs

Write-Host "==================================================" -ForegroundColor Green
Write-Host " FERTIG! Das 3D-Modell wurde verarbeitet & geoeffnet." -ForegroundColor Green
Write-Host "==================================================" -ForegroundColor Green
