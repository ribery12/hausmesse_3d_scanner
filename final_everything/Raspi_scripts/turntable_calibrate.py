#!/usr/bin/env python3
"""
Drehteller-Kalibrierung per Kommandozeile (Alternative zum Kalibriermodus im Display):
Dreht den Schrittmotor (28BYJ-48 via ULN2003) in gleichmäßigen Schritten und macht
nach jedem Schritt ein Foto vom Schachbrett, das fest auf dem Drehteller liegt.

Aufruf:
    python3 turntable_calibrate.py                          # Standard: 10° Schritte, 120° gesamt
    python3 turntable_calibrate.py --step-degrees 15
    python3 turntable_calibrate.py --step-degrees 10 --total-degrees 120

WICHTIG: Der gleiche Schrittwinkel muss danach bei calibrate_turntable_axis.py
als --step-degrees angegeben werden.

Pinbelegung (BCM) - identisch zu stepmotor_with_new_cam.py und calib_hardware.py:
    IN1 = GPIO5, IN2 = GPIO6, IN3 = GPIO12, IN4 = GPIO13

Benötigt: RPi.GPIO / rpi-lgpio
          rpicam-still muss auf dem System vorhanden sein
"""

import argparse

import subprocess
import time
from pathlib import Path

import RPi.GPIO as GPIO

# ---------------------------------------------------------------------------
# Konfiguration
# ---------------------------------------------------------------------------

IN1, IN2, IN3, IN4 = 5, 6, 12, 13
PINS = [IN1, IN2, IN3, IN4]

STEP_ANGLE_DEG = 10          # Standard-Schrittwinkel (per --step-degrees änderbar)
TOTAL_ANGLE_DEG = 120        # Standard-Gesamtdrehung (wie TURNTABLE_TOTAL_DEG in calib_hardware.py:
                             # ein flaches Schachbrett ist nur bis ca. +-60° Schräglage erkennbar)
STEP_DELAY = 0.0015          # Pause zwischen einzelnen Motorschritten (Sekunden)
SETTLE_TIME = 0.5            # Wartezeit nach dem Anhalten, bevor fotografiert wird (Vibrationen abklingen lassen)

OUTPUT_DIR = Path("/home/hausmesse/turntablecalibration")   # gleicher Ordner wie im Display-Kalibriermodus
IMAGE_PREFIX = "turntable"
IMAGE_WIDTH = 4608            # ggf. an deine Kamera anpassen
IMAGE_HEIGHT = 2592

# Gemessener Wert für deinen Aufbau (wie in den anderen Skripten)
STEPS_PER_REVOLUTION = 15838

# Halbschritt-Sequenz (8 Schritte) für höhere Auflösung/Laufruhe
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
# Motor-Steuerung
# ---------------------------------------------------------------------------

def setup_gpio():
    GPIO.setmode(GPIO.BCM)
    for pin in PINS:
        GPIO.setup(pin, GPIO.OUT)
        GPIO.output(pin, GPIO.LOW)


def cleanup_gpio():
    for pin in PINS:
        GPIO.output(pin, GPIO.LOW)
    GPIO.cleanup()


def rotate_steps(num_steps: int, delay: float = STEP_DELAY):
    """Dreht den Motor um num_steps Halbschritte (positive Richtung)."""
    seq_len = len(HALFSTEP_SEQ)
    for i in range(num_steps):
        step = HALFSTEP_SEQ[i % seq_len]
        for pin, value in zip(PINS, step):
            GPIO.output(pin, value)
        time.sleep(delay)
    # Motor stromlos schalten, um Erwärmung/Vibration zu vermeiden
    for pin in PINS:
        GPIO.output(pin, GPIO.LOW)


# ---------------------------------------------------------------------------
# Foto-Aufnahme
# ---------------------------------------------------------------------------

def take_photo(index: int, angle: float):
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    filename = OUTPUT_DIR / f"{IMAGE_PREFIX}_{index:03d}_{angle:05.1f}deg.jpg"

    cmd = [
        "rpicam-still",
        "-o", str(filename),
        "--width", str(IMAGE_WIDTH),
        "--height", str(IMAGE_HEIGHT),
        "--nopreview",
        "--timeout", "2000",   # 2s Vorlaufzeit: Autofokus & Belichtung/Weißabgleich pendeln sich ein
        "--autofocus-mode", "auto",
        "--autofocus-on-capture", "1",
    ]

    print(f"  -> Foto {index}: {filename.name}")
    # subprocess.run blockiert, bis rpicam-still fertig ist (Foto abgeschlossen)
    result = subprocess.run(cmd, capture_output=True, text=True)

    if result.returncode != 0:
        print(f"     Warnung: rpicam-still Fehler:\n{result.stderr}")

    return filename


# ---------------------------------------------------------------------------
# Hauptablauf
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Drehteller-Kalibrierfotos aufnehmen")
    parser.add_argument("--step-degrees", type=float, default=STEP_ANGLE_DEG)
    parser.add_argument("--total-degrees", type=float, default=TOTAL_ANGLE_DEG)
    args = parser.parse_args()
    if args.step_degrees <= 0:
        parser.error("--step-degrees muss größer als 0 sein.")
    step_deg, total_deg = args.step_degrees, args.total_degrees

    num_photos = int(total_deg / step_deg)
    steps_per_photo = int(round(STEPS_PER_REVOLUTION * step_deg / 360))

    print(f"Starte Scan: {num_photos + 1} Fotos, alle {step_deg:g}° (gesamt {total_deg:g}°)")
    print(f"Motorschritte pro Etappe: {steps_per_photo}")
    print(f"Zielordner: {OUTPUT_DIR}")

    setup_gpio()

    try:
        current_angle = 0.0

        # Erstes Foto bei 0 Grad (vor der ersten Drehung)
        take_photo(0, current_angle)

        for i in range(1, num_photos + 1):
            rotate_steps(steps_per_photo)
            current_angle += step_deg

            # kurz warten, bis Vibrationen abgeklungen sind, dann fotografieren
            time.sleep(SETTLE_TIME)
            take_photo(i, current_angle % 360)

        print("Scan abgeschlossen.")

    except KeyboardInterrupt:
        print("\nAbgebrochen durch Benutzer.")

    finally:
        cleanup_gpio()


if __name__ == "__main__":
    main()
