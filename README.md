# ScanToPDF Studio

A web application and CLI toolkit that transforms smartphone photos of notebook pages, handwritten assignments, and physical documents into clean, perspective-straightened, professional PDF files.

---

## 🌟 Key Features

1. **User-Friendly Web Interface**:
   - **Drag & Drop Upload**: Drag multiple notebook photos (JPG, PNG, WEBP, HEIC, BMP).
   - **Mobile Camera Support**: Directly capture notebook pages via mobile browser camera.
   - **1-Click Demo**: Test the app immediately using the **"Try Sample Notes"** button.

2. **Automated OpenCV Document Processing**:
   - **4-Point Perspective Warp**: Detects page corners and straightens tilted/angled notebook shots into rectangular flat sheets.
   - **Axis-Aligned Bounding Crop**: Trims away messy desks and fabric backgrounds.
   - **B&W Adaptive Document Scan**: High-contrast thresholding that eliminates uneven shadows and turns dingy lighting into crisp white paper with sharp dark ink.
   - **CLAHE Enhanced Color Scan**: Boosts local contrast while preserving colored pens, diagrams, and highlighters.
   - **Smooth Grayscale**: Ideal for pencil sketches and math derivations.

3. **Interactive Page Management**:
   - Reorder pages with **Move Left / Move Right** controls.
   - Rotate individual pages or all pages simultaneously (**⟲ 90° CCW / ⟳ 90° CW**).
   - **Live Before/After Compare Modal**: Click any page thumbnail to see side-by-side comparisons and inspect the green OpenCV edge detection contour.

4. **Instant PDF Compilation**:
   - Customize output PDF file name.
   - One-click **Download PDF** with file size optimization via `img2pdf`.
   - **In-Browser PDF Viewer** for direct full-screen preview.

---

## 🚀 Running the Web Application

The web server is already running on:
👉 **[http://127.0.0.1:8000](http://127.0.0.1:8000)**

To run or restart the web server at any time:
```bash
./start_website.sh
```
Or directly with Python:
```bash
./scanenv/bin/python3 web_server.py --port 8000
```

---

## 💻 CLI Usage (Original Backend)

You can also run the command-line script directly as before:
```bash
# Process a folder of photos into a PDF:
./scanenv/bin/python3 scan_to_pdf.py photos/ -o scanned_notes.pdf

# Keep color instead of B&W:
./scanenv/bin/python3 scan_to_pdf.py photos/ -o notes_color.pdf --color

# Skip auto-crop:
./scanenv/bin/python3 scan_to_pdf.py photos/ -o full_frame.pdf --no-crop
```
