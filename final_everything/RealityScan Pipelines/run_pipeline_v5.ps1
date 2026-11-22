param(

[switch]$SkipPiScan,

# NEU: Ordner mit bereits uebertragenen Fotos (vom pc_receiver.py). Dann entfaellt SSH/SCP komplett.
[string]$ImagesDir = ""

)



# ==============================================================================

# VOLLAUTOMATISIERTE 3D-SCAN PIPELINE - V5 (MIT ZWISCHENSCHRITTEN & VALIDIERUNG)

# ==============================================================================



# ------------------------------------------------------------------------------

# 1. ZENTRALE KONFIGURATION (Alle Pfade & Parameter an einem Ort)

# ------------------------------------------------------------------------------

# Raspberry Pi Einstellungen

$PiUser = "hausmesse"

$PiIP = "10.0.0.2"

$PiScanScript = "/home/hausmesse/stepmotor_with_new_cam.py"

$PiImageFolder = "/home/hausmesse/scan_photos/*.jpg"

$ClearPiImagesAfterDownload = $true # Löscht Bilder nach erfolgreichem Download vom Pi



# Lokale Basis-Pfade & Programme

$BaseDir = "V:\Hausmesse\PipelineV5"

$RC_Exe = "V:\Epic Games\RealityScan_2.2\RealityScan.exe"

$BlenderExe = "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe"

$BlenderScript = "V:\Hausmesse\PipelineV5\setup_turntable.py"



# RealityScan Parameter & Export-Settings

$RC_AlignType = "-align"

$RC_ModelType = "-calculateNormalModel"

$ExportModelName = "Model 1"

$XmlSettings = "V:\Hausmesse\PipelineV5\export_settings.xml"

$MinExpectedImgs = 5 # Mindestanzahl an Bildern, damit RealityScan überhaupt startet



# ------------------------------------------------------------------------------

# 2. ORDNERSTRUKTUR & DATEIPFADE ANLEGEN

# ------------------------------------------------------------------------------

$ScanNum = 1

do {

$ScanFolder = "Scan_" + $ScanNum.ToString("000")

$WorkDir = Join-Path -Path $BaseDir -ChildPath $ScanFolder

$ScanNum++

} while (Test-Path -Path $WorkDir)



# Klare Unterordner für jeden Pipeline-Schritt

$DirImages = Join-Path -Path $WorkDir -ChildPath "01_Raw_Images"

$DirProject = Join-Path -Path $WorkDir -ChildPath "02_RC_Project"

$DirMeshes = Join-Path -Path $WorkDir -ChildPath "03_Meshes_Intermediate"

$DirBlender = Join-Path -Path $WorkDir -ChildPath "04_Blender"



# Konkrete Dateipfade für Zwischenschritte & Endergebnisse

$LogFile = Join-Path -Path $WorkDir -ChildPath "scan_log.txt"

$OutputRCProj = Join-Path -Path $DirProject -ChildPath "scan_project.rcproj"

$OutputStl = Join-Path -Path $DirMeshes -ChildPath "model_raw.stl"

$OutputPly = Join-Path -Path $DirMeshes -ChildPath "model_final.ply"

$OutputBlend = Join-Path -Path $DirBlender -ChildPath "turntable_scene.blend"



# Alle Ordner erstellen

$AllDirs = @($DirImages, $DirProject, $DirMeshes, $DirBlender)

foreach ($Dir in $AllDirs) {

New-Item -ItemType Directory -Path $Dir -Force | Out-Null

}



# ------------------------------------------------------------------------------

# 3. LOGGING-HILFSFUNKTION (Schreibt gleichzeitig in Konsole & Logdatei)

# ------------------------------------------------------------------------------

function Write-PipelineLog {

param (

[string]$Message,

[string]$Color = "White",

[switch]$NoTimestamp

)

$TimeStamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"

$LogEntry = if ($NoTimestamp) { $Message } else { "[$TimeStamp] $Message" }


Write-Host $Message -ForegroundColor $Color

$LogEntry | Out-File -FilePath $LogFile -Encoding UTF8 -Append

}



# --- PIPELINE START & PFAD-ÜBERSICHT ---

Write-PipelineLog "==================================================================" -Color Cyan -NoTimestamp

Write-PipelineLog " 3D-SCAN PIPELINE GESTARTET: $ScanFolder" -Color Cyan

Write-PipelineLog "==================================================================" -Color Cyan -NoTimestamp

Write-PipelineLog "SPEICHERORTE DIESES DURCHLAUFS:" -Color Gray -NoTimestamp

Write-PipelineLog " Hauptordner: $WorkDir" -Color Gray -NoTimestamp

Write-PipelineLog " 1. Kamerabilder: $DirImages" -Color Gray -NoTimestamp

Write-PipelineLog " 2. RC-Projekt: $OutputRCProj" -Color Gray -NoTimestamp

Write-PipelineLog " 3. Zwischen-STL: $OutputStl" -Color Gray -NoTimestamp

Write-PipelineLog " 4. Finales PLY: $OutputPly" -Color Gray -NoTimestamp

Write-PipelineLog " 5. Log-Datei: $LogFile" -Color Gray -NoTimestamp

Write-PipelineLog "------------------------------------------------------------------" -Color Gray -NoTimestamp



# Vorab-Check: Existieren RealityScan, Blender und XML-Settings?

foreach ($RequiredPath in @($RC_Exe, $BlenderExe, $BlenderScript, $XmlSettings)) {

if (-not (Test-Path -Path $RequiredPath)) {

Write-PipelineLog "KRITISCHER FEHLER: Benötigte Datei nicht gefunden: $RequiredPath" -Color Red

exit 1

}

}



# ------------------------------------------------------------------------------

# SCHRITT 1: Aufnahmeskript auf dem Raspberry Pi starten

# ------------------------------------------------------------------------------

if (-not $SkipPiScan -and -not $ImagesDir) {

Write-PipelineLog "[1/4] Starte Kamera & Drehteller auf Raspberry Pi ($PiIP)..." -Color Yellow

ssh "$PiUser@$PiIP" "python3 $PiScanScript"



if ($LASTEXITCODE -ne 0) {

Write-PipelineLog "FEHLER: Hardware-Steuerung auf dem Pi fehlgeschlagen (Exit-Code: $LASTEXITCODE)!" -Color Red

exit 1

}

Write-PipelineLog "-> Foto-Durchlauf auf dem Pi erfolgreich beendet." -Color Green

} else {

Write-PipelineLog "[1/4] Übersprungen (Fotos wurden bereits über das Pi-Display aufgenommen)." -Color Gray

}



# ------------------------------------------------------------------------------

# SCHRITT 2: Bilder via SCP herunterladen & validieren

# ------------------------------------------------------------------------------

Write-PipelineLog "[2/4] Lade Bilder via SCP herunter nach: $DirImages" -Color Yellow



$ScpSource = "$PiUser@$PiIP`:$PiImageFolder"

if ($ImagesDir) {

Write-PipelineLog "-> Verwende bereits uebertragene Bilder aus: $ImagesDir" -Color Gray

Copy-Item -Path (Join-Path $ImagesDir "*.jpg") -Destination $DirImages

$global:LASTEXITCODE = 0

} else {

scp $ScpSource "$DirImages\"

}



if ($LASTEXITCODE -ne 0) {

Write-PipelineLog "FEHLER: SCP-Download ist fehlgeschlagen (Exit-Code: $LASTEXITCODE)!" -Color Red

exit 1

}



$ImageCount = (Get-ChildItem -Path $DirImages -Filter *.jpg).Count

Write-PipelineLog "-> Heruntergeladene Bilder: $ImageCount Stück" -Color Green



if ($ImageCount -lt $MinExpectedImgs) {

Write-PipelineLog "FEHLER: Zu wenige Bilder ($ImageCount < $MinExpectedImgs). Breche vor 3D-Rekonstruktion ab!" -Color Red

exit 1

}



# Optional: Bilder auf dem Pi aufräumen, damit beim nächsten Scan keine Altlasten bleiben

if ($ClearPiImagesAfterDownload -and -not $ImagesDir) {

Write-PipelineLog "-> Räume temporäre Bilder auf dem Raspberry Pi auf..." -Color Gray

ssh "$PiUser@$PiIP" "rm -f $PiImageFolder"

}





# ------------------------------------------------------------------------------

# SCHRITT 3: 3D-Rekonstruktion & Zwischenschritte speichern (RealityScan CLI)

# ------------------------------------------------------------------------------

Write-PipelineLog "[3/4] Starte RealityScan 3D-Rekonstruktion..." -Color Yellow

Write-PipelineLog " Parameter: $RC_AlignType | $RC_ModelType" -Color Gray



# Ablauf in RealityScan:

# 1. Bilder laden & Alignment berechnen

# 2. Zwischenstand als .rcproj speichern (falls Meshing fehlschlägt, bleibt Alignment erhalten)

# 3. 3D-Mesh berechnen (-calculateNormalModel)

# 4. ZWISCHENSCHRITT: Rohes 3D-Modell als .STL exportieren (für 3D-Druck / Slicer)

# 5. ENDERGEBNIS: Modell als .PLY exportieren (für Blender)

# 6. Projektdatei (.rcproj) final aktualisieren und beenden

$RC_Args = @(

"-newScene",

"-addFolder `"$DirImages`"",

"$RC_AlignType",

"-save `"$OutputRCProj`"",

"$RC_ModelType",

"-exportModel `"$ExportModelName`" `"$OutputStl`" `"$XmlSettings`"",

"-exportModel `"$ExportModelName`" `"$OutputPly`" `"$XmlSettings`"",

"-save `"$OutputRCProj`"",

"-quit"

) -join " "



Start-Process -FilePath $RC_Exe -ArgumentList $RC_Args -Wait -NoNewWindow



# Prüfen, ob die Zwischenschritte (.stl und .ply) tatsächlich erzeugt wurden

$StlExists = Test-Path -Path $OutputStl

$PlyExists = Test-Path -Path $OutputPly



if (-not $StlExists) {

Write-PipelineLog "WARNUNG: Zwischenschritt STL ($OutputStl) wurde nicht erstellt!" -Color Yellow

} else {

Write-PipelineLog "-> Zwischenschritt STL gespeichert: $OutputStl" -Color Green

}



if (-not $PlyExists) {

Write-PipelineLog "FEHLER: RealityScan hat kein PLY-Modell ($OutputPly) erzeugt! Vermutlich schlug das Alignment fehl." -Color Red

Write-PipelineLog "TIPP: Öffne '$OutputRCProj' in RealityScan, um die Kamerapositionen zu prüfen." -Color Yellow

exit 1

}

Write-PipelineLog "-> Finales PLY-Modell gespeichert: $OutputPly" -Color Green



# ------------------------------------------------------------------------------

# SCHRITT 4: Visualisierung in Blender

# ------------------------------------------------------------------------------

Write-PipelineLog "[4/4] Öffne Modell in Blender..." -Color Yellow



$BlenderArgs = "--python `"$BlenderScript`" -- `"$OutputPly`" `"$OutputBlend`""

Start-Process -FilePath $BlenderExe -ArgumentList $BlenderArgs



# ------------------------------------------------------------------------------

# 5. ABSCHLUSS-BERICHT (Wo liegt was?)

# ------------------------------------------------------------------------------

Write-PipelineLog "==================================================================" -Color Green -NoTimestamp

Write-PipelineLog " PIPELINE ERFOLGREICH ABGESCHLOSSEN!" -Color Green

Write-PipelineLog "==================================================================" -Color Green -NoTimestamp

Write-PipelineLog "ZUSAMMENFASSUNG ALLER GESPEICHERTEN DATEIEN:" -Color Cyan -NoTimestamp



$SummaryFiles = @(

@{ Name = "Kamerabilder ($ImageCount JPGs)"; Path = $DirImages },

@{ Name = "RealityScan Projekt (.rcproj)"; Path = $OutputRCProj },

@{ Name = "3D-Druck Rohmodell (.stl)"; Path = $OutputStl },

@{ Name = "Blender 3D-Modell (.ply)"; Path = $OutputPly },

@{ Name = "Scan-Logbuch (.txt)"; Path = $LogFile }

)



foreach ($Item in $SummaryFiles) {

if (Test-Path -Path $Item.Path) {

$FileInfo = Get-Item -Path $Item.Path

if ($FileInfo.PSIsContainer) {

Write-PipelineLog (" [OK] {0,-32} -> {1}" -f $Item.Name, $Item.Path) -Color Green -NoTimestamp

} else {

$SizeMB = [math]::Round($FileInfo.Length / 1MB, 2)

Write-PipelineLog (" [OK] {0,-32} -> {1} ({2} MB)" -f $Item.Name, $Item.Path, $SizeMB) -Color Green -NoTimestamp

}

} else {

Write-PipelineLog (" [FEHLT] {0,-29} -> {1}" -f $Item.Name, $Item.Path) -Color Red -NoTimestamp

}

}

Write-PipelineLog "==================================================================" -Color Green -NoTimestamp