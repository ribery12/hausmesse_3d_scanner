# 3D-Laserscanner – Projektstand: Laserplane-Kalibrierung

## Zweck dieses Dokuments

Dieses Dokument beschreibt den aktuellen Stand der Laserplane-Kalibrierung des selbstgebauten 3D-Laserscanners.

Es dient gleichzeitig als:
- technische Projektdokumentation
- Lernnotiz für die verwendete Mathematik und OpenCV-Funktionen
- Kontext-/Prompt-Dokument für zukünftige KI-Unterstützung

### Arbeitsweise

Der Code soll weitgehend selbst geschrieben werden, um die Mathematik und OpenCV wirklich zu verstehen.

Bevorzugter Ablauf:
1. mathematischen Zusammenhang erklären
2. relevante OpenCV-/NumPy-Funktion und Parameter erklären
3. kleine eigene Programmieraufgabe geben
4. Code des Projekts gemeinsam überprüfen
5. erst danach zum nächsten Schritt weitergehen

Keine vollständigen Copy-Paste-Lösungen liefern, außer sie werden ausdrücklich verlangt.

---

# 1. Gesamtprojekt

Der Scanner besteht aus:
- Kamera
- Linienlaser
- Drehteller
- Objekt

Das Objekt wird in bekannten Winkelinkrementen gedreht. Die Laserlinie wird mit der Kamera aufgenommen. Aus Kamerageometrie und Laser-Geometrie soll später eine 3D-Punktwolke entstehen.

Der Gesamtprozess ist grob:

    Kamera kalibrieren
          ↓
    Laserlinie im Bild erkennen
          ↓
    Laserplane kalibrieren
          ↓
    Laserpixel → Kamerastrahl
          ↓
    Strahl ∩ Laserplane
          ↓
    3D-Punkt
          ↓
    Drehwinkel berücksichtigen
          ↓
    3D-Punktwolke

Die Kamerakalibrierung ist bereits durchgeführt.

---

# 2. Kamerakalibrierung

## Chessboard

Verwendet wird ein Chessboard mit:

- 9 × 6 inneren Ecken
- square_size = 24.285 mm
- 34 Kalibrierungsbilder

Die Chessboard-Punkte liegen im eigenen Koordinatensystem auf:

    Z = 0

Beispiel:

    (0, 0, 0)
    (24.285, 0, 0)
    (48.57, 0, 0)
    ...

## OpenCV-Funktionen

Verwendet wurden unter anderem:

    cv.findChessboardCorners()
    cv.cornerSubPix()
    cv.calibrateCamera()
    cv.Rodrigues()
    cv.projectPoints()

Die Kamerakalibrierung liefert insbesondere:

    cameraMatrix
    distCoeffs
    rvecs
    tvecs

Dabei beschreiben `rvecs[i]` und `tvecs[i]` die Pose des Chessboards relativ zur Kamera.

Die Transformation lautet:

    P_camera = R P_board + t

mit:

    R = Rodrigues(rvec)
    t = tvec

---

# 3. Speicherung der Kamerakalibrierung

Die Kalibrierungsdaten werden nicht zwischen Skripten per Copy-Paste übertragen.

Sie werden in einer NumPy-Datei gespeichert:

    calib.npz

Gespeichert werden mindestens:

    cameraMatrix
    distCoeffs

Im Laser-Kalibrierungsskript werden sie mit `np.load()` geladen:

    data = np.load("calib.npz")

    cameraMatrix = data["cameraMatrix"]
    distCoeffs = data["distCoeffs"]

Damit können Kamera- und Laser-Kalibrierung in getrennten Skripten bleiben.

---

# 4. Laserplane-Kalibrierung – Grundidee

Die Laserplane wird mithilfe eines Chessboards kalibriert.

Eine einzelne Chessboard-Aufnahme reicht geometrisch nicht aus, weil die Schnittmenge von Laserplane und Chessboard-Ebene nur eine Linie ist.

Deshalb sollen mehrere Chessboard-Positionen bzw. Orientierungen verwendet werden.

Prinzip:

1. Laserlinie im Bild erkennen
2. Laserbereich auf das Chessboard beschränken
3. breite 2D-Lasermaske zu einer dünnen Laserlinie reduzieren
4. Laserpixel über die Kamerakalibrierung auf 3D-Punkte auf dem Chessboard abbilden
5. viele 3D-Punkte sammeln
6. daraus später die Laserplane fitten

Aktueller Fokus:

    Lasermaske → 2D-Laserlinie → 3D-Punkte auf dem Chessboard

---

# 5. Erkennung der Laserlinie

## HSV / V-Kanal

Die Laserlinie ist ungefähr 15–20 Pixel breit.

Sie erscheint:
- auf schwarzen Chessboard-Feldern stark/hell
- auf weißen Chessboard-Feldern teilweise fast weiß
- der Hintergrund enthält ebenfalls helle Bereiche

Eine reine Rot-Erkennung wurde deshalb nicht als optimal angesehen.

Aktuell wird der V-Kanal des HSV-Bildes verwendet:

    hsv = cv.cvtColor(img, cv.COLOR_BGR2HSV)
    h, s, v = cv.split(hsv)
    _, laser_mask = cv.threshold(v, 220, 255, cv.THRESH_BINARY)

Hinweis:
`cv.split()` muss hier auf `hsv` angewendet werden, wenn der V-Kanal verwendet werden soll.

Ein niedrigerer Threshold wie 200 würde mehr Bereiche des weißen Bodens erfassen. Mit 220 verschwinden einige dunklere Laserbereiche auf schwarzen Feldern, was momentan akzeptiert wird.

---

# 6. Chessboard-Maske

Die Lasererkennung wird auf den Bereich des Chessboards beschränkt.

Chessboard-Ecken:

    ret, corners = cv.findChessboardCorners(gray, (9,6), None)

Bei erfolgreicher Erkennung werden die vier äußeren erkannten Ecken verwendet:

    board_corners = np.array([
        corners[0],
        corners[8],
        corners[-9],
        corners[-1]
    ], dtype=np.int32)

Danach:

    board_mask = np.zeros(gray.shape, dtype=np.uint8)
    cv.fillConvexPoly(board_mask, board_corners, 255)

Die Laser-Maske wird mit der Chessboard-Maske kombiniert:

    laser_on_board = cv.bitwise_and(laser_mask, board_mask)

Dadurch werden Laser-/helle Bereiche außerhalb des Chessboards entfernt.

---

# 7. Aus der breiten Maske eine dünne 2D-Laserlinie machen

Aus der Maske werden zunächst alle Pixelkoordinaten extrahiert:

    ys, xs = np.where(laser_on_board > 0)

`xs[i]` und `ys[i]` gehören immer zum selben Pixel.

Dann werden die unterschiedlichen Bildzeilen bestimmt:

    rows = np.unique(ys)

Für jede Zeile werden nur die zugehörigen X-Werte ausgewählt:

    x_values = xs[ys == y]

Der Mittelpunkt der Laserbreite wird über den Mittelwert bestimmt:

    np.average(x_values)

Aktueller Code:

    avg_per_line = []

    for y in rows:
        x_values = xs[ys == y]
        avg_per_line.append([np.average(x_values), y])

    avg_per_line = np.array(avg_per_line)

Die Daten haben aktuell:

    avg_per_line.shape
    → (706, 2)

Jeder Eintrag ist:

    [x_mittelpunkt, y]

Damit wird aus der breiten Laser-Maske eine dünne 2D-Laserlinie.

---

# 8. Von Laserpixel zu normalisierten Kamerakoordinaten

Für die Kamerageometrie wird `cv.undistortPoints()` verwendet.

Aufruf:

    points = cv.undistortPoints(
        src=avg_per_line,
        distCoeffs=distCoeffs,
        cameraMatrix=cameraMatrix,
        R=None,
        P=None
    )

`R=None`:
Keine zusätzliche Rotation des Ergebnisses.

`P=None`:
Es werden normalisierte, entzerrte Kamerakoordinaten zurückgegeben und nicht wieder normale Pixelkoordinaten.

Die Ausgabe hat:

    points.shape
    → (706, 1, 2)

Ein einzelner Punkt kann z. B. so aussehen:

    [[-0.25430229 -0.07561513]]

Die beiden Werte sind:

    x_norm
    y_norm

---

# 9. Kamerastrahl

Aus den normalisierten Koordinaten wird ein Richtungsvektor des Kamerastrahls aufgebaut.

Für einen Punkt:

    d = [
        x_norm,
        y_norm,
        1
    ]

Die Form des Richtungsvektors ist also:

    (3,)

Für den ersten Punkt wurde beispielsweise ungefähr:

    d = [-0.2543, -0.0756, 1]

verwendet.

Der Strahl startet im Kamerazentrum, das im Kamerakoordinatensystem bei

    (0, 0, 0)

liegt.

Die Strahlgleichung lautet:

    P(λ) = λ d

Wichtig:
`d` ist eine Richtung, noch kein 3D-Punkt.

---

# 10. Alle 706 Richtungsvektoren

Da `points` die Form

    (706, 1, 2)

hat, wurde daraus ein Array mit 706 Richtungsvektoren der Form `(706, 3)` aufgebaut:

    directions = np.column_stack((
        np.concatenate(points, axis=0),
        np.ones(706)
    ))

Ergebnis:

    directions.shape
    → (706, 3)

Damit enthält `directions`:

    [x0, y0, 1]
    [x1, y1, 1]
    [x2, y2, 1]
    ...
    [x705, y705, 1]

Der nächste Schritt ist, die Schnittpunkt-Skalierung λ für alle diese Richtungen zu berechnen.

---

# 11. Chessboard-Ebene im Kamerakoordinatensystem

Das Chessboard-Koordinatensystem liegt auf:

    Z = 0

Die Kamerakalibrierung liefert für das jeweilige Chessboard-Bild:

    rvecs[i]
    tvecs[i]

Aus `rvecs[0]` wurde die Rotationsmatrix berechnet:

    r_matrix, _ = cv.Rodrigues(rvecs[0])

Die ersten beiden Spalten von `R` spannen die Chessboard-Ebene auf:

    r1 = r_matrix[:, 0]
    r2 = r_matrix[:, 1]

Für die aktuelle Aufnahme ergaben sich:

    r1 =
    [-0.09615909
      0.96360823
      0.24942455]

    r2 =
    [-0.99529332
     -0.09611195
     -0.01239749]

---

# 12. Normalenvektor der Chessboard-Ebene

Ein Vektor senkrecht zur Ebene wird mit dem Kreuzprodukt berechnet:

    n = np.cross(r1, r2)

Für die aktuelle Aufnahme:

    n =
    [ 0.01202635
     -0.24944272
      0.96831488]

Das entspricht hier praktisch der dritten Spalte der Rotationsmatrix.

`n` ist die Normale der Chessboard-Ebene im Kamerakoordinatensystem.

---

# 13. Position der Chessboard-Ebene

`tvecs[0]` beschreibt die Position des Ursprungs des Chessboard-Koordinatensystems relativ zur Kamera.

Für die aktuelle Aufnahme:

    tvecs[0] =
    [[ 90.4563931 ]
     [-61.97747133]
     [361.76369996]]

Für Vektoroperationen wurde die Shape korrigiert:

    t = tvecs[0].flatten()

Damit:

    t.shape
    → (3,)

` t` ist ein konkreter Punkt auf der Chessboard-Ebene.

Warum?

Der Chessboard-Ursprung ist:

    P_board = [0, 0, 0]

Mit:

    P_camera = R P_board + t

folgt:

    P_camera = t

---

# 14. Ebenengleichung

Wir haben jetzt:

- einen Punkt `t` auf der Ebene
- eine Normale `n`

Die Ebene kann deshalb geschrieben werden als:

    n · (P - t) = 0

Dabei ist `P` ein beliebiger Punkt auf der Chessboard-Ebene.

---

# 15. Schnitt von Kamerastrahl und Chessboard-Ebene

Der Kamerastrahl ist:

    P(λ) = λ d

Die Ebene ist:

    n · (P - t) = 0

Einsetzen:

    n · (λ d - t) = 0

Ausmultiplizieren:

    λ (n · d) - n · t = 0

Nach λ aufgelöst:

    λ = (n · t) / (n · d)

In NumPy:

    lam = np.dot(n, t) / np.dot(n, d)

Für den ersten Laserpunkt wurde erhalten:

    λ ≈ 372.76911003

Der zugehörige 3D-Punkt wurde berechnet mit:

    P = lam * d

Ergebnis ungefähr:

    P =
    [-94.7960379
     -28.186983
     372.76911003]

Einheiten: mm

---

# 16. Geometrische Plausibilitätsprüfung

Der berechnete Punkt wurde wieder in die Ebenengleichung eingesetzt:

    np.dot(n, P - t)

Nach Korrektur der Shape von `t` ergab sich:

    1.0658141036401503e-14

Das ist numerisch praktisch 0.

Damit wurde für den ersten Laserpunkt überprüft:

    Laserpixel
        ↓
    normalisierte Kamerarichtung
        ↓
    Strahl
        ↓
    Schnitt mit Chessboard-Ebene
        ↓
    3D-Punkt auf Chessboard-Ebene

Die Geometrie funktioniert für diesen Testpunkt.

---

# 17. Aktueller Programmstand

Der relevante konzeptionelle Code besteht derzeit aus folgenden Teilen:

    ys, xs = np.where(laser_on_board > 0)

    rows = np.unique(ys)

    avg_per_line = []

    for y in rows:
        x_values = xs[ys == y]
        avg_per_line.append([np.average(x_values), y])

    avg_per_line = np.array(avg_per_line)

    data = np.load("calib.npz")

    cameraMatrix = data["cameraMatrix"]
    distCoeffs = data["distCoeffs"]

    points = cv.undistortPoints(
        src=avg_per_line,
        distCoeffs=distCoeffs,
        cameraMatrix=cameraMatrix,
        R=None,
        P=None
    )

    directions = np.column_stack((
        np.concatenate(points, axis=0),
        np.ones(706)
    ))

    r_matrix, _ = cv.Rodrigues(rvecs[0])

    r1 = r_matrix[:, 0]
    r2 = r_matrix[:, 1]

    n = np.cross(r1, r2)

    t = tvecs[0].flatten()

Für einen einzelnen Punkt wurde anschließend:

    d = np.array([
        points[0, 0, 0],
        points[0, 0, 1],
        1
    ])

    lam = np.dot(n, t) / np.dot(n, d)

    P = lam * d

Die Verifikation:

    np.dot(n, P - t)

ergibt praktisch 0.

---

# 18. Aktueller nächster Schritt

Es gibt jetzt 706 Laser-Richtungsvektoren:

    directions.shape
    → (706, 3)

Für jeden Richtungsvektor `d_i` soll berechnet werden:

    λ_i = (n · t) / (n · d_i)

Danach:

    P_i = λ_i d_i

Damit entstehen 706 3D-Punkte auf der Chessboard-Ebene.

Der nächste konkrete Programmier-Schritt ist deshalb:

1. `np.dot(n, directions)` untersuchen
2. Shape des Ergebnisses prüfen
3. daraus alle 706 `λ_i` berechnen
4. daraus alle 706 3D-Punkte erzeugen
5. Shape und Werte plausibilisieren

Noch nicht als nächstes behandeln:
- Fitten der eigentlichen Laserplane
- Drehtellerrotation
- finale Punktwolke

Diese Schritte kommen erst, wenn die 3D-Punkte auf mehreren Chessboard-Posen zuverlässig funktionieren.

---

# 19. Wichtiger geometrischer Hinweis für die weitere Arbeit

Die verwendeten `rvecs[0]` und `tvecs[0]` gehören zu einem bestimmten Chessboard-Kalibrierungsbild.

Für die Laserplane-Kalibrierung muss die verwendete Chessboard-Pose geometrisch zu dem Bild gehören, aus dem die Laserlinie extrahiert wurde.

Bei mehreren Laser-Kalibrierungsbildern müssen deshalb jeweils die passende Chessboard-Pose bzw. passende `rvec`/`tvec` bekannt sein.

Die spätere Laserplane wird aus vielen 3D-Punkten gewonnen, die aus verschiedenen Chessboard-Posen stammen.

---

# 20. Hinweise für zukünftige KI-Unterstützung

Beim Weiterarbeiten soll die KI:

- den bisherigen mathematischen Aufbau beibehalten
- keine komplette fertige Lösung liefern, sofern nicht ausdrücklich verlangt
- immer zuerst die Mathematik erklären
- danach relevante NumPy-/OpenCV-Funktionen erklären
- kleine konkrete Programmieraufgaben geben
- den vom Nutzer geschriebenen Code überprüfen
- auf Array-Shapes achten
- zwischen Chessboard-, Kamera- und späterem Scanner-/Turntable-Koordinatensystem unterscheiden
- Einheiten beachten: Chessboard-Geometrie aktuell in mm
- bei `rvec`/`tvec` die Bedeutung und Richtung der Transformation nicht stillschweigend ändern
- keine nicht belegten Projektentscheidungen erfinden

## Bekannte NumPy-/OpenCV-Details

`cv.undistortPoints(..., R=None, P=None)` liefert bei diesem Projekt normalisierte, entzerrte Kamerakoordinaten.

`cv.Rodrigues(rvec)` wandelt einen Rotationsvektor in eine 3×3-Rotationsmatrix um.

`np.cross(r1, r2)` liefert einen Vektor senkrecht auf der Chessboard-Ebene.

`np.dot(a, b)` wird für die benötigten Skalarprodukte verwendet.

Bei `tvecs[0]` ist auf die Shape `(3,1)` zu achten. Für Vektoroperationen wurde:

    t = tvecs[0].flatten()

verwendet, sodass `t` die Shape `(3,)` besitzt.

---

# 21. Kurzstatus

## Fertig

- [x] Kamera kalibriert
- [x] `cameraMatrix` und `distCoeffs` in `calib.npz` gespeichert
- [x] Kameradaten aus Laser-Kalibrierungsskript geladen
- [x] Chessboard erkannt
- [x] Chessboard-Maske erstellt
- [x] Laserbereich auf Chessboard beschränkt
- [x] breite Laserlinie auf dünne 2D-Linie reduziert
- [x] 706 2D-Laserpunkte erzeugt
- [x] Punkte mit `cv.undistortPoints()` entzerrt
- [x] 706 Kamerastrahlen erzeugt
- [x] Chessboard-Ebene aus `R` und `t` im Kamerakoordinatensystem beschrieben
- [x] Schnittpunktrechnung für einen Laserpunkt erfolgreich getestet
- [x] 3D-Punkt auf Chessboard-Ebene numerisch verifiziert

## Als nächstes

- [ ] λ für alle 706 Strahlen berechnen
- [ ] alle 706 3D-Punkte berechnen
- [ ] 3D-Punkte visualisieren/prüfen
- [ ] mehrere Chessboard-Posen verarbeiten
- [ ] aus den gesammelten 3D-Punkten die Laserplane fitten
- [ ] später Laserpixel → Laserplane → 3D-Scannerpunkt
- [ ] später Drehtellerrotation und finale Punktwolke
