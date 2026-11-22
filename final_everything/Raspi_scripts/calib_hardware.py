#!/usr/bin/env python3
"""
Hardware-Hilfsfunktionen für den Kalibriermodus der Display-GUI.

Enthält nur "Handgriffe", keine Oberfläche:
    - Motor drehen
    - Laser 1 / Laser 2 ein- und ausschalten
    - Foto mit rpicam-still machen
    - Ordner für die Kalibrierfotos verwalten

Benötigt auf dem Raspberry Pi 5: sudo apt install python3-rpi-lgpio python3-picamera2
(das alte RPi.GPIO läuft auf dem Pi 5 nicht, rpi-lgpio ist ein Ersatz mit
derselben Schnittstelle - am Code ändert sich nichts)
"""

import subprocess
import threading
import time
from pathlib import Path

import RPi.GPIO as GPIO

# Für die Live-Vorschau. Fehlt picamera2, läuft alles trotzdem - nur ohne Vorschau.
try:
    from picamera2 import Picamera2
    from libcamera import controls as libcamera_controls
except ImportError:
    Picamera2 = None

# ---------------------------------------------------------------------------
# Einstellungen -> hier anpassen
# ---------------------------------------------------------------------------

MOTOR_PINS = [5, 6, 12, 13]        # ULN2003 IN1..IN4 (GPIO, BCM-Nummern)
LASER_PINS = {1: 16, 2: 20}        # Transistor von Laser 1 bzw. Laser 2
                                   # HIGH = Laser an

STEPS_PER_REVOLUTION = 15838       # wie im Scan-Skript
STEP_DELAY = 0.0015
SETTLE_TIME = 0.5                  # Ruhezeit nach dem Drehen, bevor fotografiert wird

# Auflösung MUSS identisch zum Scan-Skript sein, sonst passt die Kalibrierung nicht
IMAGE_WIDTH = 4608
IMAGE_HEIGHT = 2592

PREVIEW_SIZE = (320, 180)          # Größe der Live-Vorschau auf dem Display (16:9)

CALIB_BASE = Path("/home/hausmesse")   # hier entstehen die Kalibrier-Ordner

# Drehteller-Kalibrierung: über welchen Winkelbereich wird fotografiert?
# Ein flaches Schachbrett ist nur bis ca. +-60 Grad Schräglage erkennbar,
# deshalb nicht 360 Grad, sondern nur ein Ausschnitt.
TURNTABLE_TOTAL_DEG = 120

HALFSTEP_SEQ = [
    [1, 0, 0, 0],
    [1, 1, 0, 0],
    [0, 1, 0, 0],
    [0, 1, 1, 0],
    [0, 0, 1, 0],
    [0, 0, 1, 1],
    [0, 0, 0, 1],
    [1, 0, 0, 1],
]


# ---------------------------------------------------------------------------
# Start / Ende der GPIO-Nutzung
# ---------------------------------------------------------------------------

def hardware_start():
    """Alle Pins (Motor + Laser) als Ausgang einrichten, alles aus."""
    GPIO.setmode(GPIO.BCM)
    for pin in MOTOR_PINS + list(LASER_PINS.values()):
        GPIO.setup(pin, GPIO.OUT, initial=GPIO.LOW)


def hardware_stop():
    """Alles ausschalten und die Pins wieder freigeben (wichtig, damit das
    Scan-Skript sie danach selbst benutzen kann)."""
    camera_stop()
    for pin in MOTOR_PINS + list(LASER_PINS.values()):
        GPIO.output(pin, GPIO.LOW)
    GPIO.cleanup()


# ---------------------------------------------------------------------------
# Laser
# ---------------------------------------------------------------------------

def laser_set(laser_nr: int, on: bool):
    GPIO.output(LASER_PINS[laser_nr], GPIO.HIGH if on else GPIO.LOW)


# ---------------------------------------------------------------------------
# Motor
# ---------------------------------------------------------------------------

def rotate_steps(num_steps: int):
    """Dreht den Motor um num_steps Halbschritte (gleiche Richtung wie beim Scan)."""
    for i in range(num_steps):
        step = HALFSTEP_SEQ[i % len(HALFSTEP_SEQ)]
        for pin, value in zip(MOTOR_PINS, step):
            GPIO.output(pin, value)
        time.sleep(STEP_DELAY)
    for pin in MOTOR_PINS:          # stromlos schalten
        GPIO.output(pin, GPIO.LOW)


def rotate_degrees(deg: float):
    """Rechnet Grad in Motorschritte um und dreht."""
    rotate_steps(int(round(STEPS_PER_REVOLUTION * deg / 360)))


# ---------------------------------------------------------------------------
# Kamera
# ---------------------------------------------------------------------------
# Zwei Betriebsarten:
#   1. Mit picamera2: Die Kamera läuft dauerhaft in einem kleinen Vorschau-Modus.
#      Für ein Foto schaltet sie kurz auf volle Auflösung um und danach zurück.
#   2. Ohne picamera2 (oder wenn der Start fehlschlägt): wie früher per rpicam-still,
#      dann gibt es aber keine Vorschau.
# Wichtig: Nur EIN Programm darf die Kamera gleichzeitig benutzen. Deshalb wird sie
# beim Verlassen des Kalibriermodus wieder freigegeben (camera_stop).

_cam = None
_still_config = None
_cam_lock = threading.Lock()    # verhindert, dass Vorschau und Foto gleichzeitig zugreifen


def camera_start():
    """Startet die Kamera für die Vorschau. Gibt None zurück, wenn alles klappt,
    sonst einen kurzen Fehlertext (der dann auf dem Display angezeigt wird)."""
    global _cam, _still_config
    if Picamera2 is None:
        return "picamera2 fehlt"
    try:
        cam = Picamera2()
        # Volles 16:9-Sichtfeld erzwingen: (2304, 1296) nutzt 2x2-Binning über die
        # gesamte 4608x2592-Sensorfläche (ohne Crop). Ohne "sensor=..." wählt
        # picamera2 bei 320x180 sonst den beschnittenen 1536x864-Modus.
        preview_config = cam.create_preview_configuration(
            main={"size": PREVIEW_SIZE, "format": "BGR888"},
            sensor={"output_size": (IMAGE_WIDTH // 2, IMAGE_HEIGHT // 2)},
        )
        _still_config = cam.create_still_configuration(
            main={"size": (IMAGE_WIDTH, IMAGE_HEIGHT)},
            sensor={"output_size": (IMAGE_WIDTH, IMAGE_HEIGHT)},
        )
        cam.configure(preview_config)
        cam.start()
        # Autofokus dauerhaft nachführen, damit die Vorschau scharf ist
        cam.set_controls({"AfMode": libcamera_controls.AfModeEnum.Continuous})
        _cam = cam
        return None
    except Exception as e:
        _cam = None
        return str(e).splitlines()[0][:60] if str(e) else "Kamera-Start fehlgeschlagen"

def camera_stop():
    """Gibt die Kamera wieder frei."""
    global _cam
    if _cam is not None:
        with _cam_lock:
            try:
                _cam.stop()
                _cam.close()
            finally:
                _cam = None


def get_preview_frame():
    """Liefert das aktuelle Vorschaubild (Zahlen-Array Höhe x Breite x 3) oder None.
    None heißt: gerade kein neues Bild (z.B. weil gerade ein Foto gemacht wird)."""
    if _cam is None:
        return None
    if not _cam_lock.acquire(blocking=False):    # Foto läuft gerade -> nicht stören
        return None
    try:
        return _cam.capture_array("main")
    finally:
        _cam_lock.release()


def take_photo(path: Path):
    """Foto in voller Auflösung speichern. Wirft einen Fehler, wenn es nicht klappt."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if _cam is None:
        _take_photo_rpicam(path)
        return
    with _cam_lock:
        try:
            _cam.autofocus_cycle()          # einmal sauber scharfstellen
        except Exception:
            pass                            # nicht schlimm, dann gilt der letzte Fokus
        # kurz auf volle Auflösung umschalten, Foto speichern, zurück zur Vorschau
        _cam.switch_mode_and_capture_file(_still_config, str(path))


def _take_photo_rpicam(path: Path):
    """Ersatzweg ohne Vorschau: rpicam-still (gleiche Einstellungen wie im Scan-Skript)."""
    cmd = [
        "rpicam-still",
        "-o", str(path),
        "--width", str(IMAGE_WIDTH),
        "--height", str(IMAGE_HEIGHT),
        "--nopreview",
        "--timeout", "2000",
        "--autofocus-mode", "auto",
        "--autofocus-on-capture", "1",
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        tail = (result.stderr or "").strip().splitlines()[-2:]
        raise RuntimeError(" | ".join(tail) or "rpicam-still fehlgeschlagen")


# ---------------------------------------------------------------------------
# Ordner / Dateinamen
# ---------------------------------------------------------------------------

def count_photos(folder: Path) -> int:
    return len(list(folder.glob("*.jpg"))) if folder.exists() else 0


def next_photo_path(folder: Path) -> Path:
    """Nächster freier Dateiname: foto_001.jpg, foto_002.jpg, ..."""
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"foto_{count_photos(folder) + 1:03d}.jpg"


def prepare_turntable_folder() -> Path:
    """Gibt einen LEEREN Ordner 'turntablecalibration' zurück.
    Liegen dort schon Fotos von einem früheren Durchlauf, wird der alte Ordner
    umbenannt (nichts wird gelöscht) - sonst würden sich alte und neue Fotos
    mischen und die Winkelzuordnung wäre falsch."""
    folder = CALIB_BASE / "turntablecalibration"
    if count_photos(folder) > 0:
        stamp = time.strftime("%Y%m%d_%H%M%S")
        folder.rename(CALIB_BASE / f"turntablecalibration_alt_{stamp}")
    folder.mkdir(parents=True, exist_ok=True)
    return folder
