## 1. Einleitung

Ziel des Projektes ist es einen funktionsfähigen 3D Scanner zu bauen. Dieser soll Objekte von circa 20cm Höhe und Breite einscannen und ein .stl Format umwandeln können. 
Im Anschluss kann das Objekt in einem CAD Programm weiter verarbeitet werden können.

## 2. Material

Hardware:
2x Schrittmotoren
1x Raspberry Pi
2x Webcam

Software:
colmap 
Meshlab
nve

## 3. Grundlagen

Was ist ein 3D Scanner, wie Funktioniert das?

Pipeline:

![Pipeline](/pictures/Doku.drawio.png)

Ablauf eines Scans:
Der RaspberryPi macht Fotos oder Videos sehen wir dann, anschließend werden die Fotos von einem Server vearbeitet auf dem Colmap läuft, dort wird die Punktwolke erstellt, diese wird dann an Meshlab übertragen für die Surface Reconstruction. 
Der gesamte Vorgang wird via Skripte automatisiert.

Prototypen:

Erste Scanversuche:

![Pipeline](/pictures/Screenshot_20260725_194358.png)

## 4. Hardware


## 5. Software

## 6. Aufbau

wie wird die Konstruktion montiert?

## 7. Funktionsweise

hier wird erklärt wie das ganze konkret funktioniert auch mit den skripten

## 8. Probleme

billig Schritt motoren funkten nicht, statt Pi Kameras Webcams da besseres Bild, wir werden statt colmap nvme verwenden, da es mehr funktionen hat und sich direkt per cli bedienen lässt


