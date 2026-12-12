import cv2
import numpy as np

def analyze_notebook_image(image_path: str) -> dict:
    img = cv2.imread(image_path)
    if img is None:
        return {"start_y": 150, "line_step": 45, "left_margin": 150, "right_margin": 80}

    img = cv2.resize(img, (1650, 2340), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    height, width = gray.shape

    _, thresh = cv2.threshold(gray, 200, 255, cv2.THRESH_BINARY_INV)
    horizontal_sum = np.sum(thresh, axis=1)

    peaks = []
    threshold_val = width * 25 
    for i in range(1, len(horizontal_sum) - 1):
        if horizontal_sum[i] > horizontal_sum[i-1] and horizontal_sum[i] > horizontal_sum[i+1]:
            if horizontal_sum[i] > threshold_val:
                peaks.append(i)

    if len(peaks) > 5:
        line_diffs = np.diff(peaks)
        detected_line_step = int(np.median(line_diffs))
        start_y = peaks[0]
    else:
        detected_line_step = 45
        start_y = 180 

    vertical_sum = np.sum(thresh, axis=0)
    left_margin = 180 
    for x in range(50, int(width * 0.4)):
        if vertical_sum[x] > height * 50:
            left_margin = x + 20
            break

    return {
        "start_y": max(100, start_y),
        "line_step": max(30, detected_line_step),
        "left_margin": max(100, left_margin),
        "right_margin": 80
    }
