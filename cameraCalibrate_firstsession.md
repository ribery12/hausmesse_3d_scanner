
 # 3D-Laserscanner mit OpenCV – Projektdokumentation

 ## 0\. Zweck dieses Dokuments

 Dieses Dokument beschreibt den aktuellen Stand eines selbst entwickelten 3D-Laserscanners mit Python und OpenCV.

 Es dient gleichzeitig als:

 1. Projektdokumentation
2. Lernunterlage
3. Kontext für eine zukünftige KI-Unterhaltung, falls der bisherige Gesprächsverlauf verloren geht

 **Wichtig für eine zukünftige KI:**\
 Der Nutzer möchte den Code **größtenteils selbst schreiben**, um die mathematischen und OpenCV-Zusammenhänge zu verstehen. Daher sollen keine kompletten fertigen Lösungen ungefragt geliefert werden. Stattdessen sollen Funktionen erklärt, mathematische Zusammenhänge hergeleitet und kleine Hinweise gegeben werden. Bei eigenem Code des Nutzers soll dieser gemeinsam überprüft und nur bei Bedarf korrigiert werden.

---

 # 1\. Projektziel

 Es soll ein 3D-Scanner entstehen.

 Aufbau:

```
                 Kamera
                   │
                   │
                   │
                   ▼
              ┌────────┐
              │ Objekt │
              └────────┘
                 ╱
                ╱  Laserlinie
               ╱
          ───────────────
             Drehteller
```

 Ein Linienlaser projiziert eine Laserlinie auf das Objekt.

 Das Objekt befindet sich auf einem Drehteller.

 Der Drehteller wird in bekannten Winkelabständen gedreht. Für jede Position nimmt die Kamera ein Bild auf.

 Aus den Bildern soll die Laserlinie erkannt werden.

 Die Laserlinie befindet sich geometrisch auf einer festen **Laserebene**.

 Aus:

 - Kameramodell
- Kameraposition
- Laserstrahl
- Laserebene
- Rotation des Objekts

 sollen die 3D-Punkte berechnet werden.

 Am Ende soll daraus eine **3D-Punktwolke** entstehen.

---

 # 2\. Geplante Teilaufgaben

 Das Projekt wird in vier große Schritte aufgeteilt:

 ## 1\. Kamerakalibrierung

 Bestimmung von:

 - intrinsischer Kameramatrix `cameraMatrix`
- Linsenverzerrung `distCoeffs`
- Rotation `rvecs`
- Translation `tvecs`

 für die Kalibrierungsbilder.

 ## 2\. Bestimmung der Laserebene

 Die geometrische Ebene des Linienlasers soll bestimmt werden.

 Voraussichtlich werden dazu bekannte 3D-Punkte bzw. Laser-Schnittpunkte verwendet und anschließend eine Ebene angepasst.

 ## 3\. Bestimmung des Drehteller-Rotationsvektors

 Der Drehteller hat eine Rotationsachse.

 Diese soll als 3D-Rotationsachse bzw. Rotationsvektor bestimmt werden.

 Wichtig ist insbesondere die tatsächliche Lage der Rotationsachse im gewählten Koordinatensystem.

 ## 4\. Erzeugung der Punktwolke

 Für jeden Laserpunkt:

```
Pixel im Kamerabild
        ↓
Entzerrung
        ↓
Kamerastrahl
        ↓
Schnitt mit Laserebene
        ↓
3D-Punkt
        ↓
Rotation entsprechend Drehtellerwinkel
        ↓
gemeinsames 3D-Koordinatensystem
```

 Alle so bestimmten Punkte werden anschließend zu einer Punktwolke zusammengeführt.

---

 # 3\. Grundlegende Koordinatensysteme

 Im Projekt müssen mehrere Koordinatensysteme sauber unterschieden werden.

 ## 3.1 Bildkoordinatensystem

 Ein Pixel wird durch:

 $$
(u,v)
$$

 beschrieben.

 Typischerweise:

 - `u` = horizontale Pixelkoordinate
- `v` = vertikale Pixelkoordinate

 Ursprung ist normalerweise oben links:

```
(0,0)
 ┌──────────────────────► u
 │
 │
 │
 ▼
 v
```

---

 ## 3.2 Chessboard-Koordinatensystem

 Für die Kamerakalibrierung wird ein Koordinatensystem auf dem Schachbrett definiert.

 Wir haben den Ursprung bei:

 $$
(0,0,0)
$$

 an einer Chessboard-Ecke gewählt.

 Das ist nicht zwingend notwendig, aber sehr praktisch.

 Das Chessboard liegt in der Ebene:

 $$
Z=0
$$

 Daher haben alle Chessboard-Punkte die Form:

 $$
(X,Y,0)
$$

 Beispiel:

```
(0,0,0)
(24.285,0,0)
(48.570,0,0)
...
```

---

 # 4\. Chessboard-Punkte

 Das verwendete Chessboard besitzt:

```
9 × 6 innere Ecken
```

 also:

 $$
9\cdot6=54
$$

 Punkte.

 Der Code zur Erzeugung der 3D-Punkte:

```
square_size = 24.285

objp = np.zeros((9*6,3), np.float32)
objp[:,:2] = np.mgrid[0:9,0:6].T.reshape(-1,2)*square_size
```

 `24.285` ist die reale Seitenlänge eines Chessboard-Quadrats.

 Einheit ist aktuell vermutlich **mm**.

 Dadurch sind auch die späteren 3D-Koordinaten in mm.

---

 # 5\. Warum die tatsächliche Quadratgröße wichtig ist

 Die OpenCV-Dokumentation verwendet häufig:

```
objp[:,:2] = np.mgrid[0:7,0:6].T.reshape(-1,2)
```

 Dabei entsprechen die Koordinaten einfach:

```
0, 1, 2, 3, ...
```

 Das ist grundsätzlich möglich.

 Dann kennt man allerdings nur eine relative Maßeinheit.

 Wir verwenden stattdessen:

```
square_size = 24.285
```

 Dadurch bedeutet beispielsweise:

```
X = 3
```

 nicht einfach „3 Einheiten“, sondern:

 $$
3\cdot24.285
$$

 also:

 $$
72.855\text{ mm}
$$

 Damit wird die Kalibrierung metrisch.

---

 # 6\. Chessboard-Erkennung

 Verwendete OpenCV-Funktionen:

```
cv.findChessboardCorners()
```

 und anschließend:

```
cv.cornerSubPix()
```

 `findChessboardCorners()` bestimmt die Chessboard-Ecken zunächst grob.

 `cornerSubPix()` verfeinert die Position auf Subpixel-Ebene.

---

 # 7\. `cornerSubPix()` – Bedeutung der Parameter

 Verwendet wird:

```
criteria = (
    cv.TERM_CRITERIA_EPS + cv.TERM_CRITERIA_MAX_ITER,
    30,
    0.001
)
```

 und:

```
cv.cornerSubPix(
    gray,
    corners,
    (11,11),
    (-1,-1),
    criteria
)
```

 Bedeutung:

 ### `(11,11)`

 Suchfenster um die aktuelle Eckposition.

 OpenCV betrachtet einen Bereich um den gefundenen Punkt, um die Position genauer zu bestimmen.

 ### `(-1,-1)`

 Kein spezielles Ausschlussfenster.

 ### `criteria`

 Abbruchkriterien:

 - maximal 30 Iterationen
- oder Abbruch, wenn die Positionsänderung kleiner als `0.001` wird

---

 # 8\. Datenspeicherung bei der Kalibrierung

 Es gibt zwei Listen:

```
object_points = []
img_points = []
```

 ## `object_points`

 Enthält die bekannten 3D-Punkte des Chessboards.

 Beispiel:

```
(X,Y,Z)
```

 ## `img_points`

 Enthält die im jeweiligen Bild gefundenen Pixelpositionen:

```
(u,v)
```

 Für jedes erfolgreiche Bild wird:

```
object_points.append(objp)
```

 und:

```
img_points.append(corners2)
```

 ausgeführt.

 `objp` ist für jedes Bild gleich, weil das physische Chessboard immer dieselben Abmessungen besitzt.

 Die Bildpunkte ändern sich dagegen, weil das Chessboard in jedem Bild anders orientiert bzw. positioniert ist.

---

 # 9\. Aktueller Kalibrierungscode – Struktur

 Der aktuelle Code folgt diesem Prinzip:

```
import numpy as np
import cv2 as cv
import glob

square_size = 24.285

criteria = (
    cv.TERM_CRITERIA_EPS + cv.TERM_CRITERIA_MAX_ITER,
    30,
    0.001
)

objp = np.zeros((9*6,3), np.float32)
objp[:,:2] = np.mgrid[0:9,0:6].T.reshape(-1,2) * square_size

object_points = []
img_points = []

images = glob.glob(
    "selbst_gemacht/camera_calibration_images/*.jpg"
)

for fname in images:

    img = cv.imread(fname)

    gray = cv.cvtColor(
        img,
        cv.COLOR_BGR2GRAY
    )

    ret, corners = cv.findChessboardCorners(
        gray,
        (9,6),
        None
    )

    if ret:

        object_points.append(objp)

        corners2 = cv.cornerSubPix(
            gray,
            corners,
            (11,11),
            (-1,-1),
            criteria
        )

        img_points.append(corners2)
```

 Wichtig:

 `cv.calibrateCamera()` wird **NICHT innerhalb dieser Schleife** aufgerufen.

 Die Schleife sammelt zunächst alle Kalibrierungsdaten.

 Danach wird einmal mit allen Bildern kalibriert.

---

 # 10\. Warum `calibrateCamera()` außerhalb der Schleife steht

 Falsch bzw. unnötig:

```
Bild 1
 ↓
Kalibrierung

Bild 2
 ↓
Kalibrierung

Bild 3
 ↓
Kalibrierung
```

 Richtig:

```
Bild 1 ─┐
Bild 2 ─┤
Bild 3 ─┤
Bild 4 ─┤
...     ┤
Bild N ─┘
        ↓
calibrateCamera()
```

 Die Funktion soll möglichst viele verschiedene Ansichten gemeinsam verwenden.

---

 # 11\. `calibrateCamera()`

 Verwendete Funktion:

```
cv.calibrateCamera()
```

 Konzeptionell:

```
retC, cameraMatrix, distCoeffs, rvecs, tvecs = cv.calibrateCamera(
    object_points,
    img_points,
    image_size,
    None,
    None
)
```

 Die Funktion versucht ein Kameramodell zu finden, das die gemessenen Bildpunkte möglichst gut erklärt.

---

 # 12\. Kameramatrix

 Die intrinsische Kameramatrix ist:

 $$
K=
\begin{bmatrix}
f_x&0&c_x\\
0&f_y&c_y\\
0&0&1
\end{bmatrix}
$$

 Bedeutung:

 - $f_x$: Brennweite in Pixeln in X-Richtung
- $f_y$: Brennweite in Pixeln in Y-Richtung
- $c_x$: Principal Point X
- $c_y$: Principal Point Y

 Die Werte sind keine physikalischen Brennweiten in mm.

---

 # 13\. Ergebnis der bisherigen Kalibrierung

 Ein Ergebnis über alle Bilder war ungefähr:

```
retC ≈ 0.6428

cameraMatrix ≈

[[3479.36,    0, 2331.52],
 [   0,   3517.51, 1259.49],
 [   0,      0,      1]]
```

 Daraus:

 $$
f_x\approx3479.36
$$

 $$
f_y\approx3517.51
$$

 $$
c_x\approx2331.52
$$

 $$
c_y\approx1259.49
$$

 Die Werte erscheinen plausibel für die verwendete Kamera und Auflösung.

---

 # 14\. Distortion Coefficients

 Das bisherige Ergebnis war ungefähr:

```
distCoeffs ≈

[[ 0.00679,
   0.18567,
   0.000763,
   0.001948,
  -0.27403]]
```

 Typische Interpretation:

 $$
[k_1,k_2,p_1,p_2,k_3]
$$

 Also:

```
k1 =  0.00679
k2 =  0.18567
p1 =  0.000763
p2 =  0.001948
k3 = -0.27403
```

 Die radialen Parameter $k_1,k_2,k_3$ beschreiben hauptsächlich radiale Verzerrung.

 $p_1,p_2$ beschreiben tangentiale Verzerrung.

---

 # 15\. Warum Distortion später wichtig ist

 Ein realer Kamerasensor bildet einen Punkt nicht perfekt nach dem idealen Pinhole-Modell ab.

 Deshalb muss ein Laser-Pixel später zunächst entzerrt werden.

 Eine relevante OpenCV-Funktion wird sein:

```
cv.undistortPoints()
```

 Dadurch kann aus einem real gemessenen Pixel ein geometrisch geeigneter Punkt bzw. Kamerastrahl bestimmt werden.

---

 # 16\. `rvecs` und `tvecs`

 `calibrateCamera()` liefert für jedes Kalibrierungsbild:

```
rvecs[i]
tvecs[i]
```

 Diese beschreiben die Pose des Chessboards relativ zur Kamera.

 Für jedes Bild existiert ein eigenes Paar:

```
Bild 0 → rvecs[0], tvecs[0]
Bild 1 → rvecs[1], tvecs[1]
Bild 2 → rvecs[2], tvecs[2]
...
```

---

 # 17\. Rotationsvektor

 `rvec` ist kein einfacher Vektor:

```
[x-Drehung, y-Drehung, z-Drehung]
```

 Stattdessen verwendet OpenCV die Rodrigues-Darstellung.

 Konzeptionell:

 $$
\vec r = \theta \vec a
$$

 wobei:

 - $\theta$ = Rotationswinkel
- $\vec a$ = normierte Rotationsachse

 Mit:

```
R, _ = cv.Rodrigues(rvec)
```

 kann daraus eine $3\times3$-Rotationsmatrix erzeugt werden.

---

 # 18\. Rotationsmatrix

 Eine Rotationsmatrix hat die Form:

 $$
R=
\begin{bmatrix}
r_{11}&r_{12}&r_{13}\\
r_{21}&r_{22}&r_{23}\\
r_{31}&r_{32}&r_{33}
\end{bmatrix}
$$

 Die einzelnen Werte sind nicht einfach einzelne Winkel.

 Die Matrix beschreibt, wie die Basisvektoren eines Koordinatensystems relativ zum anderen orientiert sind.

 Eine Rotation wird beispielsweise verwendet als:

 $$
P_{camera}=RP_{board}+t
$$

---

 # 19\. Translationsvektor

 `tvec` beschreibt die Position des Chessboard-Koordinatensystems relativ zur Kamera.

 Beispiel:

 $$
t=
\begin{bmatrix}
50\\
-30\\
700
\end{bmatrix}
$$

 Die genaue Interpretation hängt von der verwendeten Koordinatensystemrichtung ab.

 Die Einheit entspricht der Einheit der `object_points`.

 Da `square_size = 24.285` vermutlich mm ist, sind auch `tvecs` in mm.

---

 # 20\. Wichtiger Unterschied: Kalibrierung vs. Position der Kamera

 Die Kamera wurde für die Kalibrierungsbilder etwas anders positioniert als später im fertigen Scanner-Aufbau.

 Das ist für die intrinsische Kalibrierung grundsätzlich kein Problem.

 Intrinsics:

```
K
distCoeffs
```

 beschreiben hauptsächlich Kamera/Objektiv und die verwendeten Bildeinstellungen.

 Die Position und Orientierung der Kamera im Raum sind dagegen extrinsische Größen.

 Wenn die Kamera später physisch bewegt wird, muss die neue räumliche Pose für die Scannergeometrie entsprechend bestimmt werden.

 Wichtig sind dabei gleiche Kameraeinstellungen, insbesondere:

 - Auflösung
- Zoom
- Fokus
- Brennweite

---

 # 21\. Reprojektion mit `projectPoints()`

 Zur Kontrolle der Kalibrierung wird:

```
cv.projectPoints()
```

 verwendet.

 Konzeptionell:

```
3D-Punkt
   ↓
rvec + tvec
   ↓
Kamerakoordinatensystem
   ↓
cameraMatrix
   ↓
distCoeffs
   ↓
2D-Pixel
```

 Beispiel:

```
projected_points, _ = cv.projectPoints(
    object_points[0],
    rvecs[0],
    tvecs[0],
    cameraMatrix,
    distCoeffs
)
```

 Wichtig:

 `projectPoints()` kalibriert die Kamera NICHT neu.

 Es benutzt lediglich das bereits berechnete Kameramodell.

---

 # 22\. Shape der Punktarrays

 Bei den eigenen `img_points` war:

```
img_points[0].shape
→ (54, 2)
```

 `projectPoints()` liefert typischerweise:

```
projected_points.shape
→ (54, 1, 2)
```

 Deshalb wurde:

```
projected = projected_points.reshape(-1, 2)
```

 verwendet.

 Danach:

```
img_points[0] → (54,2)
projected     → (54,2)
```

---

 # 23\. Reprojektionsfehler

 Für einen Punkt:

 $$
p_\text{gemessen}=(u_m,v_m)
$$

 und:

 $$
p_\text{berechnet}=(u_p,v_p)
$$

 ist der Fehler:

 $$
e=
\sqrt{
(u_m-u_p)^2+
(v_m-v_p)^2
}
$$

 In NumPy wurde dafür:

```
difference = img_points[0] - projected

errors = np.linalg.norm(
    difference,
    axis=1
)
```

 verwendet.

 Dadurch entsteht ein Array mit 54 Fehlerwerten.

 Jeder Fehler ist in Pixeln.

 Der mittlere Fehler eines Bildes:

```
mean_error = np.mean(errors)
```

---

 # 24\. Gemessene Fehler der Kalibrierungsbilder

 Die berechneten mittleren Fehler pro Bild waren:

```
0.405963
0.49461898
0.9647103
0.2624865
0.47143337
0.47375533
0.47967324
0.7783992
0.57467955
0.45375094
0.4969777
0.35660914
0.35350668
0.7257652
0.58454967
0.6286958
0.49989185
0.5404731
0.29889864
0.6128887
0.70071244
0.43187556
0.5860261
0.5257974
0.44110522
0.57766813
0.40753645
0.5745564
0.59303695
0.47252485
0.89844996
0.4664508
0.6052322
0.59871584
```

 Die Werte liegen ungefähr zwischen:

 $$
0.26\text{ px}
$$

 und:

 $$
0.96\text{ px}
$$

 Die meisten Werte liegen zwischen etwa 0.3 und 0.7 Pixeln.

 Die Kalibrierung erscheint daher aktuell gut.

 Es gibt keine offensichtlich völlig ausreißenden Bilder.

---

 # 25\. Unterschied zwischen mittlerem Fehler und `retC`

 `retC` ist ein RMS-Reprojektionsfehler.

 Die pro Bild berechneten Werte sind dagegen arithmetische Mittelwerte der Punktfehler.

 Daher müssen sie nicht identisch sein.

 Ein einzelner Punktfehler ist:

 $$
e_i=\sqrt{\Delta u_i^2+\Delta v_i^2}
$$

 Ein Mittelwert ist:

 $$
\frac{1}{N}\sum_i e_i
$$

 Ein RMS-Wert verwendet dagegen Quadrate:

 $$
\sqrt{
\frac{1}{N}
\sum_i e_i^2
}
$$

 Das erklärt, warum unterschiedliche Fehlermaße unterschiedliche Zahlen liefern.

---

 # 26\. Visuelle Überprüfung

 Die tatsächlichen Chessboard-Ecken wurden zusammen mit den berechneten `projected_points` in einem Bild dargestellt.

 Geplant/umgesetzt:

 - gemessene Punkte → grün
- projizierte Punkte → rot
- optional Verbindungslinie zwischen beiden

 Die Punkte lagen **fast vollständig übereinander**.

 Damit wurde die Kamerakalibrierung zusätzlich visuell bestätigt.

---

 # 27\. Aktueller Stand

 ## Schritt 1 – Kamerakalibrierung

 ### Status: ABGESCHLOSSEN / sehr gut bestätigt

 Vorhanden:

```
cameraMatrix
distCoeffs
rvecs
tvecs
```

 Die Kalibrierung wurde über mehrere Chessboard-Bilder durchgeführt.

 Die Reprojektionsfehler sind klein.

---

 # 28\. Noch offene Schritte

 ## Schritt 2 – Laserebene

 Ziel:

 Die Ebene des Linienlasers mathematisch bestimmen.

 Eine Ebene kann beispielsweise dargestellt werden als:

 $$
ax+by+cz+d=0
$$

 oder:

 $$
\vec n\cdot\vec P+d=0
$$

 mit:

 $$
\vec n=
\begin{bmatrix}
a\\b\\c
\end{bmatrix}
$$

 als Normalenvektor.

 Für einen Laserpunkt auf der Ebene gilt:

 $$
aX+bY+cZ+d=0
$$

 Die konkrete Kalibrierungsmethode muss noch gemeinsam entwickelt werden.

---

 # 29\. Schritt 3 – Drehteller

 Der Drehteller besitzt eine Rotationsachse.

 Gesucht ist die geometrische Rotationsachse im verwendeten 3D-Koordinatensystem.

 Ein Rotationsvektor bzw. eine Rotationsachse muss von der Rotation unterschieden werden:

```
Rotationsachse → Richtung
Rotationswinkel → wie weit gedreht wurde
```

 Für einen Winkel $\theta$ wird später eine entsprechende Rotation benötigt.

 OpenCV verwendet dafür ebenfalls Rodrigues-Darstellung bzw. Rotationsmatrizen.

---

 # 30\. Schritt 4 – Triangulation

 Für einen erkannten Laserpunkt im Bild:

```
Pixel (u,v)
    ↓
Distortion entfernen
    ↓
Kamerakoordinaten
    ↓
3D-Strahl aus Kamera
    ↓
Schnitt mit Laserebene
    ↓
3D-Punkt
```

 Ein Kamerastrahl lässt sich konzeptionell darstellen als:

 $$
P(\lambda)=C+\lambda d
$$

 mit:

 - $C$ = Kamerazentrum
- $d$ = Strahlrichtung
- $\lambda$ = unbekannter Abstand entlang des Strahls

 Für die Laserebene:

 $$
n\cdot P+d_0=0
$$

 Einsetzen des Strahls:

 $$
n\cdot(C+\lambda d)+d_0=0
$$

 Daraus kann $\lambda$ bestimmt werden.

 Damit entsteht der 3D-Punkt.

---

 # 31\. Anschließende Rotation

 Der Punkt befindet sich zunächst in einem Koordinatensystem der jeweiligen Aufnahme.

 Da sich das Objekt mit dem Drehteller dreht, müssen die Punkte entsprechend dem bekannten Winkel in ein gemeinsames Koordinatensystem transformiert werden.

 Konzeptionell:

 $$
P_\text{global}
=
R(\theta)P_\text{lokal}
$$

 bzw. je nach Definition zusätzlich mit einer Translation des Rotationszentrums.

 Das genaue Koordinatensystem muss beim nächsten Schritt sauber festgelegt werden.

---

 # 32\. Wichtige OpenCV-Funktionen für das Gesamt Ein Objekt befindet sich auf einem Drehteller. Ein Linienlaser projiziert eine Laserlinie auf das Objekt. Die Kamera nimmt Bilder in bekannten Winkelabständen auf. Aus den Laserlinienpunkten sollen über eine kalibrierte Laserebene und Kamerageometrie 3D-Punkte trianguliert werden. Die Punkte werden entsprechend der Drehtellerrotation in ein gemeinsames Koordinatensystem transformiert undibrierung wurde bereits mit einem 9×6-Chessboard und 34 Bildern erfolgreich durchgeführt. Die Chessboard-Quadratgrößefehler liegen überwiegend unter 0,7 Pixel, maximal ungefähr 0,96 Pixel. Die proj allem die Mathematik verstehen. Bitte deshalb keine vollständigen Lösungen ungefragt liefern. Stattdessen Funktionen und universell gültig — sie gehören zu genau deiner bisherigenprojekt

 Bisher verwendet:

```
cv.imread()
cv.cvtColor()
cv.findChessboardCorners()
cv.cornerSubPix()
cv.drawChessboardCorners()
cv.calibrateCamera()
cv.Rodrigues()
cv.projectPoints()
cv.circle()
cv.line()
cv.imshow()
cv.waitKey()
```

 Voraussichtlich später relevant:

```
cv.undistortPoints()
```

 Weitere Funktionen werden abhängig von der konkreten Laserebenen- und Rotationskalibrierung ausgewählt.

---

 # 33\. Lernprinzip des Projekts

 Der Nutzer möchte das Projekt **nicht als fertiges Copy-Paste-Skript** erhalten.

 Vorgehensweise:

 1. mathematischen Zusammenhang erklären
2. OpenCV-Funktion erklären
3. Parameter erklären
4. kleine eigene Implementierung durch den Nutzer
5. Code gemeinsam prüfen
6. erst danach nächsten Schritt

 Die KI soll möglichst häufig fragen bzw. anleiten:

 > „Versuch diesen Teil zunächst selbst.“

 und anschließend den Code des Nutzers korrigieren oder Hinweise geben.

 Keine unnötig vollständigen Endlösungen.

---

 # 34\. Wichtige bisherige Erkenntnisse

 ### Chessboard-Koordinatensystem

 Der Ursprung bei `(0,0,0)` ist eine praktische Wahl, aber keine zwingende Voraussetzung.

 ### Chessboard-Z-Koordinate

 Da das Chessboard in der definierten Ausgangsebene liegt:

 $$
Z=0
$$

 für alle Chessboard-Punkte.

 ### `object_points`

 Sind reale 3D-Punkte des Chessboards.

 ### `img_points`

 Sind gemessene 2D-Pixelpunkte.

 ### `cameraMatrix`

 Enthält die intrinsischen Kameraparameter.

 ### `distCoeffs`

 Beschreiben die Linsenverzerrung.

 ### `rvecs/tvecs`

 Beschreiben die Pose des Chessboards für jedes Kalibrierungsbild.

 ### `projectPoints()`

 Verwendet ein vorhandenes Kameramodell, um 3D-Punkte in 2D zu projizieren.

 ### Reprojektionsfehler

 Vergleicht gemessene und berechnete Pixelpositionen.

---

 # 35\. Aktueller nächster Schritt

 Die Kamerakalibrierung ist praktisch abgeschlossen.

 Als nächstes soll **Schritt 2: Kalibrierung der Laserebene** beginnen.

 Dabei sollte zunächst geklärt werden:

 1. Welches 3D-Koordinatensystem soll im fertigen Scanner verwendet werden?
2. Wie wird die Laserebene experimentell kalibriert?
3. Welche bekannten 3D-Punkte können für die Laserebenenbestimmung gewonnen werden?
4. Wie werden Kamera und Laser zueinander räumlich referenziert?
5. Wie wird ein Pixel auf der Laserlinie in einen Kamerastrahl umgewandelt?
6. Wie wird der Schnittpunkt dieses Strahls mit der Laserebene berechnet?

 Danach folgt die Kalibrierung der Drehtellerachse.

---

 # 36\. Kontext für eine zukünftige KI

 Wenn diese Dokumentation in einer neuen Unterhaltung verwendet wird, soll die KI davon ausgehen:

 > Ich entwickle einen 3D-Laserscanner mit Python und OpenCV. Ein Objekt befindet sich auf einem Drehteller. Ein Linienlaser projiziert eine Laserlinie auf das Objekt. Die Kamera nimmt Bilder in bekannten Winkelabständen auf. Aus den Laserlinienpunkten sollen über eine kalibrierte Laserebene und Kamerageometrie 3D-Punkte trianguliert werden. Die Punkte werden entsprechend der Drehtellerrotation in ein gemeinsames Koordinatensystem transformiert und zu einer Punktwolke zusammengeführt.
>
>  Die Kamerakalibrierung wurde bereits mit einem 9×6-Chessboard und 34 Bildern erfolgreich durchgeführt. Die Chessboard-Quadratgröße beträgt 24,285 mm. Die Intrinsics und Distortion wurden mit `cv.calibrateCamera()` über alle Bilder bestimmt. Die Reprojektionsfehler liegen überwiegend unter 0,7 Pixel, maximal ungefähr 0,96 Pixel. Die projizierten Chessboardpunkte und tatsächlichen Punkte liegen visuell fast vollständig übereinander.
>
>  Die bekannten Kamerakalibrierungsdaten sind `cameraMatrix`, `distCoeffs`, `rvecs` und `tvecs`.
>
>  Der Nutzer möchte den Code selbst schreiben und vor allem die Mathematik verstehen. Bitte deshalb keine vollständigen Lösungen ungefragt liefern. Stattdessen Funktionen und mathematische Zusammenhänge erklären, kleine Aufgaben stellen und den vom Nutzer geschriebenen Code überprüfen.
>
>  Als nächstes soll die Laserebene kalibriert werden. Danach soll die Rotationsachse des Drehtellers bestimmt werden. Anschließend soll aus Laser-Pixel → Kamerastrahl → Schnitt mit Laserebene → 3D-Punkt → Rotation eine Punktwolke erzeugt werden.

---

 # 37\. Technische Schlüsselbegriffe für spätere Suche/Unterhaltung

```
OpenCV
Python
NumPy
camera calibration
intrinsic parameters
extrinsic parameters
camera matrix
distortion coefficients
Chessboard calibration
findChessboardCorners
cornerSubPix
calibrateCamera
Rodrigues rotation
rotation vector
translation vector
projectPoints
undistortPoints
camera ray
laser plane
plane equation
line-plane intersection
triangulation
turntable
rotation axis
point cloud
3D reconstruction
structured light
laser scanning
```


