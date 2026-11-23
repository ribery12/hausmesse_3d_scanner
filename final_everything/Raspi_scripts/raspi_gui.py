#!/usr/bin/env python3
"""
Touch-Oberfläche für das 3,5"-Display am Raspberry Pi.

Scan-Ablauf:
    1. Button "SCAN START"
    2. Auswahl: RealityScan / Laserscan / Beides
    3. Slider für den Winkelabstand (1-10 Grad)
    4. Je nach Auswahl laufen auf dem Raspi:
         RealityScan -> stepmotor_with_new_cam.py  (Fotos in /home/hausmesse/scan_photos)
         Laserscan   -> stepmotor_two_lasers.py    (Fotos in /home/hausmesse/scan_laser/laser1 + laser2)
         Beides      -> erst das eine, dann das andere Skript
    5. Die Fotos werden direkt über das Netzwerk an pc_receiver.py auf dem Rechner geschickt
       (kein SSH / scp nötig). Der Rechner rechnet weiter (Punktwolke -> Mesh bzw. RealityScan)
       und antwortet am Ende mit "OK" oder einer Fehlermeldung.

Kalibriermodus (Button "Kalibrierung" auf der Startseite):
    - Live-Vorschau der Kamera auf allen Kalibrier-Seiten
    - Kamera:    Foto per Knopfdruck        -> /home/hausmesse/cameracalibration
    - Laser 1/2: Foto per Knopfdruck, Laser
                 per Knopf an/aus           -> /home/hausmesse/lasercalibration1 (bzw. 2)
                                               mit Unterordnern ohne_laser / mit_laser
    - Drehteller: Motor + Kamera automatisch
                 in 10-20-Grad-Schritten    -> /home/hausmesse/turntablecalibration

Benötigt die Datei calib_hardware.py im selben Ordner.

Start:  python3 raspi_gui.py
"""

import json
import shutil
import subprocess
import threading
import time
import socket
import tkinter as tk
from pathlib import Path
from tkinter import ttk

import calib_hardware as hw

# ---------------------------------------------------------------------------
# Einstellungen -> hier anpassen
# ---------------------------------------------------------------------------

PC_HOST = "192.168.178.148"      # <-- IP des (neuen) Rechners, auf dem pc_receiver.py läuft
PC_PORT = 5050            # <-- Muss zu PORT in pc_receiver.py passen

# Scan-Skripte auf dem Raspi
SCAN_SCRIPT_REALITY = "/home/hausmesse/stepmotor_with_new_cam.py"   # Fotos ohne Laser
SCAN_SCRIPT_LASER = "/home/hausmesse/stepmotor_two_lasers.py"       # Fotos mit Laser 1 und 2

# Hier landen die Fotos der beiden Scan-Arten
REALITY_DIR = Path("/home/hausmesse/scan_photos")
LASER_DIR = Path("/home/hausmesse/scan_laser")      # enthält die Unterordner laser1 und laser2

# Wie viele Fotos entstehen pro Winkelposition?
PHOTOS_PER_POSITION = {"reality": 1, "laser": 2, "both": 3}

MIN_DEG, MAX_DEG, DEFAULT_DEG = 1, 10, 5

BG = "#111111"
FONT = "DejaVu Sans"
GREEN = "#2e9e4f"
GREY = "#555555"
RED = "#c0392b"


# ---------------------------------------------------------------------------
# Hilfsfunktion: externes Kommando ausführen, bei Fehler verständliche Meldung
# ---------------------------------------------------------------------------

def run(cmd: list[str]) -> None:
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        tail = (result.stderr or result.stdout).strip().splitlines()[-3:]
        raise RuntimeError(" | ".join(tail) or f"{cmd[0]} fehlgeschlagen")


# ---------------------------------------------------------------------------
# Fotos zum Rechner schicken (ohne SSH)
# ---------------------------------------------------------------------------

def collect_files(mode: str) -> list[tuple[Path, str]]:
    """Sucht alle Fotos, die zum Rechner müssen.
    Ergebnis: Liste aus (Pfad auf dem Pi, Name auf dem Rechner)."""
    files = []
    if mode in ("reality", "both"):
        for p in sorted(REALITY_DIR.glob("*.jpg")):
            files.append((p, f"realityscan/{p.name}"))
    if mode in ("laser", "both"):
        for nr in (1, 2):
            for p in sorted((LASER_DIR / f"laser{nr}").glob("*.jpg")):
                files.append((p, f"laser{nr}/{p.name}"))
    return files


def send_to_pc(mode: str, deg: int, files: list, on_progress) -> str:
    """Schickt die Fotos an pc_receiver.py und wartet auf dessen Antwort.

    Ablauf (ein einfaches 'Paket'):
      1. Eine Kopfzeile mit Scan-Art, Winkel und Dateiliste (Name + Größe)
      2. Danach alle Fotos direkt hintereinander (Rohdaten)
      3. Der Rechner rechnet und antwortet mit "OK" oder "ERR:..."
    """
    header = {"mode": mode, "step": deg,
              "files": [[name, path.stat().st_size] for path, name in files]}
    with socket.create_connection((PC_HOST, PC_PORT), timeout=10) as sock:
        sock.settimeout(60)
        sock.sendall((json.dumps(header) + "\n").encode("utf-8"))
        for i, (path, _) in enumerate(files, 1):
            with open(path, "rb") as f:
                while chunk := f.read(1024 * 1024):     # in 1-MB-Stücken senden
                    sock.sendall(chunk)
            on_progress(i)
        sock.settimeout(1800)       # bis zu 30 Min. auf die Berechnung warten
        return sock.recv(1024).decode("utf-8", errors="replace").strip()


# ---------------------------------------------------------------------------
# Oberfläche
# ---------------------------------------------------------------------------

class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.hw_active = False      # sind Motor-/Laser-Pins gerade belegt?
        self.camera_error = None    # None = Vorschau läuft, sonst Fehlertext
        self.controls = []          # Knöpfe, die während einer Aufnahme gesperrt werden
        root.overrideredirect(True)
        root.geometry("480x320+0+0")
        root.configure(bg=BG)
        self.container = tk.Frame(root, bg=BG)
        self.container.pack(fill="both", expand=True)
        self.show_start()

    def clear(self):
        """Räumt den Bildschirm leer, damit die nächste 'Seite' gezeichnet werden kann."""
        for widget in self.container.winfo_children():
            widget.destroy()

    # --- Seite 1: Start-Button ---------------------------------------------

    def show_start(self):
        self.leave_calibration()    # Pins freigeben, falls wir aus der Kalibrierung kommen
        self.clear()
        tk.Button(self.container, text="SCAN START", font=(FONT, 34, "bold"),
                  bg=GREEN, fg="white", activebackground="#237a3d",
                  command=self.show_mode_select
                  ).pack(expand=True, fill="both", padx=20, pady=(20, 10))
        tk.Button(self.container, text="Kalibrierung", font=(FONT, 18), height=1,
                  bg=GREY, fg="white", command=self.show_calib_menu
                  ).pack(fill="x", padx=20, pady=(0, 20))

    # --- Seite 2: Scan-Art wählen ------------------------------------------

    def show_mode_select(self):
        self.clear()
        tk.Label(self.container, text="Scan-Art", font=(FONT, 20),
                 bg=BG, fg="white").pack(pady=(10, 0))
        for mode, text in [("reality", "RealityScan"),
                           ("laser", "Laserscan"),
                           ("both", "Beides")]:
            tk.Button(self.container, text=text, font=(FONT, 22, "bold"),
                      command=lambda m=mode: self.show_slider(m)
                      ).pack(expand=True, fill="both", padx=20, pady=5)
        tk.Button(self.container, text="Zurück", font=(FONT, 16),
                  command=self.show_start).pack(fill="x", padx=20, pady=(5, 15))

    # --- Seite 3: Slider für den Winkel ------------------------------------

    def show_slider(self, mode: str):
        self.mode = mode            # merkt sich die Wahl für den Scan
        self.clear()
        tk.Label(self.container, text="Winkelabstand", font=(FONT, 20),
                 bg=BG, fg="white").pack(pady=(15, 0))

        self.angle = tk.IntVar(value=DEFAULT_DEG)
        self.info = tk.Label(self.container, font=(FONT, 16), bg=BG, fg="#aaaaaa")

        # Großer Slider, damit man ihn mit dem Finger treffen kann
        tk.Scale(self.container, from_=MIN_DEG, to=MAX_DEG, orient="horizontal",
                 variable=self.angle, length=420, width=55, sliderlength=80,
                 font=(FONT, 20), bg=BG, fg="white", highlightthickness=0,
                 command=self.update_info).pack(pady=10)
        self.info.pack()
        self.update_info()

        buttons = tk.Frame(self.container, bg=BG)
        buttons.pack(side="bottom", fill="x", padx=15, pady=15)
        tk.Button(buttons, text="Zurück", font=(FONT, 18), height=2,
                  command=self.show_mode_select).pack(side="left", expand=True, fill="x", padx=5)
        tk.Button(buttons, text="LOS", font=(FONT, 18, "bold"), height=2,
                  bg=GREEN, fg="white",
                  command=self.start_scan).pack(side="left", expand=True, fill="x", padx=5)

    def update_info(self, _=None):
        deg = self.angle.get()
        positions = int(360 / deg) + 1
        photos = positions * PHOTOS_PER_POSITION[self.mode]
        self.info.config(text=f"{deg}°  ->  {positions} Positionen, {photos} Fotos")

    # --- Seite 4: Fortschritt ----------------------------------------------

    def start_scan(self):
        deg = self.angle.get()
        positions = int(360 / deg) + 1

        self.clear()
        self.status = tk.Label(self.container, text="Starte ...", font=(FONT, 18),
                               bg=BG, fg="white", wraplength=440)
        self.status.pack(expand=True)
        self.bar = ttk.Progressbar(self.container, length=420, maximum=positions)
        self.bar.pack(pady=20)

        # Eigener Thread, sonst friert die Oberfläche während des Scans ein
        threading.Thread(target=self.pipeline, args=(deg, positions), daemon=True).start()

    def set_status(self, text: str, progress: int | None = None, maximum: int | None = None):
        """Darf aus dem Thread aufgerufen werden: root.after reicht die Änderung sicher weiter."""
        def apply():
            self.status.config(text=text)
            if maximum is not None:
                self.bar.config(maximum=maximum)
            if progress is not None:
                self.bar["value"] = progress
        self.root.after(0, apply)

    def show_done_button(self):
        tk.Button(self.container, text="Neuer Scan", font=(FONT, 18), height=2,
                  command=self.show_start).pack(side="bottom", fill="x", padx=20, pady=15)

    # --- Der eigentliche Ablauf --------------------------------------------

    def pipeline(self, deg: int, positions: int):
        try:
            mode = self.mode

            # Alte Fotos auf dem Raspi löschen, sonst mischen sich alte und neue Scans
            for folder in (REALITY_DIR, LASER_DIR):
                shutil.rmtree(folder, ignore_errors=True)

            # 1) Welche Scan-Skripte müssen laufen? (Name für die Anzeige, Kommando)
            runs = []
            if mode in ("reality", "both"):
                runs.append(("RealityScan-Fotos",
                             ["python3", "-u", SCAN_SCRIPT_REALITY,
                              "--step-degrees", str(deg), "--output-dir", str(REALITY_DIR)]))
            if mode in ("laser", "both"):
                runs.append(("Laser-Fotos",
                             ["python3", "-u", SCAN_SCRIPT_LASER,
                              "--step-degrees", str(deg), "--out-dir", str(LASER_DIR)]))

            # 2) Die Skripte nacheinander starten und den Fortschritt mitlesen.
            #    Beide Skripte geben pro Winkelposition eine Zeile mit "-> Foto" aus.
            total = positions * len(runs)
            count = 0
            self.set_status("Scan läuft ...", 0, total)
            for name, cmd in runs:
                proc = subprocess.Popen(cmd, stdout=subprocess.PIPE,
                                        stderr=subprocess.STDOUT, text=True)
                done_in_run = 0
                for line in proc.stdout:
                    if "-> Foto" in line:
                        count += 1
                        done_in_run += 1
                        self.set_status(f"{name}: Position {done_in_run}/{positions}", count)
                if proc.wait() != 0:
                    raise RuntimeError(f"Scan-Skript fehlgeschlagen ({name})")

            # 3) Fotos zum Rechner schicken
            files = collect_files(mode)
            if not files:
                raise RuntimeError("Keine Fotos gefunden")
            n = len(files)
            self.set_status("Sende Fotos zum PC ...", 0, n)

            def on_progress(i):
                if i < n:
                    self.set_status(f"Sende Foto {i}/{n} ...", i)
                else:
                    self.set_status("PC berechnet 3D-Modell ...\n(bitte warten)", n)

            response = send_to_pc(mode, deg, files, on_progress)
            if response != "OK":
                raise RuntimeError(response or "Keine Antwort vom PC")

            self.set_status("Fertig!\nDas Ergebnis liegt am PC im Ordner scans.")
        except Exception as e:
            self.set_status(f"Fehler:\n{e}")
        finally:
            self.root.after(0, self.show_done_button)

    # =======================================================================
    # Kalibriermodus
    # =======================================================================

    # --- Pins belegen / freigeben ------------------------------------------

    def enter_calibration(self):
        """Motor- und Laser-Pins werden nur im Kalibriermodus belegt."""
        if not self.hw_active:
            hw.hardware_start()
            self.camera_error = hw.camera_start()   # dauert ca. 1-2 Sekunden
            self.hw_active = True

    def leave_calibration(self):
        if self.hw_active:
            hw.hardware_stop()
            self.hw_active = False

    def set_busy(self, busy: bool):
        """Sperrt/entsperrt die Knöpfe, solange eine Aufnahme läuft."""
        state = "disabled" if busy else "normal"
        for widget in self.controls:
            widget.config(state=state)

    # --- Menü: was soll kalibriert werden? ---------------------------------

    def show_calib_menu(self):
        self.enter_calibration()
        self.clear()
        tk.Label(self.container, text="Kalibrierung", font=(FONT, 20),
                 bg=BG, fg="white").pack(pady=(10, 0))
        for text, command in [("Kamera", self.show_camera_page),
                              ("Laser", self.show_laser_select),
                              ("Drehteller", self.show_turntable_page)]:
            tk.Button(self.container, text=text, font=(FONT, 22, "bold"),
                      command=command).pack(expand=True, fill="both", padx=20, pady=5)
        tk.Button(self.container, text="Zurück", font=(FONT, 16),
                  command=self.show_start).pack(fill="x", padx=20, pady=(5, 15))

    def show_laser_select(self):
        self.clear()
        tk.Label(self.container, text="Welcher Laser?", font=(FONT, 20),
                 bg=BG, fg="white").pack(pady=(10, 0))
        for nr in (1, 2):
            tk.Button(self.container, text=f"Laser {nr}", font=(FONT, 22, "bold"),
                      command=lambda n=nr: self.show_laser_page(n)
                      ).pack(expand=True, fill="both", padx=20, pady=5)
        tk.Button(self.container, text="Zurück", font=(FONT, 16),
                  command=self.show_calib_menu).pack(fill="x", padx=20, pady=(5, 15))

    # --- Live-Vorschau -----------------------------------------------------

    @staticmethod
    def frame_to_photoimage(frame) -> tk.PhotoImage:
        """Macht aus dem Kamerabild (Zahlen-Array) ein Bild, das Tkinter anzeigen kann.
        Trick: Tkinter versteht das einfache PPM-Format direkt - Kopfzeile + Rohdaten,
        dafür braucht man keine extra Bibliothek."""
        height, width = frame.shape[:2]
        header = f"P6 {width} {height} 255\n".encode()
        return tk.PhotoImage(data=header + frame.tobytes(), format="PPM")

    def make_preview(self, parent) -> tk.Frame:
        """Erzeugt den schwarzen Vorschau-Kasten. Du musst ihn danach noch .pack()-en."""
        w, h = hw.PREVIEW_SIZE
        box = tk.Frame(parent, width=w, height=h, bg="black")
        box.pack_propagate(False)               # Kasten behält seine feste Größe
        label = tk.Label(box, bg="black", fg="#aaaaaa", font=(FONT, 11), wraplength=w - 20)
        label.pack(expand=True, fill="both")
        if self.camera_error:
            label.config(text=f"Keine Vorschau:\n{self.camera_error}")
        else:
            label.config(text="Vorschau startet ...")
            self.update_preview(label)
        return box

    def update_preview(self, label: tk.Label):
        """Holt ca. 10x pro Sekunde ein neues Bild. Hört von selbst auf, sobald die
        Seite gewechselt wird (dann existiert das Label nicht mehr)."""
        if not label.winfo_exists():
            return
        frame = hw.get_preview_frame()
        if frame is not None:
            label.image = self.frame_to_photoimage(frame)   # Referenz merken, sonst verschwindet das Bild
            label.config(image=label.image, text="")
        self.root.after(100, self.update_preview, label)

    # --- Foto-Seite (gemeinsam für Kamera und Laser) -----------------------

    def show_camera_page(self):
        self.build_photo_page("Kamera-Kalibrierung", laser_nr=None,
                              back=self.show_calib_menu)

    def show_laser_page(self, laser_nr: int):
        self.build_photo_page(f"Laser {laser_nr} kalibrieren", laser_nr=laser_nr,
                              back=self.show_laser_select)

    def build_photo_page(self, title: str, laser_nr: int | None, back):
        self.clear()
        self.laser_nr = laser_nr
        self.laser_on = False
        self.photo_back = back

        tk.Label(self.container, text=title, font=(FONT, 16),
                 bg=BG, fg="white").pack(pady=(6, 0))
        self.counter = tk.Label(self.container, font=(FONT, 12), bg=BG, fg="#aaaaaa")
        self.counter.pack()

        middle = tk.Frame(self.container, bg=BG)
        middle.pack(expand=True, fill="both", padx=10, pady=5)

        # Links: Live-Vorschau + Statuszeile
        left = tk.Frame(middle, bg=BG)
        left.pack(side="left")
        self.make_preview(left).pack()
        self.status = tk.Label(left, text="Bereit", font=(FONT, 12), bg=BG,
                               fg="white", wraplength=320)
        self.status.pack(pady=3)

        # Rechts: Knöpfe
        right = tk.Frame(middle, bg=BG)
        right.pack(side="left", expand=True, fill="both", padx=(8, 0))

        photo_btn = tk.Button(right, text="FOTO", font=(FONT, 22, "bold"),
                              bg=GREEN, fg="white", command=self.take_calib_photo)
        photo_btn.pack(expand=True, fill="both", pady=(0, 4))
        self.controls = [photo_btn]

        if laser_nr is not None:
            self.laser_btn = tk.Button(right, text="Laser: AUS", font=(FONT, 14),
                                       bg=GREY, fg="white", command=self.toggle_laser)
            self.laser_btn.pack(fill="x", pady=4, ipady=6)
            self.controls.append(self.laser_btn)

        back_btn = tk.Button(right, text="Zurück", font=(FONT, 14),
                             command=self.leave_photo_page)
        back_btn.pack(fill="x", pady=(4, 0), ipady=6)
        self.controls.append(back_btn)

        self.update_counter()

    def photo_folder(self) -> Path:
        """In welchen Ordner kommt das nächste Foto?"""
        if self.laser_nr is None:
            return hw.CALIB_BASE / "cameracalibration"
        sub = "mit_laser" if self.laser_on else "ohne_laser"
        return hw.CALIB_BASE / f"lasercalibration{self.laser_nr}" / sub

    def update_counter(self):
        if self.laser_nr is None:
            n = hw.count_photos(self.photo_folder())
            self.counter.config(text=f"Fotos bisher: {n}")
        else:
            base = hw.CALIB_BASE / f"lasercalibration{self.laser_nr}"
            ohne = hw.count_photos(base / "ohne_laser")
            mit = hw.count_photos(base / "mit_laser")
            self.counter.config(text=f"ohne Laser: {ohne}   |   mit Laser: {mit}")

    def toggle_laser(self):
        self.laser_on = not self.laser_on
        hw.laser_set(self.laser_nr, self.laser_on)
        if self.laser_on:
            self.laser_btn.config(text="Laser: AN", bg=RED)
        else:
            self.laser_btn.config(text="Laser: AUS", bg=GREY)

    def take_calib_photo(self):
        self.set_busy(True)
        self.set_status("Foto wird gemacht ...")
        # Eigener Thread, damit das Display währenddessen nicht einfriert
        threading.Thread(target=self.photo_worker, daemon=True).start()

    def photo_worker(self):
        try:
            path = hw.next_photo_path(self.photo_folder())
            hw.take_photo(path)
            self.set_status(f"Gespeichert:\n{path.parent.name}/{path.name}")
        except Exception as e:
            self.set_status(f"Fehler:\n{e}")
        finally:
            self.root.after(0, self.photo_done)

    def photo_done(self):
        self.set_busy(False)
        self.update_counter()

    def leave_photo_page(self):
        if self.laser_nr is not None:
            hw.laser_set(self.laser_nr, False)    # Laser immer ausschalten beim Verlassen
        self.photo_back()

    # --- Drehteller-Kalibrierung -------------------------------------------

    def show_turntable_page(self):
        self.clear()
        tk.Label(self.container, text="Drehteller-Kalibrierung", font=(FONT, 16),
                 bg=BG, fg="white").pack(pady=(6, 0))

        # Buttons zuerst packen (unten), dann Vorschau + Slider darüber
        buttons = tk.Frame(self.container, bg=BG)
        buttons.pack(side="bottom", fill="x", padx=15, pady=8)
        tk.Button(buttons, text="Zurück", font=(FONT, 16), height=1,
                  command=self.show_calib_menu).pack(side="left", expand=True, fill="x", padx=5)
        tk.Button(buttons, text="START", font=(FONT, 16, "bold"), height=1,
                  bg=GREEN, fg="white",
                  command=self.start_turntable).pack(side="left", expand=True, fill="x", padx=5)

        tk.Label(self.container, bg=BG, fg="#aaaaaa", font=(FONT, 11),
                 text="Brett ca. 60° schräg starten, in allen Fotos sichtbar"
                 ).pack(side="bottom")

        middle = tk.Frame(self.container, bg=BG)
        middle.pack(expand=True, fill="both", padx=10, pady=5)

        # Links: Live-Vorschau (zum Ausrichten des Bretts)
        self.make_preview(middle).pack(side="left")

        # Rechts: Schrittweite
        right = tk.Frame(middle, bg=BG)
        right.pack(side="left", expand=True, fill="both", padx=(8, 0))
        self.step = tk.IntVar(value=10)
        self.turn_info = tk.Label(right, font=(FONT, 12), bg=BG, fg="#aaaaaa",
                                  wraplength=130)
        # resolution=5 -> der Slider springt nur auf 10, 15, 20
        tk.Scale(right, from_=10, to=20, resolution=5, orient="horizontal",
                 variable=self.step, length=130, width=35, sliderlength=40,
                 font=(FONT, 14), bg=BG, fg="white", highlightthickness=0,
                 command=self.update_turn_info).pack(pady=(10, 5))
        self.turn_info.pack()
        self.update_turn_info()

    def update_turn_info(self, _=None):
        deg = self.step.get()
        n = hw.TURNTABLE_TOTAL_DEG // deg + 1
        self.turn_info.config(text=f"{deg}°-Schritte\n{n} Fotos\n(gesamt {deg * (n - 1)}°)")

    def start_turntable(self):
        deg = self.step.get()
        total = hw.TURNTABLE_TOTAL_DEG // deg + 1

        self.clear()
        self.status = tk.Label(self.container, text="Starte ...", font=(FONT, 18),
                               bg=BG, fg="white", wraplength=440)
        self.status.pack(expand=True)
        self.bar = ttk.Progressbar(self.container, length=420, maximum=total)
        self.bar.pack(pady=20)
        threading.Thread(target=self.turntable_worker, args=(deg, total), daemon=True).start()

    def turntable_worker(self, deg: int, total: int):
        try:
            folder = hw.prepare_turntable_folder()
            for i in range(total):
                angle = i * deg
                if i > 0:                                   # erstes Foto bei 0°, ohne Drehung
                    self.set_status(f"Drehe auf {angle}° ...", i)
                    hw.rotate_degrees(deg)
                    time.sleep(hw.SETTLE_TIME)              # Vibrationen abklingen lassen
                self.set_status(f"Foto {i + 1}/{total} bei {angle}° ...", i)
                # Dateiname mit laufender Nummer -> alphabetisch = Aufnahmereihenfolge
                hw.take_photo(folder / f"turntable_{i:03d}_{angle:05.1f}deg.jpg")
            self.set_status(f"Fertig!\n{total} Fotos in\n{folder.name}", total)
        except Exception as e:
            self.set_status(f"Fehler:\n{e}")
        finally:
            self.root.after(0, self.show_calib_back_button)

    def show_calib_back_button(self):
        tk.Button(self.container, text="Zurück", font=(FONT, 18), height=2,
                  command=self.show_calib_menu).pack(side="bottom", fill="x", padx=20, pady=15)


if __name__ == "__main__":
    root = tk.Tk()
    App(root)
    root.mainloop()
