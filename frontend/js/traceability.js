// Traceability Matrix implementation for ArchTech RAG
import { getRequirements, getSelectedIds, getElements } from './state.js';
import { toast } from './components/ui.js';

export function buildTraceabilityMatrix() {
    const elements = getElements();
    const requirements = getRequirements();
    const selectedIds = getSelectedIds();
    const panel = elements.tracePanel;
    
    if (!panel) return;
    
    const selectedReqs = requirements.filter(r => selectedIds.has(r.id));
    
    if (selectedReqs.length === 0) {
        toast("Select requirements first", "error");
        return;
    }
    
    panel.innerHTML = '<div class="matrix-container"></div>';
    const container = panel.querySelector('.matrix-container');
    
    // Create matrix table
    const table = document.createElement('table');
    table.className = 'trace-matrix';
    
    // Header row
    const thead = document.createElement('thead');
    const headerRow = document.createElement('tr');
    headerRow.innerHTML = '<th>Req ID</th><th>Type</th><th>Linked To</th><th>Relationship</th>';
    thead.appendChild(headerRow);
    table.appendChild(thead);
    
    // Body
    const tbody = document.createElement('tbody');
    selectedReqs.forEach(req => {
        const row = document.createElement('tr');
        
        // Find links (mock logic for now: based on shared keywords)
        const links = requirements.filter(r => 
            r.id !== req.id && 
            r.keywords.some(k => req.keywords.includes(k))
        );
        
        row.innerHTML = `
            <td class="req-id">${req.id}</td>
            <td><span class="tag tag-normal">${req.type || 'TechSpec'}</span></td>
            <td>${links.length > 0 ? links.map(l => `<span class="matrix-link" title="${l.text}">${l.id}</span>`).join(', ') : '<span style="color:var(--muted)">No links found</span>'}</td>
            <td>${links.length > 0 ? 'Keyword Match' : '—'}</td>
        `;
        tbody.appendChild(row);
    });
    
    table.appendChild(tbody);
    container.appendChild(table);
    
    toast(`Matrix built with ${selectedReqs.length} requirements`, "success");
}
