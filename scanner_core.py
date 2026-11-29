#!/usr/bin/env python3
"""
scanner_core.py - Core image processing and PDF compilation engine
for Scan-to-PDF web application and CLI.
"""

import os
import io
import cv2
import numpy as np
from PIL import Image

IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".heic", ".webp", ".bmp", ".tif", ".tiff")


def shrink_quad(pts, margin_frac=0.012):
    """Pull each corner slightly toward the quad's center to shave off background slivers."""
    center = pts.mean(axis=0)
    return center + (pts - center) * (1 - margin_frac)


def order_points(pts):
    """Order 4 points as: top-left, top-right, bottom-right, bottom-left."""
    rect = np.zeros((4, 2), dtype="float32")
    s = pts.sum(axis=1)
    rect[0] = pts[np.argmin(s)]
    rect[2] = pts[np.argmax(s)]
    diff = np.diff(pts, axis=1)
    rect[1] = pts[np.argmin(diff)]
    rect[3] = pts[np.argmax(diff)]
    return rect


def crop_to_bounding_box(image, pts):
    """Straight (axis-aligned) crop to the detected region without perspective warping."""
    h, w = image.shape[:2]
    x_min = max(0, int(np.floor(pts[:, 0].min())))
    x_max = min(w, int(np.ceil(pts[:, 0].max())))
    y_min = max(0, int(np.floor(pts[:, 1].min())))
    y_max = min(h, int(np.ceil(pts[:, 1].max())))
    if x_max - x_min < 10 or y_max - y_min < 10:
        return image
    return image[y_min:y_max, x_min:x_max]


def four_point_transform(image, pts):
    """Warp angled perspective into a true flat rectangular page."""
    rect = order_points(pts)
    (tl, tr, br, bl) = rect

    widthA = np.linalg.norm(br - bl)
    widthB = np.linalg.norm(tr - tl)
    maxWidth = max(int(widthA), int(widthB))

    heightA = np.linalg.norm(tr - br)
    heightB = np.linalg.norm(tl - bl)
    maxHeight = max(int(heightA), int(heightB))

    if maxWidth < 20 or maxHeight < 20:
        return image

    dst = np.array([
        [0, 0],
        [maxWidth - 1, 0],
        [maxWidth - 1, maxHeight - 1],
        [0, maxHeight - 1]], dtype="float32")

    M = cv2.getPerspectiveTransform(rect, dst)
    warped = cv2.warpPerspective(image, M, (maxWidth, maxHeight))
    return warped


def _largest_quad_from_mask(mask, small_area):
    """Given a binary mask where the page is the foreground, find its largest contour."""
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8), iterations=2)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((7, 7), np.uint8), iterations=1)

    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None, 0

    c = max(contours, key=cv2.contourArea)
    area = cv2.contourArea(c)
    if area < 0.15 * small_area:
        return None, area

    peri = cv2.arcLength(c, True)
    for eps_frac in (0.02, 0.01, 0.03, 0.04, 0.05):
        approx = cv2.approxPolyDP(c, eps_frac * peri, True)
        if len(approx) == 4:
            return approx.reshape(4, 2).astype("float32"), area

    rect = cv2.minAreaRect(c)
    box = cv2.boxPoints(rect)
    return box.astype("float32"), area


def find_page_contour(image):
    """Find the page in the photo and return (4_corner_points, debug_edges)."""
    orig_h, orig_w = image.shape[:2]
    ratio = 1000.0 / orig_w if orig_w > 1000 else 1.0
    small = cv2.resize(image, (int(orig_w * ratio), int(orig_h * ratio)))
    small_area = small.shape[0] * small.shape[1]

    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(gray, (7, 7), 0)

    candidates = []

    # Strategy 1: Otsu threshold
    _, otsu = cv2.threshold(blurred, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    for m in (otsu, cv2.bitwise_not(otsu)):
        quad, area = _largest_quad_from_mask(m, small_area)
        if quad is not None:
            candidates.append((area, quad))

    # Strategy 2: Canny edge detection
    edged = cv2.Canny(blurred, 50, 150)
    edged = cv2.dilate(edged, np.ones((5, 5), np.uint8), iterations=2)
    edged = cv2.erode(edged, np.ones((5, 5), np.uint8), iterations=1)
    quad, area = _largest_quad_from_mask(edged, small_area)
    if quad is not None:
        candidates.append((area, quad))

    if not candidates:
        return None, edged

    sane = [c for c in candidates if c[0] / small_area <= 0.92]
    pool = sane if sane else candidates
    pool.sort(key=lambda item: item[0], reverse=True)
    best_quad = pool[0][1]
    best_quad = best_quad / ratio
    return best_quad.astype("float32"), edged


def rotate_image(image, angle):
    """Rotate image by 0, 90, 180, or 270 degrees clockwise."""
    angle = int(angle) % 360
    if angle == 90:
        return cv2.rotate(image, cv2.ROTATE_90_CLOCKWISE)
    elif angle == 180:
        return cv2.rotate(image, cv2.ROTATE_180)
    elif angle == 270:
        return cv2.rotate(image, cv2.ROTATE_90_COUNTERCLOCKWISE)
    return image


def enhance_page(warped, mode="bw"):
    """
    Apply document enhancement:
    - 'bw': Adaptive Gaussian thresholding (crisp b&w document)
    - 'color': CLAHE contrast boost on lightness in LAB space
    - 'grayscale': CLAHE contrast boost in grayscale
    - 'original': No modification
    """
    if mode == "color":
        lab = cv2.cvtColor(warped, cv2.COLOR_BGR2LAB)
        l, a, b = cv2.split(lab)
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        l = clahe.apply(l)
        lab = cv2.merge((l, a, b))
        return cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)
    elif mode == "grayscale":
        gray = cv2.cvtColor(warped, cv2.COLOR_BGR2GRAY)
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        enhanced_gray = clahe.apply(gray)
        return cv2.cvtColor(enhanced_gray, cv2.COLOR_GRAY2BGR)
    elif mode == "original":
        return warped
    else:  # default 'bw'
        gray = cv2.cvtColor(warped, cv2.COLOR_BGR2GRAY)
        result = cv2.adaptiveThreshold(
            gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY, 25, 15
        )
        return cv2.cvtColor(result, cv2.COLOR_GRAY2BGR)


def process_image_array(
    image,
    crop_mode="perspective",
    enhance_mode="bw",
    rotation=0,
    return_debug=False
):
    """
    Full pipeline on a numpy BGR image array.
    crop_mode: 'perspective' (straighten quad), 'bbox' (crop bounding box), 'none' (no crop)
    enhance_mode: 'bw', 'color', 'grayscale', 'original'
    rotation: 0, 90, 180, 270
    """
    if image is None:
        return None, None

    # 1. Rotate first if specified
    if rotation:
        image = rotate_image(image, rotation)

    debug_vis = None
    contour = None

    # 2. Page detection & crop
    if crop_mode != "none":
        contour, _ = find_page_contour(image)
        if return_debug:
            debug_vis = image.copy()
            if contour is not None:
                pts = contour.astype(int)
                cv2.drawContours(debug_vis, [pts], -1, (0, 255, 0), 4)
                for pt in pts:
                    cv2.circle(debug_vis, tuple(pt), 8, (0, 0, 255), -1)

        if contour is not None:
            contour = shrink_quad(contour)
            if crop_mode == "perspective":
                warped = four_point_transform(image, contour)
            else:  # bbox
                warped = crop_to_bounding_box(image, contour)
        else:
            warped = image
    else:
        warped = image

    # 3. Enhance
    final = enhance_page(warped, mode=enhance_mode)
    return final, debug_vis


def create_thumbnail(image, max_dim=300):
    """Generate a lightweight thumbnail for UI grids."""
    h, w = image.shape[:2]
    scale = min(max_dim / max(h, w), 1.0)
    if scale < 1.0:
        return cv2.resize(image, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
    return image


def encode_image_jpg(image, quality=90):
    """Encode an OpenCV BGR image into JPEG bytes."""
    success, buffer = cv2.imencode(".jpg", image, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    if success:
        return buffer.tobytes()
    return None


def generate_pdf_from_paths(image_paths, output_pdf_path):
    """Combine a list of processed image file paths into a single PDF."""
    try:
        import img2pdf
        with open(output_pdf_path, "wb") as f:
            f.write(img2pdf.convert(image_paths))
        return True
    except Exception:
        # Fallback to Pillow
        imgs = [Image.open(p).convert("RGB") for p in image_paths]
        if not imgs:
            return False
        imgs[0].save(output_pdf_path, save_all=True, append_images=imgs[1:])
        return True
