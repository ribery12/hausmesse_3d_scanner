#!/usr/bin/env python3
"""
Dreht einen Schrittmotor (28BYJ-48 via ULN2003) um 360 Grad und nimmt
Fotos mit festem Fokus, fester Belichtungszeit, festem Gain und festem
Weissabgleich ueber rpicam-still auf.

Kompatibel mit raspi_gui.py (--step-degrees & "-> Foto" Fortschritts-Ausgabe)
und direktem Aufruf ueber SSH / run_pipeline_v5.ps1.

Betriebsarten fuer die Kamera-Sperre:
  1. Einmalig einmessen & dauerhaft speichern (empfohlen bei fester Scan-Box):
       python3 stepmotor_with_new_cam.py --calibrate --ev -0.7
     -> Speichert /home/hausmesse/camera_lock.json und /home/hausmesse/calib_check.jpg.
     -> Alle zukuenftigen Scans nutzen automatisch exakt diese gesperrten Werte.
  2. Ohne vorheriges --calibrate:
     -> Misst vor Foto 0 einmalig Fokus/Belichtung/Weissabgleich mit --ev -0.7 ein
        und sperrt genau diese Werte fuer alle Fotos dieses Durchlaufs.
  3. Direkt feste Werte im Skript eintragen (MANUAL_LENS_POSITION, MANUAL_SHUTTER_US, ...).

Pinbelegung (BCM): IN1=5, IN2=6, IN3=12, IN4=13
"""

import argparse
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import RPi.GPIO as GPIO

# ---------------------------------------------------------------------------
# Konfiguration: Motor & Pfade
# ---------------------------------------------------------------------------
IN1, IN2, IN3, IN4 = 5, 6, 12, 13
PINS = [IN1, IN2, IN3, IN4]

STEP_ANGLE_DEG = 5.0
TOTAL_ANGLE_DEG = 360.0
STEP_DELAY = 0.0015
SETTLE_TIME = 0.5
STEPS_PER_REVOLUTION = 15838

OUTPUT_DIR = Path("/home/hausmesse/scan_photos")
CAMERA_LOCK_FILE = Path("/home/hausmesse/camera_lock.json")
CALIB_PREVIEW_JPG = Path("/home/hausmesse/calib_check.jpg")
IMAGE_PREFIX = "scan"
IMAGE_WIDTH = 4608
IMAGE_HEIGHT = 2592
JPEG_QUALITY = 95

# ---------------------------------------------------------------------------
# Konfiguration: Manueller Fokus & Belichtung
# ---------------------------------------------------------------------------
# Auf None lassen, damit automatisch camera_lock.json genutzt wird (oder einmalig
# vor Bild 0 eingemessen und fuer den gesamten Scan gesperrt wird).
# Wenn du feste Zahlen eintraegst, werden diese immer direkt verwendet:
MANUAL_LENS_POSITION = None        # Dioptrien (1 / Abstand in Metern), z. B. 3.8
MANUAL_SHUTTER_US = None           # Belichtungszeit in Mikrosekunden, z. B. 20000
MANUAL_GAIN = 1.0                  # 1.0 = minimales Bildrauschen
MANUAL_AWB_GAINS = None            # (Rot, Blau), z. B. (1.85, 1.52)

# Belichtungskorrektur beim einmaligen Einmessen (-0.7 bis -1.0 verhindert
# ausgebrannte weisse Stellen auf hellen Figuren vor dem schwarzen Filz):
DEFAULT_CALIB_EV = -0.7

# Sicherheitsgrenzen fuer Belichtungszeit in Mikrosekunden (1 ms bis 250 ms)
MIN_SHUTTER_US = 1000
MAX_SHUTTER_US = 250000

MANUAL_TIMEOUT_MS = 400            # Schneller Ausloeser bei gesperrten Werten
CALIB_TIMEOUT_MS = 2000            # Einpendelzeit nur beim einmaligen Einmessen
CAMERA_RELEASE_PAUSE = 0.15        # Kurze Pause nach rpicam-still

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
    for pin in PINS:
        GPIO.output(pin, GPIO.LOW)


# ---------------------------------------------------------------------------
# Kamera-Kalibrierung & Sperre
# ---------------------------------------------------------------------------
def parse_awb_gains(value: str) -> list[float]:
    parts = [p.strip() for p in value.split(",")]
    if len(parts) != 2:
        raise argparse.ArgumentTypeError("awbgains muss das Format 'Rot,Blau' haben (z. B. 1.85,1.52)")
    return [float(parts[0]), float(parts[1])]


def measure_camera_settings(ev_comp: float, target_gain: float, save_lock: bool = False) -> dict:
    """
    Macht genau ein Referenzfoto mit Autofokus/Auto-Belichtung (+ EV-Korrektur),
    liest die Metadaten aus, rechnet den Gain fuer minimales Rauschen auf target_gain
    um und gibt die gesperrten Kamera-Parameter zurueck.
    """
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)
        meta_path = tmp_path / "calib_meta.json"
        img_path = CALIB_PREVIEW_JPG if save_lock else (tmp_path / "calib_probe.jpg")

        cmd = [
            "rpicam-still",
            "-o", str(img_path),
            "--width", str(IMAGE_WIDTH),
            "--height", str(IMAGE_HEIGHT),
            "--nopreview",
            "--timeout", str(CALIB_TIMEOUT_MS),
            "--autofocus-mode", "auto",
            "--autofocus-on-capture", "1",
            "--ev", f"{ev_comp:.2f}",
            "--quality", str(JPEG_QUALITY),
            "--metadata", str(meta_path),
        ]

        print(f"Messe Kamera einmalig ein (EV {ev_comp:+.2f}) ...", flush=True)
        result = subprocess.run(cmd, capture_output=True, text=True)
        time.sleep(CAMERA_RELEASE_PAUSE)

        if result.returncode != 0 or not meta_path.exists():
            tail = "\n".join((result.stderr or "").strip().splitlines()[-4:])
            raise RuntimeError(f"Einmessen mit rpicam-still fehlgeschlagen:\n{tail}")

        meta = json.loads(meta_path.read_text(encoding="utf-8"))

    lens_pos = float(meta.get("LensPosition", 3.5))
    exp_us = float(meta.get("ExposureTime", 20000))
    measured_gain = float(meta.get("AnalogueGain", 1.0))
    colour_gains = meta.get("ColourGains", [1.8, 1.5])

    # Rauschen minimieren: gemessenen Gain auf target_gain (Standard 1.0) umrechnen
    safe_gain = max(float(target_gain), 1.0)
    shutter_us = int(round(exp_us * (measured_gain / safe_gain)))
    shutter_us = max(MIN_SHUTTER_US, min(MAX_SHUTTER_US, shutter_us))

    settings = {
        "lens_position": round(lens_pos, 3),
        "shutter_us": shutter_us,
        "gain": round(safe_gain, 2),
        "awb_gains": [round(float(colour_gains[0]), 3), round(float(colour_gains[1]), 3)],
        "ev_used_for_calibration": round(ev_comp, 2),
    }

    if save_lock:
        CAMERA_LOCK_FILE.write_text(json.dumps(settings, indent=2), encoding="utf-8")
        print(f"Kamera-Sperre gespeichert in: {CAMERA_LOCK_FILE}", flush=True)
        print(f"Kontrollfoto gespeichert in:  {CALIB_PREVIEW_JPG}", flush=True)

    return settings


def resolve_camera_settings(args) -> dict:
    """Bestimmt die festen Kamera-Werte (CLI > Skript-Konstanten > JSON-Datei > Auto-Lock)."""
    base = None

    if not args.auto_lock and CAMERA_LOCK_FILE.exists():
        try:
            base = json.loads(CAMERA_LOCK_FILE.read_text(encoding="utf-8"))
            print(f"Lade feste Kamera-Werte aus: {CAMERA_LOCK_FILE}", flush=True)
        except Exception as exc:
            print(f"Warnung: Konnte {CAMERA_LOCK_FILE} nicht lesen ({exc}) -> messe neu ein.", flush=True)

    # Pruefen, ob alle Werte bereits ueber Skript-Konstanten oder CLI vollstaendig vorgegeben sind
    explicit_lens = args.lens_position if args.lens_position is not None else MANUAL_LENS_POSITION
    explicit_shutter = args.shutter if args.shutter is not None else MANUAL_SHUTTER_US
    explicit_gain = args.gain if args.gain is not None else MANUAL_GAIN
    explicit_awb = args.awbgains if args.awbgains is not None else (
        list(MANUAL_AWB_GAINS) if MANUAL_AWB_GAINS is not None else None
    )

    if base is None:
        if all(v is not None for v in (explicit_lens, explicit_shutter, explicit_gain, explicit_awb)):
            base = {
                "lens_position": float(explicit_lens),
                "shutter_us": int(explicit_shutter),
                "gain": float(explicit_gain),
                "awb_gains": [float(explicit_awb[0]), float(explicit_awb[1])],
            }
        else:
            # Einmalig vor Foto 0 einmessen und fuer den gesamten Scan sperren
            base = measure_camera_settings(
                ev_comp=args.ev,
                target_gain=explicit_gain if explicit_gain is not None else 1.0,
                save_lock=False,
            )

    # Einzelne CLI- oder Skript-Overrides gezielt uebernehmen
    if explicit_lens is not None:
        base["lens_position"] = float(explicit_lens)
    if explicit_shutter is not None:
        base["shutter_us"] = int(explicit_shutter)
    if args.gain is not None:
        base["gain"] = float(args.gain)
    if explicit_awb is not None:
        base["awb_gains"] = [float(explicit_awb[0]), float(explicit_awb[1])]

    return base


# ---------------------------------------------------------------------------
# Foto-Aufnahme (100 % manuell & konstant ueber den gesamten Scan)
# ---------------------------------------------------------------------------
def take_photo(index: int, angle: float, output_dir: Path, cam_cfg: dict) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    filename = output_dir / f"{IMAGE_PREFIX}_{index:03d}_{angle:05.1f}deg.jpg"

    awb_r, awb_b = cam_cfg["awb_gains"]
    cmd = [
        "rpicam-still",
        "-o", str(filename),
        "--width", str(IMAGE_WIDTH),
        "--height", str(IMAGE_HEIGHT),
        "--nopreview",
        "--timeout", str(MANUAL_TIMEOUT_MS),
        "--autofocus-mode", "manual",
        "--lens-position", f"{cam_cfg['lens_position']:.3f}",
        "--shutter", str(int(cam_cfg["shutter_us"])),
        "--gain", f"{cam_cfg['gain']:.2f}",
        "--awbgains", f"{awb_r:.3f},{awb_b:.3f}",
        "--quality", str(JPEG_QUALITY),
    ]

    print(f"  -> Foto {index}: {filename.name}", flush=True)
    result = subprocess.run(cmd, capture_output=True, text=True)

    if result.returncode != 0:
        print(f"     Warnung: rpicam-still Fehler:\n{result.stderr}", flush=True)

    time.sleep(CAMERA_RELEASE_PAUSE)
    return filename


# ---------------------------------------------------------------------------
# Hauptablauf
# ---------------------------------------------------------------------------
def parse_args():
    parser = argparse.ArgumentParser(
        description="360-Grad Drehteller-Scan mit gesperrtem Fokus und manueller Belichtung."
    )
    parser.add_argument("--step-degrees", type=float, default=STEP_ANGLE_DEG,
                        help=f"Winkelabstand zwischen Fotos in Grad (Standard: {STEP_ANGLE_DEG})")
    parser.add_argument("--total-degrees", type=float, default=TOTAL_ANGLE_DEG,
                        help=f"Gesamtdrehung in Grad (Standard: {TOTAL_ANGLE_DEG})")
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR,
                        help=f"Zielordner fuer Scan-Fotos (Standard: {OUTPUT_DIR})")
    parser.add_argument("--calibrate", action="store_true",
                        help="Misst Fokus/Belichtung/Weissabgleich einmalig ein und speichert camera_lock.json (kein Motorlauf).")
    parser.add_argument("--auto-lock", action="store_true",
                        help="Ignoriert camera_lock.json und misst vor Bild 0 neu ein (danach fuer alle Bilder gesperrt).")
    parser.add_argument("--ev", type=float, default=DEFAULT_CALIB_EV,
                        help=f"Belichtungskorrektur beim Einmessen (Standard: {DEFAULT_CALIB_EV})")
    parser.add_argument("--lens-position", type=float, default=None,
                        help="Feste Fokus-Position in Dioptrien ueberschreiben (z. B. 3.8)")
    parser.add_argument("--shutter", type=int, default=None,
                        help="Feste Belichtungszeit in Mikrosekunden ueberschreiben (z. B. 20000)")
    parser.add_argument("--gain", type=float, default=None,
                        help="Festen Gain ueberschreiben (Standard: 1.0)")
    parser.add_argument("--awbgains", type=parse_awb_gains, default=None,
                        help="Feste Weissabgleich-Werte 'Rot,Blau' ueberschreiben (z. B. 1.85,1.52)")
    return parser.parse_args()


def main():
    args = parse_args()

    # Modus 1: Nur einmalig einmessen & camera_lock.json speichern
    if args.calibrate:
        target_gain = args.gain if args.gain is not None else MANUAL_GAIN
        cfg = measure_camera_settings(ev_comp=args.ev, target_gain=target_gain, save_lock=True)
        print("Ermittelte Festwerte:", json.dumps(cfg, indent=2), flush=True)
        print("Pruefe /home/hausmesse/calib_check.jpg auf Schaerfe und Belichtung.", flush=True)
        return

    # Modus 2: Normaler 360-Grad-Scan mit gesperrten Kamera-Parametern
    if args.step_degrees <= 0:
        raise SystemExit("Fehler: --step-degrees muss groesser als 0 sein.")

    cam_cfg = resolve_camera_settings(args)
    num_photos = int(args.total_degrees / args.step_degrees)
    steps_per_photo = int(round(STEPS_PER_REVOLUTION * args.step_degrees / 360.0))

    print(f"Starte Scan: {num_photos + 1} Fotos, alle {args.step_degrees:g} Grad", flush=True)
    print(f"Motorschritte pro Etappe: {steps_per_photo}", flush=True)
    print(f"Zielordner: {args.output_dir}", flush=True)
    print(
        f"Kamera GESPERRT -> Fokus: {cam_cfg['lens_position']:.3f} | "
        f"Shutter: {cam_cfg['shutter_us']} us | Gain: {cam_cfg['gain']:.2f} | "
        f"AWB: {cam_cfg['awb_gains'][0]:.3f},{cam_cfg['awb_gains'][1]:.3f}",
        flush=True,
    )

    setup_gpio()
    try:
        current_angle = 0.0

        # Erstes Foto bei 0 Grad (vor der ersten Drehung)
        take_photo(0, current_angle, args.output_dir, cam_cfg)

        for i in range(1, num_photos + 1):
            rotate_steps(steps_per_photo)
            current_angle += args.step_degrees
            time.sleep(SETTLE_TIME)
            take_photo(i, current_angle % 360.0, args.output_dir, cam_cfg)

        print("Scan abgeschlossen.", flush=True)

    except KeyboardInterrupt:
        print("\nAbgebrochen durch Benutzer.", flush=True)
        sys.exit(130)

    finally:
        cleanup_gpio()


if __name__ == "__main__":
    main()
