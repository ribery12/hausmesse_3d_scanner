import cv2 as cv
import numpy as np
import glob

img = cv.imread("selbst_gemacht/laser_calibraton_images/lasercal0.jpg")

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
h, s, v = cv.split(img)
_, laser_mask = cv.threshold(v, 220, 255, cv.THRESH_BINARY)
laser_on_board = cv.bitwise_and(laser_mask, board_mask)

ys, xs = np.where(laser_on_board > 0)
print(xs[:20])
print(ys[:20])
print(len(ys))