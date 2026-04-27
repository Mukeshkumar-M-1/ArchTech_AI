// Outline component for ArchTech RAG
import { getElements, getCurrentMd, setCurrentMd, getSelectedIds } from '../state.js';
import { toast } from './ui.js';
import { renderDocWithMermaid } from '../document-generator.js';

export function updateOutline(md) {
    const elements = getElements();
    if (!elements.outlineContent) return;
    
    const lines = md.split('\n');
    const sections = [];
    let currentSection = null;
    
    lines.forEach((line, index) => {
        const match = line.match(/^(#+)\s+(.+)$/);
        if (match) {
            if (currentSection) {
                currentSection.endIndex = index - 1;
            }
            currentSection = {
                level: match[1].length,
                title: match[2],
                startIndex: index,
                id: `section-${sections.length}`
            };
            sections.push(currentSection);
        }
    });
    
    if (currentSection) {
        currentSection.endIndex = lines.length - 1;
    }
    
    if (sections.length === 0) {
        elements.outlineContent.innerHTML = '<div class="code-placeholder"><span>No headings found</span></div>';
        return;
    }
    
    elements.outlineContent.innerHTML = '';
    sections.forEach(section => {
        const item = document.createElement('div');
        item.className = `outline-item level-${section.level}`;
        item.style.paddingLeft = `${(section.level - 1) * 12 + 12}px`;
        
        item.innerHTML = `
            <span>${section.title}</span>
            <div class="actions">
                <button class="outline-btn" title="Rephrase" data-action="rephrase" data-id="${section.id}"><i class="fas fa-magic"></i></button>
                <button class="outline-btn" title="Remove" data-action="remove" data-id="${section.id}"><i class="fas fa-trash"></i></button>
            </div>
        `;
        
        item.addEventListener('click', (e) => {
            if (e.target.closest('.outline-btn')) {
                const btn = e.target.closest('.outline-btn');
                handleSectionAction(btn.dataset.action, section, sections);
            } else {
                scrollToSection(section);
            }
        });
        
        elements.outlineContent.appendChild(item);
    });
}

function scrollToSection(section) {
    const elements = getElements();
    const preview = elements.docPreview;
    const headings = preview.querySelectorAll('h1, h2, h3, h4, h5, h6');
    
    for (const h of headings) {
        if (h.textContent.trim() === section.title.trim()) {
            h.scrollIntoView({ behavior: 'smooth', block: 'start' });
            break;
        }
    }
}

async function handleSectionAction(action, section, allSections) {
    const md = getCurrentMd();
    const lines = md.split('\n');
    
    if (action === 'remove') {
        if (!confirm(`Are you sure you want to remove section "${section.title}"?`)) return;
        
        const newLines = [
            ...lines.slice(0, section.startIndex),
            ...lines.slice(section.endIndex + 1)
        ];
        const newMd = newLines.join('\n');
        setCurrentMd(newMd);
        await renderDocWithMermaid(newMd);
        updateOutline(newMd);
        toast("Section removed", "info");
    } else if (action === 'rephrase') {
        toast("Generating suggestions...", "info");
        
        const sectionText = lines.slice(section.startIndex, section.endIndex + 1).join('\n');
        
        try {
            const resp = await fetch("/rephrase", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    text: sectionText,
                    requirement_ids: Array.from(getSelectedIds()),
                    style: "technical"
                })
            });
            
            const data = await resp.json();
            if (data.suggestions && data.suggestions.length) {
                showSuggestionPicker(data.suggestions, (choice) => {
                    const newLines = [
                        ...lines.slice(0, section.startIndex),
                        choice,
                        ...lines.slice(section.endIndex + 1)
                    ];
                    const newMd = newLines.join('\n');
                    setCurrentMd(newMd);
                    renderDocWithMermaid(newMd);
                    updateOutline(newMd);
                    toast("Section updated", "success");
                });
            }
        } catch (err) {
            toast("Rephrase failed", "error");
        }
    }
}

function showSuggestionPicker(suggestions, onSelect) {
    const overlay = document.createElement('div');
    overlay.className = 'modal-overlay';
    overlay.style.display = 'flex';
    
    const modal = document.createElement('div');
    modal.className = 'modal-content';
    modal.style.maxWidth = '600px';
    modal.innerHTML = `
        <h3>Select a Version</h3>
        <div class="suggestions-list">
            ${suggestions.map((s, i) => `
                <div class="suggestion-card" data-index="${i}">
                    <pre>${s}</pre>
                </div>
            `).join('')}
        </div>
        <div style="margin-top: 15px; display: flex; justify-content: flex-end;">
            <button class="btn btn-ghost" id="cancelSuggestion">Cancel</button>
        </div>
    `;
    
    overlay.appendChild(modal);
    document.body.appendChild(overlay);
    
    modal.querySelectorAll('.suggestion-card').forEach(card => {
        card.addEventListener('click', () => {
            onSelect(suggestions[card.dataset.index]);
            document.body.removeChild(overlay);
        });
    });
    
    document.getElementById('cancelSuggestion').addEventListener('click', () => {
        document.body.removeChild(overlay);
    });
}
