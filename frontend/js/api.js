// API functions for ArchTech RAG
import { 
    getRequirements, setRequirements, getSelectedIds, getChainDocs, setChainDocs, 
    setActiveChainDoc, setCurrentMd, setDocsGenerated, incrementDocsGenerated, 
    getElements, getProtocols
} from './state.js';
import { renderRequirements, updateStats, setPipelineStep, toast } from './components/ui.js';

// UI helpers
const el = (tag, attrs = {}, ...children) => {
    const e = document.createElement(tag);
    Object.assign(e, attrs);
    children.forEach((c) =>
        e.appendChild(typeof c === "string" ? document.createTextNode(c) : c),
    );
    return e;
};

let elements;

// Initialize API functions
export function initializeAPI() {
    elements = getElements();
    console.log("API functions initialized");
}

// Fetch requirements
export async function fetchRequirements() {
    const r = await fetch("/requirements");
    const requirements = await r.json();
    requirements.sort((a, b) => (b.priority === "High") - (a.priority === "High"));
    setRequirements(requirements);
    renderRequirements();
    updateStats();
}