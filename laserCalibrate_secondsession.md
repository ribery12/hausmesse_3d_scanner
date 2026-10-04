
````
# 3D-Laserscanner mit OpenCV – Projektstand

## Projektidee

Ziel ist ein selbstgebauter 3D-Scanner mit:

- Kamera
- Linienlaser
- Drehteller
- OpenCV
- Chessboard zur Kamerakalibrierung und Laserkalibrierung

Das Objekt steht auf einem Drehteller und wird schrittweise gedreht. Der Linienlaser projiziert eine Linie auf das Objekt. Die Kamera nimmt in bekannten Winkelabständen Bilder auf.

Aus den Laserlinien in den Bildern sollen anschließend 3D-Punkte berechnet und zu einer Punktwolke zusammengefügt werden.

Geplante Hauptschritte:

1. Kamera kalibrieren
2. Laserebene bestimmen
3. Rotationsvektor bzw. Rotationsachse des Drehtellers bestimmen
4. Punktwolke aus den Laserlinien berechnen

---

# 1. Kamerakalibrierung

## Chessboard

Für die Kamerakalibrierung wird ein Chessboard mit

- 9 × 6 inneren Ecken
- bekannter Quadratgröße

verwendet.

Die Quadratgröße beträgt aktuell:

```text
square_size = 24.285
````

 Die 3D-Objektpunkte werden mit Ursprung `(0,0,0)` erzeugt.

 Die Punkte liegen zunächst auf:

```
Z = 0
```

 Die Einheiten entsprechen dabei der verwendeten Quadratgröße.

 Beispiel:

```
(0, 0, 0)
(24.285, 0, 0)
(48.570, 0, 0)
...
```

 ## Bilder

 Die Kamerakalibrierungsbilder werden aus einem Ordner eingelesen:

```
selbst_gemacht/camera_calibration_images/
```

 Alle Bilder werden mit `cv.findChessboardCorners()` überprüft.

 Die gefundenen Ecken werden anschließend mit

```
cv.cornerSubPix()
```

 genauer bestimmt.

 Die Parameter für `cornerSubPix()` wurden verstanden als:

 - `winSize`: Größe des Suchfensters
- `zeroZone`: Bereich in der Mitte, der nicht berücksichtigt wird
- `criteria`: Abbruchkriterien der Optimierung

 Aktuell:

```
criteria = (
    cv.TERM_CRITERIA_EPS +
    cv.TERM_CRITERIA_MAX_ITER,
    30,
    0.001
)
```

 ## Kamerakalibrierung

 Wichtig: `cv.calibrateCamera()` muss erst ausgeführt werden, nachdem alle Bilder verarbeitet und `object_points` sowie `img_points` vollständig gefüllt wurden.

 Die Funktion liefert unter anderem:

 - `retC`
- `cameraMatrix`
- `distCoeffs`
- `rvecs`
- `tvecs`

 `rvecs` und `tvecs` beschreiben jeweils die Lage des Chessboards relativ zur Kamera für jedes Kalibrierungsbild.

 ## Ergebnisse

 Ein Beispiel einer Kalibrierung ergab:

```
retC = 0.29079327391979565

cameraMatrix =
[[ 5.81349813e+03  0.00000000e+00  2.17423051e+03]
 [ 0.00000000e+00  7.10663963e+03 -4.81565009e+02]
 [ 0.00000000e+00  0.00000000e+00  1.00000000e+00]]

distCoeffs =
[[ 1.41381481e-01
  -2.58565923e-01
  -1.99682529e-02
   3.91920632e-04
   4.03686057e-01]]
```

 Die Werte können sich abhängig von den verwendeten Bildern unterscheiden.

 ## Reprojektionstest

 Die Kalibrierung wurde anschließend überprüft, indem die bekannten 3D-Chessboardpunkte mit

```
cv.projectPoints()
```

 wieder in das Bild projiziert wurden.

 Die projizierten Punkte wurden mit den tatsächlich erkannten Chessboard-Ecken verglichen.

 Die Fehler lagen bei den getesteten Bildern größtenteils unter 1 Pixel.

 Beispiele für mittlere Fehler:

```
0.405963
0.494619
0.964710
0.262487
0.471433
...
```

 Die Reprojektion sah visuell nahezu deckungsgleich mit den tatsächlich erkannten Ecken aus.

 Die Kamerakalibrierung scheint damit für den weiteren Aufbau brauchbar.

---

 # 2\. Laserebenen-Kalibrierung

 ## Grundidee

 Der Linienlaser erzeugt eine Ebene im Raum.

 Diese Ebene soll bestimmt werden.

 Dafür wird erneut das Chessboard verwendet.

 Der Laser wird auf das Chessboard projiziert. Das Chessboard wird dabei mehrfach in unterschiedlichen Positionen und leicht unterschiedlichen Ausrichtungen fotografiert.

 Die Idee:

 1. Laserlinie im Bild erkennen
2. Laserpixel auf dem Chessboard bestimmen
3. Pixel mithilfe der Kamerakalibrierung in 3D-Punkte auf der Chessboard-Ebene umwandeln
4. Viele solcher 3D-Punkte aus mehreren Chessboard-Positionen sammeln
5. Aus diesen Punkten die Laserebene bestimmen

 Ein einzelnes Chessboardbild reicht geometrisch nicht aus, weil die Schnittlinie von Laserebene und Chessboard-Ebene nur eine Linie ergibt.

 Deshalb werden mehrere unterschiedliche Chessboard-Positionen bzw. Ausrichtungen verwendet.

 Das Chessboard muss dabei nicht senkrecht stehen. Aufgrund der Kameraposition wird es innerhalb des sichtbaren Bereichs bewegt und leicht gekippt.

---

 # 3\. Lasererkennung

 ## Beobachtungen

 Der Laser ist im Kamerabild deutlich sichtbar.

 Eigenschaften:

 - auf schwarzen Chessboard-Feldern deutlich rot
- auf weißen Chessboard-Feldern teilweise sehr hell bzw. fast weiß
- Laserlinie ungefähr 15–20 Pixel breit
- auf schwarzem Hintergrund weiterhin sichtbar
- Hintergrund ist größtenteils mit schwarzem Filz abgedunkelt
- ein Teil des Bodens im Kamerabild ist weiß

 Deshalb ist eine reine Rot-Erkennung nicht optimal.

 Auch HSV liefert unterschiedliche Informationen:

 - `V`: Laser sehr deutlich sichtbar, aber auch andere helle Bereiche
- `S`: Hintergrund wird gut unterdrückt, Laser auf schwarzen Quadraten teilweise problematisch
- `H`: Laser auf weißen Quadraten gut sichtbar, auf schwarzen Bereichen deutlich schwächer

 Daher wird aktuell hauptsächlich der `V`-Kanal verwendet.

---

 # 4\. Laser-Maske

 Das Bild wird zunächst nach HSV umgewandelt:

```
hsv = cv.cvtColor(img, cv.COLOR_BGR2HSV)
h, s, v = cv.split(hsv)
```

 Ein Threshold auf dem V-Kanal wurde getestet.

 Bei ungefähr:

```
_, laser_mask = cv.threshold(
    v,
    220,
    255,
    cv.THRESH_BINARY
)
```

 wird der Laser bereits relativ gut sichtbar.

 Bei niedrigeren Thresholds, z. B. 200, wird zusätzlich deutlich mehr vom weißen Boden erkannt.

 Bei 220 verschwinden teilweise dunklere Bereiche auf schwarzen Chessboard-Feldern. Das ist momentan akzeptabel.

---

 # 5\. Chessboard-Maske

 Da der Laser auch auf dem Hintergrund und Boden sichtbar ist, wird die Lasererkennung auf den Bereich des Chessboards beschränkt.

 Die Chessboard-Ecken werden mit:

```
ret, corners = cv.findChessboardCorners(
    gray,
    (9, 6),
    None
)
```

 gefunden.

 Aus den äußersten inneren Chessboard-Ecken werden vier Punkte ausgewählt:

```
board_corners = np.array([
    corners[0],
    corners[8],
    corners[-9],
    corners[-1]
], dtype=np.int32)
```

 Anschließend wird eine Maske erzeugt:

```
board_mask = np.zeros(
    gray.shape,
    dtype=np.uint8
)

cv.fillConvexPoly(
    board_mask,
    board_corners,
    255
)
```

 Dabei bedeutet:

```
0   = Bereich ignorieren
255 = Bereich verwenden
```

 Die Chessboard-Maske funktioniert.

---

 # 6\. Kombination aus Laser- und Chessboard-Maske

 Die beiden Masken werden kombiniert:

```
V-Threshold
    +
Chessboard-Maske
    ↓
Laser-Kandidaten nur auf dem Chessboard
```

 Dafür soll `cv.bitwise_and()` verwendet werden.

 Das Ergebnis wurde visuell überprüft und sieht gut aus:

 - Laser auf dem Chessboard wird erkannt
- Laser auf dem Boden wird entfernt
- Laser auf dem Hintergrund wird entfernt
- auf manchen schwarzen Quadraten entstehen Lücken

 Die Lücken werden momentan akzeptiert, da später nur die tatsächlich erkannten Laserbereiche verwendet werden müssen.

---

 # 7\. Aktueller Code-Stand der Lasererkennung

 Vereinfacht befindet sich der Code aktuell bei:

```
gray = cv.cvtColor(img, cv.COLOR_BGR2GRAY)

ret, corners = cv.findChessboardCorners(
    gray,
    (9, 6),
    None
)

if ret:
    board_corners = np.array([
        corners[0],
        corners[8],
        corners[-9],
        corners[-1]
    ], dtype=np.int32)

board_mask = np.zeros(
    gray.shape,
    dtype=np.uint8
)

cv.fillConvexPoly(
    board_mask,
    board_corners,
    255
)

hsv = cv.cvtColor(
    img,
    cv.COLOR_BGR2HSV
)

h, s, v = cv.split(hsv)

_, laser_mask = cv.threshold(
    v,
    220,
    255,
    cv.THRESH_BINARY
)

# laser_mask und board_mask anschließend kombinieren
```

 Die kombinierte Maske funktioniert bereits zufriedenstellend.

---

 # 8\. Nächster Schritt

 Als nächstes soll aus der relativ breiten Laserfläche eine möglichst genaue 2D-Laserlinie erzeugt werden.

 Die Laserlinie ist etwa 15–20 Pixel breit.

 Geplant ist zunächst eine zeilenweise Auswertung.

 Dazu:

```
ys, xs = np.where(laser_on_board > 0)
```

 Damit erhält man die Koordinaten aller weißen Pixel der Laser-Maske.

 Für jede Bildzeile sollen anschließend die zugehörigen X-Koordinaten betrachtet werden.

 Beispiel:

```
y = 100:
x = 120 ... 126

Mittelpunkt:
x ≈ 123
```

 Dadurch entsteht aus der breiten Laserfläche eine dünne Folge von Mittelpunkten:

```
(y1, x1)
(y2, x2)
(y3, x3)
...
```

 Diese 2D-Punkte sollen anschließend in 3D umgewandelt werden.

---

 # 9\. Geplanter nächster Geometrieschritt

 Für einen erkannten Laserpixel `(u,v)` soll bestimmt werden, welcher 3D-Punkt auf dem Chessboard diesem Pixel entspricht.

 Grundidee:

```
Laserpixel
    ↓
Kamerastrahl
    ↓
Schnitt mit Chessboard-Ebene
    ↓
3D-Punkt
```

 Dafür werden benötigt:

 - `cameraMatrix`
- `distCoeffs`
- `rvec`
- `tvec`
- Laserpixel `(u,v)`

 Die Chessboard-Pose aus `rvec` und `tvec` beschreibt die Lage des Chessboards relativ zur Kamera.

 Ein Pixel entspricht zunächst einem Strahl ausgehend vom Kamerazentrum. Dieser Strahl muss mit der bekannten Chessboard-Ebene geschnitten werden.

 Aus vielen solcher 3D-Punkte soll anschließend die Laserebene bestimmt werden.

---

 # 10\. Gesamtplanung des Projekts

 ## Schritt 1 – Kamerakalibrierung

 Status: **weitgehend abgeschlossen**

 - Chessboard erkennen
- Subpixel-Verfeinerung
- mehrere Bilder verwenden
- `calibrateCamera()`
- Reprojektion prüfen

 ## Schritt 2 – Laserebene

 Status: **in Arbeit**

 Bereits erledigt:

 - Laserbilder aufgenommen
- HSV/V-Kanal untersucht
- V-Threshold getestet
- Chessboard-Maske erstellt
- Laser auf Chessboard erfolgreich isoliert

 Als nächstes:

 - Laserlinie aus der breiten Maske extrahieren
- 2D-Mittelpunkte bestimmen
- 2D-Punkte über Kamerageometrie in 3D umwandeln
- mehrere Chessboard-Bilder verwenden
- Laserebene aus den 3D-Punkten bestimmen

 ## Schritt 3 – Drehteller

 Noch nicht begonnen.

 Geplant:

 - Rotationsachse des Drehtellers bestimmen
- Rotationsvektor bzw. Rotationsachse berechnen
- Drehwinkel aus bekannten Winkelabständen verwenden

 ## Schritt 4 – Punktwolke

 Noch nicht begonnen.

 Geplant:

 - Laserlinie aus Objektbildern erkennen
- jeden Laserpixel mit der Laserebene schneiden
- dadurch 3D-Punkte bestimmen
- für jeden bekannten Drehtellerwinkel die Punkte entsprechend rotieren
- alle Punkte in ein gemeinsames Koordinatensystem transformieren
- Punktwolke erzeugen

---

 # Arbeitsweise

 Das Projekt soll bewusst größtenteils selbst programmiert werden.

 Daher:

 - keine vollständigen fertigen Skripte, sofern nicht ausdrücklich gewünscht
- Funktionen und deren Parameter erklären
- mathematische Zusammenhänge verständlich erklären
- kleine Codebausteine und Hinweise geben
- Fehler im eigenen Code gemeinsam untersuchen
- OpenCV-Funktionen gezielt kennenlernen
- zuerst einfache Tests durchführen und anschließend komplexere Funktionen darauf aufbauen

 Aktueller Fokus:

 **Lasermaske → 2D-Laserlinie → 3D-Punkte auf dem Chessboard.**

```
