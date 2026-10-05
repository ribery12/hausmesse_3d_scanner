import cv2 as cv
import numpy as np
import glob

img = cv.imread("gitadds/laser_calibraton_images/lasercal0.jpg")

gray = cv.cvtColor(img, cv.COLOR_BGR2GRAY)
ret, corners = cv.findChessboardCorners(gray, (9,6), None)
if ret:
    board_corners = np.array([
        corners[0],
        corners[8],
        corners[-9],
        corners[-1]
    ], dtype=np.int32)
board_mask = np.zeros(gray.shape, dtype=np.uint8)
cv.fillConvexPoly(board_mask, board_corners, 255)

hsv = cv.cvtColor(img, cv.COLOR_BGR2HSV)
h, s, v = cv.split(hsv)
_, laser_mask = cv.threshold(v, 220, 255, cv.THRESH_BINARY)
laser_on_board = cv.bitwise_and(laser_mask, board_mask)


ys, xs = np.where(laser_on_board > 0)
rows = np.unique(ys)
avg_per_line = []

for y in rows:
    x_values = xs[ys == y]
    avg_per_line.append([np.average(x_values), y])

avg_per_line= np.array(avg_per_line)
data = np.load("calib.npz")
cameraMatrix = data["cameraMatrix"]
distCoeffs = data["distCoeffs"]
rvecs = data["rvecs"]
tvecs = data["tvecs"] 

points = cv.undistortPoints(src=avg_per_line, distCoeffs=distCoeffs, cameraMatrix=cameraMatrix, R=None, P=None)

r_matrix, _ = cv.Rodrigues(rvecs[0])
r1 = r_matrix[:, 0]
r2 = r_matrix[:, 1]
n = np.cross(r1, r2)
t = tvecs[0].flatten()
d = np.array([points[0, 0, 0],points[0, 0, 1],1])
lam = np.dot(n, t) / np.dot(n, d)
P = lam * d
directions = np.column_stack((np.concatenate(points, axis=0),np.ones(706)))
print(directions.shape)