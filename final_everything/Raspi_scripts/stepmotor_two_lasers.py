#!/usr/bin/env python3
"""
Version 2 (zwei Laser) von stepmotor_with_new_cam.py

Ablauf pro Winkelposition:
    1. Drehteller dreht ein Stueck weiter
    2. Laser 1 an  -> Foto  -> Laser 1 aus
    3. Laser 2 an  -> Foto  -> Laser 2 aus

Die Fotos landen in zwei Unterordnern:
    <out-dir>/laser1/scan_000_000.0deg.jpg, scan_001_005.0deg.jpg, ...
    <out-dir>/laser2/scan_000_000.0deg.jpg, scan_001_005.0deg.jpg, ...
Gleiche Nummer = gleicher Drehwinkel.

Pinbelegung (BCM) - identisch zu stepmotor_with_new_cam.py und calib_hardware.py:
    Motor:   IN1=5, IN2=6, IN3=12, IN4=13
    Laser 1: GPIO16  (ueber Transistor)
    Laser 2: GPIO20  (ueber Transistor)

Nutzung (so ruft es auch raspi_gui.py auf):
    python3 stepmotor_two_lasers.py --step-degrees 5 --out-dir /home/hausmesse/scans/test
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

LASER_PINS = {"laser1": 16, "laser2": 20}   # Name des Ordners -> GPIO-Pin

STEP_DELAY = 0.0015
SETTLE_TIME = 0.5            # Vibrationen abklingen lassen
LASER_ON_TIME = 0.3          # kurz warten, bis der Laser hell leuchtet

IMAGE_PREFIX = "scan"
# MUSS zur Kamerakalibrierung passen (Kamera v3: 4608x2592, wie in calib_hardware.py)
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
# GPIO: Motor + Laser
# ---------------------------------------------------------------------------

def setup_gpio():
    GPIO.setmode(GPIO.BCM)
    for pin in PINS:
        GPIO.setup(pin, GPIO.OUT)
        GPIO.output(pin, GPIO.LOW)
    for pin in LASER_PINS.values():
        GPIO.setup(pin, GPIO.OUT)
        GPIO.output(pin, GPIO.LOW)      # beide Laser starten aus


def cleanup_gpio():
    for pin in PINS + list(LASER_PINS.values()):
        GPIO.output(pin, GPIO.LOW)
    GPIO.cleanup()


def rotate_steps(num_steps: int, delay: float = STEP_DELAY):
    seq_len = len(HALFSTEP_SEQ)
    for i in range(num_steps):
        step = HALFSTEP_SEQ[i % seq_len]
        for pin, value in zip(PINS, step):
            GPIO.output(pin, value)
        time.sleep(delay)
    for pin in PINS:
        GPIO.output(pin, GPIO.LOW)


# ---------------------------------------------------------------------------
# Foto-Aufnahme
# ---------------------------------------------------------------------------

def take_photo(filename: Path):
    cmd = [
        "rpicam-still",
        "-o", str(filename),
        "--width", str(IMAGE_WIDTH),
        "--height", str(IMAGE_HEIGHT),
        "--nopreview",
        "--timeout", "2000",
        "--autofocus-mode", "auto",
        "--autofocus-on-capture", "1",
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"     Warnung: rpicam-still Fehler:\n{result.stderr}")


def take_photos_both_lasers(out_dir: Path, index: int, angle: float):
    """Macht pro Laser ein Foto. Es leuchtet immer nur EIN Laser."""
    for name, pin in LASER_PINS.items():
        folder = out_dir / name
        folder.mkdir(parents=True, exist_ok=True)
        filename = folder / f"{IMAGE_PREFIX}_{index:03d}_{angle:05.1f}deg.jpg"

        GPIO.output(pin, GPIO.HIGH)     # Laser an
        time.sleep(LASER_ON_TIME)
        take_photo(filename)
        GPIO.output(pin, GPIO.LOW)      # Laser wieder aus


# ---------------------------------------------------------------------------
# Hauptablauf
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--step-degrees", type=float, default=5)
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args()

    out_dir = Path(args.out_dir)
    num_photos = int(360 / args.step_degrees)
    steps_per_photo = int(round(STEPS_PER_REVOLUTION * args.step_degrees / 360))

    print(f"Starte Scan: {num_photos + 1} Positionen x 2 Laser, alle {args.step_degrees}°")
    print(f"Zielordner: {out_dir}")

    setup_gpio()
    try:
        angle = 0.0
        # WICHTIG: raspi_gui.py zaehlt die Zeilen mit "-> Foto" fuer den
        # Fortschrittsbalken. Deshalb nur EINE solche Zeile pro Position
        # (nicht pro Foto), sonst laeuft der Balken doppelt so schnell.
        print("  -> Foto 0", flush=True)
        take_photos_both_lasers(out_dir, 0, angle)

        for i in range(1, num_photos + 1):
            rotate_steps(steps_per_photo)
            angle += args.step_degrees
            time.sleep(SETTLE_TIME)
            print(f"  -> Foto {i}", flush=True)
            take_photos_both_lasers(out_dir, i, angle % 360)

        print("Scan abgeschlossen.")

    except KeyboardInterrupt:
        print("\nAbgebrochen durch Benutzer.")
    finally:
        cleanup_gpio()


if __name__ == "__main__":
    main()
