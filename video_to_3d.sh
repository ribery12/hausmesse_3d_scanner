#!/usr/bin/env bash
#
# video_to_3d.sh
#
# Nimmt ein Video, extrahiert ~N Bilder (Standard: 120) und rekonstruiert
# daraus ein 3D-Modell mit COLMAP (Sparse + optional Dense/MVS + Mesh).
#
# Voraussetzungen: ffmpeg, ffprobe, colmap (im PATH)
#
# Nutzung:
#   ./video_to_3d.sh <input_video> <output_dir> [num_images] [--dense] [--gpu 0]
#
# Beispiele:
#   ./video_to_3d.sh mein_video.mp4 ./projekt1
#   ./video_to_3d.sh mein_video.mp4 ./projekt1 150 --dense
#
set -euo pipefail

# ---------- Argumente ----------
if [[ $# -lt 2 ]]; then
  echo "Nutzung: $0 <input_video> <output_dir> [num_images] [--dense] [--gpu <id>]"
  exit 1
fi

VIDEO="$1"
OUTDIR="$2"
shift 2

NUM_IMAGES=120
DENSE=false
GPU_INDEX="0"

# Falls das naechste Argument eine reine Zahl ist, ist es num_images
if [[ $# -ge 1 && "$1" =~ ^[0-9]+$ ]]; then
  NUM_IMAGES="$1"
  shift
fi

# Restliche Argumente durchgehen: --dense und --gpu <id>
while [[ $# -ge 1 ]]; do
  case "$1" in
    --dense)
      DENSE=true
      shift
      ;;
    --gpu)
      GPU_INDEX="${2:-0}"
      shift 2
      ;;
    *)
      echo "Unbekanntes Argument: $1"
      shift
      ;;
  esac
done

if [[ ! -f "$VIDEO" ]]; then
  echo "Fehler: Video '$VIDEO' nicht gefunden."
  exit 1
fi

command -v ffmpeg  >/dev/null || { echo "Fehler: ffmpeg nicht gefunden."; exit 1; }
command -v ffprobe >/dev/null || { echo "Fehler: ffprobe nicht gefunden."; exit 1; }
command -v colmap  >/dev/null || { echo "Fehler: colmap nicht gefunden."; exit 1; }

IMG_DIR="$OUTDIR/images"
DB_PATH="$OUTDIR/database.db"
SPARSE_DIR="$OUTDIR/sparse"
DENSE_DIR="$OUTDIR/dense"

mkdir -p "$IMG_DIR" "$SPARSE_DIR"

echo "=== 1/6: Videolaenge ermitteln ==="
DURATION=$(ffprobe -v error -show_entries format=duration \
  -of default=noprint_wrappers=1:nokey=1 "$VIDEO")

if [[ -z "$DURATION" ]]; then
  echo "Fehler: Videolaenge konnte nicht ermittelt werden."
  exit 1
fi

# Ziel-FPS berechnen: num_images gleichmaessig ueber die Videolaenge verteilt
FPS=$(python3 -c "print(max(${NUM_IMAGES} / ${DURATION}, 0.01))")

echo "Videolaenge: ${DURATION}s -> Ziel: ${NUM_IMAGES} Bilder -> Extraktions-FPS: ${FPS}"

echo "=== 2/6: Frames extrahieren ==="
ffmpeg -y -i "$VIDEO" -qscale:v 2 -vf "fps=${FPS}" \
  "$IMG_DIR/frame_%05d.jpg"

ACTUAL_COUNT=$(find "$IMG_DIR" -name "frame_*.jpg" | wc -l)
echo "Extrahierte Bilder: ${ACTUAL_COUNT}"

if [[ "$ACTUAL_COUNT" -lt 10 ]]; then
  echo "Warnung: Sehr wenige Bilder extrahiert. Pruefe Video/FPS-Berechnung."
fi

echo "=== 3/6: COLMAP Feature-Extraktion ==="
colmap feature_extractor \
  --database_path "$DB_PATH" \
  --image_path "$IMG_DIR" \
  --ImageReader.single_camera 1 \
  --FeatureExtraction.use_gpu 1 \
  --FeatureExtraction.gpu_index "$GPU_INDEX"

echo "=== 4/6: COLMAP Feature-Matching ==="
colmap exhaustive_matcher \
  --database_path "$DB_PATH" \
  --FeatureMatching.use_gpu 1 \
  --FeatureMatching.gpu_index "$GPU_INDEX"

echo "=== 5/6: Sparse-Rekonstruktion (Structure-from-Motion) ==="
colmap mapper \
  --database_path "$DB_PATH" \
  --image_path "$IMG_DIR" \
  --output_path "$SPARSE_DIR"

if [[ ! -d "$SPARSE_DIR/0" ]]; then
  echo "Fehler: Sparse-Rekonstruktion fehlgeschlagen (kein Modell erzeugt)."
  echo "Tipp: Mehr Ueberlappung zwischen Frames, gleichmaessigere Beleuchtung,"
  echo "      mehr Textur/Struktur in der Szene, oder Anzahl Bilder anpassen."
  exit 1
fi

echo "Sparse-Modell erstellt in: $SPARSE_DIR/0"

if [[ "$DENSE" == "true" ]]; then
  echo "=== 6/6: Dense-Rekonstruktion (MVS) + Mesh ==="
  mkdir -p "$DENSE_DIR"

  colmap image_undistorter \
    --image_path "$IMG_DIR" \
    --input_path "$SPARSE_DIR/0" \
    --output_path "$DENSE_DIR" \
    --output_type COLMAP

  colmap patch_match_stereo \
    --workspace_path "$DENSE_DIR" \
    --workspace_format COLMAP \
    --PatchMatchStereo.gpu_index "$GPU_INDEX"

  colmap stereo_fusion \
    --workspace_path "$DENSE_DIR" \
    --workspace_format COLMAP \
    --input_type geometric \
    --output_path "$DENSE_DIR/fused.ply"

  colmap poisson_mesher \
    --input_path "$DENSE_DIR/fused.ply" \
    --output_path "$DENSE_DIR/meshed-poisson.ply"

  echo "Dense-Punktwolke: $DENSE_DIR/fused.ply"
  echo "Mesh:             $DENSE_DIR/meshed-poisson.ply"
else
  echo "Hinweis: Nur Sparse-Rekonstruktion durchgefuehrt."
  echo "Fuer eine dichte Punktwolke/Mesh das Skript mit '--dense' aufrufen."
fi

echo ""
echo "=== Fertig ==="
echo "Bilder:          $IMG_DIR"
echo "Sparse-Modell:   $SPARSE_DIR/0"
if [[ "$DENSE" == "true" ]]; then
  echo "Dense-Ergebnis:  $DENSE_DIR"
fi
