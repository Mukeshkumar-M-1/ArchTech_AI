// Application state management
let appState = {
    // Requirements data
    requirements: [],
    selectedIds: new Set(),
    
    // Document generation
    chainDocs: {}, // { SyRS: md, HRS: md, ... }
    activeChainDoc: null,
    currentMd: "",
    
    // UI state
    activeKwFilter: null,
    activeReqCategory: 'all',
    docsGenerated: 0,
    
    // Constants
    PROTOCOLS: [
        "uart", "usart", "spi", "i2c", "can", "rs422", "rs232", "pcie", "pci", 
        "jtag", "adc", "dac", "ethernet"
    ],
    CHAIN_TYPES: ["SyRS", "HRS", "SRS", "SDD"],
    
    // DOM element references
    elements: {},
    abortController: null
};

// Initialize the application state
export function initializeApp() {
    loadState();
    console.log("Application state initialized");
}

// Load state from localStorage
function loadState() {
    try {
        const savedPath = localStorage.getItem('archtech_path');
        if (savedPath && appState.elements.pathInput) {
            appState.elements.pathInput.value = savedPath;
        }
        
        const savedSelected = localStorage.getItem('archtech_selected');
        if (savedSelected) {
            appState.selectedIds = new Set(JSON.parse(savedSelected));
        }
    } catch (e) {
        console.error("Failed to load state", e);
    }
}

// Save specific state to localStorage
export function saveState() {
    try {
        if (appState.elements.pathInput) {
            localStorage.setItem('archtech_path', appState.elements.pathInput.value);
        }
        localStorage.setItem('archtech_selected', JSON.stringify([...appState.selectedIds]));
    } catch (e) {
        console.error("Failed to save state", e);
    }
}

// State getters
export function getRequirements() {
    return appState.requirements;
}

export function getSelectedIds() {
    return appState.selectedIds;
}

export function getChainDocs() {
    return appState.chainDocs;
}

export function getActiveChainDoc() {
    return appState.activeChainDoc;
}

export function getCurrentMd() {
    return appState.currentMd;
}

export function getActiveKwFilter() {
    return appState.activeKwFilter;
}

export function getDocsGenerated() {
    return appState.docsGenerated;
}

export function getProtocols() {
    return appState.PROTOCOLS;
}

export function getChainTypes() {
    return appState.CHAIN_TYPES;
}

export function getActiveReqCategory() {
    return appState.activeReqCategory;
}

export function getElements() {
    return appState.elements;
}

// State setters
export function setRequirements(requirements) {
    appState.requirements = requirements;
}

export function setSelectedIds(selectedIds) {
    appState.selectedIds = selectedIds;
}

export function setChainDocs(chainDocs) {
    appState.chainDocs = chainDocs;
}

export function setActiveChainDoc(activeChainDoc) {
    appState.activeChainDoc = activeChainDoc;
}

export function setCurrentMd(currentMd) {
    appState.currentMd = currentMd;
}

export function setActiveKwFilter(activeKwFilter) {
    appState.activeKwFilter = activeKwFilter;
}

export function setDocsGenerated(docsGenerated) {
    appState.docsGenerated = docsGenerated;
}

export function setActiveReqCategory(activeReqCategory) {
    appState.activeReqCategory = activeReqCategory;
}

export function setElements(elements) {
    appState.elements = elements;
}

export function getAbortController() {
    return appState.abortController;
}

export function setAbortController(ac) {
    appState.abortController = ac;
}

// Helper functions for state management
export function addSelectedId(id) {
    appState.selectedIds.add(id);
    saveState();
}

export function removeSelectedId(id) {
    appState.selectedIds.delete(id);
    saveState();
}

export function clearSelectedIds() {
    appState.selectedIds.clear();
    saveState();
}

export function incrementDocsGenerated() {
    appState.docsGenerated++;
}

// Initialize DOM element references
export function initializeElements() {
    appState.elements = {
        // Header elements
        statReqs: document.getElementById("stat-reqs"),
        statSelected: document.getElementById("stat-selected"),
        statProtos: document.getElementById("stat-protos"),
        statDocs: document.getElementById("stat-docs"),
        
        // Chain pipeline elements
        chainPipeline: document.getElementById("chainPipeline"),
        cpTechSpec: document.getElementById("cp-TechSpec"),
        
        // Sidebar elements
        pathInput: document.getElementById("pathInput"),
        browseFolderBtn: document.getElementById("browseFolderBtn"),
        folderInput: document.getElementById("folderInput"),
        browseFileBtn: document.getElementById("browseFileBtn"),
        requirementInput: document.getElementById("requirementInput"),
        scanBtn: document.getElementById("scanBtn"),
        keywordCloud: document.getElementById("keywordCloud"),
        reqSearch: document.getElementById("reqSearch"),
        selectAllBtn: document.getElementById("selectAllBtn"),
        clearAllBtn: document.getElementById("clearAllBtn"),
        reqTypeTabs: document.getElementById("reqTypeTabs"),
        reqList: document.getElementById("reqList"),
        warehouseBtn: document.getElementById("warehouseBtn"),
        warehouseInput: document.getElementById("warehouseInput"),
        warehouseStatus: document.getElementById("warehouseStatus"),
        warehouseList: document.getElementById("warehouseList"),
        warehouseSearch: document.getElementById("warehouseSearch"),
        
        // Tab elements
        tabGenerate: document.querySelector('.tab[data-tab="generate"]'),
        tabCode: document.querySelector('.tab[data-tab="code"]'),
        tabTrace: document.querySelector('.tab[data-tab="trace"]'),
        
        // Generate tab elements
        templateType: document.getElementById("templateType"),
        userQuery: document.getElementById("userQuery"),
        genBtn: document.getElementById("genBtn"),
        chainBtn: document.getElementById("chainBtn"),
        stopBtn: document.getElementById("stopBtn"),
        uploadTemplateBtn: document.getElementById("uploadTemplateBtn"),
        templateInput: document.getElementById("templateInput"),
        progressWrap: document.getElementById("progressWrap"),
        progressFill: document.getElementById("progressFill"),
        progressPct: document.getElementById("progressPct"),
        progressLabel: document.getElementById("progressLabel"),
        chainTabs: document.getElementById("chainTabs"),
        docTitle: document.getElementById("docTitle"),
        docPreview: document.getElementById("docPreview"),
        saveBtn: document.getElementById("saveBtn"),
        copyBtn: document.getElementById("copyBtn"),
        downloadBtn: document.getElementById("downloadBtn"),
        printBtn: document.getElementById("printBtn"),
        
        // Outline elements
        outlinePanel: document.getElementById("outlinePanel"),
        outlineContent: document.getElementById("outlineContent"),
        
        // Code tab elements
        codeGenBtn: document.getElementById("codeGenBtn"),
        codePanel: document.getElementById("codePanel"),
        
        // Traceability elements
        traceBtn: document.getElementById("traceBtn"),
        exportExcelBtn: document.getElementById("exportExcelBtn"),
        tracePanel: document.getElementById("tracePanel"),
        
        // Toast element
        toast: document.getElementById("toast")
    };
    
    // Chain steps
    appState.elements.cpSteps = {};
    appState.CHAIN_TYPES.forEach(type => {
        appState.elements.cpSteps[type] = document.getElementById(`cp-${type}`);
    });
}