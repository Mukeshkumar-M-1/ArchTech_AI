// Main application module for ArchTech RAG
import {
  getElements,
  initializeElements,
  getRequirements,
  getSelectedIds,
  getCurrentMd,
  setCurrentMd,
  getChainDocs,
  setActiveChainDoc,
  getActiveChainDoc,
  getAbortController
} from "./state.js";
import { initializeComponents } from "./components/index.js";
import { initializeAPI, fetchRequirements } from "./api.js";
import { renderRequirements, updateStats, toast } from "./components/ui.js";
import { generateSingle, generateChain, renderDocWithMermaid } from "./document-generator.js";
import { buildTraceabilityMatrix } from "./traceability.js";

let elements;
let pendingFiles = null;

// Initialize the application
export function initializeApp() {
  // Initialize state and components
  initializeElements();
  initializeComponents();
  initializeAPI();

  // Get elements reference
  elements = getElements();

  // Set up event listeners
  setupEventListeners();

  // Initial load
  (async () => {
    try {
      await fetchRequirements();
      await fetchWarehouseDocs();
    } catch {}
  })();

  console.log("ArchTech RAG application initialized");
}

// Set up event listeners
function setupEventListeners() {
  // Tab switching (Main)
  document.querySelectorAll(".tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      document
        .querySelectorAll(".tab")
        .forEach((t) => t.classList.remove("active"));
      document
        .querySelectorAll(".tab-content")
        .forEach((c) => c.classList.remove("active"));
      tab.classList.add("active");
      document.getElementById("tab-" + tab.dataset.tab).classList.add("active");
    });
  });

  // Requirement Type Tabs (Sidebar)
  if (elements.reqTypeTabs) {
    elements.reqTypeTabs.querySelectorAll(".req-type-tab").forEach((tab) => {
      tab.addEventListener("click", () => {
        elements.reqTypeTabs
          .querySelectorAll(".req-type-tab")
          .forEach((t) => t.classList.remove("active"));
        tab.classList.add("active");

        import("./state.js").then((m) => {
          m.setActiveReqCategory(tab.dataset.type);
          renderRequirements(
            elements.reqSearch ? elements.reqSearch.value : "",
          );
        });
      });
    });
  }

  // Upload Folder (Cross-platform HTML5 Directory Upload)
  if (elements.browseFolderBtn && elements.folderInput) {
    elements.browseFolderBtn.addEventListener("click", () => {
      console.log("📂 Select Folder clicked");
      elements.folderInput.click();
    });

    elements.folderInput.addEventListener("change", (e) => {
      const files = e.target.files;
      if (!files.length) return;

      const pdfCount = Array.from(files).filter((f) =>
        f.name.toLowerCase().endsWith(".pdf")
      ).length;

      if (pdfCount === 0) {
        toast("No PDFs found in the selected folder", "error");
        return;
      }

      pendingFiles = { type: "folder", data: files };
      if (elements.pathInput) {
        elements.pathInput.value = `Folder: ${files[0].webkitRelativePath.split('/')[0]} (${pdfCount} PDFs)`;
      }
      if (elements.scanBtn) {
        elements.scanBtn.disabled = false;
      }
      toast(`Selected folder with ${pdfCount} PDFs. Click Scan to proceed.`, "info");
    });
  }

  // Upload File (Cross-platform HTML5 File Upload)
  if (elements.browseFileBtn && elements.requirementInput) {
    elements.browseFileBtn.addEventListener("click", () => {
      console.log("📄 Select Files clicked");
      elements.requirementInput.click();
    });

    elements.requirementInput.addEventListener("change", (e) => {
      const files = e.target.files;
      if (!files.length) return;

      pendingFiles = { type: "files", data: files };
      if (elements.pathInput) {
        elements.pathInput.value = `${files.length} file(s) selected`;
      }
      if (elements.scanBtn) {
        elements.scanBtn.disabled = false;
      }
      toast(`Selected ${files.length} files. Click Scan to proceed.`, "info");
    });
  }

  // Scan Button Execution
  if (elements.scanBtn) {
    elements.scanBtn.addEventListener("click", async () => {
      if (!pendingFiles) return;

      const btn = elements.scanBtn;
      btn.innerHTML = '<i class="fas fa-spinner fa-spin"></i>Scanning…';
      btn.disabled = true;
      
      const formData = new FormData();
      if (pendingFiles.type === "folder") {
        for (const file of pendingFiles.data) {
          if (file.name.toLowerCase().endsWith(".pdf")) {
            formData.append("files", file);
          }
        }
      } else {
        for (const file of pendingFiles.data) {
          formData.append("files", file);
        }
      }

      try {
        toast("Starting extraction process...", "info");
        const resp = await fetch("/upload-requirements", {
          method: "POST",
          body: formData,
        });
        const result = await resp.json();
        if (result.status === "success") {
          toast(
            `Successfully extracted ${result.extracted_count} requirements`,
            "success"
          );
          await fetchRequirements();
          renderRequirements(
            elements.reqSearch ? elements.reqSearch.value : ""
          );
          
          // Clear selection after success
          pendingFiles = null;
          if (elements.pathInput) elements.pathInput.value = "";
          if (elements.folderInput) elements.folderInput.value = "";
          if (elements.requirementInput) elements.requirementInput.value = "";
        } else {
          toast("Scan failed: " + (result.detail || "Unknown error"), "error");
          btn.disabled = false;
        }
      } catch (err) {
        toast("Scan failed: Network or Server error", "error");
        btn.disabled = false;
      } finally {
        btn.innerHTML = '<i class="fas fa-radar"></i>Scan';
      }
    });
  }

  // Warehouse Upload
  if (elements.warehouseBtn && elements.warehouseInput) {
    elements.warehouseBtn.addEventListener("click", () => {
      elements.warehouseInput.click();
    });

    elements.warehouseInput.addEventListener("change", async (e) => {
      const files = e.target.files;
      if (!files.length) return;

      const formData = new FormData();
      for (const file of files) {
        formData.append("files", file);
      }

      toast(`Indexing ${files.length} knowledge documents...`, "info");
      elements.warehouseBtn.disabled = true;
      elements.warehouseBtn.innerHTML = '<i class="fas fa-spinner fa-spin"></i>Indexing…';

      try {
        const resp = await fetch("/upload-warehouse", {
          method: "POST",
          body: formData,
        });
        const result = await resp.json();
        if (result.success) {
          toast(`Successfully indexed ${result.count} documents. Total: ${result.total}`, "success");
          if (elements.warehouseStatus) {
            elements.warehouseStatus.innerText = `${result.total} files indexed in RAG memory`;
          }
        } else {
          toast("Warehouse upload failed", "error");
        }
      } catch (err) {
        toast("Warehouse upload error", "error");
      } finally {
        elements.warehouseBtn.disabled = false;
        elements.warehouseBtn.innerHTML = '<i class="fas fa-file-pdf"></i>Select Files (PDF, MD, DOCX)';
        fetchWarehouseDocs();
      }
    });
  }

  // Warehouse search
  if (elements.warehouseSearch) {
    elements.warehouseSearch.addEventListener("input", (e) => {
      const query = e.target.value.toLowerCase();
      fetchWarehouseDocs(query);
    });
  }

  // Template Upload
  if (elements.uploadTemplateBtn && elements.templateInput) {
    elements.uploadTemplateBtn.addEventListener("click", () => {
      elements.templateInput.click();
    });

    elements.templateInput.addEventListener("change", async (e) => {
      const file = e.target.files[0];
      if (!file) return;

      const formData = new FormData();
      formData.append("file", file);

      try {
        const resp = await fetch("/upload-template", {
          method: "POST",
          body: formData,
        });
        const result = await resp.json();
        if (result.status === "success") {
          toast(`Template ${result.filename} uploaded!`, "success");
          // Add to select and select it
          const opt = document.createElement("option");
          opt.value = result.filename.replace(".md", "");
          opt.innerText = result.filename;
          elements.templateType.appendChild(opt);
          elements.templateType.value = opt.value;
        } else {
          toast("Upload failed: " + result.detail, "error");
        }
      } catch (err) {
        toast("Template upload failed", "error");
      }
    });
  }

  // Path input changes
  if (elements.pathInput) {
    elements.pathInput.addEventListener("input", () => {
      import("./state.js").then((m) => m.saveState());
    });
  }



  // Requirements search
  if (elements.reqSearch) {
    elements.reqSearch.addEventListener("input", (e) =>
      renderRequirements(e.target.value),
    );
  }

  // Select all button
  if (elements.selectAllBtn) {
    elements.selectAllBtn.addEventListener("click", () => {
      getRequirements().forEach((r) => getSelectedIds().add(r.id));
      renderRequirements(elements.reqSearch ? elements.reqSearch.value : "");
      updateStats();
    });
  }

  // Clear all button
  if (elements.clearAllBtn) {
    elements.clearAllBtn.addEventListener("click", () => {
      getSelectedIds().clear();
      renderRequirements(elements.reqSearch ? elements.reqSearch.value : "");
      updateStats();
    });
  }

  // Generate button
  if (elements.genBtn) {
    elements.genBtn.addEventListener("click", generateSingle);
  }

  // Chain generation button
  if (elements.chainBtn) {
    elements.chainBtn.addEventListener("click", generateChain);
  }

  // Stop generation button
  if (elements.stopBtn) {
    elements.stopBtn.addEventListener("click", () => {
      const ac = getAbortController();
      if (ac) {
        ac.abort();
        toast("Stopping generation...", "info");
      }
    });
  }

  // Chain Tab Switching
  if (elements.chainTabs) {
    elements.chainTabs.querySelectorAll(".chain-tab").forEach((tab) => {
      tab.addEventListener("click", () => {
        const docType = tab.dataset.doc;
        const chainDocs = getChainDocs();
        const content = chainDocs[docType] || "";

        elements.chainTabs
          .querySelectorAll(".chain-tab")
          .forEach((t) => t.classList.remove("active"));
        tab.classList.add("active");

        setActiveChainDoc(docType);
        setCurrentMd(content);
        renderDocWithMermaid(content, false);
      });
    });
  }

  // Save button (manual edits)
  if (elements.saveBtn) {
    elements.saveBtn.addEventListener("click", () => {
      const editableDoc = document.getElementById("editableDoc");
      if (editableDoc) {
        // We'll treat the edited text as the new markdown for now, 
        // though this loses some precise markdown formatting if edited as HTML.
        // For a more robust solution, we'd use a dedicated MD editor.
        const newText = editableDoc.innerText;
        setCurrentMd(newText);
        
        // Update chain docs if in chain mode
        const activeDoc = getActiveChainDoc();
        if (activeDoc) {
          const chainDocs = getChainDocs();
          chainDocs[activeDoc] = newText;
          setChainDocs({...chainDocs});
        }
        
        toast("Manual edits saved to state", "success");
      }
    });
  }

  // Copy button
  if (elements.copyBtn) {
    elements.copyBtn.addEventListener("click", () => {
      navigator.clipboard
        .writeText(getCurrentMd())
        .then(() => toast("Copied to clipboard", "success"));
    });
  }

  // Download button
  if (elements.downloadBtn) {
    elements.downloadBtn.addEventListener("click", () => {
      if (!getCurrentMd()) return;
      const type =
        getActiveChainDoc() ||
        (elements.templateType ? elements.templateType.value : "SyRS");
      const blob = new Blob([getCurrentMd()], { type: "text/markdown" });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = `${type}_Document.md`;
      a.click();
      URL.revokeObjectURL(a.href);
      toast(`Downloaded ${type}_Document.md`, "success");
    });
  }

  // Print button
  if (elements.printBtn) {
    elements.printBtn.addEventListener("click", () => {
      if (!getCurrentMd()) return;
      const win = window.open("", "_blank");
      win.document.write(`<!DOCTYPE html><html><head><meta charset="UTF-8">
            <title>ArchTech Document</title>
            <script src="external_resources/mermaid.min.js"><\/script>
            <style>
              body{font-family:Georgia,serif;max-width:860px;margin:40px auto;padding:0 20px;color:#111;line-height:1.7}
              h1{font-size:1.8rem;border-bottom:2px solid #333;padding-bottom:.4rem}
              h2{font-size:1.3rem;margin-top:2rem;color:#222}h3{font-size:1.1rem;margin-top:1.6rem;color:#333}
              table{width:100%;border-collapse:collapse;margin:1rem 0;font-size:.9rem}
              th{background:#f4f4f4;padding:8px;border:1px solid #ccc;font-weight:bold}td{padding:7px 8px;border:1px solid #ddd}
              code{background:#f0f0f0;padding:1px 4px;border-radius:3px;font-size:.85rem}
              pre{background:#1e1e1e;color:#d4d4d4;padding:16px;border-radius:6px;overflow:auto}
              .mermaid{text-align:center;margin:1rem 0}
              @media print{body{margin:0}}
            </style></head><body>
            ${marked.parse(getCurrentMd()).replace(/<pre><code class="language-mermaid">([\s\S]*?)<\/code><\/pre>/gi, (_, c) => `<div class="mermaid">${c.trim()}</div>`)}
            <script>mermaid.initialize({startOnLoad:true,theme:'default'});<\/script>
            </body></html>`);
      win.document.close();
      setTimeout(() => win.print(), 1000);
    });
  }

  // Traceability button
  if (elements.traceBtn) {
    elements.traceBtn.addEventListener("click", buildTraceabilityMatrix);
  }

  // Export to Excel
  if (elements.exportExcelBtn) {
    elements.exportExcelBtn.addEventListener("click", async () => {
      toast("Preparing Excel export...", "info");
      try {
        const resp = await fetch("/export-excel", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            requirement_ids: Array.from(getSelectedIds()),
          }),
        });

        if (resp.ok) {
          const blob = await resp.blob();
          const a = document.createElement("a");
          a.href = URL.createObjectURL(blob);
          a.download = `ArchTech_Traceability_${new Date().toISOString().slice(0, 10)}.xlsx`;
          a.click();
          toast("Excel export complete", "success");
        } else {
          toast("Export failed", "error");
        }
      } catch (err) {
        toast("Export failed", "error");
      }
    });
  }
}
// Warehouse functions
async function fetchWarehouseDocs(filter = "") {
  try {
    const resp = await fetch("/warehouse-list");
    const docs = await resp.json();
    
    if (elements.warehouseStatus) {
      elements.warehouseStatus.innerText = `${docs.length} files indexed in RAG memory`;
    }
    
    renderWarehouseList(docs, filter);
  } catch (err) {
    console.error("Error fetching warehouse docs:", err);
  }
}

function renderWarehouseList(docs, filter = "") {
  if (!elements.warehouseList) return;
  
  const filtered = docs.filter(d => 
    d.name.toLowerCase().includes(filter.toLowerCase()) || 
    d.type.toLowerCase().includes(filter.toLowerCase())
  );
  
  if (filtered.length === 0) {
    elements.warehouseList.innerHTML = `
      <div class="empty-list-placeholder">
        <div class="placeholder-content">
          <i class="fas fa-book-open"></i>
          <p>${filter ? 'No documents match your search' : 'No documents indexed in warehouse'}</p>
        </div>
      </div>`;
    return;
  }
  
  elements.warehouseList.innerHTML = `
    <table class="warehouse-table">
      <thead>
        <tr>
          <th>Name</th>
          <th>Type</th>
          <th>Size</th>
          <th>Modified</th>
          <th>Status</th>
        </tr>
      </thead>
      <tbody>
        ${filtered.map(doc => `
          <tr class="warehouse-item">
            <td class="wh-name"><i class="fas ${getFileIcon(doc.type)}"></i>${doc.name}</td>
            <td><span class="tag tag-normal">${doc.type}</span></td>
            <td class="wh-size">${(doc.size / 1024).toFixed(1)} KB</td>
            <td class="wh-date">${doc.modified.split(' ').slice(1, 4).join(' ')}</td>
            <td><span class="wh-status-badge"><i class="fas fa-check-circle"></i> Indexed</span></td>
          </tr>
        `).join('')}
      </tbody>
    </table>
  `;
}

function getFileIcon(type) {
  switch (type.toLowerCase()) {
    case 'pdf': return 'fa-file-pdf';
    case 'docx': return 'fa-file-word';
    case 'md': return 'fa-file-code';
    case 'txt': return 'fa-file-alt';
    default: return 'fa-file';
  }
}
