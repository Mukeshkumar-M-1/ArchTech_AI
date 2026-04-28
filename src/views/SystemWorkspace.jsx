import React, { useState, useEffect } from 'react';
import ReactMarkdown from 'react-markdown';
import { 
  FileText, 
  Share2, 
  Download, 
  History, 
  Zap, 
  Plus, 
  CheckCircle2,
  AlertTriangle,
  ArrowUpRight,
  ChevronRight,
  Layers,
  Activity
} from 'lucide-react';
import { motion } from 'framer-motion';

import { useParams } from 'react-router-dom';

export default function SystemWorkspace({ project: activeProject }) {
  const [activeTab, setActiveTab] = useState('doc');
  const [projectData, setProjectData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [isGenerating, setIsGenerating] = useState(false);
  const [generatedDoc, setGeneratedDoc] = useState(null);

  const fetchProject = async () => {
    if (!activeProject?.id) return;
    try {
      console.log(`[FRONTEND] Sending GET request to /api/projects/${activeProject.id}`);
      const res = await fetch(`/api/projects/${activeProject.id}`);
      console.log(`[FRONTEND] Received response: ${res.status}`);
      const data = await res.json();
      setProjectData(data);
      // Find SyRS in documents
      const syrs = data.documents?.find(d => d.doc_type === 'SYRS');
      if (syrs) setGeneratedDoc(syrs);
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchProject();
  }, [activeProject]);

  const handleGenerate = async () => {
    setIsGenerating(true);
    try {
      console.log(`[FRONTEND] Sending POST request to /api/projects/${activeProject.id}/generate`);
      const res = await fetch(`/api/projects/${activeProject.id}/generate`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ doc_types: ['SYRS'] })
      });
      console.log(`[FRONTEND] Received response: ${res.status}`);
      if (!res.ok) throw new Error('Generation failed');
      await fetchProject(); // Refresh
      alert("SyRS synthesized successfully.");
    } catch (err) {
      alert("Synthesis failed.");
    } finally {
      setIsGenerating(false);
    }
  };

  return (
    <div className="grid grid-cols-12 gap-8 h-full">
      
      {/* Editor Surface */}
      <div className="col-span-12 xl:col-span-8 flex flex-col h-full glass-panel rounded-[32px] overflow-hidden">
        
        {/* Editor Toolbar */}
        <div className="px-8 py-6 bg-white/50 border-b border-white/20 flex items-center justify-between">
           <div className="flex bg-slate-100 p-1 rounded-2xl">
              <button 
                onClick={() => setActiveTab('doc')}
                className={`px-6 py-2.5 rounded-xl text-sm font-bold transition-all ${activeTab === 'doc' ? 'bg-white shadow-md text-blue-600' : 'text-slate-500 hover:text-slate-700'}`}
              >
                SyRS Document
              </button>
              <button 
                onClick={() => setActiveTab('flow')}
                className={`px-6 py-2.5 rounded-xl text-sm font-bold transition-all ${activeTab === 'flow' ? 'bg-white shadow-md text-blue-600' : 'text-slate-500 hover:text-slate-700'}`}
              >
                Integrated Visio
              </button>
           </div>
           
           <div className="flex items-center gap-3">
              <button 
                onClick={handleGenerate}
                disabled={isGenerating}
                className="flex items-center gap-2 px-4 py-2 bg-blue-600 text-white rounded-xl text-xs font-bold hover:bg-blue-500 transition-all shadow-md disabled:opacity-50"
              >
                {isGenerating ? <Activity className="animate-spin" size={14} /> : <Zap size={14} />}
                {isGenerating ? 'Synthesizing...' : 'Synthesize SyRS'}
              </button>
              <div className="flex items-center gap-2 px-4 py-2 bg-emerald-50 text-emerald-600 rounded-xl text-xs font-bold ring-1 ring-emerald-100">
                <CheckCircle2 size={14} />
                {generatedDoc ? 'Draft Ready' : 'Baseline Synced'}
              </div>
           </div>
        </div>

        {/* Content Area */}
        <div className="flex-1 overflow-y-auto p-12 bg-white/30">
          {activeTab === 'doc' ? (
            <div className="max-w-4xl mx-auto space-y-12 pb-20">
              <header className="border-b border-slate-100 pb-10">
                 <div className="text-4xl font-extrabold text-slate-900 leading-tight mb-4 tracking-tight">System Requirements Specification (SyRS)</div>
                 <div className="flex items-center gap-6 text-sm text-slate-400 font-bold">
                    <span className="flex items-center gap-2 px-3 py-1 bg-slate-100 rounded-lg">{generatedDoc ? `v1.0-${generatedDoc.id.slice(-4)}` : 'Draft v1.4.2'}</span>
                    <span>Last Edit: {generatedDoc ? new Date(generatedDoc.created_at).toLocaleTimeString() : 'Today, 10:24 PM'}</span>
                    <span className="flex items-center gap-2 text-blue-500 cursor-pointer"><Download size={14} /> Download ODT</span>
                 </div>
              </header>

              {generatedDoc ? (
                <div className="prose prose-slate max-w-none prose-headings:font-black prose-p:font-medium prose-table:border prose-table:rounded-xl">
                  <ReactMarkdown>{generatedDoc.content}</ReactMarkdown>
                </div>
              ) : (
                <div className="space-y-10">
                  <section>
                     <h3 className="text-xl font-bold text-slate-800 mb-4 tracking-tight">1. Project Scope & Architecture</h3>
                     <div className="p-8 bg-blue-600 text-white rounded-[24px] shadow-xl relative overflow-hidden group">
                        <div className="relative z-10">
                          <p className="text-blue-100 font-medium leading-relaxed">
                            ArchTech V3 Core operates as the central cognitive engine for high-throughput space-to-ground telemetry. 
                            The system architecture must maintain strict adherence to IEEE 12207 standards for system life cycle processes.
                          </p>
                        </div>
                        <div className="absolute right-[-20px] bottom-[-20px] opacity-10 group-hover:scale-110 transition-transform">
                          <Layers size={140} />
                        </div>
                     </div>
                  </section>

                  <section>
                     <h3 className="text-xl font-bold text-slate-800 mb-6 tracking-tight">2. Extracted Requirements</h3>
                     <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                        {loading ? (
                          <div className="col-span-2 text-slate-400 font-bold p-8 text-center bg-slate-50 rounded-3xl">Parsing Technical Baseline...</div>
                        ) : projectData?.requirements?.length > 0 ? (
                          projectData.requirements.map(req => (
                            <ReqNode key={req.id} id={req.category || 'REQ'} text={req.text} severity={req.severity || 'Medium'} />
                          ))
                        ) : (
                          <div className="col-span-2 text-slate-400 font-bold p-8 text-center bg-slate-50 rounded-3xl">No requirements extracted yet. Run Synthesis.</div>
                        )}
                        {!loading && (
                          <div className="border-2 border-dashed border-slate-100 rounded-3xl flex items-center justify-center p-8 text-slate-400 font-bold text-sm cursor-pointer hover:border-blue-200 hover:bg-slate-50 transition-all">
                             <Plus size={16} className="mr-2" /> Add Requirement
                          </div>
                        )}
                     </div>
                  </section>
                </div>
              )}
            </div>
          ) : (
            <div className="h-full flex flex-col items-center justify-center">
               <div className="w-full max-w-3xl aspect-[1.6/1] bg-white rounded-[40px] shadow-2xl border border-slate-100 p-12 relative overflow-hidden">
                  <div className="absolute inset-0 bg-[radial-gradient(#e2e8f0_1px,transparent_1px)] [background-size:24px_24px] opacity-50"></div>
                  <div className="relative z-10 flex flex-col h-full">
                     <div className="flex justify-between items-center mb-12">
                        <div className="px-4 py-2 bg-slate-900 text-white rounded-xl text-[10px] font-black uppercase tracking-widest">Active Flow Engine / Mermaid</div>
                        <div className="flex gap-2">
                           <div className="w-3 h-3 rounded-full bg-red-400"></div>
                           <div className="w-3 h-3 rounded-full bg-amber-400"></div>
                           <div className="w-3 h-3 rounded-full bg-green-400"></div>
                        </div>
                     </div>
                     <div className="flex-1 flex flex-col items-center justify-center gap-8">
                        <div className="px-10 py-5 bg-blue-50 border-2 border-blue-200 rounded-2xl text-blue-800 font-bold shadow-sm">Ground Control Segment</div>
                        <div className="w-0.5 h-12 bg-slate-200"></div>
                        <div className="flex gap-10">
                           <div className="px-8 py-4 bg-white border border-slate-200 rounded-xl text-slate-700 font-bold shadow-sm hover:border-blue-400 transition-colors">Uplink Module</div>
                           <div className="px-8 py-4 bg-white border border-slate-200 rounded-xl text-slate-700 font-bold shadow-sm hover:border-blue-400 transition-colors">Downlink Module</div>
                        </div>
                     </div>
                  </div>
               </div>
               <p className="mt-8 text-slate-400 font-medium flex items-center gap-2">
                  <Zap size={14} className="text-amber-400" />
                  Live Syncing with ODT Baseline
               </p>
            </div>
          )}
        </div>
      </div>

      {/* Side Intelligence Panel */}
      <div className="col-span-12 xl:col-span-4 flex flex-col gap-8">
        
        <div className="bg-slate-900 rounded-[32px] p-8 text-white shadow-2xl relative overflow-hidden">
           <div className="absolute top-[-10%] right-[-10%] w-[50%] h-[50%] bg-blue-600 rounded-full blur-[80px] opacity-20"></div>
           <div className="relative z-10">
              <h3 className="text-xl font-bold mb-6 flex items-center gap-3">
                 <Zap className="text-blue-400" />
                 AI Synthesis Core
              </h3>
              <div className="space-y-4">
                 <AiInsight text="Extracted 12 nodes from TechSpec.pdf" type="success" />
                 <AiInsight text="3 orphans detected in Hardware Mapping" type="warning" />
                 <AiInsight text="ICD consistency check: 100% Match" type="success" />
              </div>
              <button className="w-full mt-10 py-4 bg-blue-600 rounded-2xl font-bold text-sm hover:bg-blue-500 transition-all shadow-lg shadow-blue-900/50 flex items-center justify-center gap-2">
                 Run Advanced Validation
                 <ArrowUpRight size={16} />
              </button>
           </div>
        </div>

        <div className="bg-white rounded-[32px] p-8 border border-slate-100 shadow-xl">
           <h3 className="text-lg font-bold text-slate-900 mb-6 flex items-center gap-3">
              <Share2 className="text-indigo-600" size={20} />
              Artifact Export
           </h3>
           <div className="space-y-3">
              <ExportBtn label="Convert to ODT (LibreOffice)" icon={FileText} color="indigo" />
              <ExportBtn label="Share Collaborative Link" icon={Plus} color="slate" />
           </div>
        </div>

      </div>

    </div>
  );
}

function ReqNode({ id, text, severity }) {
  return (
    <div className="p-6 bg-white border border-slate-100 rounded-3xl shadow-sm hover:shadow-md transition-all group">
       <div className="flex items-center justify-between mb-3">
          <span className="text-[10px] font-black text-blue-600 tracking-widest uppercase">{id}</span>
          <span className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${severity === 'High' ? 'bg-red-50 text-red-600' : 'bg-slate-100 text-slate-500'}`}>{severity}</span>
       </div>
       <p className="text-sm font-semibold text-slate-700 leading-relaxed group-hover:text-slate-900 transition-colors">{text}</p>
    </div>
  );
}

function AiInsight({ text, type }) {
  return (
    <div className="flex items-start gap-3 p-3.5 bg-white/5 border border-white/10 rounded-2xl">
       {type === 'success' ? <CheckCircle2 className="text-emerald-400 mt-1" size={16} /> : <AlertTriangle className="text-amber-400 mt-1" size={16} />}
       <p className="text-sm text-slate-300 font-medium">{text}</p>
    </div>
  );
}

function ExportBtn({ label, icon: Icon, color }) {
  return (
    <button className={`w-full flex items-center justify-between p-4 bg-${color}-50 border border-${color}-100 rounded-2xl text-${color}-600 font-bold text-sm hover:shadow-md transition-all`}>
       <div className="flex items-center gap-3">
          <Icon size={18} />
          {label}
       </div>
       <ChevronRight size={14} className="opacity-40" />
    </button>
  );
}
