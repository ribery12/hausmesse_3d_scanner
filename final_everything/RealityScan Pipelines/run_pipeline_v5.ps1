[CmdletBinding()]
param(
    [switch]$SkipPiScan,

    # Ordner mit bereits uebertragenen Fotos (z.B. fuer lokalen Test oder vom pc_receiver.py).
    # Wenn gesetzt, entfaellt SSH/SCP komplett.
    [string]$ImagesDir = "",

    # Optional: Deaktiviert die Hintergrund-Maske fuer Vergleichstests
    [switch]$NoMask
)

# ==============================================================================
# VOLLAUTOMATISIERTE 3D-SCAN PIPELINE - V5 (DYNAMISCHE MASKE, MARKER & AUTO-CUT)
# ==============================================================================

# ------------------------------------------------------------------------------
# 1. ZENTRALE KONFIGURATION (Alle Pfade & Parameter an einem Ort)
# ------------------------------------------------------------------------------
# Raspberry Pi Einstellungen
$PiUser                     = "hausmesse"
$PiIP                       = "10.0.0.2"
$PiScanScript               = "/home/hausmesse/stepmotor_with_new_cam.py"
$PiImageFolder              = "/home/hausmesse/scan_photos/*.jpg"
$ClearPiImagesAfterDownload = $true  # Loescht Bilder nach erfolgreichem Download vom Pi

# Lokale Basis-Pfade & Programme
$BaseDir                    = "V:\Hausmesse\PipelineV5"
$RC_Exe                     = "V:\Epic Games\RealityScan_2.2\RealityScan.exe"
$BlenderExe                 = "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe"
$BlenderScript              = "V:\Hausmesse\PipelineV5\setup_turntable.py"
$PythonExe                  = "python"  # Python mit OpenCV/NumPy (wie fuer scan_to_pointcloud.py)

# RealityScan Parameter, XML-Vorlagen & dynamische Maske
$RC_AlignType               = "-align"
$RC_ModelType               = "-calculateNormalModel"
$ExportModelName            = "Model 1"
$XmlSettings                = "V:\Hausmesse\PipelineV5\export_settings.xml"
$DetectMarkersXml           = "V:\Hausmesse\PipelineV5\detect_markers.xml"

# Dynamische Maske (richtet sich pro Scan automatisch an den Markern auf dem Teller aus!)
$DynamicMaskScript          = "V:\Hausmesse\PipelineV5\generate_dynamic_mask.py"
$FallbackMaskPath           = "V:\Hausmesse\PipelineV5\turntable_mask.png"
$UseMask                    = (-not $NoMask)
$MaskTopExtend              = "0.75"  # Bereich X oberhalb des Tellers (0.5 = flach, 0.75 = Standard, 1.1 = sehr hoch)
$MaskMargin                 = "1.06"  # Sicherheitsrand um die aeusseren Marker-Ecken (6 %)
$MaskDomeWidth              = "0.74"  # Breite der Kuppel ueber dem Teller (0.74 = 74 % der Tellerbreite)
$MinExpectedImgs            = 5       # Mindestanzahl an Bildern, damit RealityScan ueberhaupt startet

# Marker-Reihenfolge auf dem Teller (im Uhrzeigersinn): 002 -> 003 -> 000 -> 001 -> 005 -> 004
# Dummy-Massstab (1.0 = Durchmesser zwischen den gegenueberliegenden Markern 002 und 001)
$ScaleMarkerA               = "2x12:002"
$ScaleMarkerB               = "2x12:001"
$ScaleDistanceM             = "1.0"

# 3 stabile Marker GEGEN den Uhrzeigersinn (001 -> 003 -> 004) fuer Schnitt-Box NACH OBEN!
$BoxCP1                     = "2x12:001"
$BoxCP2                     = "2x12:003"
$BoxCP3                     = "2x12:004"
$BoxHeightM                 = "1.5"    # Hoehe ueber dem Teller relativ zum Marker-Durchmesser

# Box auf 0.82 nach innen skalieren (bleibt im Marker-Kreis -> kein Filz/Rand)
# Box leicht (-0.05) unter den Teller schieben -> deckt Z = [-0.05 .. +1.45] ab.
# Der eigentliche Bodenschnitt ueber dem Teller erfolgt danach sauber in Blender!
$BoxScaleXY                 = "0.82"
$BoxMeshOffsetZ             = "-0.05"
$FloorCutZ                  = "0.012"  # Schnitt in Blender: ca. 2 mm ueber der Teller-Ebene

# ------------------------------------------------------------------------------
# 2. ORDNERSTRUKTUR & DATEIPFADE ANLEGEN
# ------------------------------------------------------------------------------
$ScanNum = 1
do {
    $ScanFolder = "Scan_" + $ScanNum.ToString("000")
    $WorkDir    = Join-Path -Path $BaseDir -ChildPath $ScanFolder
    $ScanNum++
} while (Test-Path -Path $WorkDir)

# Klare Unterordner fuer jeden Pipeline-Schritt
$DirImages   = Join-Path -Path $WorkDir -ChildPath "01_Raw_Images"
$DirProject  = Join-Path -Path $WorkDir -ChildPath "02_RC_Project"
$DirMeshes   = Join-Path -Path $WorkDir -ChildPath "03_Meshes_Intermediate"
$DirBlender  = Join-Path -Path $WorkDir -ChildPath "04_Blender"

# Konkrete Dateipfade fuer Zwischenschritte & Endergebnisse
$LogFile        = Join-Path -Path $WorkDir    -ChildPath "scan_log.txt"
$DynamicMaskPng = Join-Path -Path $WorkDir    -ChildPath "dynamic_mask.png"
$MaskPreviewJpg = Join-Path -Path $WorkDir    -ChildPath "mask_preview.jpg"
$OutputRCProj   = Join-Path -Path $DirProject -ChildPath "scan_project.rcproj"
$OutputStl      = Join-Path -Path $DirMeshes  -ChildPath "model_raw.stl"
$OutputCleanStl = Join-Path -Path $DirMeshes  -ChildPath "model_clean.stl"
$OutputPly      = Join-Path -Path $DirMeshes  -ChildPath "model_final.ply"
$OutputObj      = Join-Path -Path $DirMeshes  -ChildPath "model_textured.obj"
$OutputBlend    = Join-Path -Path $DirBlender -ChildPath "turntable_scene.blend"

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
    $LogEntry  = if ($NoTimestamp) { $Message } else { "[$TimeStamp] $Message" }

    Write-Host $Message -ForegroundColor $Color
    $LogEntry | Out-File -FilePath $LogFile -Encoding UTF8 -Append
}

# --- PIPELINE START & PFAD-UEBERSICHT ---
Write-PipelineLog "==================================================================" -Color Cyan -NoTimestamp
Write-PipelineLog " 3D-SCAN PIPELINE GESTARTET: $ScanFolder" -Color Cyan
Write-PipelineLog "==================================================================" -Color Cyan -NoTimestamp
Write-PipelineLog "SPEICHERORTE DIESES DURCHLAUFS:" -Color Gray -NoTimestamp
Write-PipelineLog " Hauptordner:      $WorkDir" -Color Gray -NoTimestamp
Write-PipelineLog " 1. Bilder:        $DirImages" -Color Gray -NoTimestamp
Write-PipelineLog " 2. Mask-Vorschau: $MaskPreviewJpg" -Color Gray -NoTimestamp
Write-PipelineLog " 3. RC-Projekt:    $OutputRCProj" -Color Gray -NoTimestamp
Write-PipelineLog " 4. Textur-OBJ:    $OutputObj" -Color Gray -NoTimestamp
Write-PipelineLog " 5. Clean-STL:     $OutputCleanStl" -Color Gray -NoTimestamp
Write-PipelineLog " 6. Log-Datei:     $LogFile" -Color Gray -NoTimestamp
Write-PipelineLog "------------------------------------------------------------------" -Color Gray -NoTimestamp

# Vorab-Check: Existieren RealityScan, Blender, Skripte und XMLs?
$RequiredPaths = @($RC_Exe, $BlenderExe, $BlenderScript, $XmlSettings, $DetectMarkersXml)
if ($UseMask) {
    $RequiredPaths += $DynamicMaskScript
}

foreach ($RequiredPath in $RequiredPaths) {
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
    Write-PipelineLog "[1/4] Übersprungen (Fotos wurden bereits aufgenommen / lokal übergeben)." -Color Gray
}

# ------------------------------------------------------------------------------
# SCHRITT 2: Bilder laden (lokal oder via SCP) & validieren
# ------------------------------------------------------------------------------
if ($ImagesDir) {
    Write-PipelineLog "[2/4] Kopiere lokale Bilder aus: $ImagesDir" -Color Yellow
    if (-not (Test-Path -Path $ImagesDir)) {
        Write-PipelineLog "FEHLER: Angegebener Bilderordner nicht gefunden: $ImagesDir" -Color Red
        exit 1
    }
    Copy-Item -Path (Join-Path $ImagesDir "*.jpg") -Destination $DirImages
    $global:LASTEXITCODE = 0
} else {
    Write-PipelineLog "[2/4] Lade Bilder via SCP herunter nach: $DirImages" -Color Yellow
    $ScpSource = "$PiUser@$PiIP`:$PiImageFolder"
    scp $ScpSource "$DirImages\"

    if ($LASTEXITCODE -ne 0) {
        Write-PipelineLog "FEHLER: SCP-Download ist fehlgeschlagen (Exit-Code: $LASTEXITCODE)!" -Color Red
        exit 1
    }
}

$JpgFiles   = Get-ChildItem -Path $DirImages -Filter *.jpg
$ImageCount = $JpgFiles.Count
Write-PipelineLog "-> Geladene Bilder: $ImageCount Stück" -Color Green

if ($ImageCount -lt $MinExpectedImgs) {
    Write-PipelineLog "FEHLER: Zu wenige Bilder ($ImageCount < $MinExpectedImgs). Breche vor 3D-Rekonstruktion ab!" -Color Red
    exit 1
}

# Optional: Bilder auf dem Pi aufraeumen, damit beim naechsten Scan keine Altlasten bleiben
if ($ClearPiImagesAfterDownload -and -not $ImagesDir) {
    Write-PipelineLog "-> Räume temporäre Bilder auf dem Raspberry Pi auf..." -Color Gray
    ssh "$PiUser@$PiIP" "rm -f $PiImageFolder"
}

# ------------------------------------------------------------------------------
# SCHRITT 2.5: Dynamische Marker-Maske fuer diesen Scan automatisch berechnen
# ------------------------------------------------------------------------------
if ($UseMask) {
    Write-PipelineLog "-> Berechne dynamische Teller-Maske anhand der Marker (+TopExtend $MaskTopExtend)..." -Color Yellow
    $ActiveMaskPath = ""

    $MaskOut = & $PythonExe $DynamicMaskScript $DirImages $DynamicMaskPng `
        --top-extend $MaskTopExtend `
        --margin $MaskMargin `
        --dome-width $MaskDomeWidth `
        --preview $MaskPreviewJpg 2>&1

    foreach ($Line in $MaskOut) {
        Write-PipelineLog "   $Line" -Color Gray -NoTimestamp
    }

    if ($LASTEXITCODE -eq 0 -and (Test-Path -Path $DynamicMaskPng)) {
        $ActiveMaskPath = $DynamicMaskPng
        Write-PipelineLog "-> Dynamische Maske erstellt (Sichtcheck: $MaskPreviewJpg)" -Color Green
    } elseif (Test-Path -Path $FallbackMaskPath) {
        $ActiveMaskPath = $FallbackMaskPath
        Write-PipelineLog "WARNUNG: Dynamische Maske fehlgeschlagen – nutze Fallback-Maske ($FallbackMaskPath)." -Color Yellow
    } else {
        Write-PipelineLog "WARNUNG: Keine Maske verfügbar – fahre ohne Maske fort." -Color Yellow
    }

    if ($ActiveMaskPath) {
        foreach ($ImgFile in $JpgFiles) {
            $MaskDest = "$($ImgFile.FullName).mask.png"
            Copy-Item -Path $ActiveMaskPath -Destination $MaskDest -Force
        }
        Write-PipelineLog "-> Masken-Layer (.jpg.mask.png) für alle $ImageCount Bilder verknüpft." -Color Green
    }
} else {
    Write-PipelineLog "-> Hintergrund-Maske deaktiviert (-NoMask)." -Color Gray
}

# ------------------------------------------------------------------------------
# SCHRITT 3: 3D-Rekonstruktion, Ausrichtung & Texturierung (RealityScan CLI)
# ------------------------------------------------------------------------------
Write-PipelineLog "[3/4] Starte RealityScan 3D-Rekonstruktion + Texturierung..." -Color Yellow
Write-PipelineLog " Parameter: $RC_AlignType | $RC_ModelType | -calculateTexture | Maske: $UseMask" -Color Gray
Write-PipelineLog " Box-Marker (CCW -> OBEN): $BoxCP1, $BoxCP2, $BoxCP3 | ScaleXY: $BoxScaleXY | MeshOffsetZ: $BoxMeshOffsetZ" -Color Gray

$RC_Args = @(
    "-newScene",
    "-addFolder `"$DirImages`"",
    "-selectAllImages",
    "-detectMarkers `"$DetectMarkersXml`"",
    "-defineDistance `"$ScaleMarkerA`" `"$ScaleMarkerB`" $ScaleDistanceM",
    "$RC_AlignType",
    "-selectMaximalComponent",
    "-update",
    "-setReconstructionRegionOnCPs `"$BoxCP1`" `"$BoxCP2`" `"$BoxCP3`" $BoxHeightM",
    "-scaleReconstructionRegion $BoxScaleXY $BoxScaleXY 1.0 center factor",
    "-setGroundPlaneFromReconstructionRegion",
    "-moveReconstructionRegion 0 0 $BoxMeshOffsetZ",
    "-save `"$OutputRCProj`"",
    "$RC_ModelType",
    "-calculateTexture",
    "-exportModel `"$ExportModelName`" `"$OutputObj`"",
    "-exportModel `"$ExportModelName`" `"$OutputStl`" `"$XmlSettings`"",
    "-exportModel `"$ExportModelName`" `"$OutputPly`" `"$XmlSettings`"",
    "-save `"$OutputRCProj`"",
    "-quit"
) -join " "

Start-Process -FilePath $RC_Exe -ArgumentList $RC_Args -Wait -NoNewWindow

# Pruefen, ob die Ergebnisse erzeugt wurden
$ObjExists = Test-Path -Path $OutputObj
$StlExists = Test-Path -Path $OutputStl
$PlyExists = Test-Path -Path $OutputPly

if ($ObjExists) {
    Write-PipelineLog "-> Texturiertes OBJ gespeichert: $OutputObj" -Color Green
} else {
    Write-PipelineLog "WARNUNG: Texturiertes OBJ ($OutputObj) wurde nicht erstellt – falle auf PLY zurück." -Color Yellow
}

if ($StlExists) {
    Write-PipelineLog "-> Zwischenschritt Roh-STL gespeichert: $OutputStl" -Color Green
} else {
    Write-PipelineLog "WARNUNG: Zwischenschritt STL ($OutputStl) wurde nicht erstellt!" -Color Yellow
}

$BlenderInputModel = if ($ObjExists) { $OutputObj } elseif ($PlyExists) { $OutputPly } else { "" }

if (-not $BlenderInputModel) {
    Write-PipelineLog "FEHLER: RealityScan hat weder OBJ noch PLY erzeugt! Vermutlich schlug das Alignment fehl." -Color Red
    Write-PipelineLog "TIPP: Prüfe '$MaskPreviewJpg' und öffne '$OutputRCProj' in RealityScan." -Color Yellow
    exit 1
}

# ------------------------------------------------------------------------------
# SCHRITT 4: Automatischer Bodenschnitt & Visualisierung in Blender
# ------------------------------------------------------------------------------
Write-PipelineLog "[4/4] Schneide Boden weg & öffne texturiertes Modell in Blender..." -Color Yellow

$BlenderArgs = "--python `"$BlenderScript`" -- `"$BlenderInputModel`" `"$OutputBlend`" `"$FloorCutZ`" `"$OutputCleanStl`""
Start-Process -FilePath $BlenderExe -ArgumentList $BlenderArgs

# ------------------------------------------------------------------------------
# 5. ABSCHLUSS-BERICHT (Wo liegt was?)
# ------------------------------------------------------------------------------
Write-PipelineLog "==================================================================" -Color Green -NoTimestamp
Write-PipelineLog " PIPELINE ERFOLGREICH ABGESCHLOSSEN!" -Color Green
Write-PipelineLog "==================================================================" -Color Green -NoTimestamp
Write-PipelineLog "ZUSAMMENFASSUNG ALLER GESPEICHERTEN DATEIEN:" -Color Cyan -NoTimestamp

$SummaryFiles = @(
    @{ Name = "Kamerabilder ($ImageCount JPGs)";  Path = $DirImages },
    @{ Name = "Masken-Kontrollbild (.jpg)";      Path = $MaskPreviewJpg },
    @{ Name = "RealityScan Projekt (.rcproj)";   Path = $OutputRCProj },
    @{ Name = "Texturiertes Modell (.obj)";      Path = $OutputObj },
    @{ Name = "Blender 3D-Modell (.ply)";        Path = $OutputPly },
    @{ Name = "3D-Druck Rohmodell (.stl)";       Path = $OutputStl },
    @{ Name = "Scan-Logbuch (.txt)";             Path = $LogFile }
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
