# Turntable 3D Scanner – Open House Project

[🇩🇪 Deutsch](README.md) · 🇬🇧 English

An object sits on a motorised turntable. A Raspberry Pi rotates the plate step by step and photographs the object from all sides. The photos are sent over a network cable to a PC, which computes a 3D model (`.ply` / `.stl`) from them.

Visitors choose between three methods on the touch display:

| Method | Principle | Result |
|---|---|---|
| **RealityScan** (photogrammetry) | Normal photos from many angles, RealityScan reconstructs the model | Textured model, presented as a rotating scene in Blender |
| **Laser scan** (laser triangulation) | Two red line lasers draw a line on the object; the 3D shape is computed from where the line appears in the image | Point cloud → mesh (`model.stl`), preview in an Open3D window |
| **Both** | Laser scan first, then RealityScan | both results |

## Contents

1. [System overview](#system-overview)
2. [Repository structure](#repository-structure)
3. [Hardware](#hardware)
4. [Quick start](#quick-start)
5. [Raspberry Pi installation](#raspberry-pi-installation)
6. [PC installation](#pc-installation)
7. [Calibration](#calibration-laser-scan-only)
8. [Operation](#operation)
9. [Configuration](#configuration)
10. [How it works](#how-it-works)
11. [Troubleshooting](#troubleshooting)
12. [Known issues](#known-issues--open-points)

---

## System overview

```mermaid
flowchart LR
    subgraph Pi["Raspberry Pi 5"]
        GUI["raspi_gui.py<br/>display"] --> SCAN["Scan scripts<br/>motor, camera, laser"]
        SCAN --> SEND["Send photos<br/>TCP 5050"]
    end
    subgraph PC["PC (Windows)"]
        RECV["pc_receiver.py"] --> LASER["Laser pipeline<br/>point cloud → mesh"]
        RECV --> RS["RealityScan pipeline<br/>RealityScan → Blender"]
        CAL[("Calibration data<br/>.npz")] --> LASER
    end
    SEND -- "network cable" --> RECV
    RECV -. "OK / ERR" .-> GUI
```

**What happens during a scan:**

1. On the touch display tap **SCAN START**, then choose the scan type and the angle step (1–10°).
2. The Pi deletes old photos and starts the matching scan script: photo at 0°, then repeatedly *rotate → wait 0.5 s → photo* until 360° is reached.
3. The Pi sends all photos via TCP to `pc_receiver.py` on the PC.
4. The PC stores the photos in `scans/scan_<date_time>/` and starts the matching pipeline.
5. The PC replies `OK` or `ERR:<message>`, and the display shows the result.

---

## Repository structure

```
final_everything/
├── Raspi_scripts/                  → goes onto the Raspberry Pi (/home/hausmesse/)
│   ├── raspi_gui.py                  Touch interface (entry point on the Pi)
│   ├── calib_hardware.py             Hardware functions for the calibration mode (imported by the GUI)
│   ├── stepmotor_with_new_cam.py     Scan for RealityScan (photos without laser)
│   ├── stepmotor_two_lasers.py       Scan for laser scan (one photo per laser and position)
│   └── turntable_calibrate.py        Turntable calibration photos via command line (alternative to the GUI)
│
├── laserscan_scripts/              → goes onto the PC (folder "scanner/")
│   ├── pc_receiver.py                Receives photos from the Pi, starts the pipelines (entry point on the PC)
│   ├── pc_pipeline_two_lasers.py     Laser pipeline: 2× point cloud → merge → mesh
│   ├── scan_to_pointcloud.py         Laser photos → 3D point cloud
│   ├── 05_pointcloud_to_mesh.py      Point cloud → triangle mesh (Poisson)
│   ├── calibrate_camera_with_pictureerror.py   Camera calibration (with per-image error)
│   ├── calibrate_laser_plane.py      Laser plane calibration
│   ├── calibrate_turntable_axis.py   Rotation axis calibration
│   ├── merge_scans.py                Extra tool: merge two scans of the same object
│   └── *.npz                         Our calibration data (belongs in calibration/, see below)
│
├── RealityScan Pipelines/          → goes onto the PC (e.g. V:\Hausmesse\PipelineV5\)
│   ├── run_pipeline_v5.ps1           Runs RealityScan from the command line + starts Blender
│   └── setup_turntable.py            Blender script: centre model, camera/light, 360° animation
│
└── scans/                          Output folder (filled automatically)
```

---

## Hardware

| Part | Note |
|---|---|
| Raspberry Pi 5 | Needs `rpi-lgpio` instead of `RPi.GPIO` (see installation) |
| Raspberry Pi Camera Module 3 | 12 MP, 76°, autofocus; resolution used in this project: 4608 × 2592 |
| Joy-IT RB-TFT3.5 (3.5" touch display) | GUI is designed for roughly 480 × 320 pixels |
| Stepper motor 28BYJ-48 + ULN2003 driver board | 5 V, 4 input pins |
| 2 × red line laser | 650 nm, 5 mW, 3 V operating voltage, laser class 1 |
| 2 × transistor (S8050) + base resistor (1 kΩ) | Switches one laser each, since a GPIO pin cannot supply enough current |
| Turntable with self-designed ring gear (internal teeth) | Driven by the motor through a pinion |
| Power supply | Pi 5: USB-C, 5 V / 5 A (we use 45 W). A weak supply makes lasers and motor flicker |
| Network cable | Direct connection Pi ↔ PC |
| Calibration chessboard | Flat and rigid (glued on wood/aluminium). Ours has **9 × 6 inner corners, 24.285 mm squares**. Template: [OpenCV chessboard](https://github.com/kyle-bersani/opencv-examples/blob/master/CalibrationByChessboard/chessboard-to-print.pdf) |
| Windows PC | For RealityScan and Blender. The laser pipeline runs with Python on other systems too |

### Wiring (BCM numbering = GPIO number, not physical pin number)

| Function | GPIO (BCM) | Pin | Target |
|---|---|---|---|
| Motor IN1 | GPIO 5 | 29 | ULN2003 IN1 |
| Motor IN2 | GPIO 6 | 31 | ULN2003 IN2 |
| Motor IN3 | GPIO 12 | 32 | ULN2003 IN3 |
| Motor IN4 | GPIO 13 | 33 | ULN2003 IN4 |
| Laser 1 | GPIO 16 | 36 | Base of transistor 1 (via 1 kΩ), HIGH = laser on |
| Laser 2 | GPIO 20 | 38 | Base of transistor 2 (via 1 kΩ), HIGH = laser on |

Motor (5 V) and lasers (3.3 V, switched by the transistors) share ground (GND) with the Pi.

> The pins are hard-coded in `calib_hardware.py`, `stepmotor_with_new_cam.py`, `stepmotor_two_lasers.py` and `turntable_calibrate.py`. If you change them, update **all four** files.

### Mechanics

- **`STEPS_PER_REVOLUTION = 15838`**: half-steps for **one full turn of the plate** (motor ≈ 4076 half-steps × pinion/ring gear ratio). If your gear ratio differs, measure again: mark the plate, run one revolution, adjust the value until the mark ends up exactly at the start. The value appears in all four Pi scripts.
- **The setup must be rigid:** after calibration, camera, lasers and turntable must not move relative to each other, otherwise the calibration is no longer valid.
- Align both lasers so their lines run vertically across the object and are clearly visible from the camera (offset sideways from the camera so triangulation is possible).
- TODO: add distances/angles of our setup and a photo of the build.

---

## Quick start

Short version. Details are in the following chapters.

1. **Network:** connect Pi and PC with a cable and assign static IPs (PC `10.0.0.1`, Pi `10.0.0.2`, netmask `255.255.255.0`).
2. **Pi:** install dependencies, copy `Raspi_scripts/*` to `/home/hausmesse/`.
3. **PC:** install the Python packages, create the `scanner/` folder, open Windows Firewall for port 5050.
4. **Calibrate** (once, then only when the setup was moved): camera → laser planes → rotation axis. Put the resulting `.npz` files into `scanner/calibration/`.
5. **Run:** first `python pc_receiver.py` on the PC, then `python3 raspi_gui.py` on the Pi.

---

## Raspberry Pi installation

Prerequisite: Raspberry Pi OS (Bookworm or newer, with desktop), user **`hausmesse`** (the scripts expect paths under `/home/hausmesse/`).

1. Install packages:
   ```bash
   sudo apt update
   sudo apt install python3-rpi-lgpio python3-picamera2 python3-tk
   ```
   `rpicam-still` is already included in Raspberry Pi OS. Test: `rpicam-still -o test.jpg`
2. Copy all files from `Raspi_scripts/` **directly** to `/home/hausmesse/` (no subfolders; `raspi_gui.py` expects the other scripts there).
3. Check in `raspi_gui.py`:
   ```python
   PC_HOST = "10.0.0.1"   # IP of the PC
   PC_PORT = 5050
   ```
4. Start:
   ```bash
   cd /home/hausmesse
   python3 raspi_gui.py
   ```
5. For calibration: enable SSH on the Pi so the calibration photos can be fetched to the PC via SCP.

---

## PC installation

### Laser scan + receiver (Python)

1. Python 3.10 or newer (Open3D does not always support the very latest version; if in doubt use 3.11 or 3.12).
2. Packages:
   ```bash
   pip install numpy opencv-python scipy open3d
   ```
   | Package | Used for |
   |---|---|
   | `numpy`, `opencv-python` | Image processing, calibration, triangulation |
   | `scipy` | Rotation axis calibration (`calibrate_turntable_axis.py`) |
   | `open3d` | Mesh generation, preview, `merge_scans.py` |
3. Create the folder. **Important:** the `.npz` files must be in the `calibration/` subfolder:
   ```
   scanner/
   ├── pc_receiver.py
   ├── pc_pipeline_two_lasers.py
   ├── scan_to_pointcloud.py
   ├── 05_pointcloud_to_mesh.py
   ├── calibrate_*.py, merge_scans.py
   ├── calibration/
   │   ├── camera_calibration.npz
   │   ├── laser_plane_1.npz
   │   ├── laser_plane_2.npz
   │   └── turntable_axis.npz
   └── scans/                     (created automatically)
   ```
4. Open Windows Firewall for the receiver (PowerShell as administrator):
   ```powershell
   New-NetFirewallRule -DisplayName "3D-Scanner Empfang" -Direction Inbound -Protocol TCP -LocalPort 5050 -Action Allow
   ```

### RealityScan + Blender (only for "RealityScan" / "Both")

1. Install **RealityScan** (Epic Games), we use version 2.2.
2. Install **Blender**, we use version 5.2.
3. Copy the contents of `RealityScan Pipelines/` to `V:\Hausmesse\PipelineV5\` (or another folder; then adjust the paths).
4. Put **`export_settings.xml`** into the same folder. ⚠ This file is **not in the repo**. It holds RealityScan's export settings and is saved when you export a model in RealityScan. TODO: add the file to the repo.
5. Adjust the paths at the top of `run_pipeline_v5.ps1`:
   ```powershell
   $BaseDir       = "V:\Hausmesse\PipelineV5"
   $RC_Exe        = "V:\Epic Games\RealityScan_2.2\RealityScan.exe"
   $BlenderExe    = "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe"
   $BlenderScript = "V:\Hausmesse\PipelineV5\setup_turntable.py"
   $XmlSettings   = "V:\Hausmesse\PipelineV5\export_settings.xml"
   ```
   The script aborts if one of these files is missing.
6. Enter the path to the PowerShell script in `pc_receiver.py` (otherwise "RealityScan" reports an error):
   ```python
   REALITYSCAN_SCRIPT = r"V:\Hausmesse\PipelineV5\run_pipeline_v5.ps1"
   ```

---

## Calibration (laser scan only)

The laser scan needs three calibrations. They must be done **in this order** (laser plane and rotation axis need the camera calibration) and **repeated** whenever camera, lasers or plate were moved.

| # | What | Why |
|---|---|---|
| 1 | Camera | Focal length, image centre, lens distortion, so a pixel can be turned into a viewing ray |
| 2 | Laser plane 1 and 2 | Position of the two laser fans in space, so viewing ray ∩ laser plane gives a 3D point |
| 3 | Turntable axis | Position of the rotation axis, so the points of all photos are rotated back correctly |

> The calibration is only valid for the resolution 4608 × 2592. If you change the resolution in the scan scripts, calibrate again.

### Taking the photos (Pi display → "Kalibrierung")

All calibration pages show a live preview so you can see whether the chessboard is fully in the frame.

**Camera** (`/home/hausmesse/cameracalibration/`):
- Hold the chessboard in front of the camera at different positions, distances and tilts, pressing **FOTO** each time.
- At least 10, preferably 15–25 photos. The board must be completely in the frame and in focus.

**Laser 1 / Laser 2** (`/home/hausmesse/lasercalibration1/` or `…2/`, each with `ohne_laser/` and `mit_laser/`):
For every board position:
1. Place the board so the laser line runs across it.
2. Laser **AUS** (off) → **FOTO** (saved to `ohne_laser/`).
3. Laser **AN** (on) → **FOTO** (saved to `mit_laser/`).
4. Move the board to the next position (different distance, different tilt).

Photos are numbered per folder (`foto_001.jpg`, …). To keep the pairs matched, always follow *off → on* and do not move the board between the two photos. At least 3 pairs, better 10+ (we used 13).

**Turntable** (`/home/hausmesse/turntablecalibration/`):
- Fix the chessboard on the plate, about 60° tilted towards the camera, so it is visible in all photos.
- Choose a step of **10°** → **START**. The plate automatically turns 120° in 13 steps.
- Old photos are not deleted but renamed to `turntablecalibration_alt_<timestamp>`.

### Getting the photos to the PC

Calibration photos are **not** transferred automatically. On the PC, e.g. via SCP:
```powershell
mkdir kalibfotos
scp -r hausmesse@10.0.0.2:/home/hausmesse/cameracalibration     kalibfotos\
scp -r hausmesse@10.0.0.2:/home/hausmesse/lasercalibration1     kalibfotos\
scp -r hausmesse@10.0.0.2:/home/hausmesse/lasercalibration2     kalibfotos\
scp -r hausmesse@10.0.0.2:/home/hausmesse/turntablecalibration  kalibfotos\
```

### Evaluating (inside the `scanner/` folder)

`--cols` / `--rows` = **inner** corners of the chessboard (ours: 9 × 6), `--square-size` = square size in mm (24.285).

```powershell
# 1. Camera
python calibrate_camera_with_pictureerror.py kalibfotos\cameracalibration --cols 9 --rows 6 --square-size 24.285 --out calibration\camera_calibration.npz

# 2. Laser planes
python calibrate_laser_plane.py --board-dir kalibfotos\lasercalibration1\ohne_laser --laser-dir kalibfotos\lasercalibration1\mit_laser --calib calibration\camera_calibration.npz --cols 9 --rows 6 --square-size 24.285 --out calibration\laser_plane_1.npz
python calibrate_laser_plane.py --board-dir kalibfotos\lasercalibration2\ohne_laser --laser-dir kalibfotos\lasercalibration2\mit_laser --calib calibration\camera_calibration.npz --cols 9 --rows 6 --square-size 24.285 --out calibration\laser_plane_2.npz

# 3. Rotation axis (--step-degrees = the step used when the photos were taken!)
python calibrate_turntable_axis.py --images-dir kalibfotos\turntablecalibration --calib calibration\camera_calibration.npz --cols 9 --rows 6 --square-size 24.285 --step-degrees 10 --out calibration\turntable_axis.npz
```

### Checking quality

| Calibration | Metric | Guideline | Our result |
|---|---|---|---|
| Camera | Mean re-projection error | < 0.5 px very good, < 1 px ok | 0.54 px |
| Laser plane 1 | Mean distance of points to the plane | as close to 0 as possible | 0.19 mm (13 pairs) |
| Laser plane 2 | same | as close to 0 as possible | 0.23 mm (13 pairs) |
| Rotation axis | Mean point error | as close to 0 as possible | radius 77.8 mm, 13 images |

The scripts list the errors **per image** and flag outliers. Remove those images from the folder and run the script again; this often improves the result a lot.

> The values above come from an earlier calibration and should be updated after the next one.

---

## Operation

### Start (mind the order)

1. **PC:** start the receiver and keep the window open:
   ```powershell
   cd scanner
   python pc_receiver.py
   ```
   Output: `Warte auf den Raspberry Pi (Port 5050) ...`
   ⚠ Do not run `pc_listener.ps1` at the same time, both use port 5050.
2. **Pi:** `python3 raspi_gui.py` (unless started automatically).

### Using the display

1. **SCAN START**
2. Scan type: **RealityScan**, **Laserscan** or **Beides** (both)
3. Angle step via slider (1–10°). Below it you see how many photos will be taken.
4. **LOS** (go) → progress bar: capture → sending → "PC berechnet 3D-Modell"
5. "Fertig!" or an error message → **Neuer Scan**

### Number of photos

Positions = 360 ÷ angle + 1. RealityScan takes 1 photo per position, laser scan 2, both 3.

| Angle | RealityScan | Laser scan | Both |
|---|---|---|---|
| 2° | 181 | 362 | 543 |
| 4° | 91 | 182 | 273 |
| 6° | 61 | 122 | 183 |
| 8° | 46 | 92 | 138 |
| 10° | 37 | 74 | 111 |

Recommendation: use angles that divide 360° without remainder (see [Known issues](#known-issues--open-points)).

### Capture duration (rough estimate)

About 3 s per photo (the camera restarts every time), plus 0.5 s pause and rotation time.

| Angle | RealityScan | Laser scan |
|---|---|---|
| 4° | ~6 min | ~11 min |
| 10° | ~2.5 min | ~4.5 min |

Transfer and computation on the PC come on top.

### Where are the results?

| Scan type | Folder | Files |
|---|---|---|
| Laser scan | `scanner/scans/scan_<date_time>/` | `laser1/`, `laser2/`, `pointcloud_laser1.ply`, `pointcloud_laser2.ply`, `pointcloud.ply`, **`model.ply`**, **`model.stl`** |
| RealityScan | `V:\Hausmesse\PipelineV5\Scan_XXX\` | `01_Raw_Images/`, `02_RC_Project/scan_project.rcproj`, `03_Meshes_Intermediate/model_raw.stl` + **`model_final.ply`**, `scan_log.txt` |

Laser scan: the model then opens automatically in an Open3D window. RealityScan: Blender opens and rotates the model.

---

## Configuration

| Setting | File | Variable | Default |
|---|---|---|---|
| IP / port of the PC | `raspi_gui.py` | `PC_HOST`, `PC_PORT` | `10.0.0.1`, `5050` |
| Receiver port | `pc_receiver.py` | `PORT` | `5050` |
| Angle slider range | `raspi_gui.py` | `MIN_DEG`, `MAX_DEG`, `DEFAULT_DEG` | 1, 10, 5 |
| Motor speed | Pi scripts | `STEP_DELAY` | 0.0015 s per half-step |
| Pause before photo | Pi scripts | `SETTLE_TIME` | 0.5 s |
| Wait after laser on | `stepmotor_two_lasers.py` | `LASER_ON_TIME` | 0.3 s |
| Half-steps per plate revolution | Pi scripts | `STEPS_PER_REVOLUTION` | 15838 |
| Angle range of turntable calibration | `calib_hardware.py` | `TURNTABLE_TOTAL_DEG` | 120° |
| Path to RealityScan pipeline | `pc_receiver.py` | `REALITYSCAN_SCRIPT` | `None` (must be set) |
| Result window for laser scan | `pc_pipeline_two_lasers.py` | `SHOW_RESULT` | `True` |
| Extra point cloud options | `pc_pipeline_two_lasers.py` | `EXTRA_POINTCLOUD_ARGS` | `["--align-to-z"]` |
| Mesh detail | `05_pointcloud_to_mesh.py` | `VOXEL_SIZE`, `POISSON_DEPTH` | 0.5 mm, 8 |
| Red laser line detection | `scan_to_pointcloud.py` | `--sat-min`, `--val-min`, `--min-brightness` | 80, 60, 30 |

---

## How it works

### Raspberry Pi

- **`raspi_gui.py`** starts the scan scripts as subprocesses and reads their output. Every line containing `-> Foto` advances the progress bar. The scan runs in its own thread so the display does not freeze.
- **Motor:** the 28BYJ-48 is driven in half-step mode (8 coil states, alternating one and two coils on). After each move the coils are switched off so nothing gets hot.
- **Camera:** the scan scripts use `rpicam-still` with a 2 s warm-up (exposure, white balance and autofocus settle). The calibration mode uses `picamera2` to allow a live preview.
- **Laser scan:** at each position only **one** laser is on at a time (laser 1 on → photo → off, laser 2 on → photo → off), so the lines can be told apart clearly.
- **File names** like `scan_007_035.0deg.jpg`: the three-digit number makes alphabetical order equal capture order. The processing relies on that.

### Transfer Pi → PC

A simple custom protocol over TCP (no SSH needed):

1. One line of JSON: scan type, angle, list of all files with name and size in bytes.
2. Then all files as raw data, one after another. From the known sizes the receiver knows where one file ends.
3. After computing, the PC replies `OK` or `ERR:<message>` (timeout on the Pi: 30 min).

The receiver validates file names so nothing can be written outside the scan folder.

### Laser scan processing (per photo)

1. **Undistort** using the camera calibration.
2. **Find the laser line:** HSV colour mask for red, then per image row the brightness-weighted centroid of each red segment (more precise than one pixel). Several separate segments in one row (e.g. mug body and handle) produce several points.
3. **Triangulation:** each line point gives a viewing ray from the camera. Its intersection with the calibrated laser plane is the 3D point on the object.
4. **Rotate back:** photo no. *i* was taken at *i* × angle. The points are rotated back by that angle around the rotation axis, so all photos end up in the same coordinate system.
5. Both laser point clouds are merged and aligned to the Z axis (`--align-to-z`).
6. **Mesh:** downsample, remove outliers, orient normals outwards, Poisson reconstruction, remove weakly supported surfaces (lowest 2 % density).

### RealityScan pipeline

`run_pipeline_v5.ps1` creates a new `Scan_XXX` folder, copies the photos into it and calls RealityScan from the command line (`-addFolder`, `-align`, `-calculateNormalModel`, export as STL and PLY). Then Blender starts with `setup_turntable.py`: the model is centred, camera and light are placed to match the model size, and the model turns once around itself over 250 frames.

### Extra tool: `merge_scans.py`

Merges two point clouds of the same object, e.g. scanned once upright and once lying on its side to capture top and bottom. Coarse alignment via shape features (FPFH + RANSAC), fine alignment via ICP.
```bash
python merge_scans.py scan1.ply scan2.ply --out merged.ply
```

---

## Troubleshooting

| Problem | Possible cause / fix |
|---|---|
| Display: "Fehler: [Errno 111] Connection refused" / timeout | `pc_receiver.py` not running, wrong IP, cable, Windows Firewall (port 5050) |
| Display: "ERR: RealityScan ist am PC nicht eingerichtet" | Set `REALITYSCAN_SCRIPT` in `pc_receiver.py` |
| Laser scan aborts, `.npz` not found | Calibration files are not in `scanner/calibration/` |
| `ModuleNotFoundError: RPi` / GPIO error on the Pi 5 | `sudo apt install python3-rpi-lgpio` |
| Calibration mode: "Keine Vorschau: picamera2 fehlt" | `sudo apt install python3-picamera2`. Photos still work, just without preview |
| Camera "busy" / photo fails | Another program is using the camera (only one at a time) |
| Laser flickers or turns off while the motor runs | Power supply too weak, or laser not switched via transistor |
| Laser scan: few or no points detected | Room too bright, laser too weak → lower `--sat-min` / `--val-min` / `--min-brightness`; check the laser photos |
| Laser line overexposed, point cloud "smeared" | A shorter exposure time clearly improved our point cloud (e.g. add `--shutter` in `take_photo()` of the scan scripts) |
| Many stray points (floor, plate, background) | Dark, matte background; use `--max-radius` / `--min-height` in `scan_to_pointcloud.py` |
| Model mirrored or twisted | `--invert-rotation` or `--mirror` in `EXTRA_POINTCLOUD_ARGS` (`pc_pipeline_two_lasers.py`) |
| Point cloud of one laser is offset from the other | Calibration of that laser outdated or inaccurate → recalibrate the laser plane |
| Model has a seam / doubled edges | Calibration outdated (setup moved) or motor angle error (see below) |
| RealityScan produces no PLY | Alignment failed: open the `.rcproj` in RealityScan and check camera positions; more photos (smaller angle), more structure/texture on the object |
| Calibration script: "Schachbrett nicht erkannt" | Board blurry, cut off, reflective, or wrong `--cols`/`--rows` (inner corners: 9 × 6) |

---

## Known issues / open points

- **Angle rounding:** the motor can only do whole half-steps (`STEPS_PER_REVOLUTION × angle / 360`, rounded), while the processing uses the exact angle. For angles that do not divide 360° evenly (e.g. 7°), part of the revolution is missing at the end, and small rounding errors add up across photos. So use angles like 2, 4, 5, 6, 8, 10.
- **Last photo:** at 360° the plate is back at the start position, so the last photo duplicates the first.
- **Calibration is sensitive:** if camera, lasers or plate are moved even slightly, recalibrate.
- **Calibration photos** have to be fetched from the Pi manually via SCP.
- **`export_settings.xml`** is missing from the repo (see PC installation).
- **`REALITYSCAN_SCRIPT`** is `None` by default and must be set before the first RealityScan run.
- TODO: set up GUI autostart on boot and describe it here.
- TODO: add a photo and dimensions of the build.
