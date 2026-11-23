#!/usr/bin/env python3
"""
Erzeugt automatisch eine dynamische Hintergrund-Maske fuer RealityScan,
indem die aufgeklebten runden Marker ueber mehrere Scan-Fotos erkannt,
eine Ellipse um den Drehteller gefittet und nach oben eine Kuppel (+X)
fuer hoehere Objekte ergaenzt wird.

Aufruf:
    python generate_dynamic_mask.py <images_dir> <output_mask_png>
           [--top-extend 0.75] [--margin 1.06] [--preview <preview_jpg>]
"""

import argparse
import glob
import os
import sys
import cv2
import numpy as np


def detect_markers_in_image(img_bgr, work_width=1024):
    """Findet die weissen Marker-Aufkleber mit dunklem Innenring in einem Bild."""
    orig_h, orig_w = img_bgr.shape[:2]
    scale = work_width / float(orig_w)
    sw = work_width
    sh = int(round(orig_h * scale))
    small = cv2.resize(img_bgr, (sw, sh), interpolation=cv2.INTER_AREA)
    img_area = sw * sh

    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    v = hsv[:, :, 2]
    s = hsv[:, :, 1]

    found_centers = []
    found_hulls = []

    # Zwei Helligkeitsstufen, um sowohl dunklere hintere als auch helle vordere Marker zu treffen
    for pct in (88, 93):
        v_thresh = max(140, min(215, int(np.percentile(v, pct))))
        white_mask = ((v >= v_thresh) & (s <= 65)).astype(np.uint8) * 255
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
        white_mask = cv2.morphologyEx(white_mask, cv2.MORPH_OPEN, kernel)

        contours, _ = cv2.findContours(white_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for c in contours:
            area = cv2.contourArea(c)
            if not (img_area * 0.0018 <= area <= img_area * 0.020):
                continue

            x, y, bw, bh = cv2.boundingRect(c)
            ar = bw / float(bh)
            if not (0.50 <= ar <= 2.60):
                continue

            hull = cv2.convexHull(c)
            hull_area = cv2.contourArea(hull)
            if area / max(hull_area, 1.0) < 0.72:
                continue

            # Marker sind perspektivisch verzerrte Quadrate
            rect = cv2.minAreaRect(hull)
            rect_area = rect[1][0] * rect[1][1]
            if rect_area <= 0 or (hull_area / rect_area) < 0.68:
                continue

            # Inneres der Marker-Flaeche pruefen (weisser Hintergrund + dunkler Ring + farblos)
            roi_gray = gray[y:y + bh, x:x + bw]
            roi_mask = np.zeros((bh, bw), dtype=np.uint8)
            cv2.drawContours(roi_mask, [hull - [x, y]], -1, 255, -1)
            ek = max(3, int(round(min(bw, bh) * 0.08)) | 1)
            inner_mask = cv2.erode(roi_mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (ek, ek)))
            inner_px = roi_gray[inner_mask == 255]
            if len(inner_px) < 40:
                continue

            p90 = float(np.percentile(inner_px, 90))
            p15 = float(np.percentile(inner_px, 15))
            contrast = p90 - p15
            if p90 < 175 or contrast < 40:
                continue

            dark_thresh = p90 - max(32.0, contrast * 0.45)
            dark_ratio = float((inner_px < dark_thresh).mean())
            if not (0.10 <= dark_ratio <= 0.62):
                continue

            # Farbige Objekte (z. B. gelbe Figur, blauer Schmetterling) ausschliessen
            roi_sat = s[y:y + bh, x:x + bw][inner_mask == 255]
            if float(np.percentile(roi_sat, 85)) > 55:
                continue

            M = cv2.moments(hull)
            if M["m00"] <= 0:
                continue
            cx = M["m10"] / M["m00"]
            cy = M["m01"] / M["m00"]

            # Duplikate zwischen beiden Schwellenwerten entfernen
            if any(np.hypot(cx - ox, cy - oy) < 25.0 for ox, oy in found_centers):
                continue

            found_centers.append((cx, cy))
            found_hulls.append(hull.reshape(-1, 2))

    return found_centers, found_hulls, (sw, sh), (orig_w, orig_h)


def fit_ellipse_normalized(points):
    """Fittet eine Ellipse und gibt (cx, cy, rx, ry, angle_deg) mit rx >= ry zurueck."""
    ell = cv2.fitEllipse(points.astype(np.float32))
    (cx, cy), (d1, d2), angle = ell
    if d1 < d2:
        rx, ry = d2 / 2.0, d1 / 2.0
        angle = angle - 90.0
    else:
        rx, ry = d1 / 2.0, d2 / 2.0
    while angle > 45.0:
        angle -= 180.0
    while angle < -45.0:
        angle += 180.0
    return float(cx), float(cy), float(rx), float(ry), float(angle)


def normalized_radii(pts, cx, cy, rx, ry, angle_deg):
    th = np.deg2rad(angle_deg)
    dx = pts[:, 0] - cx
    dy = pts[:, 1] - cy
    xr = dx * np.cos(th) + dy * np.sin(th)
    yr = -dx * np.sin(th) + dy * np.cos(th)
    return np.sqrt((xr / max(rx, 1.0)) ** 2 + (yr / max(ry, 1.0)) ** 2)


def generate_mask(images_dir, output_mask_path, top_extend=0.75, margin=1.06,
                  dome_width_ratio=0.74, max_samples=12, preview_path=None):
    jpgs = sorted(glob.glob(os.path.join(images_dir, "*.jpg")))
    if not jpgs:
        raise RuntimeError(f"Keine .jpg-Bilder in '{images_dir}' gefunden.")

    # Gleichmaessig ueber die gesamte 360-Grad-Drehung sampeln
    if len(jpgs) > max_samples:
        idxs = np.linspace(0, len(jpgs) - 1, max_samples, dtype=int)
        sample_paths = [jpgs[i] for i in idxs]
    else:
        sample_paths = jpgs

    all_centers = []
    all_hulls = []
    sw, sh = 1024, 576
    orig_w, orig_h = 4608, 2592
    first_img = None

    for p in sample_paths:
        img = cv2.imread(p)
        if img is None:
            continue
        if first_img is None:
            first_img = img
        centers, hulls, (sw, sh), (orig_w, orig_h) = detect_markers_in_image(img)
        all_centers.extend(centers)
        all_hulls.extend(hulls)

    if len(all_centers) < 5:
        raise RuntimeError(
            f"Zu wenige Marker erkannt ({len(all_centers)} ueber {len(sample_paths)} Bilder). "
            "Mindestens 5 fuer Ellipsen-Fit benoetigt."
        )

    centers_arr = np.array(all_centers, dtype=np.float32)

    # Pass 1: Grober Ellipsen-Fit ueber alle Kandidaten
    cx, cy, rx_c, ry_c, angle = fit_ellipse_normalized(centers_arr)

    # Pass 2: Ausreisser im Inneren (z. B. weisse Objekte in Tellermitte) oder aussen entfernen
    r_c = normalized_radii(centers_arr, cx, cy, rx_c, ry_c, angle)
    inliers = (r_c >= 0.72) & (r_c <= 1.28)
    if int(inliers.sum()) >= 5:
        kept_centers = centers_arr[inliers]
        kept_hulls = [h for h, keep in zip(all_hulls, inliers) if keep]
        cx, cy, rx_c, ry_c, angle = fit_ellipse_normalized(kept_centers)
    else:
        kept_centers = centers_arr
        kept_hulls = all_hulls

    # Aeussersten Rand aller Marker-Ecken berechnen + Sicherheitsrand (margin)
    hull_pts = np.vstack(kept_hulls).astype(np.float32)
    r_hulls = normalized_radii(hull_pts, cx, cy, rx_c, ry_c, angle)
    outer_factor = float(np.percentile(r_hulls, 99.5)) * margin

    rx_plate = rx_c * outer_factor
    ry_plate = ry_c * outer_factor

    # Maske in voller Original-Aufloesung (z. B. 4608x2592) zeichnen
    s_x = orig_w / float(sw)
    s_y = orig_h / float(sh)

    cx_f = int(round(cx * s_x))
    cy_f = int(round(cy * s_y))
    rx_f = int(round(rx_plate * s_x))
    ry_f = int(round(ry_plate * s_y))

    mask_full = np.zeros((orig_h, orig_w), dtype=np.uint8)

    # 1) Drehteller-Ellipse (deckt alle 6 Marker ueber volle 360 Grad ab)
    cv2.ellipse(
        mask_full,
        (cx_f, cy_f),
        (rx_f, ry_f),
        angle,
        0,
        360,
        255,
        -1,
        lineType=cv2.LINE_8,
    )

    # 2) Bereich X oberhalb des Drehtellers (Kuppel fuer groessere Objekte)
    dome_rx_f = int(round(rx_f * dome_width_ratio))
    dome_top_y_f = max(int(round(orig_h * 0.015)), int(round((cy_f - ry_f) - top_extend * ry_f)))
    dome_center_y_f = int(round(cy_f - ry_f * 0.15))
    dome_ry_f = max(10, dome_center_y_f - dome_top_y_f)

    cv2.ellipse(
        mask_full,
        (cx_f, dome_center_y_f),
        (dome_rx_f, dome_ry_f),
        0.0,
        180,
        360,
        255,
        -1,
        lineType=cv2.LINE_8,
    )

    # Garantiert strikt binaer (nur 0 und 255)
    mask_full = np.where(mask_full >= 128, 255, 0).astype(np.uint8)
    os.makedirs(os.path.dirname(os.path.abspath(output_mask_path)), exist_ok=True)
    cv2.imwrite(output_mask_path, mask_full)

    black_pct = float((mask_full == 0).mean() * 100.0)
    print(
        f"[DynamicMask] OK: {len(kept_centers)}/{len(all_centers)} Marker-Treffer aus {len(sample_paths)} Fotos | "
        f"Teller=({cx_f},{cy_f}), rx={rx_f}, ry={ry_f}, topY={dome_top_y_f} | "
        f"Hintergrund ausgeblendet: {black_pct:.1f}%"
    )

    # Optionales Kontrollbild (fuer schnellen Sichtcheck, liegt ausserhalb von 01_Raw_Images)
    if preview_path and first_img is not None:
        prev_w = 1280
        prev_h = int(round(orig_h * (prev_w / float(orig_w))))
        vis = cv2.resize(first_img, (prev_w, prev_h), interpolation=cv2.INTER_AREA)
        m_small = cv2.resize(mask_full, (prev_w, prev_h), interpolation=cv2.INTER_NEAREST)
        # Ausmaskierten Bereich dunkelrot einfaerben
        outside = m_small == 0
        vis[outside] = (vis[outside].astype(np.float32) * 0.25 + np.array([0, 0, 60], dtype=np.float32)).astype(np.uint8)
        cnts, _ = cv2.findContours(m_small, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        cv2.drawContours(vis, cnts, -1, (0, 255, 0), 2)
        psx = prev_w / float(sw)
        psy = prev_h / float(sh)
        for mx, my in kept_centers:
            cv2.circle(vis, (int(round(mx * psx)), int(round(my * psy))), 4, (255, 180, 0), -1)
        os.makedirs(os.path.dirname(os.path.abspath(preview_path)), exist_ok=True)
        cv2.imwrite(preview_path, vis, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
        print(f"[DynamicMask] Vorschau gespeichert: {preview_path}")


def main():
    parser = argparse.ArgumentParser(description="Dynamische Marker-basierte Maske fuer RealityScan")
    parser.add_argument("images_dir", help="Ordner mit Scan-JPGs (z. B. 01_Raw_Images)")
    parser.add_argument("output_mask", help="Zielpfad fuer die erzeugte PNG-Maske")
    parser.add_argument("--top-extend", type=float, default=0.75,
                        help="Hoehe X ueber dem Teller-Rand (Vielfaches des Teller-Radius, Standard: 0.75)")
    parser.add_argument("--margin", type=float, default=1.06,
                        help="Sicherheitsrand um die aeussersten Marker-Ecken (Standard: 1.06)")
    parser.add_argument("--dome-width", type=float, default=0.74,
                        help="Breite der oberen Kuppel relativ zum Teller-Radius (Standard: 0.74)")
    parser.add_argument("--samples", type=int, default=12,
                        help="Anzahl gesampelter Fotos ueber 360 Grad (Standard: 12)")
    parser.add_argument("--preview", default="", help="Optionaler Pfad fuer Kontrollbild (.jpg)")
    args = parser.parse_args()

    try:
        generate_mask(
            images_dir=args.images_dir,
            output_mask_path=args.output_mask,
            top_extend=args.top_extend,
            margin=args.margin,
            dome_width_ratio=args.dome_width,
            max_samples=args.samples,
            preview_path=args.preview or None,
        )
    except Exception as e:
        print(f"[DynamicMask] FEHLER: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
