#!/usr/bin/env python3
"""
web_server.py - Starlette/Uvicorn backend web server for Scan-to-PDF.
Provides REST APIs for file upload, live page preview, reordering,
perspective crop/enhancement configuration, and high-speed PDF compilation.
"""

import os
import sys
import uuid
import shutil
import base64
import argparse
import tempfile
import cv2
import numpy as np

# Ensure local scanner_core is available
import scanner_core

from starlette.applications import Starlette
from starlette.routing import Route, Mount
from starlette.staticfiles import StaticFiles
from starlette.responses import JSONResponse, FileResponse, Response
from starlette.middleware import Middleware
from starlette.middleware.cors import CORSMiddleware

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")

# Use /tmp on Vercel/serverless environments where root filesystem is read-only
if os.environ.get("VERCEL") or os.environ.get("AWS_LAMBDA_FUNCTION_NAME"):
    TMP_ROOT = tempfile.gettempdir()
    UPLOAD_BASE_DIR = os.path.join(TMP_ROOT, "scan_to_pdf", "sessions")
    OUTPUT_BASE_DIR = os.path.join(TMP_ROOT, "scan_to_pdf", "outputs")
    SAMPLES_DIR = os.path.join(TMP_ROOT, "scan_to_pdf", "samples")
else:
    UPLOAD_BASE_DIR = os.path.join(BASE_DIR, "storage", "sessions")
    OUTPUT_BASE_DIR = os.path.join(BASE_DIR, "storage", "outputs")
    SAMPLES_DIR = os.path.join(STATIC_DIR, "samples")

try:
    os.makedirs(UPLOAD_BASE_DIR, exist_ok=True)
    os.makedirs(OUTPUT_BASE_DIR, exist_ok=True)
    os.makedirs(SAMPLES_DIR, exist_ok=True)
except Exception as e:
    print(f"Notice: Read-only storage warning: {e}")

# In-memory session registry: session_id -> list of page dicts
# {
#   "session_id": str,
#   "pages": [ { "id": str, "filename": str, "path": str, "width": int, "height": int, ... } ]
# }
sessions = {}


def format_file_size(size_bytes):
    """Format bytes into readable KB/MB."""
    if size_bytes < 1024:
        return f"{size_bytes} B"
    elif size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    else:
        return f"{size_bytes / (1024 * 1024):.2f} MB"


async def index_view(request):
    """Serve the single-page application index.html."""
    index_path = os.path.join(STATIC_DIR, "index.html")
    if os.path.exists(index_path):
        return FileResponse(index_path, media_type="text/html")
    return Response("Scan to PDF Web App is starting...", media_type="text/plain")


async def upload_files(request):
    """
    Handle multi-file photo uploads.
    Accepts multipart form with 'files' field and optional 'session_id'.
    """
    try:
        form = await request.form()
        session_id = form.get("session_id")
        if not session_id or session_id not in sessions:
            session_id = str(uuid.uuid4())
            sessions[session_id] = {
                "pages": []
            }

        session_folder = os.path.join(UPLOAD_BASE_DIR, session_id)
        os.makedirs(session_folder, exist_ok=True)

        uploaded_files = form.getlist("files")
        if not uploaded_files:
            return JSONResponse({"error": "No files uploaded"}, status_code=400)

        new_pages = []
        for file_item in uploaded_files:
            filename = getattr(file_item, "filename", "unnamed.jpg")
            ext = os.path.splitext(filename)[1].lower()
            if ext not in scanner_core.IMAGE_EXTENSIONS and ext not in (".jpg", ".jpeg", ".png"):
                ext = ".jpg"

            page_id = f"page_{uuid.uuid4().hex[:8]}"
            save_path = os.path.join(session_folder, f"{page_id}{ext}")

            # Read content from file-like UploadFile
            content = await file_item.read()
            if not content:
                continue

            with open(save_path, "wb") as f:
                f.write(content)

            # Read dimensions with cv2
            img = cv2.imread(save_path)
            if img is None:
                # Try Pillow fallback
                try:
                    from PIL import Image
                    with Image.open(save_path) as pil_img:
                        pil_rgb = pil_img.convert("RGB")
                        img = cv2.cvtColor(np.array(pil_rgb), cv2.COLOR_RGB2BGR)
                        cv2.imwrite(save_path, img)
                except Exception:
                    continue

            if img is None:
                continue

            h, w = img.shape[:2]
            # Create thumbnail
            thumb = scanner_core.create_thumbnail(img, max_dim=350)
            thumb_path = os.path.join(session_folder, f"{page_id}_thumb.jpg")
            cv2.imwrite(thumb_path, thumb, [int(cv2.IMWRITE_JPEG_QUALITY), 80])

            page_info = {
                "id": page_id,
                "filename": filename,
                "path": save_path,
                "thumb_path": thumb_path,
                "width": w,
                "height": h,
                "rotation": 0,
                "crop_mode": "perspective",
                "enhance_mode": "bw",
            }
            sessions[session_id]["pages"].append(page_info)
            new_pages.append({
                "id": page_id,
                "filename": filename,
                "width": w,
                "height": h,
                "rotation": 0,
                "crop_mode": "perspective",
                "enhance_mode": "bw",
                "thumb_url": f"/api/thumbnail/{session_id}/{page_id}",
            })

        return JSONResponse({
            "session_id": session_id,
            "pages": [
                {
                    "id": p["id"],
                    "filename": p["filename"],
                    "width": p["width"],
                    "height": p["height"],
                    "rotation": p["rotation"],
                    "crop_mode": p["crop_mode"],
                    "enhance_mode": p["enhance_mode"],
                    "thumb_url": f"/api/thumbnail/{session_id}/{p['id']}",
                }
                for p in sessions[session_id]["pages"]
            ]
        })
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


async def load_sample_notes(request):
    """
    Copy built-in sample notebook photos into a fresh session
    so the user can immediately test drive the application with 1 click.
    """
    try:
        session_id = str(uuid.uuid4())
        session_folder = os.path.join(UPLOAD_BASE_DIR, session_id)
        os.makedirs(session_folder, exist_ok=True)
        sessions[session_id] = {"pages": []}

        sample_files = [
            ("sample_notes_1.jpg", "Physics_Mechanics_Lecture.jpg", 1),
            ("sample_notes_2.jpg", "Calculus_Optimization_Summary.jpg", 2),
        ]

        for sfile, display_name, sidx in sample_files:
            src = os.path.join(SAMPLES_DIR, sfile)
            page_id = f"page_{uuid.uuid4().hex[:8]}"
            dst = os.path.join(session_folder, f"{page_id}.jpg")

            if os.path.exists(src):
                shutil.copyfile(src, dst)
                img = cv2.imread(dst)
            else:
                # Generate sample in memory if static file not bundled
                pw, ph = 800, 1100
                page = np.full((ph, pw, 3), 250, dtype=np.uint8)
                for y in range(120, ph - 60, 35):
                    cv2.line(page, (60, y), (pw - 40, y), (220, 200, 190), 1)
                cv2.line(page, (130, 40), (130, ph - 40), (180, 180, 240), 2)
                if sidx == 1:
                    cv2.putText(page, 'Lecture 04: Newton Mechanics', (150, 95), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (40, 40, 40), 2)
                    cv2.putText(page, 'F_net = m * a = dp/dt', (180, 190), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (20, 20, 30), 2)
                    cv2.putText(page, 'W = Integral( F . dr ) = Delta K', (180, 270), cv2.FONT_HERSHEY_SIMPLEX, 0.75, (20, 20, 30), 2)
                else:
                    cv2.putText(page, 'Calculus & Optimization', (100, 70), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (30, 30, 80), 2)
                    cv2.putText(page, 'theta_{t+1} = theta_t - alpha * grad(J)', (120, 185), cv2.FONT_HERSHEY_SIMPLEX, 0.75, (10, 10, 20), 2)
                bg_w, bg_h = 1100, 1400
                desk = np.zeros((bg_h, bg_w, 3), dtype=np.uint8)
                desk[:] = (45, 65, 95)
                src_pts = np.float32([[0, 0], [pw, 0], [pw, ph], [0, ph]])
                dst_pts = np.float32([[140, 110], [920, 150], [890, 1290], [110, 1240]])
                M = cv2.getPerspectiveTransform(src_pts, dst_pts)
                warped = cv2.warpPerspective(page, M, (bg_w, bg_h))
                mask = cv2.warpPerspective(np.ones((ph, pw), dtype=np.uint8) * 255, M, (bg_w, bg_h))
                desk[mask > 0] = warped[mask > 0]
                img = desk
                cv2.imwrite(dst, img)

            if img is None:
                continue

            h, w = img.shape[:2]
            thumb = scanner_core.create_thumbnail(img, max_dim=350)
            thumb_path = os.path.join(session_folder, f"{page_id}_thumb.jpg")
            cv2.imwrite(thumb_path, thumb, [int(cv2.IMWRITE_JPEG_QUALITY), 80])

            page_info = {
                "id": page_id,
                "filename": display_name,
                "path": dst,
                "thumb_path": thumb_path,
                "width": w,
                "height": h,
                "rotation": 0,
                "crop_mode": "perspective",
                "enhance_mode": "bw",
            }
            sessions[session_id]["pages"].append(page_info)

        return JSONResponse({
            "session_id": session_id,
            "pages": [
                {
                    "id": p["id"],
                    "filename": p["filename"],
                    "width": p["width"],
                    "height": p["height"],
                    "rotation": p["rotation"],
                    "crop_mode": p["crop_mode"],
                    "enhance_mode": p["enhance_mode"],
                    "thumb_url": f"/api/thumbnail/{session_id}/{p['id']}",
                }
                for p in sessions[session_id]["pages"]
            ]
        })
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


async def get_thumbnail(request):
    """Serve the thumbnail image for a specific page."""
    session_id = request.path_params.get("session_id")
    page_id = request.path_params.get("page_id")

    if session_id not in sessions:
        return Response("Session not found", status_code=404)

    page = next((p for p in sessions[session_id]["pages"] if p["id"] == page_id), None)
    if not page or not os.path.exists(page.get("thumb_path", "")):
        return Response("Thumbnail not found", status_code=404)

    return FileResponse(page["thumb_path"], media_type="image/jpeg")


async def preview_page(request):
    """
    Generate an instant preview for a page with selected settings.
    Accepts JSON with:
      - session_id
      - page_id
      - crop_mode: 'perspective', 'bbox', 'none'
      - enhance_mode: 'bw', 'color', 'grayscale', 'original'
      - rotation: 0, 90, 180, 270
    Returns base64 data URLs for:
      - Processed preview
      - Debug contour overlay
      - Rotated original
    """
    try:
        data = await request.json()
        session_id = data.get("session_id")
        page_id = data.get("page_id")
        crop_mode = data.get("crop_mode", "perspective")
        enhance_mode = data.get("enhance_mode", "bw")
        rotation = int(data.get("rotation", 0))

        if session_id not in sessions:
            return JSONResponse({"error": "Session not found"}, status_code=404)

        page = next((p for p in sessions[session_id]["pages"] if p["id"] == page_id), None)
        if not page or not os.path.exists(page["path"]):
            return JSONResponse({"error": "Page not found"}, status_code=404)

        orig_img = cv2.imread(page["path"])
        if orig_img is None:
            return JSONResponse({"error": "Failed to read image"}, status_code=500)

        # Scale down for ultra-fast web preview if very large
        h, w = orig_img.shape[:2]
        preview_scale = 1.0
        if max(h, w) > 1200:
            preview_scale = 1200.0 / max(h, w)
            proc_img = cv2.resize(orig_img, (int(w * preview_scale), int(h * preview_scale)))
        else:
            proc_img = orig_img

        processed, debug_vis = scanner_core.process_image_array(
            proc_img,
            crop_mode=crop_mode,
            enhance_mode=enhance_mode,
            rotation=rotation,
            return_debug=True
        )

        # Rotated original for comparison
        rotated_orig = scanner_core.rotate_image(proc_img, rotation)

        # Encode to JPEG
        processed_jpg = scanner_core.encode_image_jpg(processed, quality=85)
        debug_jpg = scanner_core.encode_image_jpg(debug_vis, quality=80) if debug_vis is not None else None
        orig_jpg = scanner_core.encode_image_jpg(rotated_orig, quality=80)

        processed_b64 = f"data:image/jpeg;base64,{base64.b64encode(processed_jpg).decode('utf-8')}"
        debug_b64 = f"data:image/jpeg;base64,{base64.b64encode(debug_jpg).decode('utf-8')}" if debug_jpg else None
        orig_b64 = f"data:image/jpeg;base64,{base64.b64encode(orig_jpg).decode('utf-8')}"

        ph, pw = processed.shape[:2]
        return JSONResponse({
            "processed_url": processed_b64,
            "debug_url": debug_b64,
            "original_url": orig_b64,
            "output_dimensions": {"width": pw, "height": ph},
            "crop_mode": crop_mode,
            "enhance_mode": enhance_mode,
            "rotation": rotation
        })
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


async def delete_page(request):
    """Remove a page from a session."""
    try:
        session_id = request.path_params.get("session_id")
        page_id = request.path_params.get("page_id")

        if session_id not in sessions:
            return JSONResponse({"error": "Session not found"}, status_code=404)

        pages = sessions[session_id]["pages"]
        sessions[session_id]["pages"] = [p for p in pages if p["id"] != page_id]

        return JSONResponse({"success": True, "remaining_count": len(sessions[session_id]["pages"])})
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


async def generate_pdf(request):
    """
    Process all ordered pages and compile them into a high-quality PDF.
    Accepts JSON:
    {
      "session_id": "...",
      "filename": "Scanned_Document.pdf",
      "pages": [
        {
          "id": "...",
          "crop_mode": "perspective" | "bbox" | "none",
          "enhance_mode": "bw" | "color" | "grayscale" | "original",
          "rotation": 0 | 90 | 180 | 270
        }
      ]
    }
    """
    try:
        data = await request.json()
        session_id = data.get("session_id")
        raw_filename = data.get("filename", "Scanned_Notebook.pdf").strip()
        if not raw_filename.lower().endswith(".pdf"):
            raw_filename += ".pdf"
        # Sanitize filename
        safe_filename = "".join(c for c in raw_filename if c.isalnum() or c in " ._-").strip()
        if not safe_filename:
            safe_filename = "scanned_document.pdf"

        page_configs = data.get("pages", [])

        if session_id not in sessions:
            return JSONResponse({"error": "Session not found"}, status_code=404)

        session_pages = {p["id"]: p for p in sessions[session_id]["pages"]}
        if not page_configs:
            # Use all pages in session order
            page_configs = [
                {
                    "id": p["id"],
                    "crop_mode": p.get("crop_mode", "perspective"),
                    "enhance_mode": p.get("enhance_mode", "bw"),
                    "rotation": p.get("rotation", 0),
                }
                for p in sessions[session_id]["pages"]
            ]

        if not page_configs:
            return JSONResponse({"error": "No pages to process"}, status_code=400)

        # Temporary directory for high-res processed page images
        pdf_id = f"pdf_{uuid.uuid4().hex[:12]}"
        temp_proc_dir = os.path.join(UPLOAD_BASE_DIR, session_id, f"temp_{pdf_id}")
        os.makedirs(temp_proc_dir, exist_ok=True)

        processed_paths = []
        for index, p_cfg in enumerate(page_configs, 1):
            p_id = p_cfg.get("id")
            if p_id not in session_pages:
                continue

            page_info = session_pages[p_id]
            img = cv2.imread(page_info["path"])
            if img is None:
                continue

            crop_mode = p_cfg.get("crop_mode", "perspective")
            enhance_mode = p_cfg.get("enhance_mode", "bw")
            rotation = int(p_cfg.get("rotation", 0))

            processed, _ = scanner_core.process_image_array(
                img,
                crop_mode=crop_mode,
                enhance_mode=enhance_mode,
                rotation=rotation,
                return_debug=False
            )

            out_jpg_path = os.path.join(temp_proc_dir, f"page_{index:03d}.jpg")
            cv2.imwrite(out_jpg_path, processed, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
            processed_paths.append(out_jpg_path)

        if not processed_paths:
            shutil.rmtree(temp_proc_dir, ignore_errors=True)
            return JSONResponse({"error": "Failed to process any pages"}, status_code=500)

        output_pdf_path = os.path.join(OUTPUT_BASE_DIR, f"{pdf_id}.pdf")
        success = scanner_core.generate_pdf_from_paths(processed_paths, output_pdf_path)

        # Cleanup temp individual page jpgs
        shutil.rmtree(temp_proc_dir, ignore_errors=True)

        if not success or not os.path.exists(output_pdf_path):
            return JSONResponse({"error": "Failed to compile PDF document"}, status_code=500)

        file_size = os.path.getsize(output_pdf_path)

        return JSONResponse({
            "success": True,
            "pdf_id": pdf_id,
            "filename": safe_filename,
            "total_pages": len(processed_paths),
            "file_size": file_size,
            "file_size_formatted": format_file_size(file_size),
            "download_url": f"/api/download/{pdf_id}?name={safe_filename}",
            "view_url": f"/api/view/{pdf_id}",
        })
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


async def download_pdf(request):
    """Download generated PDF as file attachment."""
    pdf_id = request.path_params.get("pdf_id")
    target_path = os.path.join(OUTPUT_BASE_DIR, f"{pdf_id}.pdf")
    if not os.path.exists(target_path):
        return Response("PDF file not found or expired", status_code=404)

    client_name = request.query_params.get("name", "scanned_document.pdf")
    return FileResponse(
        target_path,
        media_type="application/pdf",
        filename=client_name
    )


async def view_pdf(request):
    """Stream generated PDF inline for in-browser viewer."""
    pdf_id = request.path_params.get("pdf_id")
    target_path = os.path.join(OUTPUT_BASE_DIR, f"{pdf_id}.pdf")
    if not os.path.exists(target_path):
        return Response("PDF file not found", status_code=404)

    return FileResponse(
        target_path,
        media_type="application/pdf",
        headers={"Content-Disposition": "inline"}
    )


routes = [
    Route("/", endpoint=index_view, methods=["GET"]),
    Route("/api/upload", endpoint=upload_files, methods=["POST"]),
    Route("/api/load-samples", endpoint=load_sample_notes, methods=["POST"]),
    Route("/api/thumbnail/{session_id}/{page_id}", endpoint=get_thumbnail, methods=["GET"]),
    Route("/api/preview", endpoint=preview_page, methods=["POST"]),
    Route("/api/delete/{session_id}/{page_id}", endpoint=delete_page, methods=["DELETE", "POST"]),
    Route("/api/generate-pdf", endpoint=generate_pdf, methods=["POST"]),
    Route("/api/download/{pdf_id}", endpoint=download_pdf, methods=["GET"]),
    Route("/api/view/{pdf_id}", endpoint=view_pdf, methods=["GET"]),
    Mount("/static", app=StaticFiles(directory=STATIC_DIR), name="static"),
]

middleware = [
    Middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )
]

app = Starlette(debug=True, routes=routes, middleware=middleware)


def main():
    parser = argparse.ArgumentParser(description="Scan-to-PDF Web Server")
    parser.add_argument("--host", default="127.0.0.1", help="Host interface (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="Port to listen on (default: 8000)")
    args = parser.parse_args()

    print(f"===========================================================")
    print(f"  Scan-to-PDF Web App is running!")
    print(f"  Open in your browser: http://{args.host}:{args.port}")
    print(f"===========================================================")
    import uvicorn
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
