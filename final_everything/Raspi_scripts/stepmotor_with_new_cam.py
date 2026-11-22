#!/usr/bin/env python3
"""
Dreht einen Schrittmotor (z.B. 28BYJ-48 via ULN2003-Treiberboard) um 360 Grad
und macht im gewählten Winkelabstand ein Foto mit rpicam-still.

Pinbelegung (BCM):
    IN1 = GPIO5
    IN2 = GPIO6
    IN3 = GPIO12
    IN4 = GPIO13

Aufruf:
    python3 stepmotor_with_new_cam.py                     # Standard: alle 5°
    python3 stepmotor_with_new_cam.py --step-degrees 10   # Aufruf durch raspi_gui.py

Benötigt: RPi.GPIO / rpi-lgpio
          rpicam-still muss auf dem System vorhanden sein
"""

import argparse
import subprocess
import time
from pathlib import Path

import RPi.GPIO as GPIO

# ---------------------------------------------------------------------------
# Standard-Konfiguration
# ---------------------------------------------------------------------------

IN1, IN2, IN3, IN4 = 5, 6, 12, 13
PINS = [IN1, IN2, IN3, IN4]

STEP_ANGLE_DEG = 5.0          # Standard-Winkelabstand (wird per --step-degrees überschrieben)
TOTAL_ANGLE_DEG = 360.0       # Gesamtdrehung
STEP_DELAY = 0.0015           # Pause zwischen einzelnen Motorschritten (Sekunden)
SETTLE_TIME = 0.5             # Wartezeit nach dem Anhalten, bevor fotografiert wird

OUTPUT_DIR = Path("/home/hausmesse/scan_photos")
IMAGE_PREFIX = "scan"
IMAGE_WIDTH = 4608
IMAGE_HEIGHT = 2592

STEPS_PER_REVOLUTION = 15838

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
# Kommandozeilen-Parameter (für raspi_gui.py & manuellen Aufruf)
# ---------------------------------------------------------------------------

def parse_args():
    parser = argparse.ArgumentParser(description="360°-Drehteller-Scan mit rpicam-still")
    parser.add_argument(
        "--step-degrees",
        type=float,
        default=STEP_ANGLE_DEG,
        help=f"Winkelabstand zwischen zwei Fotos in Grad (Standard: {STEP_ANGLE_DEG})",
    )
    parser.add_argument(
        "--total-degrees",
        type=float,
        default=TOTAL_ANGLE_DEG,
        help=f"Gesamter Drehwinkel in Grad (Standard: {TOTAL_ANGLE_DEG})",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=OUTPUT_DIR,
        help=f"Zielordner für die Fotos (Standard: {OUTPUT_DIR})",
    )
    args = parser.parse_args()
    if args.step_degrees <= 0:
        parser.error("--step-degrees muss größer als 0 sein.")
    return args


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

def take_photo(index: int, angle: float, output_dir: Path):
    output_dir.mkdir(parents=True, exist_ok=True)
    filename = output_dir / f"{IMAGE_PREFIX}_{index:03d}_{angle:05.1f}deg.jpg"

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

    # Genau diese Ausgabe ("-> Foto") liest raspi_gui.py für den Fortschrittsbalken mit
    print(f"  -> Foto {index}: {filename.name}", flush=True)
    result = subprocess.run(cmd, capture_output=True, text=True)

    if result.returncode != 0:
        print(f"     Warnung: rpicam-still Fehler:\n{result.stderr}", flush=True)

    return filename


# ---------------------------------------------------------------------------
# Hauptablauf
# ---------------------------------------------------------------------------

def main():
    args = parse_args()
    step_deg = args.step_degrees
    total_deg = args.total_degrees
    output_dir = args.output_dir

    num_steps_total = int(total_deg / step_deg)
    total_photos = num_steps_total + 1
    steps_per_photo = int(round(STEPS_PER_REVOLUTION * step_deg / 360.0))

    print(f"Starte Scan: {total_photos} Fotos, alle {step_deg:g}° (gesamt {total_deg:g}°)", flush=True)
    print(f"Motorschritte pro Etappe: {steps_per_photo}", flush=True)
    print(f"Zielordner: {output_dir}", flush=True)

    setup_gpio()

    try:
        current_angle = 0.0

        # Erstes Foto bei 0 Grad (vor der ersten Drehung)
        take_photo(0, current_angle, output_dir)

        for i in range(1, num_steps_total + 1):
            rotate_steps(steps_per_photo)
            current_angle += step_deg

            # kurz warten, bis Vibrationen abgeklungen sind, dann fotografieren
            time.sleep(SETTLE_TIME)
            take_photo(i, current_angle % 360.0, output_dir)

        print("Scan abgeschlossen.", flush=True)

    except KeyboardInterrupt:
        print("\nAbgebrochen durch Benutzer.", flush=True)

    finally:
        cleanup_gpio()


if __name__ == "__main__":
    main()
