import cv2 as cv
import numpy as np
import glob
#Win
images = glob.glob(r"D:\github2\hausmesse_3d_scanner\laser_calibraton_images\*.jpg")
#Linux 
#img = cv.imread("gitadds/laser_calibraton_images/lasercal0.jpg")

criteria = (cv.TERM_CRITERIA_EPS + cv.TERM_CRITERIA_MAX_ITER, 30, 0.001)
data = np.load("calib.npz")
cameraMatrix = data["cameraMatrix"]
distCoeffs = data["distCoeffs"] 
objp = data["objp"]

all_points_3d = []

for fname in images:
    img = cv.imread(fname)
    gray = cv.cvtColor(img, cv.COLOR_BGR2GRAY)
    ret, corners = cv.findChessboardCorners(gray, (9,6), None)
    if ret:
        board_corners = np.array([
            corners[0],
            corners[8],
            corners[-9],
            corners[-1]
        ], dtype=np.int32)
        corners2 = cv.cornerSubPix(gray,corners, (11,11), (-1,-1), criteria)
        _, rvec, tvec,  = cv.solvePnP(objectPoints=objp, imagePoints=corners2, cameraMatrix=cameraMatrix, distCoeffs=distCoeffs)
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

        points = cv.undistortPoints(src=avg_per_line, distCoeffs=distCoeffs, cameraMatrix=cameraMatrix, R=None, P=None)

        r_matrix, _ = cv.Rodrigues(rvec)
        r1 = r_matrix[:, 0]
        r2 = r_matrix[:, 1]
        n = np.cross(r1, r2)
        t = tvec.flatten()
        directions = np.column_stack((np.concatenate(points, axis=0),np.ones(points.shape[0])))
        denominators = np.dot(directions, n)
        numenator = np.dot(n, t)
        lambdas = numenator / denominators
        points_3d = lambdas[:, np.newaxis] * directions
        all_points_3d.append(points_3d)


all_points = np.vstack(all_points_3d)
center = np.mean(all_points, axis=0)
centered = all_points - center
U, S, Vt = np.linalg.svd(centered)
normal = Vt[-1]
d = -np.dot(normal, center)
plane_errors = np.dot(all_points, normal) + d
abs_errors = np.abs(plane_errors)
bad = np.abs(plane_errors) > 10



for i, points in enumerate(all_points_3d):
    errors = np.dot(points, normal) + d
    e = np.abs(errors) > 10


#Delete later
img = cv.imread(r"D:\github2\hausmesse_3d_scanner\laser_calibraton_images\lasercal6.jpg")
gray = cv.cvtColor(img, cv.COLOR_BGR2GRAY)
ret, corners = cv.findChessboardCorners(gray, (9,6), None)
if ret:
    board_corners = np.array([
        corners[0],
        corners[8],
        corners[-9],
        corners[-1]
    ], dtype=np.int32)
    corners2 = cv.cornerSubPix(gray,corners, (11,11), (-1,-1), criteria)
    _, rvec, tvec,  = cv.solvePnP(objectPoints=objp, imagePoints=corners2, cameraMatrix=cameraMatrix, distCoeffs=distCoeffs)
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
    print(avg_per_line.shape)
    print(avg_per_line[:10])