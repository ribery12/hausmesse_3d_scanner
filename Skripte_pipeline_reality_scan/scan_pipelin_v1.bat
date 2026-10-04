# ==============================================================================
# VOLLAUTOMATISIERTE 3D-SCAN PIPELINE (VOM PC AUS GESTEUERT)
# ==============================================================================

# 1. KONFIGURATION
$PiUser         = "hausmesse"
$PiIP           = "10.0.0.2"                    # Oder deine Tailscale-IP
$PiScanScript   = "/home/hausmesse/stepmotor_with_new_cam.py"    # Pfad zum Python-Skript auf dem Pi
$PiImageFolder  = "/home/hausmesse/scan_photos/*.jpg"             # Wo der Pi die Aufnahmen ablegt
$BaseDir        = "C:\3D_Scans"

# 2. VARIABLEN-MANAGEMENT: Nächsten freien Ordner auf dem PC finden
$ScanNum = 1
\(WorkDir = Join-Path\)BaseDir ("Scan_{0:D3}" -f $ScanNum)

while (Test-Path $WorkDir) {
    $ScanNum++
    \(WorkDir = Join-Path\)BaseDir ("Scan_{0:D3}" -f $ScanNum)
}

\(ImagesDir = Join-Path\)WorkDir "images"
\(OutputDir = Join-Path\)WorkDir "output"
\(OutputPly = Join-Path\)OutputDir "model.ply"

New-Item -ItemType Directory -Path $ImagesDir | Out-Null
New-Item -ItemType Directory -Path $OutputDir | Out-Null

Write-Host "==================================================" -ForegroundColor Cyan
Write-Host " Starte Pipeline für Ordner: $WorkDir" -ForegroundColor Cyan
Write-Host "==================================================" -ForegroundColor Cyan

# ------------------------------------------------------------------------------
# SCHRITT 1: Aufnahmeskript auf dem Raspberry Pi starten & warten
# ------------------------------------------------------------------------------
Write-Host "[1/4] Anstoßen der Hardware-Steuerung auf dem Raspberry Pi..." -ForegroundColor Yellow

# Dieser Befehl stoßt den Pi an und WARTET, bis das Pi-Skript beendet ist:
ssh "\(PiUser@\)PiIP" "python3 $PiScanScript"

if ($LASTEXITCODE -ne 0) {
    Write-Host "FEHLER: Der Scan-Prozess auf dem Pi ist fehlgeschlagen oder wurde abgebrochen." -ForegroundColor Red
    exit
}
Write-Host "-> Pi hat den Foto-Durchlauf beendet!" -ForegroundColor Green

# ------------------------------------------------------------------------------
# SCHRITT 2: Bilder vom Pi auf den PC holen
# ------------------------------------------------------------------------------
Write-Host "[2/4] Hole Bilder vom Raspberry Pi via SCP..." -ForegroundColor Yellow
scp "\(PiUser@\){PiIP}:\(PiImageFolder" "\)ImagesDir\"

# Optional: Aufnahmen auf dem Pi aufräumen, damit der Speicher nicht voll läuft
# ssh "\(PiUser@\)PiIP" "rm $PiImageFolder"

# ------------------------------------------------------------------------------
# SCHRITT 3: 3D-Rekonstruktion via RealityCapture CLI
# ------------------------------------------------------------------------------
Write-Host "[3/4] Starte RealityCapture Verarbeitung..." -ForegroundColor Yellow
$RC_Exe = "C:\Program Files\Capturing Reality\RealityCapture\RealityCapture.exe"

& $RC_Exe -newScene `
          -addFolder "$ImagesDir" `
          -align `
          -calculateNormalModel `
          -exportModel "Component 1" "$OutputPly" "C:\3D_Scans\export_settings.xml" `
          -quit

# ------------------------------------------------------------------------------
# SCHRITT 4: Visualisierung in Blender
# ------------------------------------------------------------------------------
Write-Host "[4/4] Öffne rotierendes Modell in Blender..." -ForegroundColor Yellow
$BlenderExe    = "C:\Program Files\Blender Foundation\Blender 4.0\blender.exe"
$BlenderScript = "C:\3D_Scans\setup_turntable.py"

& \(BlenderExe --python\)BlenderScript -- "$OutputPly"

Write-Host "==================================================" -ForegroundColor Green
Write-Host " FERTIG! Das 3D-Modell wurde verarbeitet & geöffnet." -ForegroundColor Green
Write-Host "==================================================" -ForegroundColor Green