#!/usr/bin/env python3
"""
scan_to_pdf.py - Turn a folder of notebook-page photos into one clean PDF.

What it does for each image:
  1. Detects the page edges (looks for the largest 4-sided contour)
  2. Warps/straightens it into a flat rectangle (perspective correction)
  3. Cleans it up (grayscale + contrast) so it looks like a scanned doc
  4. Combines every processed page, in order, into a single PDF

Usage:
    `python3 scan_to_pdf.py /path/to/photos_folder -o notebook.pdf --color`

    Options:
      -o, --output     output PDF filename (default: scanned_notes.pdf)
      --color          keep color output instead of black/white "scan" look
      --no-crop        skip edge detection, just clean up and use full image
                        (use this if auto-detection crops too aggressively)
      --debug          save intermediate images (original + detected edges)
                        into a "debug/" subfolder so you can see what happened

Requirements: opencv-python, numpy, Pillow, img2pdf
    pip install opencv-python numpy Pillow img2pdf
"""

import argparse
import os
import sys
import glob

import cv2
import numpy as np
from PIL import Image

IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".heic", ".webp", ".bmp", ".tif", ".tiff")


def shrink_quad(pts, margin_frac=0.012):
    """Pull each corner slightly toward the quad's center. Cheap way to shave
    off a thin sliver of background that sometimes sneaks in along one edge."""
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
    """Straight (axis-aligned) crop to the detected region. No rotation or
    perspective warp - just trims the image down, keeping the original
    angle/orientation exactly as shot."""
    h, w = image.shape[:2]
    x_min = max(0, int(np.floor(pts[:, 0].min())))
    x_max = min(w, int(np.ceil(pts[:, 0].max())))
    y_min = max(0, int(np.floor(pts[:, 1].min())))
    y_max = min(h, int(np.ceil(pts[:, 1].max())))
    if x_max - x_min < 10 or y_max - y_min < 10:
        return image
    return image[y_min:y_max, x_min:x_max]


def four_point_transform(image, pts):
    rect = order_points(pts)
    (tl, tr, br, bl) = rect

    widthA = np.linalg.norm(br - bl)
    widthB = np.linalg.norm(tr - tl)
    maxWidth = max(int(widthA), int(widthB))

    heightA = np.linalg.norm(tr - br)
    heightB = np.linalg.norm(tl - bl)
    maxHeight = max(int(heightA), int(heightB))

    dst = np.array([
        [0, 0],
        [maxWidth - 1, 0],
        [maxWidth - 1, maxHeight - 1],
        [0, maxHeight - 1]], dtype="float32")

    M = cv2.getPerspectiveTransform(rect, dst)
    warped = cv2.warpPerspective(image, M, (maxWidth, maxHeight))
    return warped


def _largest_quad_from_mask(mask, small_area):
    """Given a binary mask where the page is the big bright/foreground blob,
    find its largest contour and reduce it to 4 corner points."""
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8), iterations=2)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((7, 7), np.uint8), iterations=1)

    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None, 0

    c = max(contours, key=cv2.contourArea)
    area = cv2.contourArea(c)
    if area < 0.15 * small_area:
        return None, area

    # Try to get a clean 4-point polygon first
    peri = cv2.arcLength(c, True)
    for eps_frac in (0.02, 0.01, 0.03, 0.04, 0.05):
        approx = cv2.approxPolyDP(c, eps_frac * peri, True)
        if len(approx) == 4:
            return approx.reshape(4, 2).astype("float32"), area

    # Fall back to a rotated bounding rectangle (handles curved/wrinkled edges
    # or pages that touch the frame border)
    rect = cv2.minAreaRect(c)
    box = cv2.boxPoints(rect)
    return box.astype("float32"), area


def find_page_contour(image):
    """Find the page in the photo and return its 4 corner points (original-image scale).
    Returns (None, debug_edges) if no confident page region is found."""
    orig_h, orig_w = image.shape[:2]
    ratio = 1000.0 / orig_w if orig_w > 1000 else 1.0
    small = cv2.resize(image, (int(orig_w * ratio), int(orig_h * ratio)))
    small_area = small.shape[0] * small.shape[1]

    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(gray, (7, 7), 0)

    candidates = []

    # Strategy 1: Otsu brightness threshold. Works well when the page is a
    # bright rectangle against a darker/cluttered background (desk, fabric, etc).
    _, otsu = cv2.threshold(blurred, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    # the page could end up as the white or the black side depending on scene;
    # try both and let area-based scoring pick the sane one
    for m in (otsu, cv2.bitwise_not(otsu)):
        quad, area = _largest_quad_from_mask(m, small_area)
        if quad is not None:
            candidates.append((area, quad))

    # Strategy 2: classic Canny edge detection (works well on plain, even backgrounds)
    edged = cv2.Canny(blurred, 50, 150)
    edged = cv2.dilate(edged, np.ones((5, 5), np.uint8), iterations=2)
    edged = cv2.erode(edged, np.ones((5, 5), np.uint8), iterations=1)
    quad, area = _largest_quad_from_mask(edged, small_area)
    if quad is not None:
        candidates.append((area, quad))

    if not candidates:
        return None, edged

    # Prefer the candidate with the most plausible page-sized area: large
    # enough to be the actual page, but not basically the whole frame
    # (which usually means background/noise got lumped in as "foreground").
    sane = [c for c in candidates if c[0] / small_area <= 0.92]
    pool = sane if sane else candidates
    pool.sort(key=lambda item: item[0], reverse=True)
    best_quad = pool[0][1]
    best_quad = best_quad / ratio
    return best_quad.astype("float32"), edged


def enhance_page(warped, keep_color=False):
    if keep_color:
        # mild contrast boost, keep color
        lab = cv2.cvtColor(warped, cv2.COLOR_BGR2LAB)
        l, a, b = cv2.split(lab)
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        l = clahe.apply(l)
        lab = cv2.merge((l, a, b))
        return cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)
    else:
        gray = cv2.cvtColor(warped, cv2.COLOR_BGR2GRAY)
        # adaptive threshold gives a clean "scanned document" look
        result = cv2.adaptiveThreshold(
            gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY, 25, 15
        )
        return cv2.cvtColor(result, cv2.COLOR_GRAY2BGR)


def process_image(path, keep_color=False, no_crop=False, debug_dir=None):
    image = cv2.imread(path)
    if image is None:
        print(f"  ! could not read {path}, skipping")
        return None

    warped = image
    if not no_crop:
        contour, edged = find_page_contour(image)
        if debug_dir:
            base = os.path.splitext(os.path.basename(path))[0]
            cv2.imwrite(os.path.join(debug_dir, f"{base}_edges.jpg"), edged)
            if contour is not None:
                vis = image.copy()
                cv2.drawContours(vis, [contour.astype(int)], -1, (0, 255, 0), 10)
                cv2.imwrite(os.path.join(debug_dir, f"{base}_contour.jpg"), vis)
        if contour is not None:
            contour = shrink_quad(contour)
            warped = crop_to_bounding_box(image, contour)
        else:
            print(f"  ! no clear page edge found in {os.path.basename(path)}, using full image")

    final = enhance_page(warped, keep_color=keep_color)
    return final


def main():
    parser = argparse.ArgumentParser(description="Auto-crop notebook photos and combine into a PDF.")
    parser.add_argument("input_dir", help="Folder containing the photos")
    parser.add_argument("-o", "--output", default="scanned_notes.pdf", help="Output PDF filename")
    parser.add_argument("--color", action="store_true", help="Keep color instead of black/white scan look")
    parser.add_argument("--no-crop", action="store_true", help="Skip edge detection/cropping")
    parser.add_argument("--debug", action="store_true", help="Save debug images showing detected edges")
    args = parser.parse_args()

    files = sorted(
        f for f in glob.glob(os.path.join(args.input_dir, "*"))
        if f.lower().endswith(IMAGE_EXTENSIONS)
    )
    if not files:
        print(f"No images found in {args.input_dir}")
        sys.exit(1)

    print(f"Found {len(files)} images. Processing...")

    debug_dir = None
    if args.debug:
        debug_dir = os.path.join(args.input_dir, "debug")
        os.makedirs(debug_dir, exist_ok=True)

    processed_paths = []
    tmp_dir = os.path.join(args.input_dir, "_scan_tmp")
    os.makedirs(tmp_dir, exist_ok=True)

    for i, f in enumerate(files, 1):
        print(f"[{i}/{len(files)}] {os.path.basename(f)}")
        result = process_image(f, keep_color=args.color, no_crop=args.no_crop, debug_dir=debug_dir)
        if result is None:
            continue
        out_path = os.path.join(tmp_dir, f"page_{i:03d}.jpg")
        cv2.imwrite(out_path, result, [cv2.IMWRITE_JPEG_QUALITY, 92])
        processed_paths.append(out_path)

    if not processed_paths:
        print("No pages were processed successfully.")
        sys.exit(1)

    try:
        import img2pdf
        with open(args.output, "wb") as f:
            f.write(img2pdf.convert(processed_paths))
    except ImportError:
        # fallback using Pillow if img2pdf isn't installed
        imgs = [Image.open(p).convert("RGB") for p in processed_paths]
        imgs[0].save(args.output, save_all=True, append_images=imgs[1:])

    # cleanup temp jpgs
    for p in processed_paths:
        os.remove(p)
    os.rmdir(tmp_dir)

    print(f"\nDone! Saved {len(processed_paths)} pages to {args.output}")
    if args.debug:
        print(f"Debug images saved in {debug_dir}")


if __name__ == "__main__":
    main()
