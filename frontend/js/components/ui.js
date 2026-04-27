// UI components for ArchTech RAG
import { 
    getRequirements, getSelectedIds, getChainDocs, getChainTypes, getProtocols,
    setRequirements, setSelectedIds, setChainDocs, setActiveChainDoc, setCurrentMd,
    setActiveKwFilter, getActiveKwFilter, getDocsGenerated, setDocsGenerated, incrementDocsGenerated, getElements,
    getActiveReqCategory
} from '../state.js';

// UI helpers
const $ = (id) => document.getElementById(id);
const el = (tag, attrs = {}, ...children) => {
    const e = document.createElement(tag);
    Object.assign(e, attrs);
    children.forEach((c) =>
        e.appendChild(typeof c === "string" ? document.createTextNode(c) : c),
    );
    return e;
};

// Toast notification
export function toast(msg, type = "info", ms = 3200) {
    const t = $("toast");
    if (!t) return;
    t.textContent = msg;
    t.className = `toast show ${type}`;
    setTimeout(() => (t.className = "toast"), ms);
}

// Progress bar
export function setProgress(cur, total, label = "") {
    const elements = getElements();
    const pct = total ? Math.round((cur / total) * 100) : 0;
    if (elements.progressWrap) elements.progressWrap.classList.add("visible");
    if (elements.progressFill) elements.progressFill.style.width = pct + "%";
    if (elements.progressPct) elements.progressPct.textContent = pct + "%";
    if (elements.progressLabel) elements.progressLabel.textContent = label || `Section ${cur} / ${total}`;
    if (cur >= total && elements.progressWrap)
        setTimeout(() => elements.progressWrap.classList.remove("visible"), 1200);
}

// Stats update
export function updateStats() {
    const elements = getElements();
    const requirements = getRequirements();
    const selectedIds = getSelectedIds();
    const docsGenerated = getDocsGenerated();
    const protocols = getProtocols();
    
    if (elements.statReqs) elements.statReqs.textContent = requirements.length;
    if (elements.statSelected) elements.statSelected.textContent = selectedIds.size;
    
    const protos = new Set();
    requirements
        .filter((r) => selectedIds.has(r.id))
        .forEach((r) =>
            r.keywords.forEach((k) => {
                if (protocols.includes(k.toLowerCase()))
                    protos.add(k.toUpperCase());
            }),
        );
    if (elements.statProtos) elements.statProtos.textContent = protos.size
        ? [...protos].join(", ")
        : "—";
    if (elements.statDocs) elements.statDocs.textContent = docsGenerated;
}

// Pipeline step update
export function setPipelineStep(type, state) {
    // state: '' | 'active' | 'done'
    const elements = getElements();
    const el = elements.cpSteps ? elements.cpSteps[type] : null;
    if (!el) return;
    el.className = "cp-step" + (state ? " " + state : "");
}

// Render requirements
const DOC_TYPE_CLASS = {
    SyRS: "tag-syrs",
    HRS: "tag-hrs",
    SRS: "tag-srs",
    SDD: "tag-sdd",
};

export function renderRequirements(filter = "") {
    const elements = getElements();
    const requirements = getRequirements();
    const activeKwFilter = getActiveKwFilter();
    const activeReqCategory = getActiveReqCategory();
    
    if (!elements.reqList) return;
    
    const list = elements.reqList;
    const lower = filter.toLowerCase();
    const visible = requirements.filter((r) => {
        const kMatch = !activeKwFilter || r.keywords.includes(activeKwFilter);
        const cMatch = activeReqCategory === 'all' || r.category === activeReqCategory;
        const sMatch =
            !lower ||
            r.text.toLowerCase().includes(lower) ||
            r.id.toLowerCase().includes(lower);
        return kMatch && cMatch && sMatch;
    });
    
    if (!visible.length) {
        list.innerHTML = `
            <div class="empty-state">
                <i class="fas fa-search"></i>
                <p>No requirements match the filter</p>
            </div>`;
        return;
    }
    
    list.innerHTML = "";
    const selectedIds = getSelectedIds();

    // Group requirements by category if 'all' is selected
    if (activeReqCategory === 'all') {
        const categories = [...new Set(visible.map(r => r.category || "Functional"))];
        categories.forEach(cat => {
            const catReqs = visible.filter(r => (r.category || "Functional") === cat);
            if (catReqs.length > 0) {
                const header = document.createElement("div");
                header.className = "req-category-header";
                header.innerHTML = `<h3>${cat} Requirements</h3>`;
                list.appendChild(header);
                
                catReqs.forEach(req => renderReqItem(req, list, selectedIds));
            }
        });
    } else {
        visible.forEach((req) => renderReqItem(req, list, selectedIds));
    }
}

// Helper to render a single requirement item
function renderReqItem(req, list, selectedIds) {
    const item = document.createElement("div");
    item.className = "req-item" + (selectedIds.has(req.id) ? " selected" : "");
    item.dataset.id = req.id;
    const protoTags = req.keywords
        .filter((k) => getProtocols().includes(k.toLowerCase()))
        .slice(0, 3)
        .map((k) => `<span class="tag tag-proto">${k.toUpperCase()}</span>`)
        .join("");
    
    const typeClass = DOC_TYPE_CLASS[req.type] || "tag-normal";
    const catClass = `tag-${(req.category || "Functional").toLowerCase().replace("-", "")}`;
    
    item.innerHTML = `
      <div class="req-check"></div>
      <div style="flex:1;min-width:0">
        <div style="display:flex;justify-content:space-between;align-items:center">
          <span class="req-id">${req.id}</span>
          <div style="display:flex;gap:4px">
            <span class="tag tag-cat ${catClass}">${req.category || "Functional"}</span>
            <span class="tag ${typeClass}">${req.type || "TechSpec"}</span>
            <span class="tag ${req.priority === "High" ? "tag-high" : "tag-normal"}">${req.priority}</span>
          </div>
        </div>
        <div class="req-text">${req.text.slice(0, 180)}${req.text.length > 180 ? "…" : ""}</div>
        <div class="req-meta"><span style="font-size:.65rem;color:var(--muted)">p.${req.page}</span>${protoTags}</div>
      </div>`;
    item.addEventListener("click", () => toggleReq(req.id, item));
    list.appendChild(item);
}

// Toggle requirement selection
function toggleReq(id, item) {
    const selectedIds = getSelectedIds();
    selectedIds.has(id) ? selectedIds.delete(id) : selectedIds.add(id);
    item.classList.toggle("selected");
    updateStats();
}