import numpy as np
import cv2 as cv
import glob


#Read all 
square_size = 24.285
criteria = (cv.TERM_CRITERIA_EPS + cv.TERM_CRITERIA_MAX_ITER, 30, 0.001)
objp = np.zeros((9*6,3), np.float32)
objp[:,:2] = np.mgrid[0:9,0:6].T.reshape(-1,2)*square_size

object_points = []
img_points = []

#Win
images = glob.glob(r"D:\github2\hausmesse_3d_scanner\camera_calibration_images\*.jpg")
#Linux
#images = glob.glob("gitadds/camera_calibration_images/*.jpg")

#Bilder einlesen von den Schachbrettern
for fname in images:
    #Ein Bild einlesen vom Schachbrett
    img = cv.imread(fname) #Bild einlesen
    gray = cv.cvtColor(img, cv.COLOR_BGR2GRAY) #Bild zu Graustufen -> schneller
    ret, corners = cv.findChessboardCorners(gray, (9,6), None) #Ecken grob bestimmen
    if ret: #Falls Schachbrett gefunden
        object_points.append(objp) #Punkte hinzufügen
        corners2 = cv.cornerSubPix(gray,corners, (11,11), (-1,-1), criteria) #Ecken genauer bestimmen (Subpixel)
        img_points.append(corners2) #Eckenpunkte hinzufügen
        image_size = (gray.shape[1], gray.shape[0])

retC, cameraMatrix, distCoeffs, rvecs, tvecs = cv.calibrateCamera(object_points, img_points, image_size, None, None)

np.savez("calib.npz", cameraMatrix=cameraMatrix, distCoeffs=distCoeffs, rvecs=rvecs, tvecs=tvecs, objp=objp, )

#Completely Optional to Show Predicted and Measured Points in Image
"""
img = cv.imread(images[0])
projected_points, _ = cv.projectPoints(object_points[0], rvecs[0], tvecs[0], cameraMatrix, distCoeffs)
projected = projected_points.reshape(-1, 2)
for measured, predicted in zip(img_points[0], projected):
    cv.circle(img, measured.astype(int), 5, (0, 255, 0), -1)
    cv.circle(img, predicted.astype(int), 5, (0, 0, 255), -1)

cv.imshow("img",img)
cv.waitKey(10000)
"""



