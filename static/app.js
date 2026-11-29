/**
 * app.js - ScanToPDF Studio Architectural Interface Controller
 * Powers interactive concentric polygon nexus, dynamic page desk,
 * OpenCV live edge/scan preview, and PDF generation.
 */

document.addEventListener("DOMContentLoaded", () => {
  // Application State
  let sessionId = null;
  let pages = [];
  let globalSettings = {
    enhance_mode: "bw",
    crop_mode: "perspective"
  };

  let activePreviewPage = null;
  let activePreviewData = null;
  let activePreviewTab = "processed";

  // Mode cycle maps for the satellite (+) buttons
  const enhanceModes = ["bw", "color", "grayscale", "original"];
  const cropModes = ["perspective", "bbox", "none"];

  // DOM Elements
  const heroStage = document.getElementById("heroStage");
  const workspaceDeck = document.getElementById("workspaceDeck");
  const pdfExportDock = document.getElementById("pdfExportDock");
  const dropzoneWrapper = document.getElementById("dropzoneWrapper");
  const dropzoneCenter = document.getElementById("dropzoneCenter");
  const nexusStatusText = document.getElementById("nexusStatusText");

  const fileInput = document.getElementById("fileInput");
  const addMoreInput = document.getElementById("addMoreInput");
  const btnNavMenu = document.getElementById("btnNavMenu");
  const btnTrySample = document.getElementById("btnTrySample");
  const btnClearAll = document.getElementById("btnClearAll");

  if (btnNavMenu) {
    btnNavMenu.addEventListener("click", () => {
      showToast("ScanToPDF Studio — Neural CV document rectification");
    });
  }

  const btnQuickModeToggle = document.getElementById("btnQuickModeToggle");
  const btnQuickCropToggle = document.getElementById("btnQuickCropToggle");

  const enhancePills = document.getElementById("enhancePills");
  const cropPills = document.getElementById("cropPills");
  const btnApplyAll = document.getElementById("btnApplyAll");
  const btnRotateAll = document.getElementById("btnRotateAll");

  const pagesGrid = document.getElementById("pagesGrid");
  const pageCountDisplay = document.getElementById("pageCountDisplay");
  const pdfFilenameInput = document.getElementById("pdfFilenameInput");
  const btnGeneratePdf = document.getElementById("btnGeneratePdf");

  // Loading Overlay
  const globalLoading = document.getElementById("globalLoading");
  const loadingTitle = document.getElementById("loadingTitle");
  const loadingMessage = document.getElementById("loadingMessage");

  // Modals
  const previewModal = document.getElementById("previewModal");
  const btnClosePreviewModal = document.getElementById("btnClosePreviewModal");
  const previewModalTitle = document.getElementById("previewModalTitle");
  const previewSingleView = document.getElementById("previewSingleView");
  const previewCompareView = document.getElementById("previewCompareView");
  const previewMainImg = document.getElementById("previewMainImg");
  const previewOrigImg = document.getElementById("previewOrigImg");
  const previewCompareProcessedImg = document.getElementById("previewCompareProcessedImg");
  const previewLoading = document.getElementById("previewLoading");

  const modalEnhanceSelect = document.getElementById("modalEnhanceSelect");
  const modalCropSelect = document.getElementById("modalCropSelect");
  const modalRotateCcw = document.getElementById("modalRotateCcw");
  const modalRotateCw = document.getElementById("modalRotateCw");
  const modalApplyPageBtn = document.getElementById("modalApplyPageBtn");

  const resultModal = document.getElementById("resultModal");
  const btnCloseResultModal = document.getElementById("btnCloseResultModal");
  const resultPdfName = document.getElementById("resultPdfName");
  const resultPageCount = document.getElementById("resultPageCount");
  const resultFileSize = document.getElementById("resultFileSize");
  const btnDownloadLink = document.getElementById("btnDownloadLink");
  const btnViewPdfInline = document.getElementById("btnViewPdfInline");

  const pdfViewerModal = document.getElementById("pdfViewerModal");
  const btnClosePdfViewer = document.getElementById("btnClosePdfViewer");
  const pdfIframe = document.getElementById("pdfIframe");
  const pdfViewerDownloadBtn = document.getElementById("pdfViewerDownloadBtn");

  const toastContainer = document.getElementById("toastContainer");

  // Toast Notification
  function showToast(message, isError = false) {
    const toast = document.createElement("div");
    toast.className = `cyber-toast ${isError ? "error" : ""}`;
    toast.textContent = message;
    toastContainer.appendChild(toast);
    setTimeout(() => {
      toast.style.opacity = "0";
      toast.style.transform = "translateX(20px)";
      toast.style.transition = "all 0.3s ease";
      setTimeout(() => toast.remove(), 300);
    }, 3000);
  }

  function showLoading(title, message) {
    loadingTitle.textContent = title || "PROCESSING";
    loadingMessage.textContent = message || "Please wait...";
    globalLoading.style.display = "flex";
  }

  function hideLoading() {
    globalLoading.style.display = "none";
  }

  // File Upload Logic
  async function uploadFiles(fileList) {
    if (!fileList || fileList.length === 0) return;

    showLoading("INTAKE PHOTOS", `Processing ${fileList.length} document image(s)...`);
    const formData = new FormData();
    if (sessionId) {
      formData.append("session_id", sessionId);
    }
    for (let i = 0; i < fileList.length; i++) {
      formData.append("files", fileList[i]);
    }

    try {
      const res = await fetch("/api/upload", {
        method: "POST",
        body: formData,
      });
      const data = await res.json();
      hideLoading();

      if (data.error) {
        showToast(data.error, true);
        return;
      }

      sessionId = data.session_id;
      pages = data.pages.map(p => ({
        ...p,
        crop_mode: globalSettings.crop_mode,
        enhance_mode: globalSettings.enhance_mode,
        rotation: p.rotation || 0
      }));

      renderDeck();
      showToast(`Added ${fileList.length} page(s) to deck`);
    } catch (err) {
      hideLoading();
      showToast("Upload failed: " + err.message, true);
    }
  }

  async function loadSampleNotes() {
    showLoading("LOADING SAMPLE ARCHITECTURE", "Injecting sample notebook pages into workspace...");
    try {
      const res = await fetch("/api/load-samples", { method: "POST" });
      const data = await res.json();
      hideLoading();

      if (data.error) {
        showToast(data.error, true);
        return;
      }

      sessionId = data.session_id;
      pages = data.pages.map(p => ({
        ...p,
        crop_mode: globalSettings.crop_mode,
        enhance_mode: globalSettings.enhance_mode,
        rotation: p.rotation || 0
      }));

      renderDeck();
      showToast("Sample notes loaded! Ready to inspect & compile");
    } catch (err) {
      hideLoading();
      showToast("Failed to load sample: " + err.message, true);
    }
  }

  // Drag & Drop on Central Concentric Polygon
  ["dragenter", "dragover"].forEach(evt => {
    window.addEventListener(evt, (e) => {
      e.preventDefault();
      dropzoneWrapper.classList.add("dragover");
    });
  });

  ["dragleave", "drop"].forEach(evt => {
    window.addEventListener(evt, (e) => {
      e.preventDefault();
      dropzoneWrapper.classList.remove("dragover");
    });
  });

  window.addEventListener("drop", (e) => {
    e.preventDefault();
    dropzoneWrapper.classList.remove("dragover");
    if (e.dataTransfer && e.dataTransfer.files.length > 0) {
      uploadFiles(e.dataTransfer.files);
    }
  });

  dropzoneCenter.addEventListener("click", () => {
    fileInput.click();
  });

  fileInput.addEventListener("change", (e) => {
    if (e.target.files && e.target.files.length > 0) {
      uploadFiles(e.target.files);
      e.target.value = "";
    }
  });

  addMoreInput.addEventListener("change", (e) => {
    if (e.target.files && e.target.files.length > 0) {
      uploadFiles(e.target.files);
      e.target.value = "";
    }
  });

  btnTrySample.addEventListener("click", () => {
    loadSampleNotes();
  });

  btnClearAll.addEventListener("click", () => {
    if (confirm("Clear all pages from the document deck?")) {
      pages = [];
      sessionId = null;
      renderDeck();
      showToast("Deck cleared");
    }
  });

  // Satellite Node (+) cycle toggles
  btnQuickModeToggle.addEventListener("click", (e) => {
    e.stopPropagation();
    const curIdx = enhanceModes.indexOf(globalSettings.enhance_mode);
    const nextMode = enhanceModes[(curIdx + 1) % enhanceModes.length];
    globalSettings.enhance_mode = nextMode;

    enhancePills.querySelectorAll(".hud-pill").forEach(pill => {
      pill.classList.toggle("active", pill.getAttribute("data-enhance") === nextMode);
    });

    const labels = { bw: "B&W Clean", color: "Color CLAHE", grayscale: "Smooth Gray", original: "Raw Color" };
    showToast(`Global Mode: ${labels[nextMode]}`);
  });

  btnQuickCropToggle.addEventListener("click", (e) => {
    e.stopPropagation();
    const curIdx = cropModes.indexOf(globalSettings.crop_mode);
    const nextMode = cropModes[(curIdx + 1) % cropModes.length];
    globalSettings.crop_mode = nextMode;

    cropPills.querySelectorAll(".hud-pill").forEach(pill => {
      pill.classList.toggle("active", pill.getAttribute("data-crop") === nextMode);
    });

    const labels = { perspective: "4-Pt Perspective", bbox: "Bounding Crop", none: "Full Frame" };
    showToast(`Global Crop: ${labels[nextMode]}`);
  });

  // HUD Bar Pills
  enhancePills.querySelectorAll(".hud-pill").forEach(pill => {
    pill.addEventListener("click", () => {
      enhancePills.querySelectorAll(".hud-pill").forEach(p => p.classList.remove("active"));
      pill.classList.add("active");
      globalSettings.enhance_mode = pill.getAttribute("data-enhance");
      showToast(`Filter set to ${pill.textContent.trim()}`);
    });
  });

  cropPills.querySelectorAll(".hud-pill").forEach(pill => {
    pill.addEventListener("click", () => {
      cropPills.querySelectorAll(".hud-pill").forEach(p => p.classList.remove("active"));
      pill.classList.add("active");
      globalSettings.crop_mode = pill.getAttribute("data-crop");
      showToast(`Crop set to ${pill.textContent.trim()}`);
    });
  });

  btnApplyAll.addEventListener("click", () => {
    pages.forEach(p => {
      p.enhance_mode = globalSettings.enhance_mode;
      p.crop_mode = globalSettings.crop_mode;
    });
    renderDeck();
    showToast("Applied global parameters to all pages");
  });

  btnRotateAll.addEventListener("click", () => {
    pages.forEach(p => {
      p.rotation = ((p.rotation || 0) + 90) % 360;
    });
    renderDeck();
    showToast("Deck rotated 90° clockwise");
  });

  // Render Workspace Deck
  function renderDeck() {
    if (pages.length === 0) {
      workspaceDeck.style.display = "none";
      pdfExportDock.style.display = "none";
      btnClearAll.style.display = "none";
      heroStage.style.display = "flex";
      nexusStatusText.textContent = "Drop notebook pages or click any (+) node to begin";
      return;
    }

    workspaceDeck.style.display = "block";
    pdfExportDock.style.display = "block";
    btnClearAll.style.display = "inline-flex";
    heroStage.style.display = "none"; // Hide hero to focus on document deck
    pageCountDisplay.textContent = `${pages.length} Page${pages.length === 1 ? "" : "s"}`;

    pagesGrid.innerHTML = "";

    const enhanceNames = {
      bw: "B&W Clean",
      color: "Color CLAHE",
      grayscale: "Smooth Gray",
      original: "Raw Photo"
    };

    const cropNames = {
      perspective: "4-Pt Warp",
      bbox: "Bounding Crop",
      none: "Full Frame"
    };

    pages.forEach((page, index) => {
      const card = document.createElement("div");
      card.className = "deck-card";
      card.setAttribute("data-page-id", page.id);

      const rotPill = page.rotation ? `<span class="spec-pill active-spec">⟳ ${page.rotation}°</span>` : "";

      card.innerHTML = `
        <div class="card-top-bar">
          <span class="page-index-pill">PAGE ${index + 1}</span>
          <span class="page-filename-text" title="${page.filename}">${page.filename}</span>
        </div>

        <div class="card-thumb-stage" title="Click to inspect & preview rectification">
          <img src="${page.thumb_url}?t=${Date.now()}" alt="Page ${index + 1}" style="transform: rotate(${page.rotation || 0}deg);">
          <div class="card-hover-scrim">
            <span class="scrim-badge">Inspect & Compare</span>
          </div>
        </div>

        <div class="card-specs-row">
          <span class="spec-pill active-spec">${enhanceNames[page.enhance_mode] || "B&W Clean"}</span>
          <span class="spec-pill">${cropNames[page.crop_mode] || "Perspective"}</span>
          ${rotPill}
        </div>

        <div class="card-footer-actions">
          <div class="footer-btn-group">
            <button class="mini-icon-btn btn-left" title="Move Left" ${index === 0 ? "disabled style='opacity:0.25;cursor:default;'" : ""}>
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <polyline points="15 18 9 12 15 6"></polyline>
              </svg>
            </button>
            <button class="mini-icon-btn btn-right" title="Move Right" ${index === pages.length - 1 ? "disabled style='opacity:0.25;cursor:default;'" : ""}>
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <polyline points="9 18 15 12 9 6"></polyline>
              </svg>
            </button>
          </div>

          <div class="footer-btn-group">
            <button class="mini-icon-btn btn-rot" title="Rotate Clockwise 90°">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <polyline points="23 4 23 10 17 10"></polyline>
                <path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"></path>
              </svg>
            </button>
            <button class="mini-icon-btn btn-trash" title="Delete Page">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <polyline points="3 6 5 6 21 6"></polyline>
                <path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"></path>
              </svg>
            </button>
          </div>
        </div>
      `;

      card.querySelector(".card-thumb-stage").addEventListener("click", () => {
        openPreviewModal(page, index);
      });

      const btnLeft = card.querySelector(".btn-left");
      if (btnLeft && index > 0) {
        btnLeft.addEventListener("click", () => {
          const temp = pages[index];
          pages[index] = pages[index - 1];
          pages[index - 1] = temp;
          renderDeck();
        });
      }

      const btnRight = card.querySelector(".btn-right");
      if (btnRight && index < pages.length - 1) {
        btnRight.addEventListener("click", () => {
          const temp = pages[index];
          pages[index] = pages[index + 1];
          pages[index + 1] = temp;
          renderDeck();
        });
      }

      card.querySelector(".btn-rot").addEventListener("click", (e) => {
        e.stopPropagation();
        page.rotation = ((page.rotation || 0) + 90) % 360;
        renderDeck();
      });

      card.querySelector(".btn-trash").addEventListener("click", (e) => {
        e.stopPropagation();
        pages.splice(index, 1);
        renderDeck();
        showToast(`Page ${index + 1} removed from deck`);
      });

      pagesGrid.appendChild(card);
    });
  }

  // Inspection / Live Compare Modal
  async function openPreviewModal(page, index) {
    activePreviewPage = page;
    activePreviewTab = "processed";
    previewModalTitle.textContent = `Page ${index + 1}: ${page.filename}`;

    modalEnhanceSelect.value = page.enhance_mode || "bw";
    modalCropSelect.value = page.crop_mode || "perspective";

    previewModal.querySelectorAll(".tab-cyber-btn").forEach(btn => {
      btn.classList.toggle("active", btn.getAttribute("data-tab") === "processed");
    });

    previewModal.style.display = "flex";
    await fetchPreview();
  }

  async function fetchPreview() {
    if (!activePreviewPage) return;

    previewLoading.style.display = "flex";
    previewSingleView.style.display = "none";
    previewCompareView.style.display = "none";

    try {
      const res = await fetch("/api/preview", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          session_id: sessionId,
          page_id: activePreviewPage.id,
          crop_mode: modalCropSelect.value,
          enhance_mode: modalEnhanceSelect.value,
          rotation: activePreviewPage.rotation || 0
        })
      });

      const data = await res.json();
      previewLoading.style.display = "none";

      if (data.error) {
        showToast(data.error, true);
        return;
      }

      activePreviewData = data;
      renderTab();
    } catch (err) {
      previewLoading.style.display = "none";
      showToast("Preview failed: " + err.message, true);
    }
  }

  function renderTab() {
    if (!activePreviewData) return;

    if (activePreviewTab === "compare") {
      previewSingleView.style.display = "none";
      previewCompareView.style.display = "grid";
      previewOrigImg.src = activePreviewData.original_url;
      previewCompareProcessedImg.src = activePreviewData.processed_url;
    } else {
      previewSingleView.style.display = "flex";
      previewCompareView.style.display = "none";

      if (activePreviewTab === "processed") {
        previewMainImg.src = activePreviewData.processed_url;
      } else if (activePreviewTab === "debug") {
        previewMainImg.src = activePreviewData.debug_url || activePreviewData.processed_url;
      } else if (activePreviewTab === "original") {
        previewMainImg.src = activePreviewData.original_url;
      }
    }
  }

  previewModal.querySelectorAll(".tab-cyber-btn").forEach(btn => {
    btn.addEventListener("click", () => {
      previewModal.querySelectorAll(".tab-cyber-btn").forEach(b => b.classList.remove("active"));
      btn.classList.add("active");
      activePreviewTab = btn.getAttribute("data-tab");
      renderTab();
    });
  });

  modalEnhanceSelect.addEventListener("change", fetchPreview);
  modalCropSelect.addEventListener("change", fetchPreview);

  modalRotateCcw.addEventListener("click", () => {
    if (!activePreviewPage) return;
    activePreviewPage.rotation = ((activePreviewPage.rotation || 0) + 270) % 360;
    fetchPreview();
  });

  modalRotateCw.addEventListener("click", () => {
    if (!activePreviewPage) return;
    activePreviewPage.rotation = ((activePreviewPage.rotation || 0) + 90) % 360;
    fetchPreview();
  });

  modalApplyPageBtn.addEventListener("click", () => {
    if (!activePreviewPage) return;
    activePreviewPage.enhance_mode = modalEnhanceSelect.value;
    activePreviewPage.crop_mode = modalCropSelect.value;
    previewModal.style.display = "none";
    renderDeck();
    showToast("Page parameters updated");
  });

  btnClosePreviewModal.addEventListener("click", () => {
    previewModal.style.display = "none";
  });

  // Modal Backdrop dismiss
  window.addEventListener("click", (e) => {
    if (e.target === previewModal) previewModal.style.display = "none";
    if (e.target === resultModal) resultModal.style.display = "none";
    if (e.target === pdfViewerModal) pdfViewerModal.style.display = "none";
  });

  // PDF Generation
  btnGeneratePdf.addEventListener("click", async () => {
    if (pages.length === 0) {
      showToast("No pages loaded in deck", true);
      return;
    }

    let outName = pdfFilenameInput.value.trim() || "Scanned_Notes.pdf";
    if (!outName.toLowerCase().endsWith(".pdf")) outName += ".pdf";

    showLoading("COMPILING PDF", `Rectifying ${pages.length} page(s) and assembling document...`);

    try {
      const res = await fetch("/api/generate-pdf", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          session_id: sessionId,
          filename: outName,
          pages: pages.map(p => ({
            id: p.id,
            crop_mode: p.crop_mode || globalSettings.crop_mode,
            enhance_mode: p.enhance_mode || globalSettings.enhance_mode,
            rotation: p.rotation || 0
          }))
        })
      });

      const data = await res.json();
      hideLoading();

      if (data.error) {
        showToast(data.error, true);
        return;
      }

      resultPdfName.textContent = data.filename;
      resultPageCount.textContent = data.total_pages;
      resultFileSize.textContent = data.file_size_formatted;
      btnDownloadLink.href = data.download_url;
      btnDownloadLink.setAttribute("download", data.filename);

      btnViewPdfInline.onclick = () => {
        pdfIframe.src = data.view_url;
        pdfViewerDownloadBtn.href = data.download_url;
        pdfViewerDownloadBtn.setAttribute("download", data.filename);
        resultModal.style.display = "none";
        pdfViewerModal.style.display = "flex";
      };

      resultModal.style.display = "flex";
      showToast("PDF document successfully assembled");
    } catch (err) {
      hideLoading();
      showToast("Compilation failed: " + err.message, true);
    }
  });

  btnCloseResultModal.addEventListener("click", () => {
    resultModal.style.display = "none";
  });

  btnClosePdfViewer.addEventListener("click", () => {
    pdfViewerModal.style.display = "none";
    pdfIframe.src = "";
  });
});
