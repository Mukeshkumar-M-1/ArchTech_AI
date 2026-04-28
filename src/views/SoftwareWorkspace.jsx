import React, { useState, useEffect } from 'react';
import ReactMarkdown from 'react-markdown';
import { 
  FolderTree, 
  FileCode, 
  Play, 
  Terminal as TerminalIcon, 
  ChevronRight, 
  ChevronDown,
  Download,
  CheckCircle2,
  AlertCircle,
  Hash,
  Database,
  Cpu,
  Zap,
  Activity,
  FileText
} from 'lucide-react';
import { motion } from 'framer-motion';

export default function SoftwareWorkspace({ project: activeProject }) {
  const [projectData, setProjectData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [isGenerating, setIsGenerating] = useState(false);
  const [generatedDoc, setGeneratedDoc] = useState(null);
  const [activeLayer, setActiveLayer] = useState('code'); // 'code' or 'doc'
  const [activeFile, setActiveFile] = useState('main.c');
  const [terminalOutput, setTerminalOutput] = useState([
    '$ archtech-sys --v3-engine',
    'Synthesizing Low-Level Interface Layer...',
    'HAL Compliance Verified. Generating Test Vectors...',
    'Ready for code execution.'
  ]);

  const fileTree = {
    name: 'ArchTech_Project',
    type: 'dir',
    children: [
      { name: 'main.c', type: 'file' },
      { name: 'hal_interface.h', type: 'file' },
      { 
        name: 'test', 
        type: 'dir',
        children: [
          { name: 'test_logic.py', type: 'file' },
        ]
      }
    ]
  };

  const codeSnippets = {
    'main.c': `#include "hal_interface.h"\n\n/* High-Throughput Data Loop */\nvoid process_telemetry() {\n    uint8_t buffer[1024];\n    if (hal_uart_available(UART_CH_0)) {\n        hal_uart_read(UART_CH_0, buffer, 1024);\n        // Low-level Interface Logic\n        can_transmit(CAN_BUS_A, buffer);\n    }\n}\n\nint main() {\n    hal_init_all();\n    while(1) { process_telemetry(); }\n}`,
    'hal_interface.h': `/* Standard Low-Level Call Interface */\n#ifndef HAL_INTERFACE_H\n#define HAL_INTERFACE_H\n\nvoid hal_init_all();\nvoid hal_uart_read(int port, uint8_t* buf, int len);\nvoid can_transmit(int bus, uint8_t* data);\n\n#endif`,
    'test_logic.py': `def test_interface_compliance():\n    \"\"\"Automated Requirement-Based Test Case\"\"\"\n    req_id = "SYRS-04"\n    print(f"Verifying Compliance for {req_id}...")\n    assert hal_check_latency() < 150 # ms\n    print("Verification Passed.")`,
  };

  const runProject = () => {
    setTerminalOutput([
      ...terminalOutput, 
      `$ python3 ${activeFile}`, 
      '--- ARCHTECH CORE V3.0 STARTING ---',
      'Engine status: ACTIVE (Mode: production)',
      'Session successfully terminated.'
    ]);
  };

  const handleGenerate = async () => {
    if (!activeProject?.id) return;
    setIsGenerating(true);
    try {
      console.log(`[FRONTEND] Sending POST request to /api/projects/${activeProject.id}/generate`);
      const res = await fetch(`/api/projects/${activeProject.id}/generate`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ doc_types: ['SRS', 'SDD'] })
      });
      console.log(`[FRONTEND] Received response: ${res.status}`);
      if (!res.ok) throw new Error('Generation failed');
      alert("Software Artifacts synthesized successfully.");
    } catch (err) {
      alert("Synthesis failed.");
    } finally {
      setIsGenerating(false);
    }
  };

  return (
    <div className="grid grid-cols-12 gap-8 h-full overflow-hidden">
      
      {/* Sidebar Navigation */}
      <div className="col-span-12 xl:col-span-3 flex flex-col bg-slate-50 border border-slate-100 rounded-[32px] overflow-hidden shadow-sm">
        <div className="p-6 border-b border-slate-200 bg-white flex items-center justify-between">
           <div className="flex items-center gap-3 font-extrabold text-slate-800 text-sm tracking-tight">
             <div className="p-1.5 bg-blue-100 text-blue-600 rounded-lg"><FolderTree size={16} /></div>
             Source Explorer
           </div>
           <button className="text-slate-400 hover:text-blue-600 transition-colors"><Download size={14} /></button>
        </div>
        <div className="flex-1 overflow-y-auto p-4 custom-scrollbar">
           <FileNode node={fileTree} activeFile={activeFile} onSelect={setActiveFile} />
        </div>
        <div className="p-6 border-t border-slate-200 bg-white">
           <div className="flex items-center justify-between text-[11px] font-black text-slate-400 uppercase tracking-[0.2em] mb-4">
              AI Context Status
           </div>
           <div className="flex items-center gap-3 p-3 bg-blue-50 border border-blue-100 rounded-2xl">
              <div className="p-2 bg-white rounded-xl text-blue-600 shadow-sm"><Database size={16} /></div>
              <div>
                <div className="text-xs font-bold text-blue-900">Vector DB Linked</div>
                <div className="text-[10px] text-blue-600">4.2M Knowledge Nodes</div>
              </div>
           </div>
        </div>
      </div>

      {/* Editor & Console Area */}
      <div className="col-span-12 xl:col-span-9 flex flex-col h-full gap-8">
        
        {/* Modern Code Surface */}
        <div className="flex-1 bg-slate-900 rounded-[32px] overflow-hidden shadow-2xl flex flex-col border border-white/5">
           <div className="px-8 py-5 bg-[#0f172a]/80 backdrop-blur-md flex items-center justify-between border-b border-white/5">
              <div className="flex items-center gap-3 text-xs font-mono">
                 <div className="flex gap-1.5">
                    <div className="w-2.5 h-2.5 rounded-full bg-slate-700"></div>
                    <div className="w-2.5 h-2.5 rounded-full bg-slate-700"></div>
                    <div className="w-2.5 h-2.5 rounded-full bg-slate-700"></div>
                 </div>
                 <span className="text-slate-500 ml-4 font-bold">ARC-X / src / {activeFile}</span>
              </div>
              <div className="flex items-center gap-4">
                 <div className="flex bg-slate-800 p-1 rounded-xl">
                    <button 
                      onClick={() => setActiveLayer('code')}
                      className={`px-4 py-1.5 rounded-lg text-[10px] font-black uppercase tracking-widest transition-all ${activeLayer === 'code' ? 'bg-slate-700 text-white shadow-lg' : 'text-slate-500 hover:text-slate-300'}`}
                    >
                      Code
                    </button>
                    <button 
                      onClick={() => setActiveLayer('doc')}
                      className={`px-4 py-1.5 rounded-lg text-[10px] font-black uppercase tracking-widest transition-all ${activeLayer === 'doc' ? 'bg-slate-700 text-white shadow-lg' : 'text-slate-500 hover:text-slate-300'}`}
                    >
                      SRS/SDD
                    </button>
                 </div>
                 <button 
                  onClick={handleGenerate}
                  disabled={isGenerating}
                  className="px-6 py-2 bg-blue-600 text-white rounded-xl text-xs font-bold hover:bg-blue-500 transition-all shadow-lg shadow-blue-900/40 flex items-center gap-2 disabled:opacity-50"
                 >
                    {isGenerating ? <Activity size={12} className="animate-spin" /> : <Zap size={12} />}
                    Synthesize SRS
                 </button>
              </div>
           </div>
           
           <div className="flex-1 p-10 font-mono text-sm leading-relaxed overflow-y-auto custom-scrollbar-dark selection:bg-blue-500/30">
              {activeLayer === 'doc' ? (
                <div className="max-w-4xl mx-auto py-10 prose prose-invert prose-slate prose-headings:text-white prose-p:text-slate-400 prose-table:border prose-table:border-white/10 prose-table:rounded-xl">
                   {generatedDoc ? (
                     <ReactMarkdown>{generatedDoc.content}</ReactMarkdown>
                   ) : (
                     <div className="text-center py-20">
                        <FileText size={48} className="mx-auto text-slate-700 mb-4" />
                        <h4 className="text-xl font-bold text-slate-500">No Software Artifacts Synthesized</h4>
                        <p className="text-slate-600 text-sm mt-2">Click 'Synthesize SRS' to generate specs from requirements.</p>
                     </div>
                   )}
                </div>
              ) : (
                <>
                  {codeSnippets[activeFile]?.split('\n').map((line, i) => (
                    <div key={i} className="flex gap-8 group">
                      <span className="text-slate-600 w-8 text-right select-none opacity-50 group-hover:opacity-100">{i + 1}</span>
                      <span className={line.trim().startsWith('import') || line.trim().startsWith('from') ? 'text-indigo-400' : line.trim().startsWith('def') ? 'text-blue-400' : 'text-slate-300'}>
                        {line}
                      </span>
                    </div>
                  ))}
                  <div className="inline-block w-2.5 h-5 bg-blue-500 ml-10 animate-pulse align-middle mt-2 rounded-sm"></div>
                </>
              )}
           </div>
        </div>

        {/* Terminal Surface */}
        <div className="h-56 bg-slate-950 rounded-[32px] p-8 font-mono text-xs text-slate-400 overflow-y-auto shadow-2xl border border-white/5 relative group">
          <div className="absolute top-4 right-8 flex items-center gap-3 opacity-0 group-hover:opacity-100 transition-opacity">
             <button className="p-2 bg-white/5 hover:bg-white/10 rounded-lg" onClick={() => setTerminalOutput(['$ clear'])}><AlertCircle size={14} /></button>
          </div>
          <div className="flex items-center gap-2 mb-4 text-slate-500 uppercase font-black tracking-[0.3em] text-[9px]">
            <TerminalIcon size={12} className="text-blue-500" /> System Integration Engine Output
          </div>
          <div className="space-y-1.5">
             {terminalOutput.map((line, i) => (
                <div key={i} className="flex gap-3">
                   <span className="text-slate-700 select-none">[{new Date().toLocaleTimeString([], {hour: '2-digit', minute:'2-digit'})}]</span>
                   <span className={line.startsWith('$') ? 'text-blue-500 font-bold' : line.includes('ACTIVE') || line.includes('Ready') ? 'text-emerald-400' : 'text-slate-300'}>{line}</span>
                </div>
             ))}
          </div>
        </div>
      </div>
    </div>
  );
}

function FileNode({ node, activeFile, onSelect, depth = 0 }) {
  const [isOpen, setIsOpen] = useState(true);
  const isDir = node.type === 'dir';
  const isActive = activeFile === node.name;

  return (
    <div style={{ paddingLeft: depth * 12 }}>
      <div 
        className={`flex items-center gap-2 py-2 px-3 rounded-xl cursor-pointer transition-all mb-1
          ${isActive ? 'bg-white shadow-md text-blue-600 scale-[1.02]' : 'hover:bg-white/50 text-slate-600 hover:text-slate-900'}
        `}
        onClick={() => isDir ? setIsOpen(!isOpen) : onSelect(node.name)}
      >
        {isDir ? (isOpen ? <ChevronDown size={14}/> : <ChevronRight size={14}/>) : <FileCode size={12} className={isActive ? 'text-blue-600' : 'text-slate-400'} />}
        <span className={`text-[13px] ${isActive ? 'font-black' : 'font-semibold'}`}>{node.name}</span>
      </div>
      {isDir && isOpen && node.children && (
        <div className="border-l border-slate-200 ml-4 py-1">
          {node.children.map((child, i) => (
            <FileNode key={i} node={child} activeFile={activeFile} onSelect={onSelect} depth={depth + 0.5} />
          ))}
        </div>
      )}
    </div>
  );
}
