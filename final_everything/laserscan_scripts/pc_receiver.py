#!/usr/bin/env python3
"""
Läuft auf dem RECHNER und ersetzt pc_listener.ps1.

Was das Skript macht (in einfachen Worten):
    1. Es wartet auf dem Netzwerk-Port 5050, bis der Raspi sich meldet.
    2. Der Raspi schickt zuerst eine Kopfzeile (Scan-Art, Winkelabstand, Dateiliste)
       und danach alle Fotos. Die Fotos werden in scans/scan_<Datum_Uhrzeit>/ gespeichert:
           scans/scan_.../laser1/...        (Laserscan)
           scans/scan_.../laser2/...
           scans/scan_.../realityscan/...   (RealityScan)
    3. Je nach Scan-Art wird danach eine Pipeline gestartet:
           laser   -> pc_pipeline_two_lasers.py  (Punktwolke -> Mesh)
           reality -> run_pipeline_v5.ps1        (RealityScan -> Blender)
           both    -> erst Laser, dann RealityScan
    4. Am Ende bekommt der Raspi "OK" (oder "ERR:..." mit der Fehlermeldung).

Vorteil: Es wird weder SSH noch ein SSH-Schlüssel noch ein Benutzername gebraucht -
der Raspi schickt die Dateien einfach selbst über das Netzwerkkabel.

Start:
    python pc_receiver.py

Ordner auf dem Rechner (BASE = Ordner dieser Datei):
    scanner/
        pc_receiver.py
        pc_pipeline_two_lasers.py
        scan_to_pointcloud.py
        05_pointcloud_to_mesh.py
        calibration/
            camera_calibration.npz
            laser_plane_1.npz
            laser_plane_2.npz
            turntable_axis.npz
        scans/                 <- wird automatisch angelegt
"""

import json
import socket
import subprocess
import sys
import time
from pathlib import Path

# ---------------------------------------------------------------------------
# Einstellungen
# ---------------------------------------------------------------------------

PORT = 5050                       # muss zu PC_PORT in raspi_gui.py passen
BASE = Path(__file__).resolve().parent
SCANS = BASE / "scans"

# Pfad zu run_pipeline_v5.ps1 (nur für RealityScan nötig). None = nicht eingerichtet.
# Beispiel: r"V:\Hausmesse\PipelineV5\run_pipeline_v5.ps1"
REALITYSCAN_SCRIPT = None


# ---------------------------------------------------------------------------
# Hilfsfunktionen
# ---------------------------------------------------------------------------

def run(name: str, cmd: list) -> None:
    """Startet ein Programm und wirft einen Fehler, wenn es nicht klappt."""
    cmd = [str(c) for c in cmd]          # subprocess braucht nur Text in der Liste
    print(">>", " ".join(cmd), flush=True)
    result = subprocess.run(cmd)
    if result.returncode != 0:
        raise RuntimeError(f"{name} fehlgeschlagen (Code {result.returncode})")


def receive_files(reader, header: dict, scan_dir: Path) -> None:
    """Liest die Fotos vom Raspi und speichert sie. Jede Datei hat eine bekannte Größe,
    deshalb weiß das Skript genau, wo eine Datei aufhört und die nächste anfängt."""
    scan_dir.mkdir(parents=True, exist_ok=True)
    total = len(header["files"])

    for i, (name, size) in enumerate(header["files"], 1):
        target = (scan_dir / name).resolve()
        # Sicherheitscheck: nur Dateien INNERHALB des Scan-Ordners erlauben
        if scan_dir.resolve() not in target.parents:
            raise ValueError(f"Ungültiger Dateiname: {name}")
        target.parent.mkdir(parents=True, exist_ok=True)

        remaining = size
        with open(target, "wb") as f:
            while remaining > 0:
                chunk = reader.read(min(remaining, 1024 * 1024))
                if not chunk:
                    raise ConnectionError("Verbindung während der Übertragung abgebrochen")
                f.write(chunk)
                remaining -= len(chunk)
        print(f"  Empfangen {i}/{total}: {name}", flush=True)


def process_scan(mode: str, step: float, scan_dir: Path) -> None:
    """Startet die passende Weiterverarbeitung."""
    if mode in ("laser", "both"):
        run("Laser-Pipeline", [sys.executable, BASE / "pc_pipeline_two_lasers.py",
                               "--scan-dir", scan_dir, "--step-degrees", step])

    if mode in ("reality", "both"):
        if REALITYSCAN_SCRIPT is None:
            raise RuntimeError("RealityScan ist am PC nicht eingerichtet")
        run("RealityScan-Pipeline", ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                                     "-File", REALITYSCAN_SCRIPT,
                                     "-ImagesDir", scan_dir / "realityscan"])


def handle(conn: socket.socket) -> None:
    reader = conn.makefile("rb")
    try:
        header = json.loads(reader.readline())
        mode, step = header["mode"], header["step"]
        print(f"\n[{time.strftime('%H:%M:%S')}] Scan vom Pi: Art={mode}, Winkel={step}°, "
              f"{len(header['files'])} Fotos", flush=True)

        scan_dir = SCANS / time.strftime("scan_%Y%m%d_%H%M%S")
        receive_files(reader, header, scan_dir)
        process_scan(mode, step, scan_dir)

        conn.sendall(b"OK\n")
        print("-> Fertig, OK an Pi gemeldet.", flush=True)
    except Exception as e:
        print(f"FEHLER: {e}", flush=True)
        try:
            conn.sendall(f"ERR:{e}\n".encode("utf-8", errors="replace"))
        except OSError:
            pass                      # Verbindung ist schon weg


# ---------------------------------------------------------------------------
# Hauptschleife
# ---------------------------------------------------------------------------

def main():
    SCANS.mkdir(exist_ok=True)
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("0.0.0.0", PORT))
    server.listen(1)
    print(f"Warte auf den Raspberry Pi (Port {PORT}) ...  (Beenden mit Strg+C)", flush=True)

    try:
        while True:
            conn, addr = server.accept()
            print(f"Verbindung von {addr[0]}", flush=True)
            with conn:
                handle(conn)
    except KeyboardInterrupt:
        print("\nBeendet.")
    finally:
        server.close()


if __name__ == "__main__":
    main()
