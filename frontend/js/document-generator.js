// Document generator for ArchTech RAG
import {
  getCurrentMd,
  getChainDocs,
  getChainTypes,
  getSelectedIds,
  setCurrentMd,
  setChainDocs,
  setActiveChainDoc,
  setDocsGenerated,
  incrementDocsGenerated,
  getElements,
  getAbortController,
  setAbortController,
} from "./state.js";
import {
  setProgress,
  updateStats,
  setPipelineStep,
  toast,
} from "./components/ui.js";
import { updateOutline } from "./components/outline.js";
// mermaid is loaded globally via index.html script tag
const mermaid = window.mermaid;

// SSE helper
export async function* streamSSE(url, body, signal) {
  const resp = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal: signal,
  });
  console.log("Generateing Response : ", resp);

  if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
  const reader = resp.body.getReader();
  const dec = new TextDecoder();
  let buf = "";
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    const lines = buf.split("\n");
    buf = lines.pop();
    for (const line of lines) {
      if (!line.startsWith("data: ")) continue;
      const raw = line.slice(6).trim();
      if (raw === "[DONE]") return;
      try {
        yield JSON.parse(raw);
      } catch {}
    }
  }
}

// Mermaid rendering helper
export async function renderDocWithMermaid(md, streaming = false) {
  const elements = getElements();
  const preview = elements.docPreview;
  if (!preview) return;

  preview.classList.remove("empty");

  // ── 1. Verify and Fix Markdown formation ──
  const cleanedMd = verifyAndFixMarkdown(md);

  // ── 2. Convert markdown → HTML via marked (with version-safe fallback) ──
  let html = "";
  try {
    if (typeof marked.parse === "function") {
      html = marked.parse(cleanedMd);
    } else {
      // Support for older marked versions (v0.x - v3.x)
      html = marked(cleanedMd);
    }
  } catch (err) {
    console.error("Markdown rendering failed:", err);
    // Extreme fallback: wrap in pre to keep it readable
    html = `<pre style="white-space: pre-wrap;">${cleanedMd}</pre>`;
  }

  // Replace fenced mermaid blocks with <div class="mermaid"> containers.
  html = html.replace(
    /<pre><code class="language-mermaid">([\s\S]*?)<\/code><\/pre>/gi,
    (_, code) => {
      const fixedCode = verifyAndFixMermaid(decodeHTMLEntities(code.trim()));
      return `<div class="mermaid" data-mermaid-src="${encodeURIComponent(fixedCode)}">${fixedCode}</div>`;
    },
  );

  // ── 3. Add verification status if not streaming ──
  const verificationBadge =
    !streaming && md.trim()
      ? `<div class="formation-verify-badge">` +
        `<i class="fas fa-check-double"></i> Formatting Verified & Normalized` +
        `</div>`
      : "";

  // Configure marked for proper GFM (tables, etc.)
  marked.setOptions({
    gfm: true,
    breaks: true,
    headerIds: true,
    mangle: false,
  });

  preview.innerHTML =
    verificationBadge +
    `<div class="doc-paper" id="editableDoc" contenteditable="${!streaming && md.trim() ? "true" : "false"}">` +
    html +
    (streaming ? '<span class="stream-cursor"></span>' : "") +
    `</div>`;

  // ── Render each Mermaid node individually so one bad diagram
  //    never breaks the rest of the document. ──────────────────
  const nodes = preview.querySelectorAll(".mermaid");
  for (const node of nodes) {
    try {
      await mermaid.run({ nodes: [node] });
    } catch (e) {
      // Replace failed diagram with a visible error badge
      const src = node.getAttribute("data-mermaid-src") || "";
      node.innerHTML =
        `<div style="background:#fff8e1;border:1px solid #f59e0b;border-radius:6px;` +
        `padding:10px 14px;font-size:.78rem;color:#92400e;">` +
        `<strong>⚠ Diagram render error</strong><br>` +
        `<span style="color:#78350f;">${e.message ? e.message.slice(0, 120) : "Invalid Mermaid syntax"}</span>` +
        `</div>`;
      console.warn("Mermaid render error:", e);
    }
  }

  if (streaming) preview.scrollTop = preview.scrollHeight;

  // Update outline after rendering
  if (!streaming) {
    updateOutline(md);
  }
}

function decodeHTMLEntities(text) {
  const ta = document.createElement("textarea");
  ta.innerHTML = text;
  return ta.value;
}

/**
 * Ensures Markdown follows strict formatting rules:
 * 1. Double newlines before and after tables.
 * 2. Newlines before lists.
 * 3. Space after # for headers.
 * 4. Fixes common LLM 'broken' fenced blocks.
 */
function verifyAndFixMarkdown(md) {
  if (!md) return "";

  let fixed = md.trim();

  // 1. Ensure space after # in headers (if missing)
  fixed = fixed.replace(/^(#+)([A-Za-z0-9])/gm, "$1 $2");

  // 2. Ensure tables have newlines before them (more robust)
  fixed = fixed.replace(/\|\n\s*\n\|/g, "|\n|"); // Fix gaps inside tables (CRITICAL for rendering)
  fixed = fixed.replace(/^(\|.*\|)\n(\|[- :|]*\|)/gm, "$1\n$2"); // Fix broken header rows
  fixed = fixed.replace(/([^\n])\n\|/g, "$1\n\n|");

  // 3. Ensure tables have newlines after them
  fixed = fixed.replace(/\|\n([^\n|])/g, "|\n\n$1");

  // 4. Fix lists that don't have a newline after a paragraph
  fixed = fixed.replace(/([^\n])\n([*-] )/g, "$1\n\n$2");

  // 5. Ensure bold text used as headers have a newline before them
  fixed = fixed.replace(/([^\n])\n(\*\*.*?\*\*)\n/g, "$1\n\n$2\n");

  return fixed;
}

/**
 * Ensures Mermaid syntax is valid for the browser-side renderer.
 * Common fixes:
 * - Quotes labels containing special chars: ( ) [ ] { }
 * - Ensures graph direction is present
 * - Removes invalid trailing chars
 */
function verifyAndFixMermaid(code) {
  if (!code) return "";
  let fixed = code.trim();

  // Remove any markdown wrappers if they leaked in
  fixed = fixed.replace(/^```mermaid\n?/, "").replace(/\n?```$/, "");

  // Ensure it starts with a valid graph type
  if (
    !/^(graph|flowchart|sequenceDiagram|classDiagram|stateDiagram|erDiagram|gantt|pie|gitGraph)/i.test(
      fixed,
    )
  ) {
    fixed = "graph TD\n" + fixed;
  }

  // Fix labels: Convert A[Label with (brackets)] -> A["Label with (brackets)"]
  // This targets common node patterns: ID[Label], ID(Label), ID((Label)), ID[[Label]], ID{{Label}}
  fixed = fixed.replace(
    /([a-zA-Z0-9_-]+)(\[|\(|\{\{|\(\(|\{\{\[)([\s\S]*?)(\]|\)|\}\}|\)\)|\}\}\])/g,
    (match, id, open, label, close) => {
      // If label already has quotes, leave it
      if (label.trim().startsWith('"') && label.trim().endsWith('"'))
        return match;

      // If label contains special chars, wrap in quotes
      if (/[()\[\]{}&|#]/.test(label)) {
        return `${id}${open}"${label.trim()}"${close}`;
      }
      return match;
    },
  );

  return fixed;
}

export function showDocControls(title) {
  const elements = getElements();
  if (elements.docTitle) elements.docTitle.textContent = title;
  if (elements.saveBtn) elements.saveBtn.style.display = "";
  if (elements.copyBtn) elements.copyBtn.style.display = "";
  if (elements.downloadBtn) elements.downloadBtn.style.display = "";
  if (elements.printBtn) elements.printBtn.style.display = "";
}

// Single document generation
export async function generateSingle() {
  const elements = getElements();
  if (!elements.genBtn) return;

  elements.genBtn.innerHTML =
    '<i class="fas fa-spinner fa-spin"></i>Generating…';
  elements.genBtn.disabled = true;
  if (elements.chainTabs) elements.chainTabs.classList.remove("visible");

  setCurrentMd("");
  await renderDocWithMermaid("", true);
  if (elements.progressWrap) elements.progressWrap.classList.add("visible");
  if (elements.stopBtn) elements.stopBtn.style.display = "block";

  const controller = new AbortController();
  setAbortController(controller);

  try {
    let streamedLength = 0;
    for await (const evt of streamSSE(
      "/generate-document-stream",
      {
        requirement_ids: [...getSelectedIds()],
        user_query: elements.userQuery ? elements.userQuery.value : "",
        template_type: elements.templateType
          ? elements.templateType.value
          : "SyRS",
      },
      controller.signal,
    )) {
      if (evt.error) throw new Error(evt.error);
      if (evt.done) break;

      if (evt.type === "status") {
        toast(evt.message, "info");
        continue;
      }

      if (evt.type === "section_start") {
        const prefix = getCurrentMd() ? "\n\n" : "";
        const text = prefix + (evt.heading || "");
        setCurrentMd(getCurrentMd() + text);
        streamedLength = text.length;
        await renderDocWithMermaid(getCurrentMd(), true);
        continue;
      }

      if (evt.type === "delta") {
        const text = evt.delta;
        setCurrentMd(getCurrentMd() + text);
        streamedLength += text.length;
        await renderDocWithMermaid(getCurrentMd(), true);
        continue;
      }

      // Final section content event
      const baseMd = getCurrentMd().substring(
        0,
        getCurrentMd().length - streamedLength,
      );
      const finalSection = (baseMd ? "\n\n" : "") + evt.content;
      setCurrentMd(baseMd + finalSection);
      streamedLength = 0;

      await renderDocWithMermaid(getCurrentMd(), true);
      setProgress(
        evt.section_num,
        evt.total,
        `${(evt.heading || "").slice(0, 50)} (${evt.section_num}/${evt.total})`,
      );
    }
    await renderDocWithMermaid(getCurrentMd(), false);
    showDocControls(`${elements.templateType.value} Document`);
    setPipelineStep(elements.templateType.value, "done");
    incrementDocsGenerated();
    updateStats();
    toast(
      `✅  ${elements.templateType.value} generated (${getCurrentMd().split("\n").length} lines)`,
      "success",
    );
  } catch (e) {
    if (e.name === "AbortError") {
      toast("Generation stopped by user", "info");
    } else {
      toast("Generation failed: " + e.message, "error");
    }
    setPipelineStep(elements.templateType.value, "");
    if (elements.docPreview) {
      elements.docPreview.classList.add("empty");
      elements.docPreview.innerHTML =
        '<i class="fas fa-triangle-exclamation" style="font-size:3rem;opacity:.3;display:block;margin-bottom:8px"></i><span>Generation failed — check server logs</span>';
    }
  } finally {
    elements.genBtn.innerHTML = '<i class="fas fa-play"></i>Generate';
    elements.genBtn.disabled = false;
    if (elements.stopBtn) elements.stopBtn.style.display = "none";
    setAbortController(null);
  }
}

// Chain document generation
export async function generateChain() {
  const elements = getElements();
  if (!elements.chainBtn) return;

  elements.chainBtn.innerHTML =
    '<i class="fas fa-spinner fa-spin"></i>Chaining…';
  elements.chainBtn.disabled = true;
  if (elements.genBtn) elements.genBtn.disabled = true;

  setChainDocs({});
  setCurrentMd("");
  setActiveChainDoc("");
  await renderDocWithMermaid("", true);

  if (elements.chainTabs) {
    elements.chainTabs.classList.add("visible");
    elements.chainTabs
      .querySelectorAll(".chain-tab")
      .forEach((t) => t.classList.remove("active", "done"));
    elements.chainTabs
      .querySelector('[data-doc="SyRS"]')
      .classList.add("active");
  }

  if (elements.progressWrap) elements.progressWrap.classList.add("visible");
  if (elements.stopBtn) elements.stopBtn.style.display = "block";

  const controller = new AbortController();
  setAbortController(controller);

  try {
    const chainDocs = {};
    let streamedLength = 0;

    for await (const evt of streamSSE(
      "/generate-chain-stream",
      {
        requirement_ids: [...getSelectedIds()],
        user_query: elements.userQuery ? elements.userQuery.value : "",
      },
      controller.signal,
    )) {
      if (evt.error) throw new Error(evt.error);

      if (evt.type === "status") {
        toast(evt.message, "info");
        continue;
      }

      if (evt.type === "chain_phase_done") {
        const docType = evt.doc_type;
        chainDocs[docType] = evt.full_markdown;
        setChainDocs({ ...chainDocs });
        const tab = elements.chainTabs.querySelector(`[data-doc="${docType}"]`);
        if (tab) tab.classList.add("done");
        setPipelineStep(docType, "done");

        const currentTab =
          elements.chainTabs.querySelector(".chain-tab.active");
        if (currentTab && currentTab.dataset.doc === docType) {
          setCurrentMd(evt.full_markdown);
          await renderDocWithMermaid(evt.full_markdown, false);
        }

        streamedLength = 0;
        continue;
      }

      if (evt.type === "all_done") {
        toast("✅  Full documentation chain complete!", "success");
        break;
      }

      const docType = evt.doc_type;
      const currentTab = elements.chainTabs.querySelector(".chain-tab.active");
      const isVisible = currentTab && currentTab.dataset.doc === docType;

      if (evt.type === "section_start") {
        if (isVisible) {
          const prefix = getCurrentMd() ? "\n\n" : "";
          const text = prefix + (evt.heading || "");
          setCurrentMd(getCurrentMd() + text);
          streamedLength = text.length;
          await renderDocWithMermaid(getCurrentMd(), true);
        }
        continue;
      }

      if (evt.type === "delta") {
        if (isVisible) {
          setCurrentMd(getCurrentMd() + evt.delta);
          streamedLength += evt.delta.length;
          await renderDocWithMermaid(getCurrentMd(), true);
        }
        continue;
      }

      // Final section content event
      if (isVisible) {
        const baseMd = getCurrentMd().substring(
          0,
          getCurrentMd().length - streamedLength,
        );
        const finalSection = (baseMd ? "\n\n" : "") + evt.content;
        setCurrentMd(baseMd + finalSection);
        streamedLength = 0;
        await renderDocWithMermaid(getCurrentMd(), true);
      } else {
        const prefix = chainDocs[docType] ? "\n\n" : "";
        chainDocs[docType] = (chainDocs[docType] || "") + prefix + evt.content;
      }

      setProgress(
        evt.section_num,
        evt.total,
        `[${docType}] ${(evt.heading || "").slice(0, 40)} (${evt.section_num}/${evt.total})`,
      );
    }

    incrementDocsGenerated();
    updateStats();
  } catch (e) {
    if (e.name === "AbortError") {
      toast("Chain generation stopped by user", "info");
    } else {
      toast("Chain generation failed: " + e.message, "error");
    }
  } finally {
    elements.chainBtn.innerHTML = '<i class="fas fa-link"></i>Full Chain';
    elements.chainBtn.disabled = false;
    if (elements.genBtn) elements.genBtn.disabled = false;
    if (elements.stopBtn) elements.stopBtn.style.display = "none";
    setAbortController(null);
  }
}
